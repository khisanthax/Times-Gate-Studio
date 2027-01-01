import unittest
from studio.sources import *
class Samples(unittest.TestCase):
    def test_klipper(self):
        result=printer_data('Test',dict(result=dict(status=dict(print_stats=dict(state='printing',print_duration=90),display_status=dict(progress=.6),mmu=dict(gate=0,gate_material=['ABS'],action='Loading')))))
        self.assertEqual(result.state,'Filament change')
        self.assertEqual(result.data['eta'],60)
        self.assertIsNone(result.data['bed'])
        self.assertEqual(result.data['material'],'ABS')
    def test_bambu(self):
        result=printer_data('A',dict(state='RUNNING',progress=95,temperatures={'bed':61},ams={'status':'Feeding'}),'Bambuddy')
        self.assertEqual(result.data['progress'],.95)
        self.assertEqual(result.data['feed'],'Feeding')
        with self.assertRaises(ConnectionError):printer_data('A',dict(connected=False),'Bambuddy')
    def test_block(self):
        for v in ['http://example.com','http://8.8.8.8','http://user:pw@127.0.0.1','http://169.254.169.254']:
            with self.assertRaises(ValueError):get(v,'/status')

