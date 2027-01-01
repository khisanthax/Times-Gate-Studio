import unittest
from studio.sim import *
from studio.hud import *
class Native(unittest.TestCase):
    def test_view(self):
        for name in cases:
            eng=scenario(name)
            for tm in (1,17,32):
                frames=render(eng.layout(tm),eng.cfg,tm,.4)
                self.assertEqual(len(frames),5)
                self.assertTrue(all(im.size==(128,128) for im in frames))

