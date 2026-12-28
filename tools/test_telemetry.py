import json
import unittest
from shared_profile import ROOT, TARGET, contract
from telemetry import detect, session, trend


def speed(t,kph):
    return t,'22BA001',f'7EB0562BA00{20000+100*kph:04X}'.encode()


def current(t,amps):
    return t,'22B043',f'7ED0562B043{40000+40*amps:04X}'.encode()


plug = (0,'22B71B',b'7EB0462B71B01')
fail = [(t,'22B043',b'NO DATA') for t in (50,60,70)]


class Telemetry(unittest.TestCase):
    def test_parked_load_preserved(self):
        self.assertEqual(detect([speed(0,20),speed(10,0),current(45,2)]+fail)[1],70)

    def test_shutdown(self):
        rows = [speed(0,20),speed(10,0)]+fail
        self.assertEqual(session(rows)['possible_shutdown_tail_s'],60)
        self.assertEqual(detect(rows+[speed(80,15)])[1],80)

    def test_idle_silence(self):
        self.assertEqual(detect([speed(0,10),speed(5,0),(100,'22BA00',None)])[1],100)

    def test_charging(self):
        self.assertEqual(detect([plug])[0],'charge_signal_only')
        rows = [plug,current(1,-3),current(6,-3),current(12,-3)]
        self.assertEqual(detect(rows)[0],'probable_charging')
        self.assertEqual(detect(rows+[speed(30,20)])[0],'mixed')
        self.assertEqual(detect(rows[1:]+[speed(30,20)])[0],'drive')

    def test_unknown(self):
        result = session([(0,'ATZ',b'OK')])
        self.assertEqual(result['kind'],'unknown')
        self.assertEqual(result['quality_index'],0)
        self.assertIsNone(result['soh_pct'])

    def test_health(self):
        self.assertIsNone(trend([])['change_pp'])
        self.assertEqual(trend([dict(start=d,soh_pct=v) for d,v in
            [('2026-12-02',96),('2026-12-01',97),('2026-12-03',None)]])['change_pp'],-1)

    def test_contract(self):
        data = contract(json.loads((ROOT/'signalsets/v3/default.json').read_text()))
        self.assertEqual(data,json.loads(TARGET.read_text()))
        self.assertEqual(len(data['entries']),8)
