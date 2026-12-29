"""Telemetry 1.2. Replay a single Pelican session without initiating any reads."""
import argparse
import json
from pathlib import Path
import re
from scan_energy import decode, readonly_database
from telemetry import local_time

PRIORITY = ['B71B','B048','B043','B042','B046','B061','B0CE']
CORE = {'B042','B043','B046','B048','B061','B0CE'}
LABELS = dict(B042='Pack V', B043='Pack A', B046='Raw SOC %', B061='SOH %',
              B0CE='BMS km', B71B='Cable', B048='Charge state')


def replay(rows):
    readings, modules, misses = {}, {}, set()
    frames = []
    last_core = adapter = confirmed = None
    next_frame = rows[0][0]
    for i,(t,c,r) in enumerate(rows):
        data = b''.join((r or b'').upper().split()) if isinstance(r,bytes) else b''
        cmd = ''.join((c or '').upper().split())
        did = cmd[2:6] if re.fullmatch('22[0-9A-F]{4}1?',cmd) else ''
        if data:
            if data in (b'OK',b'NODATA') or b'UNABLETOCONNECT' in data or data.startswith(b'7'):
                adapter = t
            if did and re.fullmatch(b'7[0-9A-F]{2}(?:0[4-7]|10[0-9A-F]{2})62'+did.encode()+b'[0-9A-F]{2,10}',data):
                modules[data[:3].decode()] = t
            val = None
            if did in ('B042','B043','B046'):
                result = decode(c,r)
                if result:
                    val = round(result[1],3)
            elif did in ('B061','B0CE') and re.fullmatch(b'7ED0562'+did.encode()+b'[0-9A-F]{4}',data):
                n = int(data[-4:],16)
                if did=='B061' and 0<n<=10000:
                    val = n/100
                elif did=='B0CE' and n<=4770:
                    val = n/10
            elif did in ('B71B','B048'):
                prefix = b'7EB0462B71B' if did=='B71B' else b'7ED0462B048'
                if re.fullmatch(prefix+b'[0-9A-F]{2}',data):
                    val = int(data[-2:],16)
            if val is not None:
                readings[did] = (t,val)
                if did in CORE:
                    last_core = t
                    misses.clear()
            elif did in CORE and data==b'NODATA':
                misses.add(did)

        def recent(key,age):
            if key in readings and t-readings[key][0]<=age:
                return readings[key][1]

        cable = recent('B71B',90)
        state = recent('B048',90)
        amps = recent('B043',15)
        if adapter is None or t-adapter>30:
            status = 'Link unverified'
        elif last_core is None:
            status = 'No battery readings'
        elif t-last_core>=40 and len(misses)>=2:
            status = 'Possible sleep'
        elif len(misses)>=2:
            status = 'Interrupted'
        elif t-last_core>=20:
            status = 'Stale'
        else:
            status = 'Responding'
        charge = 'Unknown'
        if cable==0 and recent('B71B',15)==0 and state not in (6,7):
            charge = 'Cable disconnected'
        elif status=='Responding' and cable==1 and state in (6,7) and amps is not None and amps<-.5:
            charge = 'Charging'
            confirmed = max(readings[k][0] for k in ('B71B','B048','B043'))
        if t<next_frame and i!=len(rows)-1:
            continue
        next_frame = t+5
        delay = {'Stale':15,'Responding':5,'Interrupted':15,'Possible sleep':60,
                 'No battery readings':30,'Link unverified':0}[status]
        frames.append(dict(time=local_time(t),status=status,charge=charge,
            lastCharge=local_time(confirmed) if confirmed is not None else None,
            delay=delay,missing=len(misses),
            modules={k:int(t-v) for k,v in modules.items()},
            values=[dict(name=LABELS[k],value=str(readings[k][1]),
                         time=local_time(readings[k][0]),age=int(t-readings[k][0]))
                    for k in PRIORITY if k in readings]))
    return dict(schema='mg-replay-1.2',priority=PRIORITY,frames=frames)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file',type=Path)
    parser.add_argument('--session',type=int,default=1)
    args = parser.parse_args()
    with readonly_database(args.file) as db:
        ids = list(db.execute('SELECT ZSESSION FROM ZCOMMANDRESPONSE GROUP BY ZSESSION ORDER BY MIN(ZTIMESTAMP)'))
        if not 1<=args.session<=len(ids):
            parser.error('Session index outside recording')
        rows = list(db.execute('SELECT ZTIMESTAMP,ZCOMMAND,ZRESPONSE FROM ZCOMMANDRESPONSE WHERE ZSESSION IS ? ORDER BY ZTIMESTAMP,Z_PK',ids[args.session-1]))
    print(json.dumps(replay(rows),allow_nan=False))
