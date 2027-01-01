import time
from PIL import ImageColor
from functools import partial
from .panel_cache import PanelCache
from .hud import render  # Historical simulator and regression entry point.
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


def animation_plan(layout,cfg,simulated=False):
    """Select timelines before painting. A sequence of one always means a still."""
    from .familiars import identity
    active=cfg['intensity']>0 and cfg['theme']!='Quiet'
    cast=bool(cfg.get('familiars') and 'Printing' in layout.slots and not layout.override)
    if cast and not (simulated or cfg.get('familiar_live')):
        cfg=dict(cfg,familiars={})
        cast=False
    actors=cast and any(identity(x.name,cfg,x.data) for x in layout.groups['Printing'])
    lengths=[]
    for c in layout.cards:
        if not active or c.role=='snapshot':count=1
        elif actors and c.cat=='Printing':
            count=2*cfg['familiar_fps'] if c.role in ('portrait','diagnosis') else 1
        elif cast and not simulated and c.cat!='Printing':count=1
        else:count=4
        lengths.append(count)

    if '_trial' in cfg and not simulated and not layout.override:
        previous,limit=cfg['_trial']
        candidates=[i for i,n in enumerate(lengths) if n>1]
        keep=list(dict.fromkeys(i for i in previous if i in candidates))[:limit]
        if len(keep)<limit:
            fresh=next((i for i in candidates if i not in keep),None)
            if fresh is not None:keep.append(fresh)
        lengths=[n if i in keep else 1 for i,n in enumerate(lengths)]
    return cfg,lengths


def payload(layout,cfg,now,hour,simulated=False,cache=None):
    """Render only permitted native timelines. The delivery owner retains the cache."""
    from .planner import finalize
    layout=finalize(layout,cfg,now,0)
    cfg,lengths=animation_plan(layout,cfg,simulated)
    if cache is None:cache=PanelCache()
    cache.prepare(layout,cfg,now)
    blobs=[]
    for i,count in enumerate(lengths):
        printer=layout.cards[i].cat=='Printing'
        duration=max(120,int(1000/cfg['fps'])) if count>1 else 250
        native=count>1 and printer and count==2*cfg['familiar_fps']
        def produce():
            frames=[cache.picture(layout,cfg,now,i,j/count) for j in range(count)]
            if native:return full_gif(frames,frame_delays(cfg['familiar_fps']))
            if printer and count>1:return full_gif(frames,duration)
            return encode(frames,duration)
        blobs.append(cache.stream(i,(count,duration,native),produce))
    return blobs,*presentation(layout,cfg,hour)


class Delivery:
    """UI-thread generation owner. Only complete, current batches enter the mailbox."""
    def __init__(self):
        self.cache=PanelCache()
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
            future=encoder.submit(partial(payload,cache=self.cache),batch,freeze(options),now,hour)
            self.pending=(version,future,batch.cards)
            self.refresh_at=now+period
