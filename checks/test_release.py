import unittest,sys
from studio.core import *
from studio.config import check,initial
from studio.sim import *
from studio.hud import render
from studio import widgets
from studio.runtime import Live,reconcile
from studio.device import Link
from studio.personal import due,reminders
from studio import ai
from unittest.mock import patch,Mock
from pathlib import Path
import tempfile

class Release(unittest.TestCase):
    def test_print_alert_manual(self):
        cfg=defaults()
        cfg['pins']=['Personal']*5
        e=Engine(cfg)
        e.put(game,1)
        e.put(error,1)
        e.put(Activity('Productivity','Reminder','Now',note=True),1)
        layout=e.layout(1)
        self.assertIn('Productivity',layout.slots)
        self.assertIn('Printing',layout.slots)
        self.assertGreaterEqual(layout.slots.count('Gaming'),2)
    def test_pin_available(self):
        cfg=defaults()
        cfg['pins'][4]='PC'
        e=Engine(cfg)
        layout=e.layout(0)
        self.assertEqual(layout.slots[4],'PC')
        self.assertEqual(len(render(layout,cfg,0)),5)
    def test_all_installed(self):
        c=initial()
        for k in c['services']:self.assertFalse(c['services'][k]['enabled'])
        check(c)
        self.assertIn('Diablo IV',c['games'])
    def test_auth(self):
        cfg=defaults()
        cfg['services']={'Private':dict(type='Home Assistant',url='http://user:pass@localhost',enabled=True)}
        with self.assertRaises(ValueError):check(cfg)
        cfg['services']['Private']['url']='http://localhost'
        cfg['services']['Private']['token']='TOKEN'
        with self.assertRaises(ValueError):check(cfg)
    def test_safe_device(self):
        with self.assertRaises(ValueError):Link().command('Device/Reset')
    def test_ai_notification(self):
        with patch('studio.ai.INBOX') as inbox:
            path=Mock()
            path.stem='Codex-build'
            path.stat.return_value.st_size=68
            path.read_bytes.return_value=b'{"state":"Working","front":false,"time":8000,"project":"PRIVATE"}'
            inbox.glob.return_value=[path]
            with patch('studio.ai.time.time',return_value=8001):
                e=Engine(defaults())
                ai.signals(e,1)
                self.assertNotIn('PRIVATE',str(e.jobs))
                self.assertEqual(len(e.jobs),1)
    def test_completion_after_reload(self):
        e=Live(defaults())
        for i in range(8):
            reconcile(e,'A',{},printer(1,'Completed'),2*i)
        self.assertEqual(e.jobs,{})
        e.shutdown()
    def test_manual_unavailable(self):
        for c in CATS:
            cfg=defaults()
            cfg.update(manual=[c]*5,automatic=False)
            e=Engine(cfg)
            frames=render(e.layout(1),cfg,1)
            self.assertEqual(len(frames),5)
    def test_low_confidence(self):
        cfg=defaults()
        e=Engine(cfg)
        e.put(Activity('Home','Sensor','Emergency',key='not listed'),1)
        self.assertFalse(e.layout(1).override)
        self.assertNotIn('Home',e.layout(12).slots)
    def test_expansion_after_completion(self):
        e=Engine(defaults())
        e.put(printer(1),0)
        e.put(Activity('AI','Codex','Working',front=True),23)
        keys=e.layout(24).slots
        self.assertIn('Printing',keys)
        self.assertIn('AI',keys)
        e.put(Activity('AI','Codex','Completed'),26)
        self.assertNotIn('AI',e.layout(37).slots)
    def test_disconnect(self):
        e=Live(defaults())
        cfg=e.cfg
        cfg.update(read_desktop=False,services={'F':dict(enabled=True,type='Moonraker',period=3,url='http://127.0.0.1:1')})
        for k in CATS:cfg['enabled'][k]=k=='Printing'
        from concurrent.futures import Future
        for i,item in enumerate([printer(0),None,printer(0)]):
            t=i*10+10
            e.next['F']=t+5
            f=Future()
            if item:f.set_result(item)
            else:f.set_exception(ConnectionError('secret'))
            e.pending['F']=f
            e.pulse(t)
            self.assertIn('Printing',e.layout(t).slots)
            self.assertNotIn('secret',str(e.history))
            self.assertEqual(e.jobs['source:F'].state,'Disconnected' if item is None else 'Printing')
        e.shutdown()

