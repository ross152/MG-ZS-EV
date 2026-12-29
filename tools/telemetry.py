"""MG ZS EV v1.1 offline session analysis. One vehicle per invocation."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import statistics
import re

from phases import split, history, charging, mode_ranges, parked_profile
from monitor import estimate
from reconstruct import restore
from regen import parse
from review import diagnostics
from scan_energy import analyze, decode, readonly_database

PERTH = timezone(timedelta(hours=8))


def local_time(t):
    return datetime.fromtimestamp(t+978307200, PERTH).isoformat(timespec='seconds')


def detect(rows):
    moving = plug = charge = False
    idle = last_activity = None
    failures, inward, soc = [], [], []
    for t, cmd, reply in rows:
        if not isinstance(reply, bytes) or not cmd:
            continue
        value = decode(cmd, reply)
        speed = parse(cmd, reply)
        data = b''.join(reply.upper().split())
        if speed and speed[0] == 'BA00':
            kph = speed[1]/100-200
            if 2 < abs(kph) <= 180:
                moving = True
                idle = None
                last_activity = t
            elif abs(kph) <= 1:
                idle = t
        if value:
            did, n = value
            if did == 'B046':
                soc.append(n)
                last_activity = t
            if did == 'B043':
                if n < -0.5:
                    inward.append(t)
                if abs(n) >= 0.5:
                    last_activity = t
        if re.fullmatch('22B71B1?', cmd) and data == b'7EB0462B71B01':
            plug = True
            last_activity = t
        if re.fullmatch('22B0481?', cmd) and data in (b'7ED0462B04806', b'7ED0462B04807'):
            charge = True
            last_activity = t
        if cmd[:6] in ('22B042','22B043','22BA00') and data in (b'NODATA', b'CANERROR'):
            failures.append(t)
    sustained = len(inward) >= 3 and inward[-1]-inward[0] >= 10
    rise = len(soc) >= 2 and soc[-1]-soc[0] >= 0.2
    if moving:
        label = 'mixed' if plug or charge or rise else 'drive'
    elif (plug or charge) and (sustained or rise):
        label = 'probable_charging'
    elif plug or charge:
        label = 'charge_signal_only'
    elif idle is not None or soc:
        label = 'stationary_or_incomplete'
    else:
        label = 'unknown'
    # Only trim a terminal diagnostic loss after a recorded stop. Never cut
    # parked loads, intermediate stops, charging, or an unexplained silence.
    end = rows[-1][0]
    if label == 'drive' and idle is not None:
        boundary = max(idle, last_activity if last_activity is not None else idle)
        lost = [t for t in failures if t > boundary]
        if len(lost) >= 3 and lost[-1]-lost[0] >= 10 and end-boundary >= 30:
            end = boundary
    return label, end, dict(movement=moving, plug=plug, charging_state=charge,
                            sustained_inward=sustained, soc_rise=rise)


def session(rows):
    label, end, evidence = detect(rows)
    active = [row for row in rows if row[0] <= end]
    estimates = {}
    for limit in (0,5,30):
        samples, filled = restore(active,limit) if limit else (active,{})
        result = analyze(samples)[0]
        estimates[str(limit)] = dict(net_kwh=result['net_energy_kwh'],
            returned_kwh=result['energy_returned_kwh'], coverage=result['coverage_fraction'],
            filled=filled, max_gap_s=result['max_sample_interval_seconds'])
        if not limit:
            original = result
    base, short, long = estimates.values()
    # Heuristic quality index, not a probability or a capacity measurement.
    score = 0
    if label == 'drive' and end-rows[0][0] >= 60 and all(
            x['net_kwh'] is not None for x in estimates.values()):
        delta = abs(short['net_kwh']-long['net_kwh'])/max(.1,abs(long['net_kwh']))
        score = round(100*(.6*base['coverage']+.4*long['coverage'])*(1-min(1,delta)))
        if long['max_gap_s'] > 10 or long['coverage'] < .90:
            score = min(score,59)
    health = diagnostics(rows)['soh_percent_counts']
    values = [float(k) for k in health if 0 < float(k) <= 100]
    raw = [original['bms_soc_'+edge+'_percent'] for edge in ('start','end')]
    return dict(start=local_time(rows[0][0]),finish=local_time(rows[-1][0]),
                kind=label,evidence=evidence,possible_shutdown_tail_s=round(rows[-1][0]-end,2),
                raw_soc=raw,estimated_display=[estimate(v) for v in raw],
                soh_pct=values[0] if len(values)==1 else None,soh_counts=health,
                quality_index=score,energy=estimates)


def trend(records):
    days = {}
    for r in records:
        if r['soh_pct'] is not None:
            days.setdefault(r['start'][:10],[]).append(r['soh_pct'])
    points = [(day,statistics.median(days[day])) for day in sorted(days)]
    change = round(points[-1][1]-points[0][1],3) if len(points)>1 else None
    return dict(daily_median_pct=points,change_pp=change)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', type=Path, nargs='*')
    parser.add_argument('--normal-km',type=float)
    parser.add_argument('--parked-profile',type=Path)
    args = parser.parse_args()
    if args.parked_profile:
        if args.files or args.normal_km is not None:
            parser.error('Generate the parked profile separately')
        print(json.dumps(parked_profile(json.loads(args.parked_profile.read_text())),indent=2))
        return
    if not args.files:
        parser.error('Supply a recording')
    records = []
    seen = set()
    for source in args.files:
        with readonly_database(source) as db:
            for sid, in db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE'):
                rows = list(db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE '
                    'WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP,Z_PK',(sid,)))
                if not rows:
                    continue
                window = (rows[0][0],rows[-1][0])
                if window in seen:
                    continue
                if any(window[0]<b and window[1]>a for a,b in seen):
                    parser.error('Overlapping sessions. Supply non-overlapping exports.')
                seen.add(window)
                record = session(rows)
                parts = list(split(rows))
                if any(kind=='charging' for kind,_ in parts):
                    record['phases'] = []
                    for kind,block in parts:
                        phase = session(block)
                        if kind=='charging':
                            phase.update(kind=kind,charge=charging(block),quality_index=0)
                        record['phases'].append(phase)
                    record['quality_index'] = 0
                records.append(record)
    records.sort(key=lambda x:x['start'])
    print(json.dumps(dict(version='1.1',sessions=records,health=trend(records),
                          soh_review=history(records),
                          mode_estimates_km=mode_ranges(args.normal_km) if args.normal_km is not None else None),indent=2))


if __name__ == '__main__':
    main()
