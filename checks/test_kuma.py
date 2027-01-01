"""Offline Kuma integration tests. No host, network or monitor changes."""
import json
import time
import unittest
from unittest.mock import patch,Mock
from concurrent.futures import Future
from studio.kuma import *
from studio.config import check,defaults,read
from studio.core import Engine
from studio.runtime import Live
from studio.hud import render
from studio.sim import game,error,printer


def fixture(**kw):
    return dict(dict(type=TYPE,mode='metrics',url='http://127.0.0.1:3001',period=60,
                     enabled=True,monitors=['*'],groups={'Storage':['1','2']}),**kw)


class Adapters(unittest.TestCase):
    def test_series(self):
        rows=metrics(b'# monitor\nmonitor_status{monitor_id="2",monitor_name="NAS",monitor_url="secret"} 0\nmonitor_status{monitor_id="3",monitor_name="DB"} 3.0 123')
        self.assertEqual(rows['2'].status,0)
        self.assertEqual(rows['3'].status,3)
        self.assertNotIn('secret',str(rows))
        with self.assertRaises(ValueError):metrics(b'monitor_status{monitor_id="1",monitor_name="X"} NaN')

    def test_private_key_endpoint(self):
        with patch('studio.kuma.secret',return_value='sample'),patch('studio.kuma.get') as api:
            api.return_value=b'monitor_status{monitor_id="9",monitor_name="X"} 1'
            self.assertEqual(snapshot(fixture())['9'].status,1)
            self.assertEqual(api.call_args.args[1:],('/metrics','OnNhbXBsZQ==','Basic',True))
            api.return_value=b''
            with self.assertRaises(ConnectionError):snapshot(fixture())

    def test_page(self):
        page={'publicGroupList':[dict(id=8,monitorList=[dict(id=8,name='Host')])]}
        beats={'8':[dict(status=1),dict(status=0,time='2000-01-01T00:01:00Z'),
                    dict(status=0,time='2000-01-01T00:02:00Z')]}
        rows=public_page(page,beats,946684980)
        self.assertEqual(rows['8'],Reading('Host',0,120,'8'))
        self.assertEqual(public_page(page,{},0)['8'].status,-1)

    def test_read_only(self):
        src=dict(type=TYPE,mode='guest',period=60,via='gateway',node='host',vm=123,
                 container='kuma',monitors=['*'])
        with patch('studio.kuma.subprocess.run') as run:
            run.return_value.stdout=json.dumps({'exitcode':0,'out-data':'[]'}).encode()
            self.assertEqual(snapshot(src),{})
            command=run.call_args.args[0]
            self.assertIn('BatchMode=yes',command)
            self.assertIn('StrictHostKeyChecking=yes',command)
            self.assertIn('SELECT m.id',command[-1])
            self.assertNotIn('shell',run.call_args.kwargs)
            for k,v in [('via','-F'),('node','other;halt'),('container','kuma && exit'),('vm','101'),('period',5)]:
                with self.assertRaises(ValueError):snapshot(dict(src,**{k:v}))
            self.assertEqual(run.call_count,1)
        self.assertFalse(re.search(r'\b(INSERT|REPLACE|DELETE|ALTER|UPDATE|ATTACH|PRAGMA)\b',QUERY,re.I))

    def test_stale(self):
        row=dict(id=1,name='X',parent=None,status=0,age=300,ttl=240,elapsed=930)
        self.assertEqual(database([row])['1'].status,-1)
        self.assertEqual(database([dict(row,age=45)])['1'].elapsed,930)

    def test_profile_migration(self):
        c=defaults()
        for k in ('requests','colors','enabled'):c[k].pop(CATEGORY)
        check(c)
        self.assertEqual(c['requests'][CATEGORY],1)
        self.assertTrue(c['enabled'][CATEGORY])
        for src in [fixture(monitors=['1',2]),fixture(groups={'A':['1'],'B':['1']}),
                    fixture(token='dummy'),fixture(enabled=1),fixture(mode='page',slug='../')]:
            with self.assertRaises(ValueError):validate(src)


class IncidentsTest(unittest.TestCase):
    def setUp(self):
        self.cfg=defaults()
        self.e=Engine(self.cfg)
        self.tracker=Incidents()
        self.src=fixture()
        self.key='kuma:LAN:Storage'

    def update(self,states,now):
        rows={str(i+1):Reading('M'+str(i+1),s) for i,s in enumerate(states)}
        self.tracker.update(self.e,'LAN',self.src,rows,now)
        return self.e.jobs.get(self.key)

    def test_group_changes_and_elapsed(self):
        self.assertIsNone(self.update([1,1],1))
        x=self.update([0,0],10)
        self.assertEqual(x.data['count'],2)
        self.assertEqual(len(self.e.jobs),1)
        self.update([0,0],70)
        self.assertEqual(len(self.e.history),1)
        x=self.update([1,0],130)
        self.assertEqual((x.state,x.data['recovered'],x.data['count']),('Outage',1,1))
        self.assertEqual(x.data['start'],10)
        x=self.update([1,1],190)
        self.assertEqual(x.state,'Recovered')
        self.assertEqual(x.data['duration'],180)
        self.assertIn('03:00',summary(x,191))
        self.assertIn(CATEGORY,self.e.layout(191).slots)
        self.assertNotIn(CATEGORY,self.e.layout(x.until+5).slots)
        self.assertIsNone(self.update([1,1],250))

    def test_group_clock_until_last_recovery(self):
        self.update([0,1],1)
        self.update([0,0],61)
        self.assertEqual(self.update([1,0],121).data['start'],1)
        self.assertEqual(self.update([1,1],181).data['duration'],180)
        self.assertEqual(self.update([0,1],301).data['start'],301)

    def test_filter_and_maintenance(self):
        self.src.update(monitors=['1','2'],muted=['2'])
        self.assertIsNone(self.update([2,0,0],1))
        self.assertIsNone(self.update([3,0,0],2))
        self.assertEqual(self.update([0,0,0],60).data['count'],1)
        self.assertIsNone(self.update([3,0,0],120))
        self.assertIsNone(self.update([1,0,0],180))
        self.assertFalse(any(r[-1].startswith('Recovered') for r in self.e.history))

    def test_recovered_requires_confirmation(self):
        self.update([0],5)
        self.assertEqual(self.update([2],8).state,'Outage')
        self.assertEqual(self.update([-1],15).state,'Unconfirmed')
        self.assertEqual(self.update([0],23).data['start'],5)
        self.assertIsNone(self.update([],40))
        self.assertIsNone(self.update([1],61))

    def test_no_double_count_and_clock(self):
        self.tracker.update(self.e,'LAN',self.src,{'1':Reading('DNS',0,111)},50)
        x=self.update([0],80)
        self.assertEqual(summary(x,80),'1 Outage / 02:21')
        self.assertEqual(self.update([1],81).data['duration'],142)
        self.assertEqual(span(91200),'1d 1h')

    def test_monitor_groups(self):
        self.update([0,0,0,0,0],0)
        self.assertEqual(len(self.e.jobs),4)
        for t in (1,60,120,150):
            layout=self.e.layout(t)
            self.assertEqual(layout.slots.count(CATEGORY),1)
            self.assertEqual(len(render(layout,self.cfg,t)),5)
        self.cfg['dnd']=True
        self.assertNotIn(CATEGORY,self.e.layout(180).slots)

    def test_reserved_layouts(self):
        for g in range(2,5):
            for p in range(1,4):
                if g+p>5:continue
                cfg=defaults()
                cfg.update(protect=g,print_min=p)
                e=Engine(cfg)
                e.put(game,0)
                e.put(error,0)
                t=Incidents()
                for at,value in [(4,0),(64,1),(124,0)]:
                    t.update(e,'LAN',self.src,{'1':Reading('A',value)},at)
                    out=e.layout(at)
                    self.assertEqual(len(out.slots),5)
                    self.assertFalse(out.override)
                    self.assertGreaterEqual(out.slots.count('Gaming'),g)
                    self.assertGreaterEqual(out.slots.count('Printing'),p)
                    if p+g==5:self.assertNotIn(CATEGORY,out.slots)
                    else:self.assertIn(CATEGORY,out.slots)

    def test_before_and_after(self):
        self.e.put(game,1)
        self.e.put(printer(0),1)
        self.update([0,0],5)
        self.cfg['emergency']=['safety']
        self.e.put(Activity('Home','Safety','Emergency',key='safety'),6)
        self.assertTrue(self.e.layout(6).override)
        self.e.drop('safety')
        self.assertIn(CATEGORY,self.e.layout(8).slots)
        self.update([1,1],66)
        self.cfg['automatic']=False
        self.cfg['manual']=['Personal']*5
        self.assertNotIn(CATEGORY,self.e.layout(67).slots)
        self.cfg['manual'][4]=CATEGORY
        self.assertEqual(len(render(self.e.layout(81),self.cfg,81)),5)

    def test_worker_failure_and_reconnect(self):
        c=defaults()
        c['services']={'LAN':self.src}
        live=Live(c)
        live.next_clock=1e8
        try:
            for t,resp,expected in [(0,0,'Outage'),(60,None,'Unconfirmed'),(120,1,'Recovered')]:
                f=Future()
                if resp is None:f.set_exception(RuntimeError('private'))
                else:f.set_result({'1':Reading('A',resp)})
                live.pending['LAN']=f
                live.next['LAN']=t+60
                live.pulse(t)
                self.assertNotIn('private',str(live.status))
                self.assertEqual(live.jobs[self.key].state,expected)
                self.assertEqual(len(render(live.layout(t),c,t)),5)
        finally:live.shutdown()

