"""Offline MG telemetry 1.3. All times in Perth. No vehicle or network access."""
import argparse
from datetime import datetime, timedelta
import json
from math import isfinite
from pathlib import Path
import statistics as stats
from phases import split, history
from telemetry import local_time, readonly_database, session, decode, trend, detect


def number(x,lo,hi):
    if type(x) not in (float,int) or not isfinite(x) or not lo<=x<=hi:
        raise ValueError('Invalid input or outside model bounds')
    return x


def ranges(km,observations):
    """Use paired Normal-mode dash and B0CE samples. Backtest in input order."""
    ratios,errors = [],[]
    for bms,dash in observations:
        number(bms,1,600)
        number(dash,1,600)
        if len(ratios)>=3:
            errors.append(abs(stats.median(ratios)*bms-dash))
        ratios.append(dash/bms)
    if len(ratios)<3:
        return None
    normal = number(km,0,600)*stats.median(ratios)
    return dict(pairs=len(ratios),factor=round(stats.median(ratios),5),
                forward_tests=len(errors),mae_km=round(stats.mean(errors),2) if errors else None,
                estimates_km={k:round(normal*f,1) for k,f in
                              [('Eco',1.05),('Normal',1),('Sport',.95)]})


def eta(request):
    start = datetime.fromisoformat(request['start'])
    if start.utcoffset()!=timedelta(hours=8):
        raise ValueError('Use Perth time with +08:00')
    soc = number(request['soc'],0,100)
    target = number(request.get('target',100),soc,100)
    capacity = number(request.get('usable_kwh',68.3),1,100)
    low,high = request.get('pack_kw',[1.33,1.44])
    number(low,.01,100)
    number(high,low,100)
    energy = (target-soc)*capacity/100
    def finish(hours):
        return (start+timedelta(hours=hours)).isoformat(timespec='minutes')
    out = dict(nominal_kwh=round(energy,3),pack_kw=[low,high],
               constant_power_window=[finish(energy/high),finish(energy/low)])
    if 'previous_charge' in request:
        gain,hours = request['previous_charge']
        rate = number(gain,.1,100)/number(hours,.01,240)
        out.update(previous_pp_per_hour=round(rate,3),prior_pace_finish=finish((target-soc)/rate),
                   prior_outside_power_model=not low<=rate*capacity/100<=high)
    return out


def unique(groups):
    # Compare actual contents, including missing responses. Discard only exact prefixes.
    previous = None
    for rows in sorted(groups,key=lambda r:(r[0][0],-len(r))):
        if previous and rows==previous[:len(rows)]:
            continue
        if previous and rows[0][0]<previous[-1][0]:
            raise ValueError('Conflicting overlapping sessions')
        yield rows
        previous = rows


def read(files):
    for path in files:
        with readonly_database(path) as db:
            for sid, in db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE'):
                rows = list(db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE '
                                       'WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP,Z_PK',(sid,)))
                if rows:
                    yield rows


def endpoint(rows,reverse):
    samples = reversed(rows) if reverse else iter(rows)
    result = {}
    for t,c,r in samples:
        if not isinstance(r,bytes):
            continue
        value = decode(c,r)
        if value and value[0] in ('B101','B046'):
            result.setdefault(value[0],(t,round(value[1],1)))
        if len(result)==2:
            break
    return result


def gap(left,right,confirmed):
    if not all(k in left and k in right for k in ('B046','B101')):
        return None
    a,x = left['B046']
    b,y = right['B046']
    start,end = local_time(a),local_time(b)
    known = [start,end] in confirmed
    km = right['B101'][1]-left['B101'][1]
    if b-a<1800 or km not in ((0,1) if known else (0,)):
        return None
    if max(abs(a-left['B101'][0]),abs(b-right['B101'][0]))>600:
        return None
    kind = 'overnight' if start[:10]!=end[:10] else 'daytime'
    return dict(start=start,end=end,period=kind,hours=round((b-a)/3600,3),
                raw_change_pp=round(y-x,2),odometer_delta_km=km,unplugged_reported=known)


def drive_blocks(rows):
    parts = list(split(rows))
    for i,(kind,block) in enumerate(parts):
        if kind=='charging':
            continue
        if i+1<len(parts) and parts[i+1][0]=='charging':
            boundary = parts[i+1][1][0][0]
            for j,(t,c,r) in enumerate(block):
                if boundary-t>30 or not isinstance(r,bytes):
                    continue
                data = b''.join(r.upper().split())
                if ((c in ('22B71B','22B71B1') and data==b'7EB0462B71B01') or
                    (c in ('22B048','22B0481') and data in (b'7ED0462B04806',b'7ED0462B04807'))):
                    block = block[:j]
                    break
        if block and detect(block)[0]=='drive':
            yield block


def report(groups,settings):
    records,drives,gaps = [],[],[]
    previous = None
    for rows in unique(groups):
        if previous:
            item = gap(endpoint(previous,True),endpoint(rows,False),settings.get('unplugged',[]))
            if item:
                gaps.append(item)
        previous = rows
        record = session(rows)
        records.append(record)
        for block in drive_blocks(rows):
            d = record if len(block)==len(rows) else session(block)
            e = d['energy']
            drives.append(dict(start=d['start'],finish=d['finish'],soc=d['estimated_display'],
                               sampled_kwh=e['0']['net_kwh'],estimated_kwh=e['30']['net_kwh'],
                               coverage=e['30']['coverage'],max_gap_s=e['30']['max_gap_s'],
                               quality=d['quality_index']))
    return dict(version='1.3',sessions=len(records),drives=drives,parked_candidates=gaps,
                health=trend(records),review=history(records),
                range_model=ranges(settings['bms_km'],settings.get('normal_pairs',[]))
                if 'bms_km' in settings else None,
                charge=eta(settings['charge']) if 'charge' in settings else None)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files',type=Path,nargs='*')
    parser.add_argument('--settings',type=Path)
    args = parser.parse_args()
    print(json.dumps(report(read(args.files),json.loads(args.settings.read_text())
                            if args.settings else {}),indent=2,allow_nan=False))
