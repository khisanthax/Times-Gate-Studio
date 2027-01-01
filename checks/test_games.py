import unittest,tempfile
from studio.desktop import *
from studio.core import *
class Gaming(unittest.TestCase):
    def test_add(self):
        c=defaults()
        c['games']['New']='Game.exe|game64.exe'
        self.assertEqual(detect(c,'game64.exe',{'game64.exe'},1),(('Gaming','New'),{'New'}))
        self.assertIsNone(detect(c,'game.exe',{'game.exe'},500)[0])
        e=Engine(c)
        e.focus(('Gaming','New'),0,{'New'})
        self.assertNotIn('Gaming',e.layout(4).slots)
        e.focus(('Gaming','New'),5,{'New'})
        # A process with no telemetry has just a session timer and foreground status.
        self.assertEqual(e.layout(5).slots.count('Gaming'),2)
        self.assertEqual({card.role for card in e.layout(5).cards if card.cat=='Gaming'},{'Session','game'})
        e.focus(None,6,set())
        self.assertNotIn('Gaming',e.layout(6).slots)
    def test_events(self):
        with tempfile.TemporaryDirectory() as d:
            reader=Loads()
            reader.file=Path(d)/'sample'
            reader.started=0
            reader.file.write_bytes(b'Showing loading screen\n')
            self.assertEqual(reader.sample(3,0)['Loads'],0)
            for n in [4,9]:
                with reader.file.open('ab') as f:f.write(b'Showing loading screen\n')
                data=reader.sample(n,0)
            self.assertEqual(data['Last gap'],5)

