"""Offline v0.9.4 charge-cycle and load-response review for a single MG ZS EV."""
import argparse
import json
import statistics as st
from pathlib import Path

from battery import battery, readonly_database
from journeys import combine, read
from regen import nearest, parse, nearest_reference
from scan_energy import analyze, dashboard_soc, decode, split_energy


def estimate(raw):
    """Keep the previous fit intact. Interpolate to driver-observed full."""
    if raw is None or not 21.7 <= round(raw,6) <= 92.4:
        return None
    if raw <= 77.3:
        return dashboard_soc(raw)
    if raw <= 80.6:
        return round(raw*1.062446612+1.36287036,2)
    if round(raw, 6) >= 92.3:
        return 100.0
    return round(87 + (raw-80.6)*13/11.7,2)


def quiet_gap(pairs, speeds, coverage):
    gaps = [(a,b) for a,b in zip(pairs,pairs[1:]) if b[0]-a[0]>5]
    if len(gaps)!=1 or coverage<.99:
        return None
    a,b = gaps[0]
    if b[0]-a[0]>6 or max(abs(a[3]),abs(b[3]))>1:
        return None
    if a[0]>30 and pairs[-1][0]-b[0]>30:
        return None
    nearby = [(t,v) for t,v in speeds if a[0]-3<=t<=b[0]+3]
    if not nearby or max(abs(v) for t,v in nearby)>1:
        return None
    if nearby[0][0]>a[0] or nearby[-1][0]<b[0]-.5:
        return None
    return round(b[0]-a[0],3)


def temperature_fit(records):
    # Descriptive session-level slope only. Each drive contributes once.
    points = [(r['temp'],r['resistance']) for r in records
              if r['temp'] is not None and r['resistance'] is not None]
    if len(points)<5 or len(set(x for x,y in points))<3:
        return None
    x,y=zip(*points)
    if max(x)-min(x)<8 or not min(x)<=25<=max(x):
        return None
    slope, intercept = st.linear_regression(x,y)
    return dict(drives=len(x),slope_mohm_per_c=slope,range_c=[min(x),max(x)],
                reference_c=25,reference_mohm=intercept+25*slope)


def bands(rows, pairs):
    origin=rows[0][0]
    soc, speeds, brake, torque = [],[],[],[]
    for t,c,r in rows:
        item=decode(c,r)
        if item and item[0]=='B046':
            soc.append((t-origin,item[1]))
        v=parse(c,r)
        if v:
            k,x=v
            if k=='BA00':
                speeds.append((t-origin,(x-20000)/100))
            elif k=='B120':
                brake.append((t-origin,x))
            elif k=='B401':
                torque.append((t-origin,(x-32767)/10))
    groups={}
    for a,b in zip(pairs,pairs[1:]):
        t=a[0]
        dt=b[0]-t
        raw=nearest(soc,t,20)
        if raw is None or not 0<dt<=5:
            continue
        name='raw_90_plus' if raw>=90 else 'raw_85_to_90' if raw>=85 else 'raw_below_85'
        g=groups.setdefault(name,dict(seconds=0,return_kwh=0,peak_kw=0,torques=[]))
        g['seconds']+=dt
        g['return_kwh']+=split_energy(a[3],b[3],dt)[1]
        g['peak_kw']=max(g['peak_kw'],-a[3],-b[3])
        speed=nearest(speeds,t)
        nm=nearest(torque,t)
        if speed is not None and 50<=speed<=90 and nearest(brake,t)==0 and a[3]<-2 and nm is not None and nm<0:
            g['torques'].append(-nm)
    for g in groups.values():
        values=g.pop('torques')
        g['samples']=len(values)
        g['p95_nm']=st.quantiles(values,n=20,method='inclusive')[-1] if len(values)>=30 else None
    return groups,speeds


def screen_level(level, high, lower):
    if high and level in (1,2) and (lower is None or nearest_reference(lower)!=level):
        return None
    return level


def files(path):
    records=list(read(path))
    with readonly_database(path) as db:
        for sid, in db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE'):
            rows=list(db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP',(sid,)))
            if not rows:
                continue
            r=next(x for x in records if x['start']==rows[0][0])
            info=battery(rows)
            _,pairs=analyze(rows)
            groups,speeds=bands(rows,pairs)
            gap=quiet_gap(pairs,speeds,info['coverage_fraction'])
            if gap and info['median_sample_interval_seconds']<=1:
                r['adequate']=True
            high=any(k!='raw_below_85' for k in groups)
            level=r['level']
            # A weaker high-SOC response could be confused with a lower setting.
            r['level']=screen_level(level,high,groups.get('raw_below_85',{}).get('p95_nm'))
            r.update(temp=info['temperatures_c']['median'],
                     resistance=info['load_response']['apparent_milliohm'],
                     details=dict(estimated_display=[estimate(r['first']),estimate(r['last'])],
                                  raw_soc=[r['first'],r['last']],bands=groups,
                                  high_soc_caution=high,unadjusted_level=level,
                                  score=info['level_match_score'] if r['level'] else None,
                                  excluded_quiet_gap_s=gap))
            yield r


def monitor(records,notes,full):
    ordered=sorted(records,key=lambda r:r['start'])
    notes=dict(notes)
    for name in full:
        first=next((i for i,r in enumerate(ordered) if r['source']==name),None)
        if first:
            if notes.get(name)=='unplugged':
                raise ValueError('Conflicting full charge and unplugged annotations')
            notes.setdefault(name,'plugged')
    result=combine(ordered,notes)
    fit=temperature_fit(ordered)
    result.update(version='0.9.4',exploratory_temperature_fit=fit)
    pending=set(full)
    for s,r in zip(result['scans'],ordered):
        s.update(r['details'],temperature_c=r['temp'],apparent_mohm=r['resistance'])
        t=r['temp']
        s['exploratory_mohm_at_25c']=None
        if fit and t is not None and r['resistance'] is not None and fit['range_c'][0]<=t<=fit['range_c'][1]:
            s['exploratory_mohm_at_25c']=round(r['resistance']-fit['slope_mohm_per_c']*(t-25),2)
        if r['source'] in pending:
            pending.remove(r['source'])
            s['reported_full']=True
            if s['period']:
                g=result['periods'][s['period']-1]
                if g['scans'][0]!=s['scan']:
                    raise ValueError('Full reference conflicts with an existing discharge period')
                g['confirmed_full_start_raw']=r['first']
                g['full_to_last_recorded_raw_drop_pp']=round(r['first']-ordered[g['scans'][-1]-1]['last'],3)
    if pending:
        raise ValueError('Full reference export missing')
    return result


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('exports',type=Path,nargs='+')
    cli.add_argument('--notes',type=Path)
    cli.add_argument('--full',action='append',default=[],type=Path)
    args=cli.parse_args()
    if len(set(p.name for p in args.exports))!=len(args.exports):
        cli.error('Choose unique filenames')
    notes=json.loads(args.notes.read_text()) if args.notes else {}
    print(json.dumps(monitor([r for p in args.exports for r in files(p)],notes,
                             {p.name for p in args.full}),indent=2))
