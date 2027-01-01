"""Small, session-owned caches. Physical encoder and Qt never share mutable PIL images."""
from collections import OrderedDict
from collections.abc import Mapping
from datetime import datetime
from hashlib import blake2b
from PIL import Image
from . import familiars as fam
from . import hud


def value_key(v):
    """Canonicalize only one immutable display record, never the entire live profile."""
    if isinstance(v,Mapping):
        return frozenset((k,value_key(a)) for k,a in v.items())
    if isinstance(v,(list,tuple)):return tuple(map(value_key,v))
    if isinstance(v,(set,frozenset)):return frozenset(map(value_key,v))
    if isinstance(v,Image.Image):
        return v.mode,v.size,hash_bytes(v.tobytes()),(hash_bytes(v.convert('RGBA').tobytes()) if v.mode=='P' else None)
    if isinstance(v,(bytes,bytearray,memoryview)):return hash_bytes(v)
    return type(v),v


def hash_bytes(raw):
    return blake2b(raw,digest_size=16).digest()


def timing(card,layout,now):
    """Only include clocks read by the given renderer, at their displayed resolution."""
    x=card.item
    d=x.data
    role=card.role
    if card.cat=='Personal':
        if role in ('Pixels','Weather'):return None
        wall=datetime.fromtimestamp(layout.wall)
        if role=='Clock':return wall.replace(microsecond=0)
        if role in ('Week','Month','Date'):return wall.date()
        if role in ('Calendar','Tasks'):
            return layout.turn,tuple(row.get('end')>layout.wall for row in d.get('rows',()) if row.get('end'))
        return wall.replace(second=0,microsecond=0)
    if card.cat=='Printing':
        if role=='material' and d.get('ams_temp') is not None and d.get('ams_humidity') is not None:return now%10>=5
        if role=='fleet':return layout.turn
    if card.cat=='Infrastructure':
        if not d.get('count'):return None
        elapsed=None if x.state=='Recovered' else int(max(0,now-d['start']))
        return elapsed,int(now//4)%d['count'],d.get('back_until',0)>now
    if card.cat=='Gaming' and role=='Session' and role not in d:return int(max(0,now-x.since))
    if card.cat in ('AI','Creation'):
        if role=='duration':
            elapsed=max(0,now-d.get('start',x.since))
            return int(elapsed//60) if card.cat=='AI' and 'Printing' in layout.slots else int(elapsed)
        if d.get('stage'):return int(now//4)%2
    if card.cat not in ('Printing','Gaming','PC','AI','Creation') and d.get('value') is None and not d.get('at'):
        return datetime.fromtimestamp(layout.wall).replace(second=0,microsecond=0)


def visible(card,cfg):
    """Telemetry belonging to a Familiar portrait is rounded exactly as in its HUD."""
    x=card.item
    d=x.data
    if card.cat=='Printing' and card.role=='portrait' and cfg.get('familiars'):
        who=fam.identity(x.name,cfg,d)
        if who and who in fam.MAPPING.values():
            progress=fam.fraction(x)
            return (who,round(progress*100) if progress is not None else None,
                    fam.timer(d.get('remaining_now',d.get('eta'))),fam.select(x),
                    'ams' in d,d.get('active_slot'),d.get('tray'))
    if card.cat=='Printing' and card.role=='model':
        return value_key((d.get('job'),d.get('thumb')))
    if card.cat=='Printing' and card.role=='thermal':
        return value_key(tuple(d.get(k) for k in ('nozzle','bed','chamber','history')))
    if card.cat=='Printing' and card.role=='material':
        return value_key(tuple(d.get(k) for k in ('material','feed','grams','ams','active_slot','ams_temp','ams_humidity')))
    if card.cat=='Printing' and card.role=='layers':
        return d.get('layer'),d.get('layers'),fam.fraction(x),fam.timer(d.get('remaining_now',d.get('eta')))
    if card.cat=='Printing':
        return value_key({k:v for k,v in d.items() if k not in ('thumb','history')})
    return value_key(d)


def signature(layout,cfg,index,now,assets):
    card=layout.cards[index]
    x=card.item
    if card.role=='snapshot':return card.identity,hash_bytes(x.data['pixels'])
    printing='Printing' in layout.slots
    style=(cfg['theme'],cfg['intensity'],cfg['accent'],cfg['colors'].get(x.name,cfg['colors'].get(card.cat)),
           cfg['game_colors'].get(x.name),cfg.get('show_titles'),cfg.get('brightness'),cfg.get('dim'))
    # Fleet rows and category palettes can change without changing the primary card.
    fleet=None
    if card.role=='fleet':
        fleet=tuple((r.name,r.state,r.data.get('progress'),cfg['colors'].get(r.name)) for r in layout.groups['Printing'])
    profile=value_key(cfg['profile'].get(card.role)) if card.cat=='Personal' else None
    return (card.identity,x.name,x.state,visible(card,cfg),layout.override,style,
            printing if card.cat=='AI' else None,timing(card,layout,now),fleet,profile,
            assets if card.cat=='Printing' and card.role=='portrait' else None)


class PanelCache:
    """One current view per physical position. Never store a plan, event or endpoint."""
    def __init__(self,preview=False):
        self.preview=preview
        self.depth=24 if preview else 1
        self.clear()

    def clear(self):
        self.keys=[None]*5
        self.images=[OrderedDict() for _ in range(5)]
        self.encoded=[None]*5
        self.stats=dict(image_hits=0,image_misses=0,gif_hits=0,gif_misses=0)
        self.version=None
        self.check_at=0

    def prepare(self,layout,cfg,now):
        assets=None
        if 'Printing' in layout.slots and cfg.get('familiars'):
            if not self.preview or self.version is None or not 0<self.check_at-now<=1:
                current=fam.asset_version(tuple(cfg['familiars'].values()))
                if current!=self.version:
                    fam.ensure_assets(current)
                    self.version=current
                self.check_at=now+1
            assets=value_key(cfg['familiars']),self.version
        for i in range(5):
            key=signature(layout,cfg,i,now,assets)
            if key!=self.keys[i]:
                self.keys[i]=key
                self.images[i].clear()
                self.encoded[i]=None

    def picture(self,layout,cfg,now,i,phase):
        frames=self.images[i]
        if phase in frames:
            self.stats['image_hits']+=1
            frames.move_to_end(phase)
            cached=frames[phase]
            # Pillow pads RGB to four bytes internally. Pack completed preview
            # frames tightly. The encoder retains only its unmodified poster.
            return Image.frombytes('RGB',(128,128),cached) if self.preview else cached
        self.stats['image_misses']+=1
        img=hud.render_panel(layout,cfg,now,phase,i)
        if self.preview or not phase:
            frames[phase]=img.convert("RGB").tobytes() if self.preview else img
            if len(frames)>self.depth:frames.popitem(last=False)
        return img

    def stream(self,index,spec,produce):
        old=self.encoded[index]
        if old and old[0]==spec:
            self.stats['gif_hits']+=1
            return old[1]
        self.stats['gif_misses']+=1
        blob=produce()
        if len(blob)<=1024*1024:self.encoded[index]=spec,blob
        else:self.encoded[index]=None
        return blob
