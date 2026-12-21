"""v0.9.2 offline review of 2023 MG ZS EV Long Range Pelican sessions."""
import argparse
import bisect
import json
import re
import statistics as st
from pathlib import Path

from review import review
from scan_energy import decode, pair_samples, readonly_database

BLOCKS = 'B001 B009 B011 B019 B021 B029 B0A3 B0AB B0B3 B0BB B0C3 B0CB B0DB B0DC B0DD B0DE B10E B10F B110 B111 B112 B113 B114 B115'.split()


def stats(values):
    return dict(n=len(values), median=st.median(values) if values else None,
                low=min(values, default=None), high=max(values, default=None))


def module(cmd, data):
    k = cmd[2:6]
    if k not in BLOCKS or cmd not in ('22'+k, '22'+k+'2'):
        return None
    m = re.fullmatch('7ED100A62'+k+r'([0-9A-F]{6})7ED21([0-9A-F]{8})(?:[0-9A-F]{2}){0,3}', data)
    if not m:
        return None
    b = bytes.fromhex(''.join(m.groups()))
    lo, hi = [1000+int.from_bytes(b[i:i+2],'big')/2 for i in (0,2)]
    if 2000 <= lo <= hi <= 4500 and b[4] <= b[5] < 255:
        return hi-lo, b[4]/2-40, b[5]/2-40


def resistance(pairs):
    # Adjacent, tightly paired samples on the discharge side only.
    ratios = []
    for (t,v,i,_,s),(u,w,j,_,r) in zip(pairs,pairs[1:]):
        if .2 <= u-t <= 1 and max(s,r)<=.15 and min(i,j)>=0 and abs(j-i)>=40:
            ratios.append(1000*(v-w)/(j-i))
    return dict(steps=len(ratios), nonpositive=sum(x<=0 for x in ratios),
                apparent_milliohm=round(st.median(ratios),2) if len(ratios)>=10 and
                sum(x>0 for x in ratios)>=.8*len(ratios) else None)


def capacity(pairs, soc):
    # Integrate only inside the raw SOC window.
    if len(soc)<2:
        return {'reason':'missing SOC'}
    (start,a),(end,b) = soc[0],soc[-1]
    drop = a-b
    window = [p for p in pairs if start<=p[0]<=end]
    if len(window)<2 or end<=start or drop<5-1e-6:
        return {'reason':'insufficient aligned samples or SOC span'}
    gaps = [q[0]-p[0] for p,q in zip(window,window[1:])]
    if min(gaps)<=0 or max(gaps)>5 or st.median(gaps)>1 or sum(gaps)<.98*(end-start):
        return {'reason':'sparse or interrupted'}
    if any(y-x>120 or d-c>1 for (x,c),(y,d) in zip(soc,soc[1:])):
        return {'reason':'SOC gap or reversal'}
    net = sum((p[3]+q[3])*dt/7200 for p,q,dt in zip(window,window[1:],gaps))
    if net<=0:
        return {'reason':'no net discharge'}
    return dict(raw_drop_pp=round(drop,2),window_kwh=round(net,3),
                kwh_per_raw_point=round(net/drop,4),
                raw_soc_extrapolation_kwh=round(net*100/drop,2) if drop>=50 else None)


def confidence(summary):
    level = summary['level_reference_only']
    if not level:
        return None
    distances = sorted(abs(summary['braking_torque_p95_nm']-x) for x in (23.5,49.175,80.5))
    return round(100*(1-distances[0]/distances[1])*min(1,summary['torque_samples']/100),1)


def battery(rows):
    summary = review(rows)
    streams = {k:[] for k in ['B042','B043','B046','B058','B059']}
    blocks = {}
    for t,cmd,response in rows:
        if not isinstance(response,bytes) or not isinstance(cmd,str):
            continue
        item = decode(cmd,response)
        if item and item[0] in streams:
            streams[item[0]].append((t,item[1]))
        data = ''.join(response.decode('ascii','replace').upper().split())
        k = cmd[2:6]
        result = module(cmd,data)
        if result:
            blocks.setdefault(k,[]).append(result)
        if k in ('B058','B059') and cmd in ('22'+k,'22'+k+'1') and re.fullmatch(
                '7ED0662'+k+'[0-9A-F]{6}(?:[0-9A-F]{2})?',data):
            mv = int(data[11:15],16)
            if 2000<=mv<=4500:
                streams[k].append((t,mv))
    pairs = pair_samples(streams['B042'],streams['B043'],.5)
    spreads = []
    lows = streams['B059']
    used = 0
    for t,v in streams['B058']:
        i = bisect.bisect_left(lows,(t,),lo=used)
        candidates = [j for j in (i-1,i) if used<=j<len(lows)]
        if candidates:
            j = min(candidates,key=lambda j:abs(lows[j][0]-t))
            if abs(lows[j][0]-t)<=.25:
                spreads.append(v-lows[j][1])
                used=j+1
    readings = [r for group in blocks.values() for r in group]
    summary.update(version='0.9.2',level_match_score=confidence(summary),
                   load_response=resistance(pairs),capacity_check=capacity(pairs,streams['B046']),
                   pack_spread_mv=stats([x for x in spreads if x>=0]),
                   crossed_extrema=sum(x<0 for x in spreads),
                   within_block_mv=stats([x[0] for x in readings]),
                   temperatures_c=stats([t for x in readings for t in x[1:]]),
                   modules={k:dict(spread_mv=stats([x[0] for x in g]),
                                   temperature_c=stats([t for x in g for t in x[1:]]))
                            for k,g in blocks.items()})
    summary['warnings'].append('Match score is heuristic. Temperature and voltage summaries span time. Load response is provisional. Raw SOC extrapolation is not usable capacity.')
    return summary


def sessions(path):
    with readonly_database(path) as db:
        for sid, in db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE ORDER BY ZSESSION'):
            yield battery(list(db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP',(sid,))))


def dashboard(summary, start, end):
    if not 0 <= end < start <= 100:
        raise ValueError('Supply matching discharge endpoints in percent')
    for edge, actual in [('start', start), ('end', end)]:
        estimate = summary['estimated_dashboard_'+edge+'_percent']
        summary[edge+'_error_pp'] = None if estimate is None else round(estimate-actual, 2)
        raw = summary['bms_soc_'+edge+'_percent']
        summary[edge+'_display_minus_raw_pp'] = None if raw is None else round(actual-raw, 2)
    energy = summary['net_energy_kwh']
    valid = (start-end >= 50 and summary['coverage_fraction'] >= .99 and
             summary['skipped_segments'] == 0 and summary['median_sample_interval_seconds'] is not None
             and summary['median_sample_interval_seconds'] <= 1 and energy and energy > 0)
    summary['display_span_extrapolated_kwh'] = round(energy*100/(start-end),2) if valid else None


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scan',type=Path)
    parser.add_argument('--dashboard', nargs=2, type=float, metavar=('START','END'))
    args = parser.parse_args()
    results = list(sessions(args.scan))
    if args.dashboard:
        if len(results)!=1:
            parser.error('Dashboard comparison requires one matching session')
        try:
            dashboard(results[0], *args.dashboard)
        except ValueError as error:
            parser.error(str(error))
    print(json.dumps(results,indent=2))
