import unittest
from response_patterns import patterns


class ResponsePatterns(unittest.TestCase):
    def test_missing_does_not_count_as_repeat(self):
        stats = patterns([('A', None), ('A', b'x'), ('A', None), ('A', b'x'), ('A', b'y')])
        self.assertEqual((stats['missing'], stats['missing_before_first']), (2, 1))
        self.assertEqual((stats['comparable'], stats['same']), (2, 1))

    def test_exact_command_only(self):
        self.assertEqual(patterns([('A', b'x'), ('A1', b'x')])['comparable'], 0)
