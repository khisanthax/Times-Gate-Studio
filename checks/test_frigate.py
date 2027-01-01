"""Event-path, preview and clock-mailbox tests. No live services, pictures or credentials."""
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from PIL import Image,ImageDraw
import json,io
from studio.frigate import TYPE, Filter, Subscriber, parse, sample, snapshot, simulate, event_image, frame
from studio.config import check
from studio.core import Activity,defaults,Engine
from studio.sim import printer,game,fire
from studio.output import payload,output_period
from studio.hud import render


def envelope(number=0,**changes):
    meta=dict(camera='demo_cam',id=f'1767000000.0123-a{number}',label='person',
              false_positive=False,has_snapshot=True,entered_zones=['entry'],
              snapshot=dict(frame_time=1000,score=.95,box=[14,6,25,27]))
    meta.update(changes)
    return dict(topic='frigate/events',payload=json.dumps(dict(type='update',after=meta)),retain=False)


def jpeg(value=50,output='JPEG'):
    im=Image.new('RGB',(256,256),(value,60,30))
    b=ImageDraw.Draw(im)
    b.rectangle((65,57,155,144),fill='#29AADD')
    buf=io.BytesIO()
    im.save(buf,output)
    return buf.getvalue()


def baseline():
    engine=Engine(defaults())
    engine.cfg['interval']=24
    engine.put(printer(0),0)
    engine.put(game,0)
    engine.output_mode(True)
    return engine


class Events(TestCase):
    def test_settings_opt_in(self):
        c=defaults()
        c['services']['Camera']=opt=sample({})
        check(c)
        self.assertFalse(opt['enabled'])
        opt['enabled']=True
        with self.assertRaises(ValueError):check(c)
        c['services']['Fixture']=dict(type='Home Assistant',url=opt['url'],enabled=False,entity='binary_sensor.test')
        check(c)
        for item in (dict(labels=[]),dict(topic='frigate/#'),dict(score=1.5),dict(password='fake'),
                     dict(zones={'else':['demo']}),dict(cameras={}),dict(hold=-1)):
            c['services']['Camera']=dict(opt,**item)
            with self.assertRaises(ValueError):check(c)

    def test_read_filter_before_fetch(self):
        rules=Filter(sample({}))
        for patchset in [dict(camera='else'),dict(label='pet'),dict(entered_zones=[]),
                         dict(false_positive=True),dict(has_snapshot=False),dict(id='../../camera'),
                         dict(snapshot={'frame_time':12,'score':1}),dict(snapshot={'frame_time':1000,'score':.01})]:
            rules.accept(envelope(**patchset),1,1000)
        for msg in [dict(envelope(),retain=True),dict(envelope(),topic='other/events'),{},dict(envelope(),payload='{')]:
            rules.accept(msg,2,1000)
        self.assertIsNone(rules.consume(lambda item:self.fail(),3,1000))
        self.assertEqual(rules.fetched,0)
        self.assertIsNotNone(parse(envelope(entered_zones=[],current_zones=['entry']),rules.cfg,1000))

    def test_unique_updates_cooldown_and_duplicate_bytes(self):
        f=Filter(sample({}))
        calls=[]
        def load(event):
            calls.append(event.code)
            return jpeg()
        for i in range(100):f.accept(envelope(),0,1000)
        self.assertFalse(calls)
        self.assertIsNotNone(f.consume(load,0,1000))
        f.accept(envelope(1),10,1000)
        f.accept(envelope(),61,1000)
        self.assertIsNone(f.consume(load,61,1000))
        self.assertEqual(len(calls),1)
        f.accept(envelope(2),65,1000)
        self.assertIsNone(f.consume(load,65,1000))
        f.accept(envelope(3),130,1000)
        self.assertIsNone(f.consume(lambda v:jpeg(51),130,1000))
        f.accept(envelope(4),310,1000)
        self.assertIsNotNone(f.consume(load,310,1000))
        self.assertEqual((f.repeated,f.fetched),(2,4))

    def test_event_path_and_invalid_images(self):
        e=parse(envelope(),sample({}),1000)
        with patch('studio.frigate.get',return_value=jpeg()) as fake:
            raw=event_image('http://127.0.0.1:8123','fixture',e)
            self.assertEqual(fake.call_count,1)
            self.assertEqual(fake.call_args.args[1].split('?')[0],'/api/frigate/notifications/'+e.code+'/snapshot.jpg')
            self.assertIn('crop=1',fake.call_args.args[1])
            self.assertEqual(snapshot(raw).size,(128,128))
        for raw in (b'bad',jpeg(51,'PNG'),b'0'*2000001):
            with self.assertRaises((ValueError,OSError)):snapshot(raw)
        with self.assertRaises(ValueError):snapshot(jpeg(),[-5,5,90,96])

    def test_crop_off_center(self):
        img=Image.new('RGB',(640,360),'blue')
        ImageDraw.Draw(img).rectangle((492,151,573,248),fill='#EE2222')
        b=io.BytesIO()
        img.save(b,'JPEG')
        with self.assertRaises(ValueError):snapshot(b.getvalue())
        obj=snapshot(b.getvalue(),[492,151,573,248])
        self.assertGreater(obj.getpixel((64,64))[0],200)
        self.assertLess(obj.getpixel((5,64))[0],50)

    def test_bounded_and_stale(self):
        cfg=sample({})
        cfg.update(cameras={f'c{i}':'TEST' for i in range(16)},zones={})
        q=Filter(cfg)
        for i in range(16):q.accept(envelope(i,camera='c'+str(i)),1,1000)
        self.assertEqual(len(q.pending),12)
        self.assertIsNone(q.consume(lambda m:self.fail('stale download'),88,1090))

    def test_static_allocation_and_restore(self):
        e=baseline()
        original=e.layout(0)
        self.assertTrue(e.overlay.wanted)
        self.assertTrue(e.overlay.begin(*simulate(0),1,10))
        self.assertFalse(e.overlay.begin(*simulate(1),2))
        preview=e.layout(24)
        changed=[i for i,c in enumerate(preview.cards) if c.role=='snapshot']
        self.assertEqual(len(changed),1)
        i=changed[0]
        self.assertEqual(sum(x.identity!=v.identity for x,v in zip(preview.cards,original.cards)),1)
        self.assertGreaterEqual(preview.slots.count('Gaming'),2)
        self.assertEqual(preview.slots.count('Printing'),1)
        self.assertEqual(e.cfg['emergency'],[])
        images=payload(preview,e.cfg,24,10,simulated=True)[0]
        with Image.open(io.BytesIO(images[i])) as photo:
            self.assertEqual(photo.size,(128,128))
            self.assertEqual(photo.n_frames,1)
        event=preview.cards[i]
        self.assertGreater(0,event.ticket)
        self.assertEqual(e.layout(34).cards[i].ticket,event.ticket)
        e.acknowledge([event.ticket],36)
        self.assertEqual(e.layout(45).cards[i].ticket,event.ticket)
        restored=e.layout(48)
        self.assertEqual([x.identity for x in original.cards],[x.identity for x in restored.cards])
        self.assertTrue(e.overlay.restore)
        e.acknowledge([restored.cards[i].ticket],52)
        self.assertFalse(e.overlay.restore)
        self.assertEqual(output_period(e.cfg),24)

    def test_suppression_protection_and_pins(self):
        e=baseline()
        e.cfg['protect']=4
        e.layout(0)
        self.assertFalse(e.overlay.wanted)
        e.cfg['protect']=2
        e.cfg['pins']=['Personal']*5
        e.layout(2)
        self.assertFalse(e.overlay.wanted)
        e.cfg['pins']=['']*5
        e.layout(3)
        self.assertTrue(e.overlay.wanted)
        e.overlay.begin(*simulate(),3)
        e.cfg['emergency']=[fire.key]
        e.put(fire,4)
        self.assertTrue(e.layout(4).override)
        e.drop(fire.key)
        e.cfg['dnd']=True
        self.assertNotIn('snapshot',[c.role for c in e.layout(5).cards])
        self.assertIsNone(e.overlay.active)

    def test_fresh_source_after_print_fault(self):
        e=baseline()
        e.layout(0)
        e.overlay.begin(*simulate(),1)
        displayed=e.layout(1)
        e.put(printer(0,'Error'),4)
        e.acknowledge([v.ticket for v in displayed.cards],5)
        after=e.layout(27)
        self.assertFalse(after.override)
        self.assertEqual([v.item.state for v in after.cards if v.cat=='Printing'],['Error'])
        self.assertGreaterEqual(after.slots.count('Gaming'),2)

    def test_no_input_polling_and_no_anonymous_images(self):
        f=Subscriber(sample({}))
        e=baseline()
        f.pulse(e,1)
        self.assertFalse(f.permit.is_set())
        e.layout(1)
        f.pulse(e,2)
        self.assertTrue(f.permit.is_set())
        self.assertEqual(f.rules.fetched,0)
        event,pixels=simulate()
        f.inbox.put((event,pixels))
        with patch('studio.frigate.time.time',return_value=1000):f.pulse(e,3)
        self.assertFalse(e.overlay.active)
        with self.assertRaises(ValueError):event_image('http://127.0.0.1','',event)
