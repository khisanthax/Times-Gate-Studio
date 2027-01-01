"""No hardware, sockets, preset changes or private configuration. Fake a complete LAN session."""
from concurrent.futures import Future
from contextlib import contextmanager
import io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image

from studio import device,output
from studio.core import defaults,Engine
from studio.output import payload,moving_panels,Delivery,output_period
from studio.sim import game,printer,scenario,cases,fire
from studio.recovery import Recovery


class RecoveryRules(unittest.TestCase):
    def test_cached_readiness_requires_both_health_signals(self):
        r=Recovery()
        r.fail()
        for t in range(0,135,12):
            r.heartbeat()
            r.complete(t,set(),())
        self.assertEqual(r.limit,0)
        r.complete(150,{0,1,2,3,4},())
        for t in (151,152,153,174,198,222):
            r.complete(t,set(),())
        self.assertEqual(r.limit,0)
        r.heartbeat()
        r.complete(246,set(),())
        self.assertEqual(r.limit,0)
        r.heartbeat()
        r.complete(270,set(),())
        self.assertEqual(r.limit,1)
        r.complete(294,set(),())
        self.assertEqual(r.limit,1)
        r.complete(318,{3},(3,))
        self.assertEqual(r.limit,2)
        r.complete(342,{2},(2,3))
        r.complete(366,{1},(1,2,3))
        r.complete(390,{0},(0,1,2,3))
        self.assertEqual(r.mode,'normal')

    def test_instability_resets_evidence_and_extends_dwell(self):
        r=Recovery()
        r.fail()
        r.complete(0,{0,1,2,3,4},())
        r.heartbeat()
        r.heartbeat()
        r.complete(12,set(),())
        r.complete(59,set(),())
        self.assertEqual(r.limit,0)
        r.complete(72,set(),())
        self.assertEqual(r.limit,1)
        r.fail()
        self.assertEqual((r.limit,r.heartbeats,r.cycles,r.dwell),(0,0,0,120))
        r.complete(96,{1,2,3,4,0},())
        for t in (120,144,168,192):
            r.heartbeat()
            r.complete(t,{2},())
            self.assertEqual(r.limit,0)
        r.complete(216,{2},())
        self.assertEqual(r.limit,1)
        for _ in range(30):r.fail()
        self.assertEqual(r.dwell,900)

    def test_recovery_only_enables_eligible_gifs(self):
        cfg=defaults()
        cfg['familiar_live']=True
        scene=scenario(next(k for k in cases if k.endswith('Farm') or k.endswith('Fleet') and k.startswith('Familiars')),cfg)
        plan=scene.layout(1)
        prior=()
        for limit in (1,2,3,4,5):
            data=payload(plan,dict(cfg,_trial=(prior,limit)),1,12)[0]
            actual=moving_panels(data)
            self.assertEqual(len(actual),limit)
            self.assertLessEqual(set(prior),set(actual))
            prior=actual
            for i,blob in enumerate(data):
                with Image.open(io.BytesIO(blob)) as im:
                    self.assertEqual(im.n_frames,24 if i in actual else 1)
        self.assertFalse(moving_panels(payload(plan,dict(cfg,_trial=((),1),intensity=0),1,12)[0]))
        self.assertFalse(moving_panels(payload(plan,dict(cfg,_trial=((),1),theme='Quiet'),1,12)[0]))

    def test_photos_stay_single_frame_during_ramp(self):
        from studio.frigate import simulate
        e=Engine(defaults())
        e.put(game,0)
        e.layout(0)
        e.overlay.begin(*simulate(),0,10)
        current=e.layout(2)
        i=next(i for i,c in enumerate(current.cards) if c.role=='snapshot')
        for cap in (1,2,3,4,5):
            raw=payload(current,dict(e.cfg,_trial=((),cap)),2,13)[0]
            self.assertNotIn(i,moving_panels(raw))

    def test_static_preferences_and_override(self):
        e=Engine(defaults())
        d=Delivery()
        link=device.Link(testing=True)
        link.recovery.fail()
        link.recovery.limit=1
        cfg=e.cfg
        class Sync:
            def __init__(self):self.batches=[]
            def submit(self,fn,*args):
                f=Future()
                frames=fn(*args)
                f.set_result(frames)
                self.batches.append(frames)
                return f
        pool=Sync()
        for i,key in enumerate(('intensity','theme','alarm')):
            if i==0:cfg['intensity']=0
            if i==1:cfg.update(intensity=60,theme='Quiet')
            if i==2:
                cfg['theme']=defaults()['theme']
                cfg['emergency']=[fire.key]
                e.put(fire,48)
            d.tick(e,link,pool,e.layout(i*24),cfg,i*24,12)
            self.assertFalse(moving_panels(pool.batches[-1][0]))

    def test_sanitized_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'link.json'
            r=Recovery()
            r.fail()
            for n in range(30):
                r.record(p,'fetch','no GET',panel=3,elapsed=10,size=2048,fetched=False,command=.1)
            log=json.loads(p.read_text())
            self.assertEqual(len(log),24)
            self.assertEqual(log[-1]['play_ms'],100)
            self.assertEqual(log[-1]['panel'],4)
            self.assertEqual(set(log[0]),{'utc','stage','result','mode','elapsed_ms','panel','bytes','downloaded','play_ms'})
            r.record(p/'not-a-directory','heartbeat','TimeoutError')
            self.assertTrue(r.last_error)


class ClockSession(unittest.TestCase):
    """Drive the real transport loop with an in-memory gallery and a virtual clock."""
    def simulate(self,fault,repeat=False):
        from studio.sim import scenario
        link=device.Link(testing=True)
        link.restore=None
        clock=[0.]
        attempted=[]
        observed=[]
        out=[]
        enc=Delivery()
        eng=Engine(defaults())
        eng.cfg.update(interval=24,familiar_live=True)
        eng.output_mode(True)
        for j in range(5):eng.put(printer(j),0)
        frozen=eng.layout(0)
        snapshots={}
        class Instant:
            def submit(self,fn,layout,opts,at,h):
                # The test transport has no sensor updates or position changes.
                flags=(opts['intensity'],opts.get('_trial'))
                if flags not in snapshots:snapshots[flags]=fn(layout,opts,at,h)
                f=Future()
                f.set_result(snapshots[flags])
                out.append((at,link.generation))
                return f
        worker=Instant()
        class Seen(set):
            def __init__(self):
                super().__init__()
                self.started=set()
                self.failed=set()
        fetched=Seen()
        cache={}
        @contextmanager
        def offline(host):
            yield 'http://127.0.0.1/fixtures/',cache,fetched
        def sender(cmd,**attrs):
            if cmd!='Device/PlayGif':return
            key=attrs['FileName'][0].split('/')[-1]
            i=attrs['LcdArray'].index(1)
            with Image.open(io.BytesIO(cache[key])) as im:n=im.n_frames
            attempted.append((round(clock[0],1),i,n))
            if len(attempted)==2:
                if fault=='api':raise TimeoutError('do not record private details')
                if fault=='pull':return
                if fault=='body':fetched.started.add(key);fetched.failed.add(key);return
                if fault=='late':
                    gate.wait_for=key
                    return
            if repeat and link.recovery.mode=='probation' and n>1 and link.recovery.failures==1:
                return
            fetched.add(key)
        class Tick:
            wait_for=None
            def wait(self,delay):
                clock[0]+=delay
                if delay==.1 and self.wait_for and clock[0]-attempted[-1][0]>=7:
                    fetched.add(self.wait_for)
                    self.wait_for=None
                if delay==.15:
                    if len(observed)<len(link.confirmed):
                        observed.append((clock[0],link.recovery.mode,link.recovery.limit,len(attempted)))
                    if clock[0]>420 or observed and observed[-1][1]=='normal' and len(observed)>1 and observed[-2][1]=='normal':return True
                    enc.tick(eng,link,worker,frozen,eng.cfg,clock[0],12)
                return False
            def is_set(self):return False
        gate=Tick()
        link.halt=gate
        link.probe=lambda:([(9,80)]*5,{})
        link.command=sender
        link.host='127.0.0.1'
        link.token=0
        def restore():
            self.assertEqual(link.restore,(9,80,{}))
            self.assertTrue(link.journal.exists())
            link.restore=None
        with tempfile.TemporaryDirectory() as tmp,patch.object(device,'gallery',offline),patch.object(device,'panels') as fake,patch.object(link,'restore_preset',restore),patch.object(device.time,'monotonic',side_effect=lambda:clock[0]):
            fake.screens.return_value=[(9,80)]*5
            fake.lighting.return_value={}
            link.journal=Path(tmp)/'preset.json'
            link.run()
        self.assertEqual(link.status,'Restored')
        self.assertTrue(observed)
        self.assertTrue(all(b[0]-a[0]>=23.99 for a,b in zip(out,out[1:])))
        self.assertTrue(all(b[0]-a[0]>=.99 for a,b in zip(attempted,attempted[1:])))
        self.assertNotIn('private details',str(link.recovery.history))
        self.assertEqual(link.recovery.mode,'normal')
        return link,attempted,observed

    def test_timeout_then_resumption(self):
        link,tries,batches=self.simulate('pull')
        self.assertEqual((link.sent,link.downloads),(12,11))
        self.assertEqual(link.recovery.history[0]['result'],'no GET')
        self.assertEqual([m for t,i,m in tries[2:7]],[1]*5)
        self.assertEqual(len(set(t//24 for t,i,n in tries[7:])),5)
        self.assertEqual([n for t,i,n in tries[7:]],[24]*5)
        self.assertFalse(link.stills_only)

    def test_delay_at_seven_seconds(self):
        link,tries,batches=self.simulate('late')
        self.assertEqual(link.recovery.failures,0)
        self.assertEqual(link.sent,5)
        self.assertEqual(link.downloads,5)
        self.assertEqual(link.recovery.history[0]['result'],'late')

    def test_rejection_and_response_failure(self):
        for stage,expected in [('api','TimeoutError'),('body','body write failed')]:
            link,tries,_=self.simulate(stage)
            self.assertEqual(link.recovery.history[0]['result'],expected)
            self.assertEqual(link.recovery.history[0]['panel'],2)
            self.assertEqual(link.recovery.history[0]['stage'],'PlayGif' if stage=='api' else 'fetch')

    def test_flapping(self):
        link,history,states=self.simulate('pull',repeat=True)
        self.assertEqual(link.recovery.failures,2)
        self.assertEqual(link.recovery.dwell,120)
        self.assertTrue(any(mode=='probation' for _,mode,cap,_ in states))
