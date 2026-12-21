import unittest
from monitor import estimate, quiet_gap, temperature_fit, monitor, screen_level
from test_journeys import trip


class MonitorTests(unittest.TestCase):
    def test_anchors(self):
        self.assertEqual([estimate(x) for x in [49.6,77.3,80.6,92.3,93,20,None]],
                         [54.06,83.49,87,100,None,None,None])
        values=[estimate(i/10) for i in range(217,924)]
        self.assertEqual(values,sorted(values))

    def test_quiet(self):
        p=[(15,400,1,.4),(20.38,400,1,.5)]
        v=[(13,0),(20,0)]
        self.assertAlmostEqual(quiet_gap(p,v,.992),5.38)
        self.assertIsNone(quiet_gap(p,[],.992))
        self.assertIsNone(quiet_gap(p,v,.98))
        self.assertIsNone(quiet_gap(p,v+[(18,5)],1))
        self.assertIsNone(quiet_gap(p+[(27,400,1,.5)],v,1))
        self.assertIsNone(quiet_gap([p[0],(20.38,400,10,4)],v,1))
        self.assertIsNone(quiet_gap([p[0],(22,400,1,.5)],v,1))

    def test_temperature(self):
        rows=[dict(temp=t,resistance=60-t) for t in (20,22,25,28,30)]
        self.assertIsNone(temperature_fit(rows[:4]))
        self.assertEqual(temperature_fit(rows)['reference_mohm'],35)

    def test_screen(self):
        self.assertIsNone(screen_level(2,True,None))
        self.assertIsNone(screen_level(1,True,50))
        self.assertEqual(screen_level(2,True,50),2)
        self.assertEqual(screen_level(3,True,None),3)
        self.assertEqual(screen_level(1,False,None),1)

    def test_full(self):
        rows=[trip('a',0,92.3,80.6),trip('b',300,80.6,70)]
        for r in rows:
            r.update(details={},temp=None,resistance=None)
        g=monitor(rows,{'b':'unplugged'},{'a'})['periods'][0]
        self.assertEqual(g['full_to_last_recorded_raw_drop_pp'],22.3)
        self.assertIsNone(g['raw_span_kwh'])
        self.assertEqual(len(monitor(rows,{}, {'b'})['periods']),2)
        with self.assertRaises(ValueError):
            monitor(rows,{'b':'unplugged'},{'b'})
