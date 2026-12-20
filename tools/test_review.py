import unittest
from review import diagnostics, review


class ReviewTests(unittest.TestCase):
    def test_health(self):
        r = diagnostics([(0,'22B0611',b'7ED0562B061258A'),(1,'22B061',b'7ED0562B061FFFF'),
                         (2,'22B061',b'7890562B061258A'),(3,'22B045',b'7ED0562B0453FFF')])
        self.assertEqual(r['soh_percent_counts'],{'96.10':1})
        self.assertEqual(r['invalid_soh_count'],1)
        self.assertEqual(r['b045_raw_counts'],{'3FFF':1})

    def test_pedal(self):
        r = diagnostics([(0,'015A',b'7EB037F0122'),(1,'015A1',b'7EB03415A00'),(2,'015A',None)])
        self.assertEqual(r['accelerator_requests'],{'valid':1,'negative_22':1,'other':1})

    def test_low_soc(self):
        r = review([(0,'22B046',b'7ED0562B0460083')])
        self.assertEqual(r['dashboard_estimate_in_fit_range'],[False,False])
        self.assertIsNone(r['level_reference_only'])
