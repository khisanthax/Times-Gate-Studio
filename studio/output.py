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


def moving_panels(images):
    """Inspect encoded GIFs rather than guessing motion from a widget's name."""
    import io
    from PIL import Image
    ids=[]
    for i,image in enumerate(images):
        with Image.open(io.BytesIO(image)) as gif:
            if gif.is_animated:ids.append(i)
    return tuple(ids)


def payload(layout,cfg,now,hour,simulated=False):
    """Render finite, looping frames. Device downloads stay independent of GIF FPS."""
    from .planner import finalize
    layout=finalize(layout,cfg,now,0)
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
        from .familiars import identity
        rows=layout.groups['Printing']
        if any(identity(row.name,cfg,row.data) for row in rows):
            delays=frame_delays(cfg['familiar_fps'])
            ids=[i for i,c in enumerate(layout.slots) if c=='Printing']
            for i in ids:
                role=layout.cards[i].role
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
        if layout.cards[i].role=='snapshot':gifs.append(encode([col[0]]))
        elif i in native:gifs.append(full_gif(native[i],delays))
        elif i in still or (cast and not simulated and layout.slots[i]!='Printing'):gifs.append(encode([col[0]]))
        elif layout.slots[i]=='Printing':
            gifs.append(full_gif(col,max(120,int(1000/cfg['fps']))))
        else:gifs.append(encode(col,max(120,int(1000/cfg['fps']))))
    if '_trial' in cfg and not simulated and not layout.override:
        prior,cap=cfg['_trial']
        actual=moving_panels(gifs)
        # Retain recovered positions. Introduce at most one additional moving LCD.
        keep=[i for i in prior if i in actual]
        fresh=[i for i in actual if i not in keep]
        keep=set(keep[:cap]+fresh[:min(1,max(0,cap-len(keep)))])
        for i in actual:
            if i not in keep:gifs[i]=encode([frames[0][i]])
    return gifs,*presentation(layout,cfg,hour)

class Delivery:
    """UI-thread generation owner. Only complete, current batches enter the mailbox."""
    def __init__(self):
        self.pending=None
        self.signature=None
        self.refresh_at=0
        self.last_override=False
        self.generation=-1

    def tick(self,engine,link,encoder,layout,cfg,now,hour):
        from dataclasses import replace
        from .planner import freeze
        period=output_period(cfg)
        mode=link.recovery
        cap=0 if link.stills_only else mode.limit
        signature=(id(engine),layout.override,cap,cfg['show_titles'],tuple(
            (c.identity,c.item.state,c.item.data.get('job'),c.item.data.get('event_id'),
             c.item.data.get('pose'),c.item.data.get('hms'),c.ticket) for c in layout.cards))
        if signature!=self.signature or self.generation!=link.generation:
            self.generation=link.invalidate()
            self.signature=signature
        if self.pending:
            version,future,plan=self.pending
            if future.done():
                self.pending=None
                if version==link.generation:
                    frames,level,rgb=future.result()
                    link.publish(version,frames,level,rgb,plan)
        if not self.pending and output_due(now,self.refresh_at,layout.override,self.last_override):
            self.last_override=layout.override
            version=self.generation
            # An override must remain coordinated, even in the one-panel trial.
            options=dict(cfg,intensity=0) if cap==0 or (cap<5 and layout.override) else cfg
            if 0<cap<5 and not layout.override:options=dict(cfg,_trial=(mode.animated,cap))
            # Source images, sensor histories and card selections belong to this batch.
            batch=replace(layout,slots=tuple(layout.slots))
            future=encoder.submit(payload,batch,freeze(options),now,hour)
            self.pending=(version,future,batch.cards)
            self.refresh_at=now+period
