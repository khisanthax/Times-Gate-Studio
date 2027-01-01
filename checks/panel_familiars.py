"""Explicit simulated-device session. Never invoked by the ordinary test suite."""
import io,time,sys,json,math
from pathlib import Path
from PIL import Image,ImageDraw
from studio.device import Link,encode,full_gif
from studio.familiars import MAPPING,STATES,BAMBU
from studio.hud import render,font
from studio.core import Layout,defaults
from studio.sim import portrait
from studio.output import payload


def durations(rate):
    length=2*rate
    ticks=lambda i:round(i*200/length)
    return [(ticks(i+1)-ticks(i))*10 for i in range(length)]


def faces(names,states,rate=4,mark=False):
    cfg=defaults()
    panels=Layout(['Printing']*5,{'Printing':[portrait(n,state) for n,state in zip(names,states)]},'#39DFEF')
    delays=durations(rate)
    timeline=[]
    for i in range(len(delays)):
        frames=render(panels,cfg,0,i/len(delays))
        if mark:
            for fr in frames:
                draw=ImageDraw.Draw(fr)
                draw.rectangle((0,0,127,16),fill='#030613')
                draw.text((64,9),str(rate)+' FPS',fill='#9AFFF9',font=font(14),anchor='mm')
        timeline.append(frames)
    return [full_gif(list(col),delays) for col in zip(*timeline)]


def compare():
    names=list(MAPPING)
    src=[(names[0],'Homing'),(names[0],'Homing'),(BAMBU,'Complete'),(BAMBU,'Complete'),(BAMBU,'Complete')]
    prepared={rate:faces([n for n,s in src],[s for n,s in src],rate,True) for rate in [4,8,12]}
    return [prepared[rate][i] for i,rate in enumerate([4,8,4,8,12])]


def play(sequences,seconds=10):
    link=Link()
    baseline,light=link.probe()
    assert not link.journal.exists() and not link.restore and len(set(baseline))==1 and baseline[0][0] and baseline[0][1]
    print('Clean readback. Starting simulated display only.',flush=True)
    total=0
    stats=[]
    try:
        link.start()
        deadline=time.monotonic()+17
        while link.status!='Connected' and time.monotonic()<deadline:
            if not link.thread.is_alive():break
            time.sleep(.1)
        assert link.status=='Connected'
        for label,content in sequences:
            mark=link.downloads
            count=sum(n!=o for n,o in zip(content,prior)) if total else 5
            start=time.monotonic()
            link.desired=(content,baseline[0][1],{})
            deadline=start+39
            while link.downloads-mark<count and time.monotonic()<deadline:
                if not link.thread.is_alive() or 'checking' in link.status:break
                time.sleep(.08)
            lag=time.monotonic()-start
            print(label,'fetches',link.downloads-mark,'expected',count,'seconds',round(lag,2),'bytes',list(map(len,content)),flush=True)
            assert link.downloads-mark==count and link.status=='Connected'
            prior=content
            total+=count
            stats.append(dict(scene=label,received=count,transfer=round(lag,3),sizes=list(map(len,content))))
            time.sleep(seconds)
    finally:
        link.stop()
        state,after=link.probe()
        print('Baseline and colors restored',baseline==state and after==light and not link.journal.exists(),flush=True)
        assert state==baseline and after==light and not link.journal.exists()
    return stats


def cycle(rate=12):
    # Render every state separately so the diagnostic companion doesn't hide a portrait.
    from studio.familiars import EXTRAS,draw
    from studio.hud import Art
    from studio.output import frame_delays
    from studio.sim import scenario
    delay=frame_delays(rate)
    names=list(MAPPING)
    cfg=defaults()
    cfg.update(familiar_live=True,familiar_fps=rate)
    def build(printer,state):
        p=portrait(printer,state)
        seq=[]
        for i in range(len(delay)):
            art=Art(cfg['colors'][printer],i/len(delay),cfg)
            art.now=i/rate
            art.palette=cfg['colors']
            art.cfg=cfg
            draw(art,p,MAPPING[printer],i/len(delay))
            seq.append(art.im)
        return full_gif(seq,delay)
    for phase in STATES:
        yield phase,[build(n,phase) for n in names]
    for phase in EXTRAS:
        yield phase,[build(n,phase if n==BAMBU else 'Printing') for n in names]
    for scene in ('Diagnostics','Game'):
        engine=scenario('Familiars  /  '+scene,cfg)
        yield scene,payload(engine.layout(1),engine.cfg,1,12,simulated=True)[0]

if __name__=='__main__':
    if sys.argv[1:]==['--compare']:
        stats=play([('Timing',compare())],100)
        Path('previews/cadence.json').write_text(json.dumps(stats,indent=2))
    elif sys.argv[1:]==['--simulated']:
        stats=play(list(cycle()),4.25)
        Path('previews/five-test.json').write_text(json.dumps(stats,indent=2))
    else:raise SystemExit('Select --compare or --simulated for temporary physical output.')

