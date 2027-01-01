"""Offline v0.11 policy and transport checks. All sources are synthetic."""
import io
import random
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import Future
from PIL import Image
from studio.core import Engine,Activity,defaults
from studio.sim import cases,scenario,game,printer,fire
from studio.familiars import plan
from studio.hud import render
from studio.device import Link
from studio.output import payload,Delivery
from studio.config import check
from studio import widgets

def ids(layout):
    return [c.identity for c in layout.cards]


class PlannerTests(unittest.TestCase):
    def engine(self,*rows):
        eng=Engine(defaults())
        for r in rows:eng.put(r,0)
        return eng

    def unique(self,layout):
        self.assertEqual(len(layout.cards),5)
        self.assertEqual(layout.slots,[c.cat for c in layout.cards])
        if layout.override:
            self.assertEqual({c.role for c in layout.cards},{'emergency'})
            return
        self.assertEqual(len(set(ids(layout))),5)
        self.assertEqual(len({c.meaning for c in layout.cards}),5)
        self.assertLessEqual(sum(c.role=='Health' for c in layout.cards),1)
        for card in layout.cards:
            if card.cat=='Personal' and card.role in ('Weather','Calendar','Tasks'):
                self.assertNotEqual(card.item.name,'Idle')
            if card.cat=='Printing':
                from studio.familiars import details
                self.assertIn(card.role,['portrait','fleet','diagnosis',*details(card.item)])

    def test_second_rotation_and_full_cycle(self):
        x=printer(0)
        self.assertEqual([r for _,r in plan([x],5,1,defaults(),15)],
                         ['portrait','layers','job','thermal','model'])
        e=self.engine(x)
        seen=set()
        for i in range(11):
            l=e.layout(i*15)
            self.unique(l)
            seen.update(c.role for c in l.cards)
            self.assertEqual(l.cards[0].role,'portrait')
        self.assertIn('layers',seen)
        self.assertEqual(len(seen),6)

    def test_every_preset(self):
        self.assertEqual(len(cases),36)
        for case in cases:
            eng=scenario(case)
            for i in range(17):
                with self.subTest(case=case,turn=i):
                    layout=eng.layout(15*i)
                    self.unique(layout)
                    again=eng.layout(15*i+.1)
                    self.assertEqual(ids(layout),ids(again))
                    if i in (0,1,2,8,16):
                        self.assertEqual([im.size for im in render(again,eng.cfg,i*15,.4)],[(128,128)]*5)

    def test_focus_and_task(self):
        e=self.engine(Activity('AI','Codex','Focused',dict(CPU=50),front=True,key='focus'))
        self.assertEqual(e.layout(0).slots.count('AI'),1)
        e.put(Activity('AI','Codex','Working',key='ai:Codex-main'),1)
        l=e.layout(1)
        self.assertEqual({c.role for c in l.cards if c.cat=='AI'},{'status','duration'})
        self.assertTrue(all(c.source!='focus' for c in l.cards))
        e.put(Activity('AI','Codex','Waiting for input',key='ai:Codex-main'),2)
        e.put(Activity('AI','Claude','Thinking'),2)
        self.unique(e.layout(2))
        self.assertEqual(sum(c.role=='status' and c.entity=='Codex' for c in e.layout(2).cards),1)
        e=self.engine(Activity('Creation','Blender','Focused',front=True))
        self.assertEqual(e.layout(0).slots.count('Creation'),1)
        e.put(Activity('Creation','Blender','Rendering',dict(frame=5,total=30),key='render'),1)
        self.assertEqual(e.layout(1).slots.count('Creation'),3)

    def test_useful_data_and_pc(self):
        e=self.engine(Activity('Printing','Resin','Printing',dict(chamber=48)))
        l=e.layout(0)
        self.assertEqual([c.role for c in l.cards if c.cat=='Printing'],['portrait','thermal'])
        e=self.engine(printer(0,'Disconnected'))
        self.assertEqual(e.layout(0).slots.count('Printing'),1)
        e=self.engine(Activity('Productivity','Excel','Focused',front=True))
        self.assertEqual(e.layout(0).slots.count('Productivity'),1)
        e=self.engine(game,Activity('PC','System','Alert',dict(CPU=98,RAM=96,hot=['CPU','RAM'])))
        for t in (0,10,100,1000):
            l=e.layout(t)
            self.unique(l)
            self.assertEqual([c.cat for c in l.cards if c.role=='Health'],['PC'])
        self.assertFalse(e.jobs['PC:System'].note)
        e.put(Activity('PC','System','Monitoring',dict(CPU=30)),1001)
        self.assertEqual(e.jobs['PC:System'].state,'Monitoring')

    def test_placement_and_pin(self):
        e=self.engine(printer(0))
        e.cfg['pins'][4]='Personal:Clock'
        check(e.cfg)
        l=e.layout(0)
        self.assertEqual(l.cards[4].role,'Clock')
        for t in (1,2,3,7,12):
            x=printer(0)
            x.data['progress']=.72+.001*t
            e.put(x,t)
            self.assertEqual(ids(e.layout(t)),ids(l))
        e.cfg['pins'][4]=''
        e.cfg['pins'][1]='Personal:Clock'
        self.assertEqual(e.layout(16).cards[1].role,'Clock')
        e.cfg['pins'][4]='Personal:Clock'
        self.unique(e.layout(31))

    def test_snapshots_and_native_frames(self):
        e=self.engine(printer(0))
        l=e.layout(0)
        before=ids(l)
        e.jobs[l.cards[0].item.key].data['history'].append(999)
        self.assertNotIn(999,l.cards[0].item.data['history'])
        with self.assertRaises(TypeError):l.cards[0].item.data['new']=2
        with patch('studio.familiars.plan',side_effect=AssertionError('second allocation')):
            blobs=payload(l,e.cfg,15,12,simulated=True)[0]
            self.assertEqual(ids(l),before)
            self.assertEqual(Image.open(io.BytesIO(blobs[0])).n_frames,24)
            self.assertEqual(len(set(blobs)),5)

    def test_random_transitions(self):
        rng=random.Random(584)
        from studio.core import CATS
        e=self.engine()
        for i in range(1200):
            now=i*3
            if i%17==0:
                e.cfg.update(automatic=rng.choice([False,True]),protect=rng.randint(2,4))
                for k in ('manual','pins'):
                    e.cfg[k]=rng.choices([*CATS,'','Personal:Clock','PC:Health','Printing:thermal'],k=5)
            cat=rng.choice(CATS)
            k=cat+':'+str(rng.randrange(6) if cat=='Printing' else 0)
            if rng.random()<.3:e.drop(k)
            else:
                r=printer(int(k[-1]),rng.choice(['Printing','Error','Paused','Disconnected'])) if cat=='Printing' else game if cat=='Gaming' else Activity(cat,cat,'Working',dict(CPU=34),front=rng.choice([True,False]))
                from dataclasses import replace
                e.put(replace(r,key=k),now)
            l=e.layout(now)
            self.unique(l)
            if any(j.cat=='Printing' and (j.state in ('Printing','Paused','Error') or j.data.get('protected')) for j in e.jobs.values()):
                self.assertIn('Printing',l.slots)
            if any(j.front and j.cat=='Gaming' for j in e.jobs.values()):
                self.assertGreaterEqual(l.slots.count('Gaming'),2)
            if i%99==0:render(l,e.cfg,now)

    def test_print_detail_fairness(self):
        e=self.engine(printer(0),printer(1))
        details=set()
        for i in range(20):
            l=e.layout(15*i)
            details.update((v.entity,v.role) for v in l.cards if v.cat=='Printing')
        for n in (0,1):
            self.assertTrue({'job','thermal','model','material','layers'}<={r for k,r in details if k==printer(n).name})

    def test_gaming_fault_and_protected(self):
        e=self.engine(game,printer(1,'Error'),printer(0),printer(5))
        printers=set()
        for s in range(15):
            l=e.layout(s*15)
            self.assertEqual(l.slots.count('Printing'),1)
            self.assertGreaterEqual(l.slots.count('Gaming'),2)
            printers.update(c.entity for c in l.cards if c.cat=='Printing')
        self.assertEqual(len(printers),3)
        e.put(fire,226)
        self.assertFalse(e.layout(226).override)
        e.cfg['emergency']=[fire.key]
        e.put(fire,227)
        self.assertTrue(e.layout(227).override)

class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.eng=Engine(defaults())
        self.eng.cfg.update(interval=24)
        self.eng.output_mode(True)
        self.link=Link(testing=True)

    def test_multiple_late_and_unsent(self):
        e=self.eng
        e.put(game,0)
        e.put(printer(0),0)
        e.put(Activity('Home','Doorbell','Visitor',key='source:ring',note=True),2)
        e.put(Activity('AI','ChatGPT','Completed',key='ai:ChatGPT-task'),3)
        e.put(Activity('Productivity','Due','Due soon',note=True,key='reminder:one'),4)
        e.put(cases['Network recovery'][-1],5)
        e.put(Activity('Home','Entry','Alert',key='source:entry'),6)
        self.assertEqual(len(e.tickets),5)
        # Simulate the feed clearing, repeated polling and a busy clock.
        e.drop('source:ring')
        e.drop('ai:ChatGPT-task')
        e.drop('reminder:one')
        e.layout(6)
        self.assertEqual(len(e.tickets),5)
        seen=set()
        for now in (24,48,72,96,120,144,168):
            l=e.layout(now)
            self.assertIn('Printing',l.slots)
            self.assertGreaterEqual(l.slots.count('Gaming'),2)
            tokens={v.ticket for v in l.cards if v.ticket}
            if not e.tickets:break
            self.assertTrue(tokens)
            self.assertFalse(tokens & seen)
            self.assertTrue(all(tok in e.tickets for tok in tokens))
            e.acknowledge(tokens,now+6)
            seen.update(tokens)
            self.assertTrue(tokens<={v.ticket for v in e.layout(now+15).cards})
            e.layout(now+17)
        self.assertEqual(len(seen),5)
        self.assertFalse(e.tickets)

    def test_epoch_cache_and_failure(self):
        e=self.eng
        e.put(Activity('AI','Claude','Completed'),1)
        l=e.layout(1)
        old=self.link.invalidate()
        self.assertTrue(self.link.publish(old,[b'x']*5,50,{},l.cards))
        self.link.invalidate()
        self.assertFalse(self.link.publish(old,[b'old']*5,50,{},l.cards))
        self.link.receipt(old,l.cards)
        self.link.drain(e)
        self.assertFalse(e.received)
        self.assertIn('AI',e.layout(90).slots)
        generation=self.link.generation
        self.link.publish(generation,[b'x']*5,50,{},l.cards)
        with patch('studio.device.time.monotonic',return_value=95):
            self.link.receipt(generation,l.cards)
        self.link.drain(e)
        self.assertIn('AI',e.layout(104).slots)
        self.assertNotIn('AI',e.layout(106).slots)

    def test_cooldown_and_superseded_encode(self):
        e=self.eng
        class Delayed:
            def __init__(self):self.waiting=[]
            def submit(self,*args):
                f=Future()
                self.waiting.append((f,args))
                return f
        d=Delivery()
        pool=Delayed()
        def tick(t):
            d.tick(e,self.link,pool,e.layout(t),e.cfg,t,11)
        tick(0)
        f,inputs=pool.waiting[0]
        e.cfg['profile']['Build']='fixture'
        self.assertNotIn('Build',inputs[2]['profile'])
        e.put(game,1)
        tick(1)
        f.set_result(([b'old']*5,40,{}))
        tick(3)
        self.assertIsNone(self.link.desired)
        tick(23)
        self.assertEqual(len(pool.waiting),1)
        tick(24)
        self.link.stills_only=True
        pool.waiting[-1][0].set_result(([b'animated']*5,40,{}))
        tick(25)
        self.assertIsNone(self.link.desired)
        tick(48)
        self.assertEqual(pool.waiting[-1][1][2]['intensity'],0)
        pool.waiting[-1][0].set_result(([b'still']*5,40,{}))
        tick(49)
        self.assertEqual(self.link.desired[0][0],b'still')
        e.drop('Gaming:'+game.name)
        tick(50)
        self.assertIsNone(self.link.desired)

    def test_blocked_by_emergency(self):
        e=self.eng
        e.cfg['emergency']=[fire.key]
        e.put(fire,0)
        e.put(Activity('Home','Doorbell','Visitor',note=True),0)
        e.put(Activity('AI','Claude','Completed'),1)
        for i in (2,20,32,75):
            l=e.layout(i)
            self.assertTrue(l.override)
            e.acknowledge([v.ticket for v in l.cards],i)
        self.assertFalse(e.received)
        e.drop(fire.key)
        self.assertEqual(sum(bool(c.ticket) for c in e.layout(80).cards),2)
        e.cfg['dnd']=True
        self.assertFalse(any(c.ticket for c in e.layout(81).cards))
        self.assertFalse(e.tickets)
    def test_sequential_worker(self):
        """Delayed pulls, supersession, cache reuse, restore journal; no LAN sockets."""
        from studio import device
        from contextlib import contextmanager
        e=self.eng
        l=self.link
        e.put(Activity('AI','Codex','Completed'),0)
        old=e.layout(0)
        e.put(game,2)
        current=e.layout(2)
        cache,fetched={},set()
        urls=[]
        order=[]
        class Gate:
            closed=False
            def is_set(self):return self.closed
            def wait(self,delay):
                if delay==.15:
                    if l.downloads==1 and not l.desired:
                        l.publish(l.generation,[b'next']*5,75,{},current.cards)
                    elif len(l.confirmed)==1 and l.generation==2:
                        l.publish(l.invalidate(),[b'next']*5,75,{},current.cards)
                    elif len(l.confirmed)==2 or len(urls)>10:self.closed=True
                elif delay==.1:
                    fetched.add(urls[-1])
                elif delay==1:
                    order.append('settle')
                    if l.downloads==1:l.invalidate()
                elif delay>=2:self.closed=True
                return self.closed
        gate=Gate()
        l.halt=gate
        l.host='127.0.0.1'
        l.token='fixture'
        @contextmanager
        def gallery(host):
            yield 'http://127.0.0.1/assets/',cache,fetched
        def send(cmd,**fields):
            for v in fields.values():
                if isinstance(v,list) and len(v)==1 and isinstance(v[0],str):
                    urls.append(v[0].split('/')[-1])
                    order.append(cache[urls[-1]])
        def restore():l.restore=None
        l.publish(l.invalidate(),[b'old']*5,75,{},old.cards)
        with tempfile.TemporaryDirectory() as tmp,patch.object(device,'gallery',gallery),patch.object(l,'probe',return_value=([(101,75)]*5,{})),patch.object(l,'restore_preset',restore),patch.object(l,'command',send):
            l.journal=Path(tmp)/'clock.json'
            l.run()
        self.assertEqual(l.downloads,6)
        self.assertEqual(order,[b'old','settle']+[b'next','settle']*5)
        self.assertEqual(len(l.confirmed),2)
        self.assertEqual(l.status,'Restored')
        l.drain(e)
        self.assertEqual(len(e.received),1)

    def test_waiting_task_and_sustained_heat(self):
        e=self.eng
        e.put(Activity('PC','System','Alert',{'CPU °C':95,'hot':['CPU °C'],'CPU':24}),0)
        e.put(Activity('AI','Claude','Waiting for input',key='a'),0)
        e.put(Activity('AI','Claude','Thinking',key='b'),2)
        for now in (10,15,24,48,72,96,171):
            l=e.layout(now)
            self.assertIn('CPU °C',[c.role for c in l.cards])
            self.assertLessEqual(sum(c.source=='a' and c.role=='status' for c in l.cards),1)
            render(l,e.cfg,now)

    def test_cycles_at_session_timing(self):
        e=self.eng
        e.cfg['interval']=24
        for x in (game,printer(0),printer(1),printer(3)):e.put(x,0)
        base=ids(e.layout(0))
        for now in (1,12,14,15,23.9):self.assertEqual(ids(e.layout(now)),base)
        rotating={next(c.entity for c in e.layout(t).cards if c.cat=='Printing') for t in (0,24,48,72)}
        self.assertEqual(len(rotating),3)


class EdgeCases(unittest.TestCase):
    def test_busy_production_fairness(self):
        cfg=defaults()
        e=Engine(cfg)
        e.put(game,0)
        for r in (printer(1),printer(2)):e.put(r,0)
        initial=e.layout(0)
        for tm in (1,2,3,6,9,12,14.99):
            for r in (printer(2),printer(1)):
                r.data['eta']-=int(tm)
                e.put(r,tm)
            self.assertEqual(ids(initial),ids(e.layout(tm)))
        self.assertNotEqual(ids(initial),ids(e.layout(15)))
        e.put(Activity('Home','Someone','Emergency',key='source:test'),16)
        self.assertFalse(e.layout(16).override)

    def test_thermal_alarm_and_thumbnail(self):
        from studio.familiars import details
        sample=Activity('Printing','Demo','Starting',dict(chamber=38,job='Calibration',layers=120))
        e=Engine(defaults())
        e.put(sample,0)
        plan=e.layout(0)
        self.assertEqual([c.role for c in plan.cards if c.cat=='Printing'],['portrait','thermal','model','layers'])
        with patch('studio.hud.Art.top',autospec=True) as top:
            render(plan,e.cfg,0)
            self.assertTrue(any('generic' in a.args[1].lower() for a in top.call_args_list))
            top.reset_mock()
            sample.data['thumb']=Image.new('RGBA',(60,60),'#00ff44')
            e.put(sample,1)
            render(e.layout(1),e.cfg,1)
            self.assertTrue(any('preview' in a.args[1].lower() for a in top.call_args_list))
        self.assertEqual(details(Activity('Printing','Demo','Disconnected',dict(layer=5))),[])
        self.assertEqual(details(Activity('Printing','Demo','Printing',dict(grams=None,job='',temp=None))),[])
        self.assertIn('thermal',details(Activity('Printing','Demo','Printing',dict(nozzle=0))))

    def test_protected_link_loss(self):
        e=Engine(defaults())
        e.put(printer(0),0)
        e.put(printer(1),0)
        e.put(printer(0,'Disconnected'),1)
        e.put(printer(1,'Disconnected'),1)
        e.put(game,1)
        e.cfg['manual']=['AI']*5
        e.cfg['automatic']=False
        self.assertTrue(any(r.data.get('protected') for r in e.jobs.values()))
        for t in [1,15,30,45,60]:
            panel=e.layout(t)
            self.assertEqual(panel.slots.count('Printing'),1)
            self.assertGreaterEqual(panel.slots.count('Gaming'),2)
            render(panel,e.cfg,t)

    def test_ordinary_metrics_lead_to_one_combined_card(self):
        e=Engine(defaults())
        for i,cat in enumerate(('AI','Creation','Gaming','PC')):
            e.put(Activity(cat,cat,'Focused' if i<2 else 'Monitoring',dict(CPU=14,GPU=51,RAM=63),front=i==2),0)
        for t in range(0,125,15):
            panel=e.layout(t)
            self.assertEqual(sum(c.role=='Health' for c in panel.cards),1)
            self.assertFalse(set(c.role for c in panel.cards)&{'RAM','CPU','GPU'})

    def test_conflicting_print_pins(self):
        e=Engine(defaults())
        e.cfg['pins']=['Printing:thermal']*5
        e.put(printer(0,'Error'),0)
        e.put(game,0)
        panels=e.layout(0)
        self.assertEqual([c.role for c in panels.cards if c.cat=='Printing'],['portrait'])
        self.assertGreaterEqual(panels.slots.count('Gaming'),2)

    def test_no_duplicate_application_tasks(self):
        e=Engine(defaults())
        e.put(Activity('AI','Claude','Focused',front=True,key='focus'),0)
        for key in ('stream1','stream2'):
            e.put(Activity('AI','Claude','Thinking',dict(task='local-session'),key=key),1)
        self.assertEqual(e.layout(1).slots.count('AI'),2)
        e.put(Activity('AI','Claude','Completed',dict(task='local-session'),key='stream2'),2)
        self.assertEqual(e.layout(2).slots.count('AI'),1)
        e.put(Activity('Productivity','Appointment','Due',dict(at=123),key='calendar1',note=True),3)
        e.put(Activity('Productivity','Appointment','Due',dict(at=123),key='calendar2',note=True),3)
        self.assertEqual(e.layout(3).slots.count('Productivity'),1)

    def test_batch_is_not_replanned_at_a_frame_boundary(self):
        e=scenario('First layer')
        l=e.layout(14.99)
        roles=ids(l)
        later=e.layout(15)
        self.assertNotEqual(roles,ids(later))
        before=[im.tobytes() for im in render(l,e.cfg,14.99,.5)]
        after=[im.tobytes() for im in render(l,e.cfg,15,.5)]
        self.assertEqual(before,after)

    def test_clock_pin_and_unique_movement(self):
        e=Engine(defaults())
        e.cfg['pins'][0]='Personal:Clock'
        e.cfg['pins'][4]='Personal:Clock'
        for t in range(0,76,15):
            cards=e.layout(t).cards
            self.assertEqual(sum(c.role=='Clock' for c in cards),1)
            self.assertEqual(cards[0].role,'Clock')
        e.cfg['pins']=['Personal:Weather','','','','']
        w=e.layout(92)
        self.assertEqual(w.cards[0].role,'Weather')
        e.cfg['pins']=['Personal','','','','']
        self.assertNotIn('Weather',[c.role for c in e.layout(108).cards])

    def test_ack_after_source_clear_and_reconnect(self):
        e=Engine(defaults())
        e.output_mode(True)
        for i in range(4):
            e.put(Activity('Home','Button '+str(i),'Press',key='home'+str(i),note=True),i)
        displayed=[]
        for i in range(4):
            layout=e.layout(i*24+24)
            current=[v for v in layout.cards if v.ticket]
            self.assertEqual(len(current),1)
            displayed.append(current[0].ticket)
            e.acknowledge([current[0].ticket],i*24+31)
        self.assertEqual(len(set(displayed)),4)
        self.assertNotIn('Home',e.layout(145).slots)
