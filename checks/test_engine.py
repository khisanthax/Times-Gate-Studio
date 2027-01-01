import unittest
from studio.core import *
from studio.sim import *

class Rules(unittest.TestCase):
    def test_cases(self):
        for name in cases:
            with self.subTest(name=name):
                e=scenario(name)
                for t in (0,9,10,15,19,21,30,61):
                    layout=e.layout(t)
                    self.assertEqual(len(layout.slots),5)
                    if layout.override:continue
                    if any(x.state in ACTIVE and x.cat=='Printing' for x in e.jobs.values()):
                        self.assertIn('Printing',layout.slots)
                    if game in cases[name]:
                        self.assertTrue(2<=layout.slots.count('Gaming')<=4)
        self.assertEqual(scenario('Idle').layout(0).slots,['Personal']*5)
        self.assertTrue(scenario('Emergency').layout(1).override)
        self.assertEqual(scenario('Pinned clock').layout(0).slots[4],'Personal')
        self.assertTrue(night(scenario('Night mode').cfg,23))
    def test_expire(self):
        e=scenario('Game begins')
        original=e.layout(0).slots
        e.put(error,1)
        self.assertEqual(e.layout(1).slots,original)
        e.put(alert,2)
        e.drop('Gaming:Diablo IV')
        self.assertEqual(e.layout(13).slots,['Printing']*5)
        e.put(fire,20)
        self.assertTrue(e.layout(20).override)
        e.drop('safe')
        self.assertEqual(e.layout(21).slots,['Printing']*5)
        e.put(Activity('Printing','Fault','Emergency'),30)
        self.assertFalse(e.layout(30).override)
    def test_grace(self):
        e=Engine(defaults())
        for t in (0,5):e.focus(('Gaming','D4'),t,{'D4'})
        e.focus(None,30,{'D4'})
        self.assertIn('Gaming',e.layout(30).slots)
        e.focus(None,36,{'D4'})
        self.assertNotIn('Gaming',e.layout(36).slots)
    def test_rotation(self):
        e=scenario('Game begins')
        for c in CATS[2:7]:e.put(Activity(c,c,data={'CPU':31} if c=='PC' else {}),0)
        slots=[e.layout(t).slots for t in range(0,120,15)]
        self.assertTrue(all(any(c in s for s in slots) for c in CATS[2:7]))
    def test_pins(self):
        e=scenario('Multiple faults')
        e.cfg['pins']=['PC']*5
        s=e.layout(1).slots
        self.assertEqual(s.count('Gaming'),2)
        self.assertIn('Printing',s)
    def test_notice(self):
        e=scenario('Reply during game')
        self.assertIn('AI',e.layout(8).slots)
        self.assertNotIn('AI',e.layout(10).slots)
        e.put(Activity('AI','ChatGPT','Completed'),11)
        self.assertNotIn('AI',e.layout(12).slots)

