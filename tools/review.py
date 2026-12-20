"""MG ZS EV v0.9.1 offline review. Run python tools/review.py scan.zip"""
import argparse
import collections
import json
import re
from pathlib import Path
from regen import report
from scan_energy import readonly_database


def diagnostics(rows):
    counts = collections.Counter()
    resistance = collections.Counter()
    health = collections.Counter()
    for _, command, response in rows:
        cmd = ''.join((command or '').upper().split())
        lines = {''.join(line.split()).upper() for line in
                 (response or b'').decode('ascii', 'replace').splitlines()}
        if cmd in ('015A','015A1'):
            good = any(re.fullmatch('7EB03415A[0-9A-F]{2}', line) for line in lines)
            rejected = '7EB037F0122' in lines
            status = 'valid' if good and not rejected else 'negative_22' if rejected and not good else 'other'
            counts[status] += 1
        for did, bucket in [('B045',resistance),('B061',health)]:
            if cmd not in ('22'+did,'22'+did+'1'):
                continue
            values = {line[-4:] for line in lines if re.fullmatch('7ED0562'+did+'[0-9A-F]{4}',line)}
            if len(values)==1:
                bucket[values.pop()] += 1
    return dict(soh_percent_counts={format(int(v,16)/100,'.2f'):n for v,n in health.items()
                                    if int(v,16)<=10000},
                invalid_soh_count=sum(n for v,n in health.items() if int(v,16)>10000),
                b045_raw_counts=dict(resistance), accelerator_requests=dict(counts))


def review(rows):
    summary, _ = report(rows)
    summary.update(diagnostics(rows))
    summary['level_reference_only'] = summary.pop('experimental_nearest_level')
    summary['dashboard_estimate_in_fit_range'] = [
        summary['estimated_dashboard_'+edge+'_percent'] is not None for edge in ('start','end')]
    if summary['median_sample_interval_seconds'] is None or summary['median_sample_interval_seconds'] > 1:
        summary['level_reference_only'] = None
    if not summary['app_samples']:
        summary['warnings'].append('Accelerator unavailable. Brake release alone cannot identify lift-off.')
    summary['warnings'].append('B045 units unknown. B061 is a reported value only. No usable capacity inferred.')
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scan', type=Path)
    args = parser.parse_args()
    with readonly_database(args.scan) as db:
        sessions = [review(list(db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP',(sid,))))
                    for sid, in db.execute('SELECT DISTINCT ZSESSION FROM ZCOMMANDRESPONSE ORDER BY ZSESSION')]
    print(json.dumps(sessions,indent=2))
