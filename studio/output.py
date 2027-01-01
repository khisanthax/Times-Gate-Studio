import time
from PIL import ImageColor
from .hud import render
from .core import night
from .device import encode,full_gif

def output_period(cfg):
    return max(12,cfg['interval'])


def output_due(now,refresh_at,override,prior_override):
    # Coalesce input changes. Designated emergency transitions bypass the display cooldown.
    return now>=refresh_at or override!=prior_override


def presentation(layout,cfg,hour):
    dim=night(cfg,hour)
    level=cfg['dim'] if dim else cfg['brightness']
    light={}
    if cfg['rgb'] or layout.override:
        level_rgb=cfg['light'] if not dim else min(cfg['light'],level)
        light=dict(OnOff=int(bool(level_rgb)),Brightness=level_rgb,ColorCycle=0,Color=layout.color,SelectLightIndex=0)
    return level,light

def frame_delays(hz):
    """Two-second loop with GIF centisecond delays. Keep the exact source beat."""
    ticks=[round(i*100/hz) for i in range(hz*2+1)]
    return [(b-a)*10 for a,b in zip(ticks,ticks[1:])]


def payload(layout,cfg,now,hour,simulated=False):
    """Render finite, looping frames. Device downloads stay independent of GIF FPS."""
    animated=cfg['intensity']>0 and cfg['theme']!='Quiet'
    cast=cfg.get('familiars') and 'Printing' in layout.slots and not layout.override
    if cast and not (simulated or cfg.get('familiar_live')):
        cfg=dict(cfg,familiars={})
        cast=False
    frames=[render(layout,cfg,now,0)]
    if not animated:
        return [encode([card]) for card in frames[0]],*presentation(layout,cfg,hour)
    for i in range(1,4):frames.append(render(layout,cfg,now,i/4))
    native={}
    still=set()
    if cast:
        from .familiars import identity,plan
        rows=layout.groups['Printing']
        if any(identity(row.name,cfg,row.data) for row in rows):
            delays=frame_delays(cfg['familiar_fps'])
            ids=[i for i,c in enumerate(layout.slots) if c=='Printing']
            turn=int(now//cfg['timing']['rotate'])
            cards=plan(rows,len(ids),turn,cfg,now)
            for i,(row,role) in zip(ids,cards):
                if role in ('portrait','diagnosis'):native[i]=[frames[0][i]]
                else:still.add(i)
            for j in range(1,len(delays)):
                if j*4%len(delays)==0:
                    poses=[frames[j*4//len(delays)][i] for i in ids]
                else:poses=render(layout,cfg,now,j/len(delays),printer_only=True)
                for i,img in zip(ids,poses):
                    if i in native:native[i].append(img)
    gifs=[]
    for i,col in enumerate(zip(*frames)):
        if i in native:gifs.append(full_gif(native[i],delays))
        elif i in still or (cast and not simulated and layout.slots[i]!='Printing'):gifs.append(encode([col[0]]))
        elif layout.slots[i]=='Printing':
            gifs.append(full_gif(col,max(120,int(1000/cfg['fps']))))
        else:gifs.append(encode(col,max(120,int(1000/cfg['fps']))))
    return gifs,*presentation(layout,cfg,hour)
