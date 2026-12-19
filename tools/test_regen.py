import unittest
from regen import classify, nearest, nearest_reference, parse, report
from test_scan_energy import sample, row


class RegenTests(unittest.TestCase):
    def test_frames(self):
        self.assertEqual(parse('015A1', b'7EB03415AFF'), ('5A',255))
        self.assertIsNone(parse('015A', b'7ED03415AFF'))
        self.assertIsNone(parse('22B401', b'7EB0562B4028000'))

    def test_context(self):
        self.assertEqual(classify(0,None,40),'no_brake_app_unknown')
        self.assertEqual(classify(0,0,40),'both_released')
        self.assertEqual(classify(1,0,40),'brake_signal')
        self.assertIsNone(nearest([(0,3)],.6))

    def test_intervals(self):
        rows = []
        for t,b in [(0,0),(1,0),(2,10),(3,10),(10,10)]:
            rows.extend(sample(t,400,-10)+[row(t,'BA00',26000,'7EB'),row(t,'B120',b,'7EB')])
        summary, samples = report(sorted(rows))
        for key in ['brake_signal','no_brake_app_unknown','transition_or_unknown']:
            self.assertAlmostEqual(summary['return_kwh_by_signal'][key],4/3600)
        self.assertAlmostEqual(samples[-1][3],summary['energy_returned_kwh'])

    def test_reference(self):
        self.assertIsNone(nearest_reference(None))
        self.assertIsNone(nearest_reference(120))
        self.assertEqual(nearest_reference(50),2)
