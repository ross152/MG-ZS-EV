"""v0.9.5 offline capacity projections for the owner's 2023 MG ZS EV Long Range."""
import argparse
import json
import math
from pathlib import Path

from monitor import files, monitor, readonly_database
from review import diagnostics

GROSS = 72.6
USABLE = 68.3


def projection(health, soc, rate):
    if health is None or not 0 < health <= 100:
        return None
    usable = USABLE * health / 100
    remaining = None if soc is None else usable * soc / 100
    return dict(soh_pct=health, usable_kwh=round(usable, 3),
                loss_kwh=round(USABLE-usable, 3), loss_pct=round(100-health, 3),
                remaining_kwh=None if remaining is None else round(remaining, 3),
                range_km=round(100*remaining/rate, 1) if remaining is not None and rate and rate > 0 else None)


def observed(group, scans):
    # Require observed dashboard endpoints on every eligible drive.
    trips = [scans[i-1] for i in group['scans']]
    if not trips or any(not t.get('display_observed') for t in trips):
        return None
    endpoints = [t['display_observed'] for t in trips]
    if any(a <= b for a,b in endpoints) or any(x[1]!=y[0] for x,y in zip(endpoints,endpoints[1:])):
        return None
    span = endpoints[0][0]-endpoints[-1][1]
    if span < 50 or group['sampled_drop_pp'] < 50:
        return None
    cap = 100*group['net_kwh']/span
    health = 100*cap/USABLE
    model = trips[-1]['soh_projection']
    return dict(display_drop_pp=span, usable_kwh=round(cap,3), inferred_soh_pct=round(health,2),
                loss_kwh=round(USABLE-cap,3),loss_pct=round(100-health,2),
                difference_from_bms_pp=round(health-model['soh_pct'],2) if model else None)


def load(path, observations):
    records = sorted(files(path),key=lambda r:r['start'])
    if len(records)!=1 and observations is not None:
        raise ValueError('Supply observations only for single-session exports')
    with readonly_database(path) as db:
        for sid, in db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE'):
            rows=list(db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP',(sid,)))
            if not rows:
                continue
            record=next(r for r in records if r['start']==rows[0][0])
            counts=diagnostics(rows)['soh_percent_counts']
            values=sorted(float(k) for k,n in counts.items() for _ in range(n) if float(k)>0)
            record['health']=values[len(values)//2] if values else None
            record['samples']=len(values)
            record['observed']=observations
    return records


def report(records, notes, full):
    records=sorted(records,key=lambda r:r['start'])
    result=monitor(records,notes,full)
    distance=energy=0.
    trend=[]
    for scan,r in zip(result['scans'],records):
        obs=r['observed']
        if obs is not None:
            endpoints=obs['soc']
            if len(endpoints)!=2 or not all(0<=x<=100 for x in endpoints):
                raise ValueError('Expected two dashboard percentages')
            if scan.get('reported_full') and endpoints[0]!=100:
                raise ValueError('Conflicting full reference')
            scan['display_observed']=endpoints
        km=obs.get('km',r['distance']) if obs is not None else r['distance']
        if km is not None and (not math.isfinite(km) or km<0):
            raise ValueError('Invalid distance')
        if scan['period'] and km and km>=5:
            distance+=km
            energy+=r['net']
        rate=100*energy/distance if distance else None
        soc=obs['soc'][1] if obs is not None else scan['estimated_display'][1]
        scan['end_soc_source']='observed' if obs is not None else ('estimated' if soc is not None else 'unknown')
        scan['rolling_kwh_per_100km']=round(rate,3) if rate else None
        scan['soh_projection']=projection(r['health'],soc,rate)
        if r['health'] is not None:
            trend.append(dict(scan=scan['scan'],soh_pct=r['health'],samples=r['samples'],
                              elapsed_days=round((r['start']-records[0]['start'])/86400,3)))
    for group in result['periods']:
        group['energy_based_estimate']=observed(group,result['scans'])
    result.update(version='0.9.5',owner_reference_kwh=dict(gross=GROSS,usable=USABLE,
                  nominal_difference=round(GROSS-USABLE,2)),history=trend,
                  rate_distance_km=round(distance,2),
                  soh_change_pp=round(trend[-1]['soh_pct']-trend[0]['soh_pct'],3) if len(trend)>1 else None)
    return result


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('exports',type=Path,nargs='+')
    cli.add_argument('--notes',type=Path)
    cli.add_argument('--observations',type=Path)
    cli.add_argument('--full',action='append',default=[],type=Path)
    args=cli.parse_args()
    obs=json.loads(args.observations.read_text()) if args.observations else {}
    notes=json.loads(args.notes.read_text()) if args.notes else {}
    names={p.name for p in args.exports}
    if len(names)!=len(args.exports) or set(obs)-names:
        cli.error('Use distinct files matching observation keys')
    rows=[r for p in args.exports for r in load(p,obs.get(p.name))]
    print(json.dumps(report(rows,notes,{p.name for p in args.full}),indent=2,allow_nan=False))
