import unittest
from capacity import projection, observed, report
from test_journeys import trip


class CapacityTests(unittest.TestCase):
    def test_projection(self):
        p=projection(96.1,87,16.127)
        self.assertAlmostEqual(p['usable_kwh'],65.636)
        self.assertEqual(p['remaining_kwh'],57.104)
        self.assertEqual(p['range_km'],354.1)
        self.assertIsNone(projection(None,50,15))
        self.assertIsNone(projection(96.1,None,15)['remaining_kwh'])
        self.assertIsNone(projection(96.1,50,0)['range_km'])

    def test_independent(self):
        group=dict(scans=[1],sampled_drop_pp=55,net_kwh=39)
        scan=dict(display_observed=[100,40],soh_projection=None)
        self.assertEqual(observed(group,[scan])['usable_kwh'],65)
        scan['display_observed']=[100,87]
        self.assertIsNone(observed(group,[scan]))
        self.assertIsNone(observed(group,[{}]))

    def test_boundary(self):
        rows=[trip('a',0,92,65),trip('b',500,65,38)]
        for i,r in enumerate(rows):
            r.update(temp=None,resistance=None,health=96.1,samples=1,
                     details=dict(estimated_display=[None,None]),observed=dict(soc=[100-30*i,70-30*i]))
        a=report(rows,{'b':'plugged'},{'a'})
        self.assertEqual(len(a['periods']),2)
        self.assertTrue(all(g['energy_based_estimate'] is None for g in a['periods']))
        b=report(rows,{'b':'unplugged'},{'a'})
        self.assertEqual(b['periods'][0]['energy_based_estimate']['usable_kwh'],50)
        self.assertEqual(b['soh_change_pp'],0)
        rows[1]['observed']['soc'][0]=71
        self.assertIsNone(report(rows,{'b':'unplugged'},{'a'})['periods'][0]['energy_based_estimate'])
