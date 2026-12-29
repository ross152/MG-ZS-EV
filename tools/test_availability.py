import unittest
from availability import replay


def row(t,did,payload,header='7ED'):
    r = f'{header}0{3+len(payload)//2}62{did}{payload}'.encode()
    return (t,'22'+did,r)


class Availability(unittest.TestCase):
    def setUp(self):
        self.base = [row(0,'B71B','01','7EB'),row(1,'B048','06'),
                     row(2,'B043','9BA6'),row(7,'B061','2545')]
        self.loss = [(12,'22B043',b'NO DATA'),(18,'22B042',b'NO DATA')]

    def end(self,more):
        return replay(self.base+more)['frames'][-1]

    def test_charge(self):
        self.assertEqual(self.end([])['charge'],'Charging')
        self.assertEqual(self.end([row(8,'B043','9C68')])['charge'],'Unknown')

    def test_sleep(self):
        self.assertEqual(self.end(self.loss)['status'],'Interrupted')
        f = self.end(self.loss+[(48,'22B921',b'718100962B921000000')])
        self.assertEqual(f['status'],'Possible sleep')
        self.assertEqual(f['charge'],'Unknown')
        self.assertEqual(f['modules']['718'],0)
        self.assertEqual(f['delay'],60)
        self.assertTrue(f['lastCharge'])
        self.assertEqual(f['values'][-1]['value'],'95.41')
        self.assertEqual(f['values'][-1]['age'],41)

    def test_silence(self):
        self.assertEqual(self.end([(29,'22B043',None)])['status'],'Stale')
        self.assertEqual(self.end(self.loss+[(50,'22B043',None)])['status'],'Link unverified')

    def test_recovery(self):
        f = self.end(self.loss+[row(70,'B042','05C3')])
        self.assertEqual(f['status'],'Responding')
        self.assertEqual(f['charge'],'Unknown')
        self.assertEqual(f['missing'],0)

    def test_unplug(self):
        self.assertEqual(self.end([row(15,'B048','03'),row(16,'B71B','00','7EB')])['charge'],'Cable disconnected')

    def test_no_inference(self):
        f = replay(self.loss)['frames'][-1]
        self.assertEqual(f['status'],'No battery readings')
        self.assertFalse(f['values'])
