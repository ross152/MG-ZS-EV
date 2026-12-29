"""Offline phase analysis. No adapter access."""
import re
from scan_energy import decode, analyze
from regen import parse


def mode_ranges(normal):
    if not 0 <= normal <= 1000:
        raise ValueError('Supply a displayed Normal range in km')
    return {k: round(normal*f, 2) for k,f in
            [('eco',1.05),('normal',1),('sport',.95)]}


def parked_profile(profile):
    # Separate small command set to reduce scheduling contention.
    selected = [c for c in profile['commands'] if c['hdr']=='7E5'
                and c['cmd'].get('22') in ('B0CE','B046')]
    if sorted(c['cmd']['22'] for c in selected) != ['B046','B0CE']:
        raise ValueError('Unexpected profile')
    return {'commands':selected}


def history(records):
    confirmed = candidate = None
    events = []
    for r in records:
        n = r['soh_pct']
        if n is None:
            continue
        if n == confirmed:
            candidate = None
            continue
        if n == candidate:
            events.append(dict(at=r['start'],previous=confirmed,confirmed=n))
            confirmed, candidate = n, None
        else:
            candidate = n
    return dict(confirmed_pct=confirmed,pending_pct=candidate,events=events)


def split(rows):
    # Require both flags and sustained negative current in one stationary
    # interval. Bound retrospective matching to accommodate asynchronous polls.
    plug = charge = first = last = start = None
    count = offset = 0
    for i,(t,c,r) in enumerate(rows):
        data = b''.join(r.upper().split()) if isinstance(r,bytes) else b''
        speed = parse(c,r) if c and data else None
        moving = speed and speed[0]=='BA00' and 2 < abs(speed[1]/100-200) <= 180
        p = re.fullmatch('22B71B1?',c or '') and data.startswith(b'7EB0462B71B')
        q = re.fullmatch('22B0481?',c or '') and data.startswith(b'7ED0462B048')
        disconnect = p and data == b'7EB0462B71B00'
        inactive = q and data == b'7ED0462B04803'
        if moving or disconnect or inactive or c in ('ATZ','ATWS','ATD') or (i and t-rows[i-1][0]>60):
            if start is not None:
                yield 'charging',rows[start:i]
                offset = i
            plug = charge = first = last = start = None
            count = 0
            continue
        if start is not None:
            continue
        if p and data == b'7EB0462B71B01':
            plug = t
        if q and data in (b'7ED0462B04806',b'7ED0462B04807'):
            charge = t
        v = decode(c,r)
        if v and v[0]=='B043':
            if v[1]>=-.5 or (last is not None and t-last>20):
                count = 0
                first = last = None
            if v[1]<-.5:
                if first is None:
                    first = i
                count += 1
                last = t
        if (count>=3 and last-rows[first][0]>=10 and t-last<=20
                and plug is not None and charge is not None
                and t-min(plug,charge)<=90):
            if rows[first][0] < min(plug,charge)-10:
                first = last = None
                count = 0
                continue
            start = first
            if start>offset:
                yield 'other',rows[offset:start]
    if start is not None:
        yield 'charging',rows[start:]
    elif offset<len(rows):
        yield 'other',rows[offset:]


def charging(rows):
    result = analyze(rows)[0]
    peak = result['sampled_power_min_kw']
    return dict(peak_inward_kw=max(0,-peak) if peak is not None else None,
                sampled_inward_kwh=result['energy_returned_kwh'],
                integrated_seconds=result['integrated_seconds'],
                partial=True)
