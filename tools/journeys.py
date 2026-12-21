"""Offline v0.9.3. Input one vehicle's exports. Gaps never contribute energy."""
import argparse
import json
import re
from pathlib import Path
from battery import battery, readonly_database


def read(path):
    with readonly_database(path) as db:
        for sid, in db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE'):
            rows = list(db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP',(sid,)))
            if not rows:
                continue
            result = battery(rows)
            flags = set()
            for _,cmd,reply in rows:
                if not isinstance(reply,bytes):
                    continue
                data = b''.join(reply.upper().split())
                if cmd in ('22B048','22B0481') and re.fullmatch(b'7ED0462B0480[67]',data):
                    flags.add('charging_status')
                if cmd in ('22B71B','22B71B1') and data == b'7EB0462B71B01':
                    flags.add('plug_signal')
            yield dict(start=rows[0][0],end=rows[-1][0],source=path.name,
                       first=result['bms_soc_start_percent'],last=result['bms_soc_end_percent'],
                       net=result['net_energy_kwh'],flags=sorted(flags),
                       adequate=result['coverage_fraction']>=.95 and
                       (result['median_sample_interval_seconds'] or 999)<=1 and
                       result['skipped_segments']==0,
                       distance=result['distance_km'],level=result['level_reference_only'])


def combine(records, notes):
    trips = sorted(records,key=lambda r:r['start'])
    periods, output, used = [], [], set()
    previous = None
    for i,r in enumerate(trips,1):
        note = notes.get(r['source']) if r['source'] not in used else None
        if note is not None:
            if not previous or not re.fullmatch(r'unplugged|plugged|ac_trickle_approx_[0-9]+min',note):
                raise ValueError('Invalid interval annotation or missing preceding scan')
            used.add(r['source'])
        gap = delta = None
        reason = 'first'
        if previous:
            gap = r['start']-previous['end']
            if gap < 0:
                raise ValueError('Overlapping exports: remove duplicate or cumulative recordings')
            if previous['last'] is not None and r['first'] is not None:
                delta = round(r['first']-previous['last'],3)
            if note and note!='unplugged':
                reason = 'reported_plugged'
            elif previous['flags'] or r['flags']:
                reason = 'plug_or_charge_signal'
            elif delta is None:
                reason = 'missing_soc'
            elif delta > 0:
                reason = 'unexplained_soc_rise'
            elif delta < -.2:
                reason = 'unobserved_soc_loss'
            elif gap>5 and note!='unplugged':
                reason = 'unverified_gap'
            else:
                reason = 'continuous' if gap<=5 else 'reported_unplugged'
        ok = (r['adequate'] and not r['flags'] and r['net'] is not None and r['net']>0
              and r['first'] is not None and r['last'] is not None and r['first']>r['last'])
        period = None
        if ok:
            if reason not in ('continuous','reported_unplugged') or not output[-1]['period']:
                periods.append(dict(scans=[],net_kwh=0.,sampled_drop_pp=0.,raw_span_kwh=None))
            period = len(periods)
            group = periods[-1]
            group['scans'].append(i)
            group['net_kwh'] += r['net']
            group['sampled_drop_pp'] += r['first']-r['last']
        output.append(dict(scan=i,period=period,interval=reason,note=note,
                           gap_seconds=round(gap,1) if gap is not None else None,
                           gap_soc_change_pp=delta,flags=r['flags'],estimated_level=r['level'],
                           km=r['distance'],sampled_net_kwh=r['net']))
        previous=r
    if set(notes)!=used:
        raise ValueError('Unmatched interval annotation')
    for g in periods:
        if g['sampled_drop_pp']>=50 and len(g['scans'])>=2:
            g['raw_span_kwh']=round(100*g['net_kwh']/g['sampled_drop_pp'],2)
    return dict(scans=output,periods=periods)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exports',type=Path,nargs='+')
    parser.add_argument('--notes',type=Path)
    args=parser.parse_args()
    notes=json.loads(args.notes.read_text()) if args.notes else {}
    if len(set(p.name for p in args.exports))!=len(args.exports):
        parser.error('Use distinct filenames')
    print(json.dumps(combine([r for p in args.exports for r in read(p)],notes),indent=2))
