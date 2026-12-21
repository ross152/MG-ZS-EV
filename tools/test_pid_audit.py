import unittest

from pid_audit import audit, classify, results


class AuditTests(unittest.TestCase):
    def test_address_and_frame_count(self):
        out = results()
        targets = {('784', '22B00F'): '78C', ('7E4', '22B00F'): '7EC'}
        audit([(1, 'ATSH784', b'OK'), (2, 'ATSH7E4', b'?'),
               (3, '22B00F1', b'78C0462B00F01'),
               (4, '22B00F', b'7EC0462B00F01')], targets, out, 'mixed')
        self.assertEqual(out['mixed', '784', '22B00F']['counts'], {'positive': 1, 'other': 1})
        audit([(5, '22B00F', b'NO DATA')], targets, out, 'mixed')
        self.assertEqual(out['mixed', '?', '22B00F']['counts'], {'no_data': 1})

    def test_negative(self):
        self.assertEqual(classify('7EB037F0122', '7EB', '015A')[0], 'nrc_22')

    def test_frames(self):
        start = '7ED100A62B0BB17A217'
        self.assertEqual(classify(start, '7ED', '22B0BB')[0], 'malformed')
        self.assertEqual(classify(start+'\r7ED21AA818187AAAAAA', '7ED', '22B0BB'),
                         ('positive', '17A217AA818187'))
