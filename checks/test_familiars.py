"""Isolated input/state/panel regressions. Never contacts real controllers."""
import hashlib,io,json,unittest,tempfile,shutil
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageSequence,ImageChops
from studio.core import *
from studio.familiars import *
from studio.hud import render
from studio.config import check
from studio.runtime import reconcile
from studio.output import payload,frame_delays
from studio.sources import printer_data,poll_printer
from studio.sim import portrait,game,scenario
from studio.printer_states import pose_moon,alias

def klip(state='printing',flags=None,**fields):
    objects=dict(print_stats=dict(state=state,filename='A.gcode',print_duration=121),
                 extruder=dict(temperature=210,target=210),heater_bed=dict(temperature=60,target=60),
                 webhooks={'state':'ready'},virtual_sdcard=dict(progress=.5))
    if flags is not None:objects['gcode_macro _KNOMI_STATUS']=flags
    objects.update(fields)
    return printer_data(next(iter(MAPPING)),dict(result=dict(status=objects)))


def ams(state='RUNNING',**fields):
    data=dict(state=state,connected=True,progress=54,remaining_time=13,ams=[])
    data.update(fields)
    return printer_data(BAMBU,data,'Bambuddy')


class Telemetry(unittest.TestCase):
    def test_moonraker_states(self):
        for raw,phase in [('standby',0),('printing',6),('paused',7),('complete',8),
                          ('cancelled',9),('canceled',9),('error',10)]:
            self.assertEqual(select(klip(raw)),STATES[phase])
        for key,idx in [('homing',1),('probing',2),('qgling',3),('heating_nozzle',4),('heating_bed',5)]:
            self.assertEqual(select(klip(flags={key:True})),STATES[idx])
            self.assertEqual(select(klip(flags={key:'false'})),STATES[6])
        self.assertEqual(select(klip(webhooks={'state':'startup'})),STATES[11])
        self.assertEqual(select(klip(webhooks={'state':'shutdown'})),STATES[10])

    def test_message_and_heating(self):
        for msg,idx in [('  Homing... ',1),('Homing',1),('Probing',2),('bed mesh calibration',2),('QGL',3),('Quad Gantry Level',3)]:
            self.assertEqual(select(klip(display_status=dict(message=msg))),STATES[idx])
        self.assertEqual(select(klip(extruder=dict(temperature=207.5,target=210))),STATES[6])
        self.assertEqual(select(klip(extruder=dict(temperature=207.49,target=210))),STATES[4])
        self.assertEqual(select(klip(heater_bed=dict(temperature=19,target=75))),STATES[5])
        self.assertEqual(select(klip('paused',flags={'qgling':True})),STATES[7])
        self.assertEqual(select(klip('error',flags={'homing':True})),STATES[10])
        self.assertEqual(select(klip('printing',flags=dict(probing=True,qgling=True,homing=True))),STATES[3])

    def test_single_query_contract(self):
        raw=dict(result=dict(status=dict(webhooks={'state':'ready'},print_stats={'state':'printing'},
                                         virtual_sdcard=dict(progress=.55),display_status=dict(message='homing'))))
        with patch('studio.sources.get',return_value=raw) as api,patch('studio.sources.secret',return_value=''):
            p=poll_printer('Lab',dict(type='Moonraker',url='http://localhost'))
            self.assertEqual(select(p),'Homing')
            api.assert_called_once()
            path=api.call_args.args[1]
            for name in ('webhooks','print_stats','heater_bed','extruder','display_status','virtual_sdcard','_KNOMI_STATUS'):
                self.assertIn(name,path)
            self.assertNotIn('script',path)
            self.assertNotIn('gcode/script',path)

    def test_ams_activity(self):
        self.assertEqual(select(ams()),'Printing')
        self.assertEqual(select(ams(ams=[dict(id=0)],ams_status_main=0)),'Printing')
        self.assertEqual(select(ams(ams_status_main=1)),'Change')
        self.assertEqual(select(ams(ams_status_main=2)),'AMS')
        self.assertEqual(select(ams(ams_status=0x102)),'Change')
        self.assertEqual(select(ams(ams_status='Unloading')),'AMS')
        self.assertEqual(select(ams('IDLE',ams_status_main=3)),'AMS')
        self.assertEqual(select(ams('PAUSED',ams_status_main=1)),'Paused')
        self.assertEqual(ams(remaining_time=13).data['eta'],780)
        self.assertEqual(ams(remaining_time=0).data['eta'],None)

    def test_fault_priority(self):
        err={'code':'0300','description':'Path obstructed','severity':1}
        a=ams('PAUSED',hms_errors=[err],ams_status_main=1)
        self.assertEqual((a.state,select(a),a.data['reason']),('Error','HMS','Path obstructed'))
        self.assertEqual(ams(hms_errors=[dict(err,severity=3)]).state,'Printing')
        self.assertEqual(ams(hms_errors=[dict(err,severity=2)]).state,'Paused')
        self.assertEqual(select(ams('OFFLINE',hms_errors=[err])),'Offline')
        with self.assertRaises(ConnectionError):ams(connected=False)

    def test_event_lifetime(self):
        cfg=defaults()
        eng=Engine(cfg)
        name=next(iter(MAPPING))
        reconcile(eng,name,{},klip('complete'),1)
        self.assertFalse(eng.jobs)
        for i,state in enumerate(('printing','paused','printing','complete')):
            reconcile(eng,name,{},klip(state),30*i+10)
        item=next(iter(eng.jobs.values()))
        self.assertEqual(select(item),'Complete')
        self.assertEqual(item.data['progress'],1)
        self.assertEqual(item.until,100+cfg['timing']['completion'])
        reconcile(eng,name,{},klip('standby'),101)
        self.assertIn('Printing',eng.layout(101).slots)
        self.assertNotIn('Printing',eng.layout(item.until+1).slots)
        reconcile(eng,name,{},klip('complete'),item.until+2)
        self.assertFalse(eng.jobs)

    def test_cancel_then_idle(self):
        cfg=defaults()
        cfg['familiar_idle']=True
        e=Engine(cfg)
        name=list(MAPPING)[2]
        for t,s in enumerate(('standby','printing','cancelled','standby')):
            reconcile(e,name,{},klip(s),t)
        self.assertEqual(select(next(iter(e.jobs.values()))),'Canceled')
        e.layout(100)
        reconcile(e,name,{},klip('cancelled'),101)
        self.assertEqual(select(next(iter(e.jobs.values()))),'Ready')

    def test_host_and_custom(self):
        cfg=defaults()
        name=next(iter(MAPPING))
        self.assertEqual(identity('Label',cfg,dict(host=name+'.local')),MAPPING[name])
        self.assertEqual(identity('Label',cfg,dict(host=None)),'')
        cfg['familiars'][name]=FIFTH
        self.assertEqual(identity(name,cfg),FIFTH)
        self.assertEqual(alias('MC-XL_a.local'),'MC XL a')
        cfg['familiars'][name]='../bad'
        with self.assertRaises(ValueError):check(cfg)


class Output(unittest.TestCase):
    def test_verified_artwork(self):
        import re
        folder=Path('artwork/knomi-1.1')
        hashes=json.loads((folder/'provenance.json').read_bytes())
        self.assertEqual(sum(1 for path in hashes if path.endswith('.gif')),48)
        self.assertEqual(list(MAPPING.values())[:4],re.search(r"const names=\[([^\]]+)",(folder/'render.cjs').read_text())[1].replace("'","").split(','))
        for p in folder.glob('*/*.gif'):
            self.assertEqual(hashes[p.relative_to(folder).as_posix()],hashlib.sha256(p.read_bytes()).hexdigest())
            with Image.open(p) as gif:
                self.assertEqual(gif.n_frames,8)
                self.assertEqual(sum(f.info['duration'] for f in ImageSequence.Iterator(gif)),2000)

    def test_all_poses(self):
        for name in MAPPING.values():
            self.assertIn(name,catalog())
            poses,effects,cues,c=load_pack(name)
            self.assertEqual(len(cues),12)
            self.assertTrue(all(im.width>=47 and im.height>=42 for im in poses))
            for j in range(12):
                samples=[sprite(name,j,i).tobytes() for i in range(8)]
                self.assertGreaterEqual(len(set(samples)),2)
                self.assertTrue(all(any(im) for im in samples))

    def test_native_frames(self):
        cfg=defaults()
        case=scenario('Familiars  /  Fleet',cfg)
        l=case.layout(0)
        self.assertEqual(l.slots,['Printing']*5)
        imgs=render(l,cfg,1)
        self.assertEqual(len({p.tobytes() for p in imgs}),5)
        for rate in (4,8,12):
            self.assertEqual(sum(frame_delays(rate)),2000)
        for raw in payload(l,cfg,1,12,simulated=True)[0]:
            with Image.open(io.BytesIO(raw)) as gif:
                self.assertEqual(gif.n_frames,24)
                self.assertEqual(gif.size,(128,128))
                self.assertEqual(gif.info['loop'],0)
                self.assertEqual(sum(f.info['duration'] for f in ImageSequence.Iterator(gif)),2000)
        self.assertFalse(cfg['familiar_live'])
        for raw in payload(l,cfg,1,12)[0]:
            self.assertLessEqual(Image.open(io.BytesIO(raw)).n_frames,4)
        cfg.update(familiar_live=True,intensity=0)
        self.assertEqual(Image.open(io.BytesIO(payload(l,cfg,1,12)[0][0])).n_frames,1)

    def test_pack_install(self):
        import studio.familiars as f
        with tempfile.TemporaryDirectory() as tmp,patch.object(f,'CUSTOM',Path(tmp)):
            root=Path(tmp)
            shutil.copytree(BUILTIN/FIFTH,root/'Pilot')
            self.assertIn('Pilot',catalog())
            self.assertEqual(len(load_pack('Pilot')[0]),4)
            (root/'Pilot'/'motion.json').write_text('[]')
            load_pack.cache_clear()
            with self.assertRaises(ValueError):load_pack('Pilot')
            cfg=defaults()
            cfg['familiars'][BAMBU]='Pilot'
            card=Layout(['Printing']*5,{'Printing':[portrait(BAMBU,'Printing')]},'#12FFFF')
            self.assertEqual(len(render(card,cfg,1)),5)

    def test_game_rotation(self):
        cfg=defaults()
        e=scenario('Familiars  /  Game',cfg)
        seen=[]
        for i in range(5):
            now=i*cfg['timing']['rotate']
            layout=e.layout(now)
            self.assertEqual(layout.slots.count('Printing'),1)
            self.assertGreaterEqual(layout.slots.count('Gaming'),2)
            pick=plan(layout.groups['Printing'],1,i,cfg,now)
            self.assertEqual(pick[0][1],'portrait')
            seen.append(pick[0][0].name)
        self.assertEqual(set(seen),set(MAPPING))

    def test_three_jobs_across_focus_and_refresh(self):
        cfg=defaults()
        cfg['familiar_live']=True
        engine=Engine(cfg)
        names=['SV07','SV08','Mercury Two']
        for name in names:
            engine.put(portrait(name,'Printing'),0)
        for now,app in [(30,'ChatGPT'),(45,'ChatGPT'),(60,'Codex'),(75,None)]:
            engine.focus(('AI',app) if app else None,now-5,set())
            engine.focus(('AI',app) if app else None,now,set())
            layout=engine.layout(now)
            self.assertEqual(layout.slots[:3],['Printing']*3)
            if app:
                self.assertEqual([card.role for card in layout.cards if card.cat=='AI'],['status'])
                self.assertEqual(layout.slots.count('Printing'),4)
            cards=plan(layout.groups['Printing'],layout.slots.count('Printing'),now//15,cfg,now)
            self.assertEqual([x.name for x,role in cards if role=='portrait'],sorted(names))
            if now==30:
                original=payload(layout,cfg,now,12)[0]
            if now==45:
                # One focus card frees a real, rotating fourth print view.
                refreshed=payload(layout,cfg,now,12)[0]
                self.assertEqual(original[:4],refreshed[:4])
                self.assertNotEqual(original[4],refreshed[4])
                later=payload(engine.layout(91),cfg,91,12)[0]
                self.assertEqual(original[:4],later[:4])
                self.assertNotEqual(original[4],later[4])

    def test_only_allocated_panels(self):
        cfg=defaults()
        e=Engine(cfg)
        e.put(game,0)
        for name in MAPPING:e.put(portrait(name,'Printing'),0)
        e.layout(0)
        e.put(portrait(BAMBU,'Error'),1)
        layout=e.layout(1)
        self.assertEqual(layout.slots.count('Printing'),1)
        self.assertFalse(layout.override)
        self.assertEqual(plan(layout.groups['Printing'],1,0,cfg,1)[0][0].name,BAMBU)
        self.assertEqual(len(render(layout,cfg,1)),5)
        e.drop(game.key or game.cat+':'+game.name)
        slots=e.layout(60)
        count=slots.slots.count('Printing')
        self.assertGreaterEqual(count,2)
        roles=plan(slots.groups['Printing'],count,0,cfg,60)
        self.assertEqual(roles[0][0].name,BAMBU)
        self.assertEqual(len({x.name for x,role in roles if role=='portrait'}),5)
        pair=plan([roles[0][0]],2,0,cfg,60)
        self.assertEqual(pair[1][1],'diagnosis')
        self.assertEqual(pair[1][0].name,BAMBU)

    def test_urgent_and_protection(self):
        cfg=defaults()
        cfg.update(print_min=2,protect=3)
        e=Engine(cfg)
        e.put(game,0)
        e.put(portrait(BAMBU,'HMS'),1)
        e.put(portrait(list(MAPPING)[3],'Error'),2)
        for t in (1,60,91):
            q=e.layout(t)
            self.assertEqual((q.slots.count('Gaming'),q.slots.count('Printing')),(3,2))
            self.assertEqual(len(render(q,cfg,t)),5)
            self.assertFalse(q.override)

    def test_extra_poses(self):
        c=defaults()
        for state in EXTRAS:
            x=portrait(BAMBU,state)
            d=Layout(['Printing']*5,{'Printing':[x]},'#36D6FF')
            self.assertEqual(select(x),state)
            self.assertEqual(len(render(d,c,20)),5)
            self.assertEqual(len(render(d,c,0,.4)),5)


class Transport(unittest.TestCase):
    def test_full_frames(self):
        from checks.panel_recheck import fixture
        import struct
        data=fixture()
        self.assertEqual(data[0],data[4])
        for i,raw in enumerate(data):
            gif=Image.open(io.BytesIO(raw))
            self.assertEqual(gif.n_frames,24 if i in (0,4) else 1)
            self.assertTrue(all(frame.dispose_extent==(0,0,128,128) for frame in ImageSequence.Iterator(gif)))
            if i not in (0,4):continue
            pos=13+(3<<(1+(raw[10]&7)))
            count=0
            while raw[pos]!=59:
                if raw[pos]==33:pos+=2
                else:
                    self.assertEqual(raw[pos],44)
                    self.assertEqual(struct.unpack_from('<HHHHB',raw,pos+1),(0,0,128,128,0))
                    count+=1
                    pos+=11
                while raw[pos]:pos+=raw[pos]+1
                pos+=1
            self.assertEqual(count,24)

    def test_cycle_rates(self):
        from studio.device import full_gif
        for rate in (4,8,12):
            ms=frame_delays(rate)
            self.assertEqual(len(ms),rate*2)
            self.assertEqual(sum(ms),2000)
            self.assertTrue(all(v%10==0 for v in ms))
            frames=[Image.new('RGB',(128,128),(i*7,123,98)) for i in range(rate*2)]
            with Image.open(io.BytesIO(full_gif(frames,ms))) as im:
                self.assertEqual([f.info['duration'] for f in ImageSequence.Iterator(im)],ms)

    def test_live_pacing_and_quiet_mode(self):
        from studio.output import output_period,output_due
        cfg=defaults()
        cfg.update(familiar_live=True,intensity=0,interval=3)
        self.assertEqual(output_period(cfg),12)
        self.assertFalse(output_due(11,12,False,False))
        self.assertTrue(output_due(12,12,False,False))
        self.assertTrue(output_due(1,12,True,False))
        self.assertTrue(output_due(2,12,False,True))
        cfg['interval']=24
        self.assertEqual(output_period(cfg),24)
        card=Layout(['Printing']*5,{'Printing':[portrait(list(MAPPING)[3],STATES[5])]},'#00BEEF')
        gifs=payload(card,cfg,1,12)[0]
        self.assertEqual(len(gifs),5)
        for data in gifs:
            with Image.open(io.BytesIO(data)) as im:
                self.assertEqual(im.n_frames,1)
                self.assertEqual(im.size,(128,128))
                im.load()

    def test_single_printer_readouts(self):
        x=portrait(list(MAPPING)[3],STATES[5])
        cfg=defaults()
        cfg.update(familiar_live=True)
        card=Layout(['Printing']*5,{'Printing':[x]},'#00BEEF')
        raw=payload(card,cfg,1,12)[0]
        self.assertEqual([Image.open(io.BytesIO(b)).n_frames for b in raw],[24,1,1,1,1])
        self.assertEqual(raw,payload(card,cfg,2,12)[0])

    def test_warning_rotation(self):
        c=defaults()
        e=Engine(c)
        e.put(game,0)
        for name,stage in zip(MAPPING,['Error','Printing','Printing','Printing','Printing']):
            e.put(portrait(name,stage),1)
        series=[]
        for i in range(8):
            layout=e.layout(i*15+1)
            self.assertIn('Printing',layout.slots)
            self.assertGreaterEqual(layout.slots.count('Gaming'),2)
            self.assertFalse(layout.override)
            series.append(plan(layout.groups['Printing'],1,i,c,i*15)[0][0].name)
        self.assertEqual(set(series),set(MAPPING))
        self.assertTrue(all(n==list(MAPPING)[0] for n in series[::2]))

    def test_all_assignments(self):
        c=defaults()
        c['familiars'][BAMBU]=''
        self.assertEqual(identity(BAMBU,c,dict(host=next(iter(MAPPING)))),'')
        for state in EXTRAS:
            x=portrait(BAMBU,state)
            self.assertEqual(select(x),state)
            self.assertIn(x.state,ACTIVE)
