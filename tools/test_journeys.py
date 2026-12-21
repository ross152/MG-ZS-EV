import unittest
from journeys import combine


def trip(name,t,a,b):
    return dict(source=name,start=t,end=t+100,first=a,last=b,flags=[],net=15,
                adequate=True,distance=90,level=2)


class Journeys(unittest.TestCase):
    def setUp(self):
        self.a=trip('a',0,80,55)
        self.b=trip('b',200,55,30)

    def test_gap(self):
        r=combine([self.b,self.a],{})
        self.assertEqual(len(r['periods']),2)
        self.assertEqual(r['scans'][1]['interval'],'unverified_gap')

    def test_unplugged(self):
        r=combine([self.a,self.b],{'b':'unplugged'})
        self.assertEqual(r['periods'][0]['raw_span_kwh'],60)

    def test_confirmed(self):
        r=combine([self.a,self.b],{'b':'ac_trickle_approx_30min'})
        self.assertEqual(len(r['periods']),2)
        self.assertEqual(r['scans'][1]['interval'],'reported_plugged')

    def test_rebound(self):
        self.b['first']=55.6
        r=combine([self.a,self.b],{'b':'unplugged'})
        self.assertEqual(r['scans'][1]['interval'],'unexplained_soc_rise')
        self.assertEqual(len(r['periods']),2)

    def test_charge(self):
        self.b['flags']=['charging_status']
        self.assertIsNone(combine([self.a,self.b],{})['scans'][1]['period'])

    def test_overlap(self):
        with self.assertRaises(ValueError):
            combine([self.a,self.a],{})

    def test_bad_notes(self):
        with self.assertRaises(ValueError):
            combine([self.a],{'missing':'plugged'})
