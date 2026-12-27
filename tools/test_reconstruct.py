import unittest
from reconstruct import restore, simulate


class Reconstruction(unittest.TestCase):
    def test_duplicate_replay(self):
        rows = [(i, '22B042', b'7ED0562B0420600') for i in range(4)]
        recovered, counts = restore(simulate(rows))
        self.assertEqual(recovered, rows)
        self.assertEqual(counts['B042'], 3)

    def test_expiry(self):
        rows = [(i,'22B043', None if i else b'7ED0562B0439C40') for i in range(5)]
        self.assertEqual(restore(rows)[1]['B043'], 2)

    def test_breaks(self):
        for middle in [('ATZ',None),('22B042',b'NO DATA'),('22B0421',None),
                       ('22B042', b'7EC0562B0420600'),('22BA00',b'CAN ERROR')]:
            rows = [(0,'22B042',b'7ED0562B0420600'), (1,*middle), (2,'22B042',None)]
            self.assertIsNone(restore(rows)[0][-1][2])

    def test_gap(self):
        rows = [(0,'22B042',b'7ED0562B0420600'),(4,'22B042',None)]
        self.assertIsNone(restore(rows)[0][-1][2])
