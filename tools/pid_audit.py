"""Offline Pelican response audit. No adapter connection or payload output."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from scan_energy import readonly_database


def classify(reply, address, request):
    if reply == 'NODATA':
        return 'no_data', None
    service = request[:2]
    prefix = ('62' if service == '22' else '41') + request[2:]
    parts = [line[3:] for line in reply.splitlines() if line.startswith(address)]
    if not parts:
        return 'other', None
    try:
        frames = [bytes.fromhex(x) for x in parts]
        first = frames[0]
        if 1 <= first[0] <= 7:
            size = first[0]
            data = first[1:]
        elif first[0] >> 4 == 1:
            size = int.from_bytes(first[:2], 'big') & 4095
            data = first[2:]
            for i, frame in enumerate(frames[1:], 1):
                if frame[0] != 32 + i % 16:
                    return 'malformed', None
                data += frame[1:]
        else:
            return 'malformed', None
    except (IndexError, ValueError):
        return 'malformed', None
    if len(data) < size:
        return 'malformed', None
    value = data[:size].hex().upper()
    if value.startswith('7F' + service) and size == 3:
        return 'nrc_' + value[-2:], None
    if value.startswith(prefix) and len(value) > len(prefix):
        return 'positive', value[len(prefix):]
    return 'other', None


def audit(rows, targets, output, context):
    header = receive = None
    first = None
    t = None
    for t, command, response in rows:
        if first is None:
            first = t
        cmd = ''.join((command or '').upper().split())
        raw = response or b''
        if isinstance(raw, bytes):
            raw = raw.decode('ascii', 'replace')
        reply = raw.upper().replace(' ', '').strip('>\r\n')
        if cmd in ('ATZ', 'ATWS', 'ATD'):
            header = receive = None
        if response is None and cmd.startswith("ATSH"):
            header = None
        if response is None and cmd.startswith("ATCRA"):
            receive = None
        if cmd.startswith('ATSH') and reply == 'OK':
            header = cmd[4:]
        if cmd.startswith('ATCRA') and reply == 'OK':
            receive = cmd[5:] or None
        m = re.fullmatch(r'(22[0-9A-F]{4}|01[0-9A-F]{2})[0-9A-F]?', cmd)
        if not m:
            continue
        req = m[1]
        key = (header, req)
        if key not in targets:
            # Only infer a missing header from a unique matching reply.
            matches = [k for k, a in targets.items() if k[1] == req and reply.startswith(a)]
            if len(matches) == 1 and (not header or header == '7DF'):
                key = matches[0]
            else:
                key = (header or '?', req)
        addr = targets.get(key, receive or ('7EB' if req.startswith('01') else '---'))
        status, payload = classify(reply, addr, req)
        entry = output[(context, *key)]
        counts = entry['counts']
        counts["unstored" if response is None else status] += 1
        if receive and receive != addr:
            entry['filter_mismatches'] += 1
        if payload is not None:
            if 'first' not in entry:
                entry['first'] = payload
            entry['changes'] |= payload != entry['first']
            if set(payload) == {'F'}:
                entry['all_ff'] += 1
    return max(0, t - first) if first is not None else 0


def results():
    return defaultdict(lambda: dict(counts=Counter(), changes=False, all_ff=0,
                                   filter_mismatches=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+', type=Path)
    parser.add_argument('--profile', type=Path, default=Path(__file__).resolve().parents[1]
                        / 'signalsets/v3/default.json')
    parser.add_argument('--context', choices=['charging', 'driving', 'mixed'], default='mixed')
    args = parser.parse_args()
    targets = {}
    for c in json.loads(args.profile.read_text())['commands']:
        if '22' in c['cmd']:
            targets[c['hdr'], '22' + c['cmd']['22']] = c.get('rax') or f"{int(c['hdr'], 16)+8:03X}"
    out = results()
    seconds = 0
    for source in args.files:
        with readonly_database(source) as db:
            for session, in db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE'):
                rows = db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE '
                                  'WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP, Z_PK', (session,))
                seconds += audit(rows, targets, out, args.context)
    total = sum(sum(e['counts'].values()) for e in out.values())
    for key, entry in sorted(out.items()):
        counts = entry['counts']
        n = sum(counts.values())
        variation = ('varied' if entry['changes'] else 'constant') if counts['positive'] > 1 else '-'
        print(*key, n, f"{counts['positive']/n:.1%} positive", f"{n/total:.2%} requests",
              variation, 'all-FF', entry['all_ff'], 'filter-mismatch', entry['filter_mismatches'],
              dict(counts))
    print('Unobserved profile requests:', ' '.join(h+'/'+q for h,q in sorted(targets)
          if (args.context,h,q) not in out))
    print(total, 'requests over', round(seconds), 'session seconds')


if __name__ == '__main__':
    main()
