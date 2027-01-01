"""Offline audit reproductions. No device, broker, or camera access."""
import json
from unittest import TestCase
from unittest.mock import patch
from PIL import Image
from checks.test_frigate import envelope, jpeg, baseline
from studio.core import Engine,defaults
from studio.sim import game,printer
from studio.frigate import Filter, Subscriber, sample, simulate, MAX_PENDING, validate
from studio.hud import Art


def packet(n,kind='new',**kw):
    p=envelope(n,**kw)
    data=json.loads(p['payload'])
    data['type']=kind
    return dict(p,payload=json.dumps(data))


def portrait(layout):
    return next(c for c in layout.cards if c.cat=='Printing')


class Interruption(TestCase):
    def test_gaming_snapshot_odd_turn_fault_and_rotation(self):
        e=baseline()
        e.put(printer(1),0)
        e.put(printer(2),0)
        start=e.layout(0)
        e.layout(24)
        e.overlay.begin(*simulate(),25,60)
        photo=e.layout(25)
        slot=photo.slots.index('Printing')
        lcd=next(i for i,c in enumerate(photo.cards) if c.role=='snapshot')
        target=next(i for i in range(3) if printer(i).name!=photo.cards[slot].entity)
        e.put(printer(target,'Error'),26)
        fault=e.layout(26)
        self.assertEqual(fault.cards[slot].item.state,'Error')
        self.assertEqual(fault.cards[slot].entity,printer(target).name)
        self.assertEqual(fault.cards[lcd].ticket,photo.cards[lcd].ticket)
        self.assertEqual(fault.slots.count('Printing'),1)
        self.assertGreaterEqual(fault.slots.count('Gaming'),2)
        self.assertEqual(fault.color,start.color)
        e.acknowledge([photo.cards[lcd].ticket],27)
        e.put(printer(target,'Error'),47)
        self.assertEqual(e.layout(48).cards[slot].item.state,'Error')
        self.assertEqual(e.layout(50).cards[slot].item.state,'Printing')
        self.assertEqual(e.layout(72).cards[lcd].role,'snapshot')
        restored=e.layout(96)
        self.assertTrue(e.overlay.restore)
        self.assertNotEqual(restored.cards[lcd].role,'snapshot')
        seen={portrait(e.layout(t)).entity for t in range(120,289,24)}
        self.assertEqual(seen,{printer(i).name for i in range(3)})
        self.assertTrue(e.overlay.restore)
        e.acknowledge([restored.cards[lcd].ticket],290)
        self.assertFalse(e.overlay.restore)

    def test_other_timers_continue_and_next_fault_preempts(self):
        e=baseline()
        for i in (1,2):e.put(printer(i),0)
        e.layout(0)
        e.overlay.begin(*simulate(),1)
        e.layout(1)
        e.layout(24)
        self.assertEqual((e.turn,e.category_turn),(1,1))
        for t,i in ((25,2),(26,1)):
            e.put(printer(i,'Error'),t)
            self.assertEqual(portrait(e.layout(t)).entity,printer(i).name)
        e.put(printer(1),27)
        self.assertEqual(portrait(e.layout(27)).entity,printer(2).name)
        e.put(printer(2),28)
        self.assertEqual(portrait(e.layout(28)).item.state,'Printing')

    def test_retry_transient_and_malformed(self):
        for error in (TimeoutError(),OSError(),ValueError()):
            f=Filter(sample({}))
            f.accept(packet(1),0,1000)
            with self.assertRaises(type(error)):f.consume(lambda ev: (_ for _ in ()).throw(error),0,1000)
            self.assertFalse(f.seen or f.cool)
            self.assertIsNone(f.consume(lambda ev:self.fail(),.1,1000))
            self.assertTrue(f.consume(lambda ev:jpeg(),3,1003))
        f=Filter(sample({}))
        f.accept(packet(1),0,1000)
        with self.assertRaises(OSError):f.consume(lambda ev:b'broken',0,1000)
        f.accept(packet(1,'update'),2,1002)
        self.assertTrue(f.consume(lambda ev:jpeg(),3,1003))

    def test_failed_id_does_not_mask_next_or_spend_delivery(self):
        f=Filter(sample({}))
        f.accept(packet(1),0,1000)
        f.accept(packet(2),0,1000)
        with self.assertRaises(OSError):f.consume(lambda ev:b'not an image',0,1000)
        item,_=f.consume(lambda ev:jpeg(),1,1001,defer=True)
        self.assertTrue(item.code.endswith('a2'))
        self.assertFalse(f.seen or f.cool or f.recent)
        f.finish(False,1)
        self.assertFalse(f.seen or f.cool or f.recent)
        self.assertEqual(len(f.pending),2)
        for t in (3,8):
            with self.assertRaises(TimeoutError):f.consume(lambda ev: (_ for _ in ()).throw(TimeoutError()),t,1000+t)
        f.accept(packet(1,'update'),10,1010)
        self.assertEqual(len(f.pending),2)
        self.assertFalse(f.seen or f.cool)

    def test_new_objects_identical_crops_and_per_type_cooldowns(self):
        cfg=dict(sample({}),labels=['person','car'],label_cooldowns={'person':4,'car':0})
        f=Filter(cfg)
        for n in range(100):f.accept(packet(0,'update'),0,1000)
        a,_=f.consume(lambda ev:jpeg(),0,1000)
        f.accept(packet(0,'end'),1,1001)
        f.accept(packet(1),1,1001)
        f.accept(packet(2,label='car'),1,1001)
        self.assertEqual(f.consume(lambda ev:jpeg(),1,1001)[0].label,'car')
        self.assertIsNone(f.consume(lambda ev:self.fail(),3,1003))
        b,_=f.consume(lambda ev:jpeg(),4,1004)
        self.assertNotEqual(a.code,b.code)
        f.accept(packet(3,'update',start_time=1001),9,1009)
        self.assertIsNotNone(f.consume(lambda ev:jpeg(),9,1009))
        self.assertEqual(f.fetched,4)

    def test_busy_camera_retains_metadata_until_restore(self):
        f=Subscriber(sample({}))
        e=baseline()
        e.layout(0)
        f.pulse(e,0)
        with patch('studio.frigate.time.time',return_value=1000),patch('studio.frigate.event_image',return_value=jpeg()) as fetch:
            f.rules.accept(packet(1),0,1000)
            f.service('fixture')
            self.assertEqual(fetch.call_count,1)
            f.pulse(e,1)
            pic=e.layout(1)
            lcd=pic.slots.index('Home')
            for i in range(2,30):f.rules.accept(packet(i),i,1000)
            f.pulse(e,2)
            f.service('fixture')
            self.assertEqual(len(f.rules.pending),MAX_PENDING)
            self.assertFalse(f.rules.cool or f.rules.seen)
            self.assertTrue(all(not hasattr(r.event,'pixels') for r in f.rules.pending.values()))
            e.acknowledge([pic.cards[lcd].ticket],4)
            f.service('fixture')
            self.assertTrue(f.rules.seen)
            back=e.layout(15)
            f.pulse(e,15)
            f.service('fixture')
            self.assertEqual(fetch.call_count,1)
            e.acknowledge([back.cards[lcd].ticket],16)
            e.layout(17)
            f.pulse(e,17)
            with patch('studio.frigate.time.monotonic',return_value=10**10):f.service('fixture')
            self.assertEqual(fetch.call_count,2)

    def test_priority_and_overlap_do_not_hide_separate_encounters(self):
        s=dict(sample({}),cameras={'demo_cam':'A','side':'B','other':'C'},
               zones={'demo_cam':['entry'],'side':['entry','lane'],'other':['entry']},
               camera_priority={'side':5},zone_priority={'side':{'entry':20},'other':{'entry':10}},
               encounters={'demo_cam':'pair','side':'pair'},label_cooldowns={'person':0})
        f=Filter(s)
        for i,cam in enumerate(s['cameras']):f.accept(packet(i,camera=cam),0,1000)
        self.assertEqual(f.consume(lambda v:jpeg(),0,1000)[0].camera,'side')
        self.assertEqual(f.consume(lambda v:jpeg(),1,1001)[0].camera,'other')
        self.assertIsNone(f.consume(lambda v:self.fail(),2,1002))
        self.assertEqual(f.fetched,2)
        for n,changes in enumerate([dict(camera='side',entered_zones=['lane']),
                                    dict(camera='demo_cam',snapshot=dict(frame_time=1006,score=.94)),
                                    dict(camera='side')],4):
            f.accept(packet(n,**changes),n,1006)
            self.assertIsNotNone(f.consume(lambda v:jpeg(),n,1006))

    def test_validate_extension_and_preserve_legacy(self):
        s=sample({})
        for key,value in [('label_cooldowns',{'person':-1}),('camera_priority',{'else':10}),
                          ('zone_priority',{'demo_cam':{'unknown':1}}),('encounters',{'demo_cam':'/bad'}),
                          ('encounter_seconds',60)]:
            with self.assertRaises(ValueError):validate(dict(s,**{key:value}))
            del s[key]
        validate(s)

    def test_font_independent_status_and_model_identity(self):
        a=Art('#00FFFF',0,defaults())
        a.palette={}
        icons=[]
        with patch.object(a,'label',side_effect=AssertionError('status needs font')):
            for kind in ('complete','offline','warning','spark'):
                a.im.paste('black',(0,0,128,128))
                a.icon(kind,64,24,'white')
                self.assertIsNotNone(a.im.getbbox())
                icons.append(a.im.tobytes())
        self.assertEqual(len(set(icons)),4)
        from studio.familiars import detail
        for thumb in (None,Image.new('RGBA',(110,90),'orange')):
            row=printer(1)
            row.data['thumb']=thumb
            with patch.object(a,'bottom') as bottom,patch.object(a,'top') as top:
                detail(a,row,'model')
                self.assertEqual(bottom.call_args.args[0],row.name)
                self.assertIn('preview' if thumb else 'generic',top.call_args.args[0].lower())

    def test_high_priority_arrival_replaces_only_unsent_metadata(self):
        rules=Filter(dict(sample({}),zones={'demo_cam':['entry','porch']},
                          zone_priority={'demo_cam':{'porch':70}}))
        for n in range(MAX_PENDING):rules.accept(packet(n),0,1000)
        rules.accept(packet(55,entered_zones=['porch']),1,1001)
        self.assertEqual(len(rules.pending),MAX_PENDING)
        self.assertEqual(rules.consume(lambda event:jpeg(),2,1002)[0].zones,('porch',))
        rules.expire(90,1090)
        self.assertFalse(rules.pending)
        self.assertEqual(rules.fetched,1)

    def test_separate_tracks_in_an_overlapping_zone(self):
        cfg=dict(sample({}),cameras={'demo_cam':'A','second':'B'},
                 zones={'demo_cam':['entry'],'second':['entry']},
                 encounters={'demo_cam':'drive','second':'drive'},label_cooldowns={'person':0})
        f=Filter(cfg)
        f.accept(packet(1),0,1000)
        f.consume(lambda ev:jpeg(),0,1000)
        for n in (2,3):f.accept(packet(n,camera='second'),1,1001)
        for n in (2,3):self.assertTrue(f.consume(lambda ev:jpeg(),n,1001))
        self.assertEqual(f.fetched,3)

    def test_preview_lease_restores_only_its_slot(self):
        e=Engine(defaults())
        e.cfg['timing']['rotate']=15
        e.put(game,0)
        e.put(printer(0),0)
        e.put(printer(1),0)
        first=e.layout(0)
        e.overlay.begin(*simulate(),1,18)
        picture=e.layout(1)
        slot=picture.slots.index('Home')
        self.assertNotEqual(portrait(e.layout(15)).entity,portrait(first).entity)
        back=e.layout(20)
        self.assertEqual(back.cards[slot].identity,first.cards[slot].identity)
        self.assertNotEqual(portrait(back).entity,portrait(first).entity)
        self.assertEqual(e.turn,1)
        self.assertIsNone(e.overlay.slot)

    def test_no_cooldown_on_preemption_before_ack(self):
        e=baseline()
        e.layout(0)
        receipts=[]
        e.overlay.begin(*simulate(),1,10,receipts.append)
        photo=e.layout(1)
        e.cfg['protect']=4
        restored=e.layout(2)
        self.assertNotIn('snapshot',[c.role for c in restored.cards])
        self.assertEqual(receipts,[False])
        e.acknowledge([c.ticket for c in photo.cards],3)
        self.assertEqual(receipts,[False])

    def test_fault_first_in_safe_transfer_order(self):
        from studio.device import transfer_order
        e=baseline()
        original=e.layout(0)
        e.overlay.begin(*simulate(),1)
        e.put(printer(1,'Error'),2)
        layout=e.layout(2)
        order=transfer_order([card.meaning for card in original.cards],layout.cards)
        self.assertEqual(layout.cards[order[0]].item.state,'Error')
        self.assertEqual(sorted(order),list(range(5)))

    def test_retry_exhaustion_and_new_update(self):
        f=Filter(sample({}))
        f.accept(packet(7),0,1000)
        for n in (0,2,6):
            with self.assertRaises(OSError):f.consume(lambda ev:b'bad',n,1000+n)
        self.assertEqual(f.fetched,3)
        self.assertFalse(f.seen or f.cool or f.pending)
        f.accept(packet(7,'update',snapshot=dict(frame_time=1009,score=.9)),9,1009)
        self.assertIsNotNone(f.consume(lambda ev:jpeg(),9,1009))

    def test_no_download_when_suppressed_or_expired(self):
        sub=Subscriber(sample({}))
        e=baseline()
        e.cfg['protect']=4
        e.layout(0)
        sub.rules.accept(packet(0),0,1000)
        with patch('studio.frigate.time.time',return_value=1000),patch('studio.frigate.event_image') as fetch:
            sub.pulse(e,1)
            sub.service('fixture')
            self.assertEqual(len(sub.rules.pending),1)
            e.cfg['protect']=2
            e.layout(90)
            sub.pulse(e,90)
            with patch('studio.frigate.time.time',return_value=1090):sub.service('fixture')
            fetch.assert_not_called()
        self.assertFalse(sub.rules.pending)
