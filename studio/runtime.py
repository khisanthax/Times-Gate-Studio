"""The UI thread owns the store. Workers exchange immutable snapshots via futures."""
import time, copy, os, json, re, threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .core import *
from . import kuma,familiars,bambu_ha
from .ai import HOME,signals
from .desktop import Loads,window_read,game_data
from .metrics import Monitor,sensors
from .sources import poll_printer,bridge,get,secret
from .personal import personal_source,reminders

PRINT_TYPES=[bambu_ha.TYPE,'Moonraker','Bambuddy','Printer bridge','SDCP']
PERSONAL_TYPES=['Home Assistant','Calendar','Tasks','HA Calendar','HA Weather','TickTick','Weather']

def read_source(name,s,cfg,wall):
    kind=s['type']
    if kind==kuma.TYPE:return kuma.snapshot(s)
    if kind==bambu_ha.TYPE:return bambu_ha.poll(name,s)
    if kind in PRINT_TYPES:
        source=s
        if kind=='Moonraker' and not familiars.identity(name,cfg) and name not in cfg['familiars']:
            source=dict(s,identify=True)
        return poll_printer(name,source)
    if kind in PERSONAL_TYPES:return personal_source(name,s,cfg,wall)
    cat={'AI bridge':'AI','Creative bridge':'Creation','PC bridge':'PC'}[kind]
    if 'url' not in s and Path(s['file']).stat().st_size>2000000:raise ValueError('Bridge data too large')
    status=get(s['url'],'/status',secret(name)) if 'url' in s else json.loads(Path(s['file']).read_text(encoding='utf-8-sig'))
    if 'url' not in s and 'time' not in status:status['time']=Path(s['file']).stat().st_mtime
    if 'time' in status and wall-float(status['time'])>cfg['timing']['stale'] and status['state'] not in FINAL:
        raise TimeoutError
    if not cfg['show_titles']:status.pop('project',None)
    if cat=='PC':
        keys=('CPU','GPU','RAM','CPU °C','GPU °C','Disk','Up','Down')
        return Activity(cat,name,'Monitoring',{k:status[k] for k in keys if type(status.get(k)) in (int,float)},want=1)
    result=bridge(cat,name,status)
    if 'time' in status and result.state in FINAL and wall-float(status['time'])>cfg['timing']['notice']:
        return None
    result.data['progress_src']=True
    return result

def reconcile(engine,name,source,result,now):
    key='source:'+name
    old=engine.jobs.get(key)
    if result is None:
        engine.drop(key)
        return
    x=result
    x.key=key
    if x.cat=='Printing':
        if x.state=='Unavailable' and old:
            x.data.setdefault('host',old.data.get('host'))
        if x.state=='Unavailable' and old and (old.state in ACTIVE or old.data.get('protected')):
            x.data['protected']=True
        watched=source.get('monitor_idle') or engine.cfg.get('familiar_idle') and familiars.identity(name,engine.cfg,x.data)
        if x.state in ('Completed','Canceled'):
            if old and old.state in ('Completed','Canceled') and old.until>now:return
            if not old or old.state not in ACTIVE:
                if watched:
                    x.state='Idle'
                    x.data.update(pose='Ready',progress=None,eta=None)
                else:
                    if old and old.state in ('Disconnected','Stale','Unavailable'):engine.drop(key)
                    return
        if x.state=='Idle':
            if old and old.state in ('Completed','Canceled') and old.until>now:return
            if not watched:engine.drop(key);return
            x.state='Ready'
            x.want=1
        if x.state in ('Completed','Canceled') and old:
            x.data['job']=old.data.get('job')
            if x.state=='Completed':
                x.data.update(eta=None,remaining_now=None,progress=1)
                for k in ('thumb','layers','layer','material','history','grams','host'):
                    if x.data.get(k) is None and k in old.data:x.data[k]=old.data[k]
        if x.state=='Printing' and x.data.get('eta') is not None:
            x.data['remaining_now']=x.data['eta']
        if not old:x.data['existing']=True
    if x.cat in ('AI','Creation') and x.state in FINAL:
        if not old or old.state==x.state:return
        x.note=True
    if x.cat=='Personal' and not engine.cfg['enabled'].get('Productivity',True):
        x.data.pop('rows',None)
    engine.put(x,now)

class Live(Engine):
    def __init__(self,cfg):
        super().__init__(cfg)
        self.pool=ThreadPoolExecutor(10,thread_name_prefix='read')
        self.pending={}
        self.next={}
        self.status={}
        self.started={}
        self.meter=Monitor()
        self.loads=Loads()
        self.sys={}
        self.idle=0
        self.last_reminders=set()
        self.next_clock=0
        self.schedule_due=0
        self.last_result={}
        self.disconnected={}
        self.known={}
        self.incidents={}
        self.camera_feed=None
    def shutdown(self):
        if self.camera_feed:self.camera_feed.stop.set()
        self.overlay.clear()
        self.pool.shutdown(wait=False,cancel_futures=True)
    def poll(self,name,interval,fn,now):
        if name not in self.pending and now>=self.next.get(name,0):
            self.pending[name]=self.pool.submit(fn)
            self.next[name]=now+interval
    def pulse(self,now):
        cfg=self.cfg
        # Between deadlines only completed workers and incoming Frigate events
        # can change the store. Keep the same clock, retry and per-service periods.
        if (now<min(self.next_clock,self.schedule_due) and not self.camera_feed
                and not any(f.done() for f in self.pending.values())):return
        wall=time.time()
        if now>=self.next_clock:
            self.next_clock=now+1
            self.epoch+=1
            if cfg.get('read_desktop',True):
                try:
                    (target,running),self.idle,procs=window_read(cfg)
                    self.focus(target,now,running)
                    for n in running:self.started.setdefault(n,now)
                    for n in set(self.started)-running:self.started.pop(n)
                    if self.last_fore and self.last_fore[0]=='Gaming':
                        name=self.last_fore[1]
                        self.jobs['focus'].data.update(game_data(name,self.started.get(name,now),now,self.loads,self.sys))
                    if 'focus' in self.jobs:self.jobs['focus'].data.update(self.sys)
                    self.status['Windows']='Idle' if self.idle>=cfg['timing']['idle'] else 'Connected'
                except Exception:self.status['Windows']='Unavailable'
            else:
                self.drop('focus')
                self.last_fore=None
            if cfg['enabled']['PC']:
                event=self.meter.measure(now,cfg)
                self.sys=event.data
                if self.idle>=cfg['timing']['idle'] and event.state!='Alert':
                    self.drop('pc')
                else:self.put(event,now)
                self.poll('_sensors',5,lambda:sensors(cfg.get('libre',False)),now)
            else:
                self.drop('pc')
                self.sys={}
            if cfg['enabled']['AI']:signals(self,now)
            if not cfg['enabled']['AI']:
                for k in list(self.jobs):
                    if k.startswith('ai:'):self.drop(k)
            for key,x in list(self.jobs.items()):
                if key.startswith('ai:') and x.front and self.last_fore and self.last_fore[0]=='Gaming':
                    x.front=False
                if x.cat in ('AI','Creation'):x.data.update(self.sys)
                if x.cat=='Printing' and x.state=='Printing' and x.data.get('eta') is not None:
                    x.data['remaining_now']=max(0,x.data['eta']-(now-x.seen))
            reminders(self,now,wall)
        from .frigate import TYPE as CAMERA,Subscriber
        muted=cfg['dnd'] or not cfg['enabled'].get('Home',True)
        for name,src in cfg['services'].items():
            if not src.get('enabled',False):continue
            if src['type']==CAMERA:
                if muted:
                    if self.camera_feed:
                        self.camera_feed.stop.set()
                        self.camera_feed=None
                    self.status[name]='Muted'
                else:
                    if self.camera_feed is None:
                        self.camera_feed=Subscriber(src)
                        self.camera_feed.thread.start()
                    self.camera_feed.pulse(self,now)
                    self.status[name]=self.camera_feed.status
                continue
            if src['type']==kuma.TYPE and not cfg['enabled'].get(kuma.CATEGORY,True):continue
            if src['type'] in PRINT_TYPES and not cfg['enabled']['Printing']:continue
            cat={'Creative bridge':'Creation','AI bridge':'AI','PC bridge':'PC','Home Assistant':'Home','HA Weather':'Personal'}.get(src['type'])
            if cat and not cfg['enabled'].get(cat,True) and 'source:'+name not in cfg['emergency']:continue
            period=src.get('period',5 if src['type'] in PRINT_TYPES else 60 if src['type'] in PERSONAL_TYPES else 3)
            # Objects remain a single request per cycle, regardless of animation rate.
            self.poll(name,period,lambda n=name,s=src:read_source(n,s,cfg,wall),now)
        late=False
        for name,f in list(self.pending.items()):
            if not f.done():continue
            self.pending.pop(name)
            # A worker that finished after its own next due time must be reconsidered
            # on the very next callback, just as in the original scheduler.
            late|=self.next.get(name,now)<=now
            try:
                result=f.result()
                if name=='_sensors':
                    self.meter.extra=result
                    self.status['GPU']='Connected' if 'GPU' in result else 'Unavailable'
                    self.status['CPU temperature']='Connected' if 'CPU °C' in result else 'Unavailable'
                    continue
                src=cfg['services'].get(name,{})
                if not src.get('enabled'):continue
                if src['type']==kuma.TYPE:
                    tracker=self.incidents.setdefault(name,kuma.Incidents())
                    self.status[name]=tracker.update(self,name,src,result,now)
                    self.last_result[name]=now
                    self.disconnected.pop(name,None)
                    continue
                if result and result.cat=='Home' and result.state=='Alert':
                    if self.known.get(name)==result.data['value'] and self.status.get(name)=='Connected':
                        self.status[name]='Connected'
                        self.last_result[name]=now
                        continue
                    self.known[name]=result.data['value']
                else:self.known.pop(name,None)
                self.status[name]='Connected'
                if result and result.cat=='Printing':
                    self.status[name]='Connected / '+result.state
                    if str(result.data.get('feed','')).startswith(('MMS ','Gate ')):
                        self.status[name]+=' / '+result.data['feed'].strip()[:22]
                    if result.data.get('grams') is not None:
                        self.status[name]+=' / '+str(round(result.data['grams']))+' g'
                self.last_result[name]=now
                self.disconnected.pop(name,None)
                if result and result.cat=='Home' and result.state=='Alert':
                    result.note=True
                if result and result.cat=='Personal' and src.get('type')=='Weather':
                    result.data['unit']=src.get('unit','fahrenheit')=='celsius' and 'C' or 'F'
                reconcile(self,name,src,result,now)
            except (SystemExit,Exception):
                if name=='_sensors':
                    self.meter.extra={}
                    continue
                if cfg['services'].get(name,{}).get('type')==kuma.TYPE:
                    self.status[name]='Feed offline / last state unconfirmed'
                    for event in list(self.jobs.values()):
                        if event.key.startswith('kuma:'+name+':') and not event.note and event.state!='Unconfirmed':
                            self.put(replace(event,state='Unconfirmed',priority=2),now)
                    continue
                self.status[name]='Disconnected'
                src=cfg['services'].get(name,{})
                if src.get('type') in PRINT_TYPES:
                    self.next[name]=max(self.next.get(name,0),now+45)
                key='source:'+name
                old=self.jobs.get(key)
                if not old:
                    if src.get('type') in PRINT_TYPES and (src.get('monitor_idle') or cfg.get('familiar_idle') and familiars.identity(name,cfg)):
                        self.put(Activity('Printing',name,'Disconnected',key=key,want=1),now)
                    self.known.pop(name,None)
                    continue
                if old.state=='Emergency':
                    old.data['value']='Link lost'
                    continue
                if old.cat=='Printing' and (old.state in ACTIVE or old.data.get('protected')):
                    self.put(Activity('Printing',name,'Disconnected',dict(protected=True,pose='Offline',host=old.data.get('host')),key=key),now)
                elif old.cat=='Printing' and (src.get('monitor_idle') or cfg.get('familiar_idle') and familiars.identity(name,cfg,old.data)):
                    self.put(Activity('Printing',name,'Disconnected',dict(pose='Offline',host=old.data.get('host')),key=key,want=1),now)
                elif not old.until:
                    self.put(Activity(old.cat,old.name,'Stale',key=key,want=1,until=now+cfg['timing']['stale']),now)
        self.schedule_due=now if late else min((t for name,t in self.next.items() if name not in self.pending and t>now),
                              default=self.next_clock)
        for key,x in list(self.jobs.items()):
            if key.startswith('source:') and x.state not in ('Stale','Disconnected','Emergency') and not x.until:
                s=cfg['services'].get(key[7:],{})
                boundary=x.seen+max(cfg['timing']['stale'],2*s.get('period',60))
                if now<=boundary:self.schedule_due=min(self.schedule_due,boundary)
                if now>boundary:
                    self.put(Activity(x.cat,x.name,'Stale',dict(protected=x.cat=='Printing' and x.state in ACTIVE),key=key,want=1),now)

