import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from scan_energy import analyze, decode, main, pair_samples, split_energy


def row(t, did, raw, header="7ED", size=5, digits=4):
    return t, "22" + did + "1", f"{header}{size:02X}62{did}{raw:0{digits}X}\r".encode()


def sample(t, volts=400, amps=100):
    return [row(t, "B042", round(volts * 4)),
            row(t + 0.05, "B043", round((amps + 1000) * 40))]


class ScanEnergyTests(unittest.TestCase):
    def test_soc_estimate(self):
        from scan_energy import dashboard_soc
        for x, y in zip([77.3,66.5,65.8,54.5,48.1,37,35.8,21.7],[83,72,72,60,52,40,39,25]):
            self.assertLess(abs(dashboard_soc(x)-y), 0.75)
        for x in (None, 21, 78):
            self.assertIsNone(dashboard_soc(x))

    def test_event_crossings(self):
        from scan_energy import recovery_events
        events = recovery_events([(t,0,0,w) for t,w in [(0,10),(1,-10),(2,10),(20,-10),(21,-10)]],5)
        self.assertEqual(len(events),2)
        self.assertAlmostEqual(events[0]["returned_kwh"],5/3600)
        self.assertAlmostEqual(events[0]["seconds"],1)

    def test_valid_voltage_current_and_padding(self):
        self.assertEqual(decode("22B0421", b"7ED0562B0420614\r"), ("B042", 389.0))
        self.assertEqual(decode("22B0431", b"7ED0562B0439C40AAAA\r"), ("B043", 0.0))
        self.assertEqual(decode("22B1011", b"7680662B101010473AA\r"), ("B101", 66675.0))

    def test_reject_bad_frames(self):
        for response in (b"NO DATA", b"7E50562B0420614", b"7ED0462B0420614",
                         b"7ED0562B0430614", b"7ED0562B04206",
                         b"7ED0562B042FFFF", b"7ED0562B0420000",
                         b"7ED0562B0420614\r7ED0562B0420615"):
            self.assertIsNone(decode("22B0421", response))
        self.assertIsNone(decode("2EB0421", b"7ED0562B0420614"))

    def test_pairing_one_to_one_and_max_skew(self):
        pairs = pair_samples([(0,400),(10,390)], [(0.1,10),(0.2,20),(9,10),(10.1,-10)], 0.5)
        self.assertEqual(len(pairs), 2)
        self.assertEqual([p[3] for p in pairs], [4,-3.9])

    def test_sign_crossing(self):
        a, b = split_energy(40, -20, 3600)
        self.assertAlmostEqual(a, 40/3)
        self.assertAlmostEqual(b, 10/3)
        self.assertAlmostEqual(a-b, 10)
        self.assertEqual(split_energy(0, 0, 10), (0,0))

    def test_constant_power_and_efficiency(self):
        rows = [r for t in range(11) for r in sample(t)]
        rows += [row(0, "B101", 1000, "768", 6, 6),
                 row(10, "B101", 1001, "768", 6, 6)]
        result, pairs = analyze(rows)
        self.assertEqual(len(pairs), 11)
        self.assertAlmostEqual(result["energy_drawn_kwh"], 40 * 10 / 3600)
        self.assertAlmostEqual(result["net_kwh_per_100km"], 40 * 10 / 3600 * 100)
        self.assertGreater(result["coverage_fraction"], 0.9)

    def test_skip_gap_and_no_extrapolation(self):
        result, _ = analyze(sample(0)+sample(30))
        self.assertIsNone(result["net_energy_kwh"])
        self.assertEqual(result["skipped_segments"], 1)
        estimate, _ = analyze(sample(0)+sample(30), max_gap=35)
        self.assertAlmostEqual(estimate["net_energy_kwh"], 40 * 30 / 3600)
        self.assertTrue(any("Sparse" in w for w in estimate["warnings"]))

    def test_partial_energy_and_odometer_reset(self):
        rows = sample(0)+sample(1)+sample(100)+sample(101)
        rows += [row(0,"B101",1000,"768",6,6),row(101,"B101",999,"768",6,6)]
        result, _ = analyze(rows)
        self.assertEqual(result["skipped_segments"], 1)
        self.assertAlmostEqual(result["net_energy_kwh"], 80/3600)
        self.assertIsNone(result["net_kwh_per_100km"])
        self.assertIsNone(result["distance_km"])

    def test_empty_and_conflicting_timestamp(self):
        result, _ = analyze([])
        self.assertIsNone(result["net_energy_kwh"])
        result, _ = analyze(sample(0)+[row(0,"B042",1601)])
        self.assertEqual(result["paired_samples"], 0)

    def test_zip_wal_multisession_and_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory)
            conn = sqlite3.connect(d / "db.sqlite")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA wal_autocheckpoint=0")
            conn.execute("CREATE TABLE ZCOMMANDRESPONSE (ZSESSION INTEGER,ZTIMESTAMP FLOAT,ZCOMMAND TEXT,ZRESPONSE BLOB)")
            conn.commit()
            for sid in (1, 2):
                conn.executemany("INSERT INTO ZCOMMANDRESPONSE VALUES (?,?,?,?)",
                    [(sid,*r) for r in sample(0)+sample(1)])
            conn.commit()
            original = {}
            with zipfile.ZipFile(d/"scan.zip", "w") as archive:
                for name in ("db.sqlite","db.sqlite-wal","db.sqlite-shm"):
                    original[name] = (d/name).read_bytes()
                    archive.write(d/name, "sessions.scanlogs/"+name)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main([str(d/"scan.zip"),"--csv",str(d/"power.csv")]), 0)
            data = json.loads(output.getvalue())
            self.assertEqual(len(data["sessions"]), 2)
            self.assertEqual([v["paired_samples"] for v in data["sessions"]], [2,2])
            self.assertEqual(len((d/"power.csv").read_text().splitlines()), 5)
            # The copied source including WAL was left alone.
            for name, content in original.items():
                self.assertEqual((d/name).read_bytes(), content)
            conn.close()


if __name__ == "__main__":
    unittest.main()
