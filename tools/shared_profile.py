"""Export a read-only cross-app signal contract. No runtime polling changes."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT/'shared/mg2023.json'
KEYS = ('7E5:B046','7E5:B0CE','724:B001','750:B001','7E5:B042','7E5:B043','7E3:BA00','7E5:B061')


def contract(profile):
    entries = []
    for key in KEYS:
        header, did = key.split(':')
        c, = [x for x in profile['commands'] if x['hdr']==header and x['cmd']=={'22':did}]
        entries.append(dict(id=key, header=header, reply=c['rax'], request='22'+did,
                            signals=c['signals']))
    return dict(version='1.0', license='CC BY-SA 4.0',
                source='https://github.com/ross152/MG-ZS-EV/blob/main/signalsets/v3/default.json',
                attribution='OBDb contributors and ross152', entries=entries,
                driveIQ=list(KEYS[:3]), wheelOrder=['FL','FR','RL','RR'])


def check(data, catalogue, swift):
    entries = {x['id']: x for x in catalogue['entries']}
    for expected in data['entries']:
        key = expected['id']
        if any(entries[key][k]!=v for k,v in expected.items()):
            raise ValueError('OBD Discovery mismatch '+key)
    # Static compatibility checks for the current Swift source, not an XCTest run.
    compact = ''.join(swift.split())
    soc, rng, tyres = data['entries'][:3]
    fmt = soc['signals'][0]['fmt']
    divisor = rng['signals'][0]['fmt']['div']
    by_id = {s['id'][-2:]:s['fmt'] for s in tyres['signals']}
    positions = [by_id[name].get('bix',0)//4 for name in data['wheelOrder']]
    factors = {s['mul'] for s in by_id.values()}
    factor, = factors
    tokens = [f"Double(n)*{fmt['mul']}+{fmt['add']}", f'Double(n)/{divisor}',
              f'Double($0)*{factor}',str(positions).replace(' ','')]
    for e in data['entries'][:3]:
        tokens.append(f"""("{e['header']}","{e['reply']}","{e['request'][2:]}")""")
    for token in tokens:
        if token not in compact:
            raise ValueError('DriveIQ source mismatch '+token)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--write',action='store_true')
    p.add_argument('--apps', nargs=2, type=Path, metavar=('CATALOG','SWIFT'))
    args = p.parse_args()
    data = contract(json.loads((ROOT/'signalsets/v3/default.json').read_text()))
    if args.apps:
        check(data,json.loads(args.apps[0].read_text()),args.apps[1].read_text())
    if args.write:
        TARGET.parent.mkdir(exist_ok=True)
        TARGET.write_text(json.dumps(data,indent=2)+'\n')
    elif data != json.loads(TARGET.read_text()):
        raise SystemExit('Shared profile out of date')
