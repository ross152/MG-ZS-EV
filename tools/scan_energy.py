#!/usr/bin/env python3
"""Read-only MG ZS EV (2023) companion analysis for Pelican scan exports."""
from __future__ import annotations

import argparse
import bisect
import csv
import json
import math
import re
import shutil
import sqlite3
import statistics
import tempfile
import zipfile
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

VERSION = "0.9.7"


def dashboard_soc(raw):
    """Empirical 2023 LR estimate, restricted to eight observed endpoints."""
    if raw is None or not 21.7 <= round(raw, 6) <= 77.3:
        return None
    return round(raw * 1.062446612 + 1.36287036, 2)


def recovery_events(pairs, max_gap):
    """Split observed pack return at zero crossings and gaps. No brake attribution."""
    events = []
    active = None
    for a, b in zip(pairs, pairs[1:]):
        dt = b[0] - a[0]
        if not 0 < dt <= min(max_gap, 2) or min(a[3], b[3]) >= 0:
            active = None
            continue
        if active is None or a[3] >= 0:
            active = dict(returned_kwh=0.0, peak_kw=0.0, seconds=0.0)
            events.append(active)
        active["returned_kwh"] += split_energy(a[3], b[3], dt)[1]
        active["peak_kw"] = max(active["peak_kw"], -min(a[3], b[3]))
        active["seconds"] += dt if max(a[3], b[3]) <= 0 else dt * abs(min(a[3], b[3]) / (a[3]-b[3]))
    return events


# Validated 2023 Australian Long Range signal definitions.
# DID: (response CAN ID, ISO-TP single-frame length, raw bytes, scale, offset).
SPECS = {
    "B042": ("7ED", 5, 2, 0.25, 0.0),       # HV pack volts
    "B043": ("7ED", 5, 2, 0.025, -1000.0),   # HV pack amps
    "B101": ("768", 6, 3, 1.0, 0.0),        # odometer km
    "B046": ("7ED", 5, 2, 0.1, 0.0),        # raw BMS SOC
}
MAX_MEMBER_BYTES = 512 * 1024 * 1024


@contextmanager
def readonly_database(source: Path):
    """Copy SQLite plus WAL to isolated scratch; never modify input or extract paths."""
    with tempfile.TemporaryDirectory(prefix="mg-scan-") as tmp:
        db = Path(tmp) / "db.sqlite"
        if zipfile.is_zipfile(source):
            with zipfile.ZipFile(source) as archive:
                names = archive.namelist()
                candidates = [n for n in names if PurePosixPath(n).name in ("db.sqlite", "recorded.sqlite")]
                if len(candidates) != 1:
                    raise ValueError("Expected exactly one db.sqlite or recorded.sqlite in the archive")
                name = candidates[0]
                for suffix in ("", "-wal", "-shm"):
                    member = name + suffix
                    if member not in names:
                        continue
                    if names.count(member) != 1:
                        raise ValueError("Duplicate SQLite member in ZIP")
                    info = archive.getinfo(member)
                    if info.file_size > MAX_MEMBER_BYTES:
                        raise ValueError("SQLite member exceeds 512 MiB limit")
                    with archive.open(info) as src, Path(str(db) + suffix).open("wb") as dst:
                        shutil.copyfileobj(src, dst)
        else:
            if not source.is_file():
                raise ValueError("Source must be an existing ZIP or SQLite file")
            for suffix in ("", "-wal", "-shm"):
                file = Path(str(source) + suffix)
                if file.is_file():
                    shutil.copyfile(file, Path(str(db) + suffix))
        # Do not use immutable=1: that can ignore an exported WAL.
        conn = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
        try:
            # Compatibility view exists only in this isolated connection.
            tables = {r[0].lower() for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if 'zcommandresponse' not in tables and {'commands', 'command_texts', 'sessions'} <= tables:
                conn.execute("""CREATE TEMP VIEW ZCOMMANDRESPONSE AS
                    SELECT c.key AS Z_PK, s.session AS ZSESSION,
                           s.started + c.at_us / 1000000.0 AS ZTIMESTAMP,
                           t.command AS ZCOMMAND, c.response AS ZRESPONSE
                    FROM main.commands c
                    JOIN main.command_texts t ON t.id = c.command
                    JOIN main.sessions s ON s.session = (c.key >> 24)""")
                if conn.execute('SELECT count(*) FROM ZCOMMANDRESPONSE').fetchone() != conn.execute(
                        'SELECT count(*) FROM commands').fetchone():
                    raise ValueError("Unrecognised Pelican session or command mapping")
            conn.execute("PRAGMA query_only = ON")
            yield conn
        finally:
            conn.close()


def decode(command, response):
    """Return (DID, decoded value), checking positive service, CAN ID and length."""
    if not isinstance(command, str):
        return None
    cmd = re.sub(r"\s+", "", command.upper())
    m = re.fullmatch(r"22([0-9A-F]{4})[0-9A-F]?", cmd)
    if not m or m[1] not in SPECS or response is None:
        return None
    did = m[1]
    hdr, size, count, scale, offset = SPECS[did]
    if isinstance(response, bytes):
        response = response.decode("ascii", errors="replace")
    if not isinstance(response, str):
        return None
    # ISO-TP single frame; optional trailing CAN padding, never search arbitrary payloads.
    pattern = re.compile(
        rf"{hdr}{size:02X}62{did}([0-9A-F]{{{count*2}}})(?:[0-9A-F]{{2}}){{0,{7-size}}}"
    )
    values = set()
    for line in response.splitlines():
        line = re.sub(r"\s+", "", line.upper())
        match = pattern.fullmatch(line)
        if match:
            values.add(int(match[1], 16))
    if len(values) != 1:
        return None
    value = values.pop() * scale + offset
    if did == "B042" and not 0 < value <= 500:
        return None
    if did == "B046" and not 0 <= value <= 100:
        return None
    return did, value


def pair_samples(volts, amps, max_skew):
    """Nearest chronological, one-to-one pairs; don't reuse old voltage samples."""
    volts = sorted(volts)
    times = [t for t, _ in volts]
    pairs = []
    first_unused = 0
    for t, i in sorted(amps):
        idx = bisect.bisect_left(times, t, lo=first_unused)
        choices = [j for j in (idx - 1, idx) if first_unused <= j < len(times)]
        if not choices:
            continue
        j = min(choices, key=lambda k: (abs(times[k] - t), k))
        skew = abs(times[j] - t)
        if skew > max_skew:
            continue
        tv, v = volts[j]
        first_unused = j + 1
        pairs.append((t, v, i, v * i / 1000, skew))
    return pairs


def split_energy(a, b, seconds):
    """Integrate a linear power segment, splitting exactly at a zero crossing."""
    hours = seconds / 3600
    if a * b >= 0:
        energy = (a + b) * hours / 2
        return max(energy, 0), max(-energy, 0)
    fraction = abs(a) / (abs(a) + abs(b))
    left, right = a * hours * fraction / 2, b * hours * (1 - fraction) / 2
    return max(left, 0) + max(right, 0), max(-left, 0) + max(-right, 0)


def analyze(rows, max_skew=0.5, max_gap=5.0):
    """One session only; rows are (timestamp, command, response)."""
    stamps, signals = [], defaultdict(dict)
    missing_power = 0
    invalid = defaultdict(set)
    for t, cmd, response in rows:
        if not isinstance(t, (int, float)) or not math.isfinite(t):
            continue
        stamps.append(t)
        if response is None and isinstance(cmd, str) and cmd.startswith(("22B042", "22B043")):
            missing_power += 1
        decoded = decode(cmd, response)
        if decoded:
            did, val = decoded
            if t in signals[did] and signals[did][t] != val:
                invalid[did].add(t)
            signals[did][t] = val
    data = {did: sorted((t, v) for t, v in signals[did].items() if t not in invalid[did])
            for did in SPECS}
    start = min(stamps) if stamps else 0
    duration = max(stamps) - start if stamps else 0
    pairs = pair_samples(data["B042"], data["B043"], max_skew)
    gaps = [b[0] - a[0] for a, b in zip(pairs, pairs[1:])]
    drawn = returned = covered = 0.0
    accepted = 0
    for a, b in zip(pairs, pairs[1:]):
        dt = b[0] - a[0]
        if not 0 < dt <= max_gap:
            continue
        d, r = split_energy(a[3], b[3], dt)
        drawn += d
        returned += r
        covered += dt
        accepted += 1
    coverage = min(1.0, covered / duration) if duration > 0 else 0
    odo = data["B101"]
    monotonic = all(b[1] >= a[1] for a, b in zip(odo, odo[1:]))
    distance = odo[-1][1] - odo[0][1] if len(odo) >= 2 and monotonic else None
    # Reject questionable distance/energy comparisons when interval coverage is incomplete.
    odo_aligned = bool(len(odo) >= 2 and pairs and
                       abs(odo[0][0] - pairs[0][0]) <= 60 and
                       abs(odo[-1][0] - pairs[-1][0]) <= 60)
    median_gap = statistics.median(gaps) if gaps else None
    warnings = []
    if missing_power:
        warnings.append(f"{missing_power} voltage/current requests lack stored replies. "
                        "Only recorded samples used. Short gaps may be interpolated.")
    if not accepted:
        warnings.append("No adequately spaced power segments; energy withheld.")
    elif coverage < 0.9:
        warnings.append("Energy covers less than 90% of scan duration; partial total only.")
    if median_gap is None or median_gap > 1 or (gaps and max(gaps) > 5):
        warnings.append("Sparse or interrupted sampling; acceleration/regen may be missed.")
    if distance is None or not odo_aligned:
        warnings.append("Odometer absent, nonmonotonic, or not aligned with battery window.")
    warnings.append("Negative current is interpreted as energy entering the pack; it is not necessarily regenerative braking.")
    warnings.append("Net energy is pack-side, not wall electricity, and is a sampled estimate.")
    net = drawn - returned if accepted else None
    eff = net * 100 / distance if (net is not None and distance and distance > 0
                                   and coverage >= 0.9 and odo_aligned) else None
    events = recovery_events(pairs, max_gap)
    summary = {
        "estimated_dashboard_start_percent": dashboard_soc(data["B046"][0][1]) if data["B046"] else None,
        "estimated_dashboard_end_percent": dashboard_soc(data["B046"][-1][1]) if data["B046"] else None,
        "pack_return_events_over_1Wh": [e for e in events if e["returned_kwh"] > 0.001],
        "duration_seconds": duration,
        "voltage_samples": len(data["B042"]),
        "current_samples": len(data["B043"]),
        "paired_samples": len(pairs),
        "voltage_min_v": min((p[1] for p in pairs), default=None),
        "voltage_max_v": max((p[1] for p in pairs), default=None),
        "sampled_power_min_kw": min((p[3] for p in pairs), default=None),
        "sampled_power_max_kw": max((p[3] for p in pairs), default=None),
        "pair_skew_max_seconds": max((p[4] for p in pairs), default=None),
        "median_sample_interval_seconds": median_gap,
        "max_sample_interval_seconds": max(gaps, default=None),
        "integration_max_gap_seconds": max_gap,
        "integrated_segments": accepted,
        "skipped_segments": len(gaps) - accepted,
        "integrated_seconds": covered,
        "coverage_fraction": coverage,
        "distance_km": distance,
        "bms_soc_start_percent": data["B046"][0][1] if data["B046"] else None,
        "bms_soc_end_percent": data["B046"][-1][1] if data["B046"] else None,
        "energy_drawn_kwh": drawn if accepted else None,
        "energy_returned_kwh": returned if accepted else None,
        "net_energy_kwh": net,
        "returned_over_drawn_fraction": returned / drawn if accepted and drawn > 0 else None,
        "net_kwh_per_100km": eff,
        "warnings": warnings,
    }
    return summary, [(t-start, v, i, p, skew) for t, v, i, p, skew in pairs]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scan", type=Path, help="Pelican ZIP export or db.sqlite")
    parser.add_argument("--max-skew", type=float, default=0.5, help="Maximum pairing time in seconds (default 0.5)")
    parser.add_argument("--max-gap", type=float, default=5, help="Maximum integration gap in seconds (default 5)")
    parser.add_argument("--csv", type=Path, help="Optional power sample CSV, all sessions; must not already exist")
    args = parser.parse_args(argv)
    if any(not math.isfinite(x) or x <= 0 for x in (args.max_skew, args.max_gap)):
        parser.error("Time limits must be positive and finite.")
    try:
        result, samples = [], []
        with readonly_database(args.scan) as db:
            # Select only measurement columns; never expose VIN, interface ID or wall-clock timestamps.
            ids = db.execute("SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE ORDER BY ZSESSION").fetchall()
            if not ids:
                raise ValueError("No command responses found")
            for (sid,) in ids:
                rows = db.execute(
                    "SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP",
                    (sid,))
                summary, pairs = analyze(rows, args.max_skew, args.max_gap)
                result.append({"session": sid, **summary})
                samples.extend((sid, *p) for p in pairs)
        if args.csv:
            with args.csv.open("x", newline="", encoding="utf-8") as file:
                out = csv.writer(file)
                out.writerow(["session", "elapsed_s", "volts", "amps", "power_kw", "pair_skew_s"])
                out.writerows(samples)
        print(json.dumps({"tool_version": VERSION, "sessions": result}, indent=2, allow_nan=False))
    except (OSError, ValueError, sqlite3.Error, zipfile.BadZipFile) as exc:
        parser.exit(1, f"Scan analysis failed: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
