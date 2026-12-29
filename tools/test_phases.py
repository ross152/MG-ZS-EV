import unittest
from phases import history, mode_ranges, split, parked_profile, charging
from test_telemetry import plug, current, speed

flags = [(4,*plug[1:]),(9,'22B048',b'7ED0462B04806')]
samples = [speed(-5,50),current(0,-3),flags[0],current(6,-3),flags[1],current(12,-3)]


class Phases(unittest.TestCase):
    def test_split_and_disconnect(self):
        rows = samples+[(15,'22B71B',b'7EB0462B71B00')]
        parts = list(split(rows))
        self.assertEqual([k for k,b in parts],['other','charging','other'])
        self.assertEqual(parts[1][1][0][0],0)
        self.assertEqual(sum([b for k,b in parts],[]),rows)

    def test_no_regen_or_missing_flag(self):
        for rows in (samples[:4]+samples[5:],samples[:-1],samples[:-1]+[speed(10,35),samples[-1]]):
            self.assertEqual(list(split(rows)),[('other',rows)])

    def test_no_power(self):
        self.assertIsNone(charging(samples)['peak_inward_kw'])

    def test_repeat(self):
        rows = [dict(start=str(i),soh_pct=n) for i,n in enumerate([96,96,95,95])]
        self.assertEqual(history(rows[:3])['pending_pct'],95)
        self.assertEqual(history(rows[:3])['confirmed_pct'],96)
        self.assertEqual(history(rows)['confirmed_pct'],95)

    def test_mode(self):
        self.assertEqual(mode_ranges(320),dict(eco=336,normal=320,sport=304))

    def test_profile(self):
        commands = [dict(hdr='7E5',cmd={'22':x}) for x in ('B046','B0CE','B043')]
        self.assertEqual(parked_profile(dict(commands=commands))['commands'],commands[:2])
