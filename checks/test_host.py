import unittest
from studio.core import defaults
from studio.desktop import detect
from studio.metrics import *
class Host(unittest.TestCase):
    def test_blender(self):
        self.assertEqual(detect(defaults(),'blender.exe',{'blender.exe'},3)[0],('Creation','Blender'))
    def test_counters(self):
        cfg=defaults()
        m=Monitor()
        m.extra={'GPU':99}
        self.assertEqual(m.measure(1,cfg).state,'Monitoring')
        a=m.measure(22,cfg)
        self.assertIn('GPU',a.data['hot'])
        self.assertNotIn('CPU °C',a.data)
        self.assertIn('Down',a.data)

