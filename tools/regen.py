"""Offline v0.9 MG ZS EV Turbo analysis. Positive battery power means draw."""
import argparse
import bisect
import collections
import csv
import json
import math
import re
import statistics
from pathlib import Path
from scan_energy import readonly_database, analyze, split_energy

FRAME = re.compile(r'7EB0562(B120|B401|B402|BA00)([0-9A-F]{4})|7EB03415A([0-9A-F]{2})')
LABELS = ('brake_signal', 'both_released', 'accelerator_signal',
          'no_brake_app_unknown', 'transition_or_unknown')


def parse(cmd, reply):
    if not isinstance(reply, bytes):
        return None
    matches = set()
    for line in reply.decode('ascii', 'replace').upper().splitlines():
        m = FRAME.fullmatch(''.join(line.split()))
        if m:
            key = m[1] or '5A'
            request = ('22' if m[1] else '01') + key
            if cmd in (request, request+'1'):
                matches.add((key, int(m[2] or m[3], 16)))
    return matches.pop() if len(matches) == 1 else None


def nearest(series, t, limit=0.5):
    i = bisect.bisect_left(series, (t,))
    pair = min(series[max(0, i-1):i+1], key=lambda p: abs(p[0]-t), default=None)
    return pair[1] if pair and abs(pair[0]-t) <= limit else None


def classify(brake, app, speed):
    if speed is None or speed < 5 or brake is None:
        return LABELS[4]
    if brake > 0:
        return LABELS[0]
    if app is None:
        return LABELS[3]
    return LABELS[1] if app == 0 else LABELS[2]


def nearest_reference(p95):
    """Exploratory only. One reference drive per level."""
    if p95 is None or not 15 <= p95 <= 95:
        return None
    refs = {1:23.5, 2:49.175, 3:80.5}
    return min(refs, key=lambda k: abs(refs[k]-p95))


def report(rows):
    summary, pairs = analyze(rows)
    origin = min((r[0] for r in rows), default=0)
    signals = collections.defaultdict(list)
    for t, cmd, reply in rows:
        item = parse(cmd, reply)
        if item:
            k, raw = item
            signals[k].append((t-origin, raw))
    for series in signals.values():
        series.sort()
    motors = []
    for t, torque in signals['B401']:
        rpm = nearest(signals['B402'], t, .25)
        if rpm is not None:
            motors.append((t, (torque-32767)*.1*(rpm-32767)*math.pi/30000))
    totals = dict.fromkeys(LABELS, 0.)
    output, torque_samples = [], []
    previous = None
    for t, volts, amps, power, skew in pairs:
        brake, app, speed, torque = [nearest(signals[k], t) for k in ('B120','5A','BA00','B401')]
        speed = None if speed is None else (speed-20000)/100
        app = None if app is None else app*100/255
        label = classify(brake, app, speed)
        if previous:
            t0, p0, l0 = previous
            dt = t-t0
            if 0 < dt <= 5:
                category = label if label == l0 and dt <= 1.5 else LABELS[4]
                totals[category] += split_energy(p0, power, dt)[1]
        previous = t, power, label
        nm = None if torque is None else (torque-32767)*.1
        if speed is not None and 50 <= speed <= 90 and brake == 0 and power < -2 and nm is not None and nm < 0:
            torque_samples.append(-nm)
        output.append((t, power, max(0,-power), sum(totals.values()), nearest(motors,t),
                       speed, None if brake is None else brake/10, app, label))
    p95 = statistics.quantiles(torque_samples,n=20,method='inclusive')[-1] if len(torque_samples)>=30 else None
    summary.pop('pack_return_events_over_1Wh', None)
    summary.update(return_kwh_by_signal=totals, app_samples=len(signals['5A']),
                   peak_motor_kw=max((v for _,v in motors),default=None),
                   braking_torque_p95_nm=p95, torque_samples=len(torque_samples), experimental_nearest_level=nearest_reference(p95))
    return summary, output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scan',type=Path)
    parser.add_argument('--csv',type=Path)
    args = parser.parse_args()
    results, output = [], []
    with readonly_database(args.scan) as db:
        for index, (sid,) in enumerate(db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE ORDER BY ZSESSION'),1):
            rows = list(db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP',(sid,)))
            summary, samples = report(rows)
            results.append(dict(session=index, **summary))
            if args.csv:
                output.extend((index,*r) for r in samples)
    if args.csv:
        with args.csv.open('x',newline='') as file:
            writer = csv.writer(file)
            writer.writerow('session seconds pack_kw return_kw cumulative_return_kwh motor_kw speed_kmh brake_pct app_pct signal_context'.split())
            writer.writerows(output)
    print(json.dumps(results,indent=2))


if __name__ == '__main__':
    main()
