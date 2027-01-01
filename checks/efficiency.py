"""Offline 0.11.2 comparison driver. Run against either checkout using stdin."""
import os,sys
if os.getenv('QT_QPA_PLATFORM')!='offscreen' or '0112' not in os.environ.get('LOCALAPPDATA',''):
    raise SystemExit('Use isolated QA profile')
from dataclasses import replace
import time,hashlib,json,gc,statistics,platform,cProfile,pstats
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio import output,hud,sim,bambu_ha as ha
from studio.core import defaults,Engine,Activity
from studio.frigate import simulate
import psutil

proc=psutil.Process()
clock=0
def stats():
    m=proc.memory_info()
    return [round(m.rss/1048576,2),round(m.peak_wset/1048576,2),proc.num_threads()]

def fixture(tag):
    e=Engine(defaults())
    e.cfg.update(familiar_live=True,familiar_idle=True,interval=24)
    if tag in ('one','gaming','photo','minimized'):e.put(sim.printer(0),0)
    if tag in ('five','recovery','long'):
        e=sim.scenario(next(x for x in sim.cases if x.startswith('Familiars') and x.endswith('Fleet')))
        e.cfg.update(familiar_live=True,interval=24)
    if tag in ('gaming','photo'):e.put(sim.game,0)
    if tag=='photo':
        e.layout(0)
        e.overlay.begin(*simulate(),0,45)
    return e

def bprobe():
    s=ha.template({})
    s.update(enabled=True,url='http://127.0.0.1:8123')
    for k in ha.FIELDS:s['entities'][k]=('binary_sensor.' if k in ha.BINARY else 'sensor.')+'test_'+k
    calls=[]
    def read(host,path,key):
        key=path.rsplit('/',1)[-1]
        calls.append(key)
        state='on' if key.endswith('online') else 'running' if key.endswith('print_status') else 'off' if key.startswith('binary_sensor.') else '30'
        return dict(entity_id=key,state=state,attributes={})
    begin=time.process_time()
    with patch.object(ha,'secret',new=lambda _: 'fixture'),patch.object(ha,'get',new=read):
        for i in range(20):ha.poll('Test',s)
    return [len(calls),len(set(calls)),round(1000*(time.process_time()-begin),3),s['period']]

def run(tag,folder):
    global clock
    from PySide6.QtWidgets import QApplication
    from studio import ui
    qt=QApplication.instance() or QApplication([])
    win=ui.Studio(testing=True)
    win.timer.stop()
    win.show()
    qt.processEvents()
    if tag=='minimized':win.showMinimized();qt.processEvents()
    e=fixture(tag)
    win.engine=e
    win.now=lambda:clock
    win.last_frame=-1
    cfg=e.cfg
    cfg['timing']['rotate']=24
    if tag=='long':e.output_mode(True)
    counts=Counter()
    enc_time=[0.]
    old_art=hud.Art.__init__
    def art(*args):
        counts['paint']+=1
        return old_art(*args)
    hud.Art.__init__=art
    def timer(fn):
        def measured(frames,*args):
            t=time.perf_counter()
            data=fn(frames,*args)
            enc_time[0]+=time.perf_counter()-t
            counts['encoded']+=1
            return data
        return measured
    output.encode=timer(output.encode)
    output.full_gif=timer(output.full_gif)
    old_layout=e.layout
    def layout(now):
        counts['layouts']+=1
        return old_layout(now)
    e.layout=layout
    cache=output.PanelCache() if hasattr(output,'PanelCache') else None
    def batch(now,cfg):
        plan=replace(e.layout(now),wall=1798761600+now)
        opts={} if not cache else dict(cache=cache)
        frames,_,_=output.payload(plan,cfg,now,12,**opts)
        return plan,frames
    with patch('time.time',new=lambda:1798761600+clock):
        initial=stats()
        batch(0,cfg)
        win.paint_frame()
        qt.processEvents()
        if cache:
            cache.clear()
            win.preview.stats=Counter()
        gc.collect()
        counts.clear()
        enc_time[0]=0
        last=[None]*5
        points=[]
        identities=[]
        start=time.perf_counter()
        cpu=time.process_time()
        digest=hashlib.sha256()
        snapshots=[]
        thread_times={r.id:r.user_time+r.system_time for r in proc.threads()}
        steps=32 if tag=='long' else 6
        for i in range(steps):
            clock=i*24
            if tag=='long':
                if i%8==0:last=[None]*5
                if i%8==1:e.output_mode(False)
                if i%8==3:e.output_mode(True)
                for j in range(10):
                    e.put(Activity('Productivity','Reminder','Due',dict(event_id=str(i*10+j)),note=True,key='task:'+str(i*10+j)),clock)
            if tag=='recovery':
                options=dict(cfg,intensity=0) if i==0 else dict(cfg,_trial=(tuple(range(i-1)),i)) if i<5 else cfg
            else:options=cfg
            before=counts.copy()
            plan,data=batch(clock,options)
            identities.append([c.identity for c in plan.cards])
            counts['device_paints']+=counts['paint']-before['paint']
            if tag=='long' and e.physical:e.acknowledge([c.ticket for c in plan.cards],clock+1)
            for j,raw in enumerate(data):
                if last[j]!=raw:counts['pulls']+=1
                last[j]=raw
                digest.update(raw)
            if i==0:
                counts['cold']=counts['device_paints']
                snapshots=[(x.cat,x.role) for x in plan.cards]
            # Same 20 Hz callback stream and four seconds of UI activity per refresh.
            for j in range(80):
                clock=24*i+j/20
                win.paint_frame()
                qt.processEvents()
            points.append(stats())
        cpu=time.process_time()-cpu
        wall=time.perf_counter()-start
        busy=sum(t.user_time+t.system_time-thread_times.get(t.id,0)>.01 for t in proc.threads())
        row=dict(counts,seconds=round(wall,4),cpu_ms=round(cpu*1000,1),core_pct=round(100*cpu/wall,2),
                 gif_ms=round(1000*enc_time[0],1),rss=statistics.median(p[0] for p in points[steps//2:]),
                 peak=points[-1][1],end=points[-1][0],start=initial[0],threads=max(p[2] for p in points),
                 active_threads=busy,sha=digest.hexdigest(),labels=identities,cards=snapshots,queued=len(e.tickets),cycles=steps,
                 hits=cache.stats if cache else {},preview=dict(win.preview.stats) if cache else {},samples=points)
        print(tag,{k:v for k,v in row.items() if k not in ('sha','cards','labels','samples','preview')},flush=True)
        if tag=='one':print(snapshots,flush=True)
        folder.joinpath(tag+'.json').write_text(json.dumps(row))
    win.quit()

def profile(folder):
    from PySide6.QtWidgets import QApplication
    from studio import ui
    qt=QApplication([])
    w=ui.Studio(testing=True)
    w.timer.stop()
    w.show()
    qt.processEvents()
    w.engine=fixture('one')
    w.last_frame=-1
    p=cProfile.Profile()
    p.enable()
    for i in range(120):
        w.now=lambda:i/20
        w.paint_frame()
        qt.processEvents()
    p.disable()
    rows={name:[v[1],round(v[3]*1000,3)] for (file,ln,name),v in pstats.Stats(p).stats.items()
          if name in ('layout','render','freeze','pix','paint_frame','_getfont','finalize','draw','render_panel')}
    rows.update(ha=bprobe(),py=platform.python_version(),pil=Image.__version__)
    print(rows)
    folder.joinpath('profile.json').write_text(json.dumps(rows))
    w.quit()

def paced(output_dir,tag):
    from studio import ui
    from PySide6.QtWidgets import QApplication
    app=QApplication([])
    w=ui.Studio(testing=True)
    w.timer.stop()
    w.engine=fixture(tag)
    w.show()
    if tag=='minimized':w.showMinimized()
    app.processEvents()
    w.last_frame=-1
    samples=[]
    perf=time.perf_counter
    def cycle(n):
        start=perf()
        for j in range(n):
            time.sleep(max(0,start+j*.05-perf()))
            w.now=lambda:j/20
            w.paint_frame()
            app.processEvents()
            if j%20==19:samples.append(stats())
    cycle(40)
    samples.clear()
    begin=stats()
    start=time.process_time()
    raw=perf()
    cycle(200)
    wall=perf()-raw
    cpu=time.process_time()-start
    row=dict(cpu_ms=round(1000*cpu,1),core=round(100*cpu/wall,2),wall=round(wall,3),rss=statistics.median(k[0] for k in samples[-5:]),
             peak=stats()[1],threads=max(k[2] for k in samples))
    output_dir.mkdir(exist_ok=True,parents=True)
    (output_dir/('paced-'+tag+'.json')).write_text(json.dumps(row))
    print(tag,row)
    w.quit()


def reconnect(folder):
    """Whole-day monotonic event simulation. Drop the worker, rejoin and acknowledge."""
    e=Engine(defaults())
    e.output_mode(True)
    e.put(sim.game,0)
    e.put(sim.printer(0,'Error'),0)
    samples=[]
    reads=0
    binds=0
    peak=0
    maximum=0
    highest_age=0
    begin=time.process_time()
    active=stats()
    wall=time.perf_counter()
    for j in range(3600):
        at=j*24
        if j%150==0:e.output_mode(False)
        if j%150==45:
            e.output_mode(True)
            binds+=1
        e.put(Activity('Productivity','Reminder','Due',dict(event_id=str(j)),note=True,key='test:'+str(j)),at)
        l=e.layout(at)
        assert l.slots.count('Gaming')>=2 and l.slots.count('Printing')==1
        if j%150==45:maximum=max(maximum,len(e.tickets))
        peak=max(len(e.tickets),peak)
        tokens=[c.ticket for c in l.cards if c.ticket]
        if e.physical and j%150>=120:
            reads+=len(tokens)
            highest_age=max([highest_age]+[at-e.tickets[t].since for t in tokens])
            e.acknowledge(tokens,at+1)
        if j%300==299:samples.append(stats())
    duration=time.perf_counter()-wall
    row=dict(cpu_ms=round(1000*(time.process_time()-begin),2),seconds=round(duration,3),ack=reads,
             reconnects=binds,max_join=maximum,peak_pending=peak,oldest_read=highest_age,
             median=statistics.median(p[0] for p in samples[6:]),samples=samples,start=active[0],
             end=samples[-1][0],peak=samples[-1][1],threads=samples[-1][2])
    print({k:v for k,v in row.items() if k!='samples'})
    (folder/'rejoin.json').write_text(json.dumps(row))


if __name__=='__main__':
    folder=Path(sys.argv[1])
    folder.mkdir(exist_ok=True)
    if sys.argv[2]=='profile':profile(folder)
    elif sys.argv[2].startswith('paced-'):paced(folder,sys.argv[2][6:])
    elif sys.argv[2]=='rejoin':reconnect(folder)
    else:run(sys.argv[2],folder)
