import unittest,time,contextlib,tempfile
from unittest.mock import patch
from pathlib import Path
from studio import device,widgets
from studio.core import *
from studio.sim import *
from studio.hud import render
from studio.runtime import Live
from studio import ai,personal
import json

class Hardware(unittest.TestCase):
    def test_worker_reconnect_restore(self):
        import inspect
        l=device.Link()
        l.restore=None
        cfg=defaults()
        host='127.0.0.1'
        fetched=set()
        saved={'Brightness':40}
        calls=[]
        @contextlib.contextmanager
        def hoster(h):
            yield 'http://127.0.0.1/assets/',{},fetched
        def command(k,**p):
            calls.append(k)
            if len(calls)==1:raise TimeoutError()
            for val in p.values():
                if isinstance(val,list) and len(val)==1 and isinstance(val[0],str):
                    fetched.add(val[0].split('/')[-1])
        def fake_probe():
            l.host=host
            l.token=1
            return [(101,83)]*5,saved
        class Halt:
            flag=False
            def clear(self):self.flag=False
            def set(self):self.flag=True
            def is_set(self):return self.flag
            def wait(self,t):
                if t==.15:
                    if l.downloads==5 or len(calls)>8:return True
                    l.desired=([b'test']*5,83,{})
                return self.flag
        from studio import device as drv
        factory=next(k for k in vars(drv) if hasattr(vars(drv)[k],'__wrapped__') and k!='contextlib')
        with tempfile.TemporaryDirectory() as f,patch.object(drv,factory,hoster),patch.object(drv.panels,'screens',return_value=[(101,83)]*5),patch.object(drv.panels,'lighting',return_value=saved),patch.object(drv.time,'sleep'):
            l.journal=Path(f)/'preset.json'
            l.probe=fake_probe
            l.command=command
            l.halt=Halt()
            l.run()
            self.assertEqual(l.downloads,5)
            self.assertTrue(l.stills_only)
            self.assertEqual(l.status,'Restored')
            self.assertFalse(l.journal.exists())
    def test_world(self):
        e=Engine(defaults())
        e.put(printer(1),0)
        e.put(printer(1,'Error'),5)
        e.put(game,6)
        self.assertEqual(e.layout(8).slots.count('Printing'),1)
        e.put(printer(1),9)
        e.drop('Gaming:Diablo IV')
        self.assertEqual(e.layout(10).slots.count('Printing'),5)
    def test_browser(self):
        import struct,io,sys
        raw=dict(service='Claude',state=ai.STATES[1],task='tab3')
        import ast
        keys=set()
        for node in ast.walk(ast.parse(Path('studio/ai.py').read_text(encoding='utf-8-sig'))):
            if isinstance(node,ast.Set) and len(node.elts)==4:keys={x.value for x in node.elts}
        raw.update({s:False for s in keys-set(raw)})
        def call(msg):
            b=json.dumps(msg).encode()
            with patch('sys.stdin') as src,patch('sys.stdout') as dst,patch.object(ai,'emit') as send:
                src.buffer=io.BytesIO(struct.pack('<I',len(b))+b)
                dst.buffer=io.BytesIO()
                ai.native()
                return send.call_count
        self.assertEqual(call(raw),1)
        self.assertEqual(call(dict(raw,content='DO NOT STORE')),0)
    def test_visual_full(self):
        e=Engine(defaults())
        e.put(printer(0),0)
        e.put(printer(1),21)
        old=e.layout(22)
        self.assertEqual(old.slots,['Printing']*5)
        self.assertEqual(len(render(old,e.cfg,22)),5)
        for c in CATS:
            e=Engine(defaults())
            for count in range(1,6):
                cfg=e.cfg
                cfg.update(automatic=False,manual=[c]*count+['Personal']*(5-count))
                e.changed=-999
                self.assertEqual(len(render(e.layout(count),cfg,count)),5)
    def test_shared_slot(self):
        eng=Engine(defaults())
        eng.put(game,0)
        eng.put(printer(1),0)
        eng.put(Activity('AI','ChatGPT','Thinking'),1)
        eng.put(Activity('Creation','Blender','Rendering'),1)
        eng.put(Activity('Productivity','Tasks','Due soon',note=True),2)
        view=eng.layout(2)
        self.assertIn('Productivity',view.slots)
        self.assertGreaterEqual(view.slots.count('Gaming'),2)
        self.assertGreaterEqual(view.slots.count('Printing'),1)
    def test_auto_clear(self):
        e=Engine(defaults())
        e.put(Activity('Home','Bell','Visitor',note=True),0)
        for i in range(4):e.put(Activity('Home','Bell','Visitor',note=True),i)
        self.assertIn('Home',e.layout(8).slots)
        self.assertNotIn('Home',e.layout(11).slots)
    def test_signal_after_relaunch(self):
        entry=Activity('Creation','Blender','Rendering',{'progress':.35})
        from studio.runtime import reconcile
        for i in range(2):
            e=Live(defaults())
            reconcile(e,'Render',{},entry,3)
            self.assertIn('Creation',e.layout(4).slots)
            e.shutdown()

