"""Compare explicit repeats with missing responses. Never reconstruct samples."""
import argparse
from collections import Counter
from pathlib import Path
from scan_energy import readonly_database


def patterns(rows):
    counts = Counter()
    last = {}
    for command, reply in rows:
        if not command:
            continue
        # Match exact ELM request including frame count. Scope to one session.
        counts['requests'] += 1
        if reply is None:
            counts['missing'] += 1
            if command not in last:
                counts['missing_before_first'] += 1
            continue
        if command in last:
            counts['comparable'] += 1
            counts['same'] += int(reply == last[command])
        last[command] = reply
    return counts


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', type=Path, nargs='+')
    args = parser.parse_args()
    for i, path in enumerate(args.files, 1):
        with readonly_database(path) as db:
            for sid, in db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE'):
                for did in ('22B042', '22B043', '22BA00', '22B120', 'ATSH7E3'):
                    rows = db.execute('SELECT ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE '
                                      'WHERE ZSESSION IS ? AND ZCOMMAND LIKE ? ORDER BY ZTIMESTAMP, Z_PK',
                                      (sid, did+'%'))
                    stats = patterns(rows)
                    if stats:
                        print(i, sid, did, dict(stats))
