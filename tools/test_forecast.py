import unittest
from forecast import eta,gap,unique,ranges,report

class Forecast(unittest.TestCase):
    def test_range(self):
        m = ranges(300,[(100,90),(200,180),(300,264),(400,364)])
        self.assertEqual(m['mae_km'],4)
        self.assertEqual(m['estimates_km']['Normal'],270)
        self.assertIsNone(ranges(100,[]))

    def test_eta(self):
        r = dict(start='2026-12-30T15:54:02+08:00',soc=70,previous_charge=[32,13.83])
        f = eta(r)
        self.assertTrue(f['prior_outside_power_model'])
        self.assertEqual(f['constant_power_window'][0],'2026-12-31T06:07+08:00')
        self.assertRaises(ValueError,eta,dict(r,target=65))
        self.assertRaises(ValueError,eta,dict(r,pack_kw=[1.4,1.3]))
        self.assertRaises(ValueError,eta,dict(r,soc=float('nan')))

    def test_nested(self):
        a = [(1,'ATZ',None),(2,'ATD',None)]
        self.assertEqual(list(unique([a[:1],a,a])),[a])
        self.assertRaises(ValueError,list,unique([a,[(1,'ATD',None)]]))

    def test_parked(self):
        a = dict(B046=(1,65),B101=(5,100))
        b = dict(B046=(4000,64.5),B101=(4050,100))
        result = gap(a,b,[])
        self.assertFalse(result['unplugged_reported'])
        self.assertEqual(result['raw_change_pp'],-.5)
        self.assertIsNone(gap(a,dict(b,B101=(4050,101)),[]))
        self.assertIsNone(gap(a,{},[]))

    def test_missing(self):
        self.assertEqual(report([[(1,'ATZ',None)]],{})['drives'],[])

    def test_early_plug(self):
        from forecast import drive_blocks
        from test_telemetry import speed, current, plug
        trip = [speed(0,20),speed(4,0)]
        tail = [(6,*plug[1:]),current(12,-3),(15,'22B048',b'7ED0462B04806'),
                current(19,-3),current(23,-3)]
        self.assertEqual(list(drive_blocks(trip+tail)),[trip])

    def test_reported_stop(self):
        from telemetry import local_time
        a = dict(B046=(1,65),B101=(5,100))
        b = dict(B046=(4000,64.5),B101=(4050,101))
        self.assertTrue(gap(a,b,[[local_time(1),local_time(4000)]])['unplugged_reported'])
