"""Deterministic hot-path tests. No network, sensors, display, registry or active profile."""
from dataclasses import replace
import io
from unittest import TestCase
from unittest.mock import patch
from PIL import Image
from studio import output, hud, familiars as fam
from studio.panel_cache import PanelCache
from studio.core import Engine,defaults,Activity
from studio.sim import printer,scenario,cases,game,fire
from studio.frigate import simulate


def plan(n=1):
    e=Engine(defaults())
    e.cfg.update(familiar_live=True,familiar_fps=12,interval=24)
    for j in range(n):e.put(printer(j),0)
    return e


def fleet():
    e=scenario(next(n for n in cases if n.startswith('Familiars') and n.endswith('Fleet')))
    e.cfg.update(familiar_live=True,familiar_fps=12)
    return e


def data_change(l,i,**updates):
    cards=list(l.cards)
    c=cards[i]
    cards[i]=replace(c,item=replace(c.item,data=dict(c.item.data,**updates)))
    return replace(l,cards=tuple(cards))


class Frames(TestCase):
    def test_28_paints_one_familiar_without_discarded_details(self):
        e=plan()
        layout=e.layout(0)
        self.assertEqual([c.role for c in layout.cards],['portrait','job','thermal','model','material'])
        cache=PanelCache()
        with patch.object(hud,'render_panel',wraps=hud.render_panel) as draw:
            a=output.payload(layout,e.cfg,0,12,cache=cache)
            self.assertEqual(draw.call_count,28)
            b=output.payload(layout,e.cfg,1,12,cache=cache)
            self.assertEqual(draw.call_count,28)
            self.assertEqual(a,b)
            self.assertEqual(cache.stats['gif_hits'],5)
            self.assertEqual([len(m) for m in cache.images],[1]*5)
        for k,raw in enumerate(a[0]):
            with Image.open(io.BytesIO(raw)) as img:
                self.assertEqual(img.size,(128,128))
                self.assertEqual(img.n_frames,1 if k else 24)
                if k:continue
                delays=[]
                for i in range(24):
                    img.seek(i)
                    delays.append(img.info['duration'])
                self.assertEqual(sum(delays),2000)
                self.assertEqual(delays,output.frame_delays(12))

    def test_recovery_before_render_and_encode(self):
        e=fleet()
        for prior,limit,expected in [((),0,()),((),1,(0,)),((4,),2,(0,4)),((0,3,2),2,(0,3))]:
            c=PanelCache()
            cfg=dict(e.cfg,_trial=(prior,limit))
            gifs=output.payload(e.layout(0),cfg,0,12,cache=c)[0]
            self.assertEqual(output.moving_panels(gifs),expected)
            self.assertEqual(c.stats['image_misses'],5+23*len(expected))
            self.assertEqual(c.stats['gif_misses'],5)

    def test_telemetry_and_palette_scope(self):
        e=plan()
        l=e.layout(0)
        c=PanelCache()
        def encode(l,**cfg):
            return output.payload(l,dict(e.cfg,**cfg),0,12,cache=c)[0]
        first=encode(l)
        i=next(j for j,x in enumerate(l.cards) if x.role=='thermal')
        second=encode(data_change(l,i,nozzle=247))
        self.assertEqual([k for k in range(5) if first[k]!=second[k]],[i])
        self.assertEqual(c.stats['gif_hits'],4)
        p=next(j for j,x in enumerate(l.cards) if x.role=='portrait')
        self.assertNotEqual(encode(data_change(l,p,progress=0))[p],first[p])
        self.assertNotEqual(encode(data_change(l,p,pose='Error'))[p],first[p])
        third=encode(l,theme='Quiet')
        self.assertFalse(output.moving_panels(third))
        self.assertEqual(encode(l),first)
        old=c.stats['gif_misses']
        encode(l,brightness=30)
        self.assertEqual(c.stats['gif_misses'],old+5)
        self.assertEqual(encode(l),first)
        self.assertEqual(len(c.encoded),5)

    def test_clock_and_deadlines(self):
        e=Engine(defaults())
        e.cfg['intensity']=0
        view=replace(e.layout(0),wall=1800000000)
        c=PanelCache()
        a=output.payload(view,e.cfg,0,12,cache=c)[0]
        b=output.payload(replace(view,wall=view.wall+.8),e.cfg,.8,12,cache=c)[0]
        self.assertEqual(c.stats['gif_hits'],5)
        self.assertEqual(a,b)
        d=output.payload(replace(view,wall=view.wall+20),e.cfg,20,12,cache=c)[0]
        diff=[x.role for x,old,new in zip(view.cards,b,d) if old!=new]
        self.assertIn('Clock',diff)
        self.assertGreaterEqual(c.stats['gif_hits'],9)

    def test_slot_aliases_and_immutable_thumbnails(self):
        e=plan()
        a=e.layout(0)
        i=next(j for j,v in enumerate(a.cards) if v.role=='model')
        pic=Image.new('RGBA',(80,66),'blue')
        c=PanelCache()
        first=output.payload(data_change(a,i,thumb=pic),e.cfg,0,12,cache=c)[0]
        pic.paste('red',(0,0,80,66))
        changed=output.payload(data_change(a,i,thumb=pic),e.cfg,0,12,cache=c)[0]
        self.assertNotEqual(first[i],changed[i])
        self.assertEqual(len([j for j in range(5) if first[j]!=changed[j]]),1)
        moved=replace(a,cards=tuple(reversed(a.cards)),slots=tuple(reversed(a.slots)))
        self.assertEqual(output.payload(moved,e.cfg,0,12,cache=c)[0],
                         list(reversed(output.payload(a,e.cfg,0,12)[0])))

    def test_snapshot_does_not_enter_motion_or_resurrect(self):
        e=plan()
        e.put(game,0)
        e.layout(0)
        e.overlay.begin(*simulate(),1,10)
        l=e.layout(1)
        c=PanelCache()
        slot=next(i for i,x in enumerate(l.cards) if x.role=='snapshot')
        shot=output.payload(l,e.cfg,1,12,cache=c)[0]
        self.assertEqual(Image.open(io.BytesIO(shot[slot])).n_frames,1)
        e.put(printer(1,'Error'),2)
        e.layout(2)
        back=e.layout(12)
        self.assertNotIn('snapshot',[x.role for x in back.cards])
        self.assertNotEqual(output.payload(back,e.cfg,12,12,cache=c)[0][slot],shot[slot])
        self.assertEqual(back.slots.count('Printing'),1)
        self.assertGreaterEqual(back.slots.count('Gaming'),2)

    def test_preview_lru_and_content_isolation(self):
        c=PanelCache(preview=True)
        e=plan()
        l=e.layout(0)
        c.prepare(l,e.cfg,0)
        for j in range(50):c.picture(l,e.cfg,0,0,j/50)
        self.assertEqual(len(c.images[0]),24)
        c.prepare(l,e.cfg,1)
        self.assertEqual(c.picture(l,e.cfg,1,0,49/50).tobytes(),hud.render(l,e.cfg,1,49/50)[0].tobytes())
        self.assertTrue(c.stats['image_hits'])
        c.clear()
        self.assertFalse(any(c.images) or any(c.encoded))

    def test_countdown_palette_and_pack_change(self):
        e=plan()
        p=e.layout(1)
        idx=next(i for i,c in enumerate(p.cards) if c.role=='portrait')
        cache=PanelCache()
        def stamp(eta):
            cache.prepare(data_change(p,idx,remaining_now=eta),e.cfg,1)
            return cache.keys[idx]
        self.assertEqual(stamp(120),stamp(119))
        self.assertNotEqual(stamp(120),stamp(121))
        key=stamp(120)
        e.cfg['colors'][p.cards[idx].item.name]='#FF25AC'
        self.assertNotEqual(key,stamp(120))
        old=stamp(120)
        with patch.object(fam,'asset_version',return_value=('changed',)):
            self.assertNotEqual(old,stamp(120))
        fam.ensure_assets(fam.asset_version(tuple(e.cfg['familiars'].values())))


class Backlog(TestCase):
    def setUp(self):
        self.e=Engine(defaults())
        self.e.output_mode(True)

    def notify(self,j,t,name=None,cat='Productivity',state='Due'):
        self.e.put(Activity(cat,'Reminder',state,dict(event_id=j),key=name or 'notice:'+str(j),note=True),t)

    def test_bounded_reconnect_queue_and_late_receipts(self):
        e=self.e
        e.layout(0)
        for i in range(500):self.notify(i,0)
        self.assertLessEqual(len(e.tickets),e.NOTICE_LIMIT)
        self.assertLessEqual(len(e.jobs),e.NOTICE_LIMIT)
        old=next(iter(e.tickets))
        e.output_mode(False)
        e.output_mode(True)
        e.layout(1)
        self.assertEqual(len(e.tickets),e.RECONNECT_LIMIT)
        self.assertNotIn(old,e.tickets)
        e.acknowledge([old],2)
        self.assertFalse(e.received)
        e.layout(181)
        self.assertFalse(e.tickets or e.received or e.jobs)

    def test_reading_window_survives_pressure(self):
        e=self.e
        self.notify(1,0)
        first=next(iter(e.tickets))
        e.acknowledge([first],179)
        for i in range(2,90):self.notify(i,180)
        self.assertIn(first,e.received)
        self.assertIn(first,e.tickets)
        e.layout(189)
        self.assertNotIn(first,e.tickets)

    def test_repeated_input_and_late_ack(self):
        e=self.e
        self.notify(1,0,'focus')
        token=e.serial
        for t in range(40):self.notify(1,t,'focus')
        self.assertEqual(len(e.tickets),1)
        self.assertEqual(e.serial,token)
        self.notify(2,50,'focus')
        e.acknowledge([token],60)
        self.assertNotIn(e.serial,e.received)
        self.assertIn(e.serial,e.tickets)

    def test_alarms_and_faults_over_backlog(self):
        e=self.e
        e.cfg['emergency']=[fire.key]
        e.put(game,0)
        e.put(printer(0,'Error'),0)
        self.notify(123,0,cat='Home',state='Alert')
        for i in range(120):self.notify(i,1)
        e.put(fire,2)
        self.assertTrue(e.layout(2).override)
        e.drop(fire.key)
        layout=e.layout(301)
        self.assertGreaterEqual(layout.slots.count('Gaming'),2)
        self.assertEqual(next(v for v in layout.cards if v.cat=='Printing').item.state,'Error')

    def test_expired_ack_and_still_pending_occurrences(self):
        e=self.e
        self.notify(4,0)
        a=e.serial
        e.layout(1)
        e.acknowledge([a],175)
        deadline=e.tickets[a].until
        e.output_mode(False)
        e.output_mode(True)
        e.layout(181)
        self.assertEqual(e.tickets[a].until,deadline)
        self.assertEqual(e.received[a],175)
        e.acknowledge([a],182)
        self.assertEqual(e.tickets[a].until,deadline)
        e.layout(deadline)
        self.assertNotIn(a,e.tickets)

    def test_pending_same_poll_does_not_keep_expired_work(self):
        e=self.e
        e.layout(0)
        self.notify(11,0)
        for j in range(1,180):self.notify(11,j)
        e.layout(180)
        self.assertFalse(e.tickets)

    def test_old_outage_does_not_age_new_banner(self):
        e=self.e
        e.put(Activity('Infrastructure','Queue','Outage',dict(count=1),key='svc'),0)
        e.put(Activity('Infrastructure','Queue','Outage',dict(count=1,recovered=1),key='svc'),240)
        self.assertIn(e.serial,e.tickets)
        e.layout(241)
        self.assertIn(e.serial,e.tickets)
        e.layout(421)
        self.assertFalse(e.tickets)
        self.assertEqual(e.jobs['svc'].state,'Outage')
        self.assertNotIn('_ticket',e.jobs['svc'].data)

    def test_reconnect_expiry_protected_priority_and_dnd(self):
        e=self.e
        self.notify(0,0,cat='Home',state='Alert')
        for n in range(24):self.notify(n+1,2)
        e.put(Activity('Home','Priority','Critical',priority=5,note=True,key='safety'),4)
        e.layout(230)
        self.assertEqual([x.key for x in e.tickets.values()],['safety'])
        e.cfg['dnd']=True
        e.layout(232)
        self.assertFalse(e.tickets)


class SchedulerAndReuse(TestCase):
    def test_coalesced_provider_deadlines_and_late_future(self):
        from studio import runtime
        from concurrent.futures import Future
        from unittest.mock import Mock
        cfg=defaults()
        cfg.update(read_desktop=False)
        cfg['enabled'].update(PC=False,AI=False)
        cfg['services']['printer']=dict(type='Moonraker',enabled=True,period=5)
        eng=runtime.Live(cfg)
        eng.pool.shutdown()
        eng.pool=Mock()
        f=Future()
        eng.pool.submit.return_value=f
        with patch.object(runtime,'reminders'):
            for i in range(142):eng.pulse(i/20)
            self.assertEqual(eng.pool.submit.call_count,1)
            f.set_result(printer(0))
            eng.pulse(7.1)
            self.assertFalse(eng.pending)
            eng.pulse(7.15)
            self.assertEqual(eng.pool.submit.call_count,2)
            self.assertAlmostEqual(eng.next['printer'],12.15)

    def test_value_only_update_changes_eligible_pixels_without_a_move(self):
        e=plan()
        c=PanelCache()
        for z in (game,printer(1)):e.put(z,0)
        first=e.layout(0)
        old=[card.identity for card in first.cards]
        a=output.payload(first,e.cfg,0,12,cache=c)[0]
        index=first.slots.index('Printing')
        for n in (0,1):
            row=printer(n)
            row.data['progress']=.79
            e.put(row,1)
        second=e.layout(1)
        self.assertEqual(old,[card.identity for card in second.cards])
        b=output.payload(second,e.cfg,1,12,cache=c)[0]
        self.assertNotEqual(a[index],b[index])
        self.assertEqual([a[k] for k in range(5) if k!=index],[b[k] for k in range(5) if k!=index])

    def test_widgets_invalidate_time_without_unrelated_rotation(self):
        from studio.panel_cache import timing
        e=plan()
        c=e.layout(1)
        activity=Activity('Creation','Editor','Rendering',{'start':1.25})
        a=replace(c.cards[0],cat=activity.cat,role='duration',item=activity)
        self.assertEqual(timing(a,c,2.26),timing(a,c,2.99))
        self.assertNotEqual(timing(a,c,2.26),timing(a,c,3.26))
        activity=Activity('Printing','Demo','Printing',dict(ams_humidity=18,ams_temp=31))
        a=replace(a,cat='Printing',role='material',item=activity)
        self.assertNotEqual(timing(a,c,4.99),timing(a,c,5))

    def test_input_snapshot_detaches_mutations(self):
        e=plan()
        shot=e.layout(1)
        baseline=output.payload(shot,e.cfg,1,12)[0]
        src=next(j for j in e.jobs.values() if j.cat=='Printing')
        src.data['progress']=.05
        src.data['history'].append(120)
        self.assertEqual(output.payload(shot,e.cfg,1,12)[0],baseline)
        self.assertNotEqual(output.payload(e.layout(2),e.cfg,2,12)[0],baseline)

    def test_full_cache_invalidation_across_static_role_and_recovery(self):
        e=fleet()
        layout=e.layout(0)
        cache=PanelCache()
        first=output.payload(layout,e.cfg,0,12,cache=cache)[0]
        quiet=output.payload(layout,dict(e.cfg,intensity=0),0,12,cache=cache)[0]
        self.assertEqual(output.moving_panels(quiet),())
        c=output.payload(layout,dict(e.cfg,_trial=((4,),2)),0,12,cache=cache)[0]
        self.assertEqual(output.moving_panels(c),(0,4))
        self.assertEqual([v==first[i] for i,v in enumerate(c)],[True,False,False,False,True])
        self.assertEqual(output.payload(layout,e.cfg,0,12,cache=cache)[0],first)
        self.assertLessEqual(sum(len(v[1]) for v in cache.encoded if v),5*1024*1024)

class VisualKeys(TestCase):
    def test_model_telemetry_does_not_move_its_panel(self):
        e=plan()
        c=PanelCache()
        first=e.layout(0)
        i=next(j for j,p in enumerate(first.cards) if p.role=='model')
        old=output.payload(first,e.cfg,0,11,cache=c)[0]
        new=printer(0)
        new.data.update(eta=1350,progress=.71,nozzle=205)
        e.put(new,.5)
        current=e.layout(.5)
        self.assertEqual([p.identity for p in current.cards],[p.identity for p in first.cards])
        self.assertEqual(output.payload(current,e.cfg,.5,11,cache=c)[0][i],old[i])
        self.assertGreaterEqual(c.stats['gif_hits'],2)
        self.assertEqual(c.stats['gif_misses']+c.stats['gif_hits'],10)

    def test_single_slot_update_invalidates_on_same_role_source_change(self):
        e=plan()
        e.put(game,0)
        e.put(printer(1),0)
        c=PanelCache()
        a=e.layout(0)
        b=e.layout(15)
        i=a.slots.index('Printing')
        self.assertEqual(i,b.slots.index('Printing'))
        self.assertNotEqual(a.cards[i].identity,b.cards[i].identity)
        raw=output.payload(a,e.cfg,0,12,cache=c)[0]
        other=output.payload(b,e.cfg,15,12,cache=c)[0]
        self.assertNotEqual(raw[i],other[i])
        self.assertEqual(other,output.payload(b,e.cfg,15,12)[0])
        self.assertEqual(output.payload(a,e.cfg,0,12,cache=c)[0],raw)

    def test_unchanged_pixels_do_not_replace_current_plan_receipts(self):
        from studio.device import Link
        e=Engine(defaults())
        e.output_mode(True)
        e.put(Activity('Home','Visitor','Due',note=True,key='ring'),1)
        layout=e.layout(1)
        token=e.serial
        cache=PanelCache()
        output.payload(layout,e.cfg,1,12,cache=cache)
        e.drop('ring')
        e.put(Activity('Home','Visitor','Due',dict(event_id='second'),note=True,key='next'),5)
        link=Link(testing=True)
        rev=link.generation
        link.receipt(rev,layout.cards)
        link.invalidate()
        link.drain(e)
        self.assertFalse(e.received)
        layout=e.layout(7)
        output.payload(layout,e.cfg,7,12,cache=cache)
        self.assertFalse(e.received)
        self.assertTrue(cache.stats['gif_hits'])
        link.receipt(link.generation,layout.cards)
        link.drain(e)
        self.assertIn(token,e.received)
        self.assertNotIn(e.serial,e.received)

    def test_profile_and_card_key_changes(self):
        e=Engine(defaults())
        e.cfg['profile']['Sample']='Example'
        e.cfg['widgets']=['Sample']
        l=e.layout(0)
        i=next(j for j,c in enumerate(l.cards) if c.role=='Sample')
        cache=PanelCache()
        a=output.payload(l,e.cfg,0,12,cache=cache)[0]
        e.cfg['profile']['Sample']='Updated'
        b=output.payload(l,e.cfg,0,12,cache=cache)[0]
        self.assertNotEqual(b[i],a[i])
        self.assertEqual(cache.stats['gif_hits'],4)
        e.cfg['intensity']=0
        c=output.payload(l,e.cfg,0,12,cache=cache)[0]
        self.assertFalse(output.moving_panels(c))
        self.assertEqual(cache.stats['gif_misses'],11)

    def test_preview_content_bound_after_many_replacements(self):
        e=plan()
        pics=PanelCache(preview=True)
        board=e.layout(0)
        for index in range(250):
            layout=data_change(board,0,progress=index/250)
            pics.prepare(layout,e.cfg,index)
            pics.picture(layout,e.cfg,index,0,0)
        self.assertLessEqual(sum(len(fr) for fr in pics.images),5)
        self.assertTrue(all(len(v)<=128*128*3 for p in pics.images for v in p.values()))

    def test_warm_output_equals_cold_for_steady_and_rotating_scenes(self):
        cache=PanelCache()
        for tag in ('Idle','Print farm','Game begins','Fault during game','Creative work','Network outage'):
            e=scenario(tag)
            e.cfg['intensity']=0
            for t in (0,10,15,30,60,91):
                l=replace(e.layout(t),wall=1760000000+t)
                warm=output.payload(l,e.cfg,t,12,cache=cache)
                self.assertEqual(warm,output.payload(l,e.cfg,t,12))
                self.assertEqual(len(set(c.meaning for c in l.cards)),5)
