"""Offline regression and visual acceptance matrix."""
from pathlib import Path
import time,unittest,json,os,sys,tempfile,copy
from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFont
from studio.ui import *
from studio.sim import *
from studio.runtime import *
from studio.output import *
from studio.sources import get,printer_data,protect,secret
from studio import ai
from studio.config import check
from studio.personal import personal_source
from studio.device import Link
import io
DIR=Path('previews')

class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
    def test_simulation(self):
        with patch.object(Link,'start',side_effect=AssertionError),patch('studio.sources.get',side_effect=AssertionError):
            w=Studio(True)
            w.show()
            w.timer.stop()
            for i,title in enumerate(cases):
                w.select_case(title)
                w.jump(1)
                w.paint_frame()
                self.app.processEvents()
                self.assertEqual(len(w.frames),5)
            w.resize(1220,806)
            w.select_case(list(cases)[-1])
            self.app.processEvents()
            w.paint_frame()
            self.app.processEvents()
            w.grab().save('previews/Studio.png')
            for section in ['Allocation','Appearance','Detection','Connections','Preferences']:
                dialog=Settings(w,section)
                check(dialog.cfg)
                dialog.reject()
            w.switch()
            w.live.pulse(time.monotonic())
            w.jump(4)
            w.paint_frame()
            self.assertFalse(w.connected())
            w.quit()
    def test_no_game_theft(self):
        for floor in [2,3,4]:
            for minprint in [1,2,3]:
                cfg=defaults()
                cfg.update(protect=floor,print_min=minprint)
                for pin in CATS:
                    cfg['pins']=[pin]*5
                    for auto in (False,True):
                        cfg['automatic']=auto
                        e=Engine(cfg)
                        for x in [game,printer(1,'Error'),chat,alert,codex]:
                            e.put(copy.deepcopy(x),0)
                        s=e.layout(0).slots
                        self.assertTrue(2<=s.count('Gaming')<=4 and 'Printing' in s)
    def test_current_state(self):
        e=Engine(defaults())
        e.put(game,0)
        e.put(printer(1,'Error'),1)
        s=e.layout(1)
        e.put(Activity('AI','Codex','Completed'),2)
        self.assertIn('AI',e.layout(3).slots)
        e.drop('Gaming:Diablo IV')
        self.assertEqual(e.layout(15).slots,['Printing']*5)
        e.drop('Printing:'+NAMES[1])
        self.assertEqual(e.layout(40).slots,['Personal']*5)
    def test_services(self):
        demo=Live(defaults())
        with patch('studio.personal.secret',return_value=''),patch('studio.personal.get',return_value={'current':{'temperature_2m':19,'weather_code':61,'wind_speed_10m':8}}):
            weather=personal_source('Temp',dict(type='Weather',lat=42,lon=2),demo.cfg,time.time())
            demo.put(weather,0)
            render(demo.layout(1),demo.cfg,1)
        with patch('studio.runtime.get',return_value={'state':'Rendering','progress':.5,'project':'PRIVATE'}),patch('studio.runtime.secret',return_value=''):
            r=read_source('Creative',dict(type='Creative bridge',url='http://localhost'),defaults(),100)
            self.assertEqual(r.data['progress'],.5)
            self.assertNotIn('PRIVATE',repr(r))
        demo.shutdown()
    def test_session_allocation(self):
        e=Engine(defaults())
        e.put(Activity('Creation','Blender','Rendering'),0)
        e.focus(('Gaming','Diablo IV'),0,{'Diablo IV'})
        e.focus(('Gaming','Diablo IV'),6,{'Diablo IV'})
        self.assertIn('Gaming',e.layout(6).slots)
        e.focus(None,12,{'Diablo IV'})
        self.assertIn('Gaming',e.layout(12).slots)
        e.focus(None,42,set())
        self.assertIn('Creation',e.layout(42).slots)
    def test_engine_bounds(self):
        import random
        r=random.Random(421)
        for _ in range(250):
            e=Engine(defaults())
            for cat in CATS:
                if r.random()<.75:e.put(Activity(cat,cat,'Printing' if cat=='Printing' else 'Active',front=r.choice([True,False]),want=r.randint(1,5)),0)
            e.cfg['pins']=[r.choice(CATS+('',)) for k in range(5)]
            s=e.layout(1).slots
            self.assertEqual(len(s),5)
            if 'Printing:Printing' in e.jobs:self.assertGreaterEqual(s.count('Printing'),1)
            if 'Gaming:Gaming' in e.jobs and e.jobs['Gaming:Gaming'].front:self.assertGreaterEqual(s.count('Gaming'),2)
    def test_redaction(self):
        e=Engine(defaults())
        e.put(Activity('AI','Codex','Thinking',dict(token='DO_NOT_RECORD')),3)
        self.assertNotIn('DO_NOT_RECORD',str(e.history))
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,LOCALAPPDATA=td):
            protect('Fixture','DO_NOT_RECORD')
            self.assertEqual(secret('Fixture'),'DO_NOT_RECORD')
            self.assertNotIn(b'DO_NOT_RECORD',next(Path(td).rglob('key-Fixture')).read_bytes())
            secret.cache_clear()
    def test_animated(self):
        e=scenario(list(cases)[-1])
        layout=e.layout(1)
        data,lvl,light=payload(layout,e.cfg,1,12)
        self.assertTrue(any(Image.open(io.BytesIO(b)).n_frames>1 for b in data))
        self.assertEqual(lvl,e.cfg['brightness'])
        self.assertEqual(light['Color'],layout.color)
    def test_live_pc(self):
        cfg=defaults()
        cfg['services']={}
        cfg['timing']['idle']=86400
        l=Live(cfg)
        for j in range(3):
            now=time.monotonic()+j*2
            l.pulse(now)
            render(l.layout(now),cfg,now)
        self.assertIn('CPU',l.sys)
        self.assertIn('RAM',l.sys)
        l.shutdown()

def gallery_sheet():
    DIR.mkdir(exist_ok=True)
    rows=list(cases)
    contact=Image.new('RGB',(1000,len(rows)*150+26),'#0C1019')
    pen=ImageDraw.Draw(contact)
    font=ImageFont.truetype('segoeuib.ttf',19)
    for i,title in enumerate(rows):
        eng=scenario(title)
        layout=eng.layout(2)
        frames=render(layout,eng.cfg,2,.4)
        y=i*150+14
        pen.text((18,y+38),str(i+1).zfill(2),fill=layout.color,font=font)
        pen.text((18,y+68),title,fill='white',font=font)
        for col,im in enumerate(frames):contact.paste(im,(274+col*144,y))
    contact.save(DIR/'Layouts.png')

if __name__=='__main__':
    gallery_sheet()
    unittest.main()

