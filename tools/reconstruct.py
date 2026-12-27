"""Optional sensitivity analysis of Pelican exports. Never feeds capacity.py."""
import argparse
import json
import re
from pathlib import Path
from scan_energy import analyze, decode, readonly_database


def simulate(rows):
    """Hide exact consecutive duplicate power responses in an older recording."""
    last = {}
    for t, c, r in rows:
        if c and c.startswith(('22B042', '22B043')):
            if r is not None and last.get(c) == r and decode(c, r):
                r = None
            else:
                last[c] = r
        yield t, c, r


def restore(rows, voltage_age=30, current_age=2):
    """Single session. Ages are seconds from a real sample, never refreshed by fills."""
    cache = {}
    result = []
    counts = {'B042': 0, 'B043': 0}
    previous = None
    for t, c, r in rows:
        cmd = c or ''
        if (previous is not None and not 0 <= t - previous <= 2) or cmd in ('ATZ','ATWS','ATD'):
            cache.clear()
        previous = t
        if r and any(x in r.upper() for x in (b'CAN ERROR', b'UNABLE TO CONNECT', b'STOPPED')):
            cache.clear()
        if re.fullmatch('22B04[23][0-9A-F]?', cmd):
            did = cmd[2:6]
            prior = cache.pop(did, None)
            if r is None and prior:
                exact, stamp, last_poll, value = prior
                limit = voltage_age if did == 'B042' else current_age
                if exact == cmd and 0 < t-last_poll <= 2 and t-stamp <= limit:
                    r = value
                    counts[did] += 1
                    cache[did] = (cmd, stamp, t, r)
            elif r is not None:
                if decode(cmd, r):
                    cache[did] = (cmd, t, t, r)
                else:
                    cache.clear()
        result.append((t, c, r))
    return result, counts


def summary(rows):
    data = analyze(rows)[0]
    return {k: data[k] for k in ('coverage_fraction', 'net_energy_kwh', 'energy_returned_kwh')}


def report(rows, replay=False):
    record = {}
    if replay:
        if any(r is None for _, c, r in rows if (c or '').startswith(('22B042','22B043'))):
            raise ValueError('Replay requires stored power replies')
        record['reference'] = summary(rows)
        rows = list(simulate(rows))
    record['stored_only'] = summary(rows)
    for seconds in (5, 30):
        restored, counts = restore(rows, seconds)
        record[f'provisional_{seconds}s'] = dict(summary(restored), fills=counts)
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+', type=Path)
    parser.add_argument('--replay', action='store_true')
    args = parser.parse_args()
    for i, path in enumerate(args.files, 1):
        with readonly_database(path) as db:
            for sid, in db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE'):
                stream = db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE '
                                    'WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP,Z_PK', (sid,))
                print(json.dumps(dict(file=i, session=sid, **report(list(stream), args.replay))))
