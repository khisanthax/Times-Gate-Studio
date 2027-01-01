import unittest,time
from studio.runtime import *
class Runtime(unittest.TestCase):
    def test_restart(self):
        e=Live(defaults())
        reconcile(e,'A',{},Activity('Printing','A','Printing'),50)
        self.assertNotIn('intro',e.jobs['source:A'].data)
        reconcile(e,'A',{},Activity('Printing','A','Completed'),60)
        reconcile(e,'A',{},Activity('Printing','A','Completed'),78)
        self.assertNotIn('Printing',e.layout(91).slots)
        e.shutdown()
    def test_background(self):
        e=Live(defaults())
        reconcile(e,'B',{},Activity('Creation','Renderer','Rendering'),0)
        reconcile(e,'B',{},Activity('Creation','Renderer','Completed'),1)
        self.assertIn('Creation',e.layout(5).slots)
        self.assertNotIn('Creation',e.layout(15).slots)
        e.shutdown()

