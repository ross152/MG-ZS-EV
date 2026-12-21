import unittest
from battery import module, resistance, capacity, confidence, dashboard, battery


class BatteryTests(unittest.TestCase):
    def test_module(self):
        data='7ED100A62B0BB17A2177ED21AA818187AAAAAA'
        self.assertEqual(module('22B0BB2',data),(4,24.5,24.5))
        for bad in (data[:-9],data.replace('7ED','78C'),data.replace('17A2','17FF')):
            self.assertIsNone(module('22B0BB',bad))

    def test_steps(self):
        p=[(i/2,380-2*(i%2),50*(i%2),0,.05) for i in range(15)]
        self.assertEqual(resistance(p)['apparent_milliohm'],40)
        self.assertIsNone(resistance(p[:5])['apparent_milliohm'])

    def test_energy(self):
        p=[(i,380,100,38,.01) for i in range(3601)]
        s=[(i,90-i/60) for i in range(0,3601,60)]
        self.assertEqual(capacity(p,s)['raw_soc_extrapolation_kwh'],63.33)
        self.assertIn('reason',capacity(p[::10],s))
        self.assertIsNone(capacity(p,s[:10])['raw_soc_extrapolation_kwh'])

    def test_score(self):
        self.assertIsNone(confidence(dict(level_reference_only=None)))
        self.assertEqual(confidence(dict(level_reference_only=1,torque_samples=50,braking_torque_p95_nm=23.5)),50)

    def test_dashboard(self):
        r=battery([(0,'22B046',b'7ED0562B0460083')])
        dashboard(r,30,14)
        self.assertIsNone(r['end_error_pp'])
        self.assertAlmostEqual(r['end_display_minus_raw_pp'],.9)
        self.assertIsNone(r['display_span_extrapolated_kwh'])
        with self.assertRaises(ValueError):
            dashboard(r,10,20)

    def test_extrema(self):
        rows=[(0,'22B058',b'7ED0662B0580FDC36'),(.2,'22B059',b'7ED0662B0590FC928')]
        self.assertEqual(battery(rows)['pack_spread_mv']['median'],19)
        self.assertEqual(battery([rows[0],(1,*rows[1][1:])])['pack_spread_mv']['n'],0)
