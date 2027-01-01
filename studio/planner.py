"""One source of card identities, eligibility, rotation and physical placement."""
from collections import defaultdict
from dataclasses import dataclass, replace
from types import MappingProxyType
import copy
import time
import math

from .core import ACTIVE, ATTENTION, FINAL, Activity, Layout
from . import familiars

VITALS=('CPU','GPU','RAM')
RATES=('Down','Up','Disk')
TEMPS=('CPU °C','GPU °C')
LOCAL=('Clock','Date','Pixels','Week','Month')
FEEDS=('Weather','Calendar','Tasks')
PIN_ROLES={'Personal':LOCAL+FEEDS,'Printing':('portrait','fleet','job','thermal','material','layers','model','diagnosis'),
           'PC':('Health',*TEMPS,*RATES),'Gaming':('Session','Loads','Since load','Last gap'),
           'AI':('status','duration'),'Creation':('status','duration')}


def pin_options(cfg):
    names=dict(PIN_ROLES,Personal=tuple(dict.fromkeys((*LOCAL,*FEEDS,*cfg['profile']))))
    return [cat+':'+role for cat,roles in names.items() for role in roles]


def split_pin(value):
    cat,_,role=value.partition(':')
    return cat,role


def freeze(value):
    if isinstance(value,MappingProxyType):return value
    if isinstance(value,dict):return MappingProxyType({k:freeze(v) for k,v in value.items()})
    if isinstance(value,(list,tuple)):return tuple(map(freeze,value))
    if isinstance(value,set):return frozenset(value)
    # PIL objects must be detached from the poller's mutable image.
    return copy.deepcopy(value)


@dataclass(frozen=True)
class Record:
    cat:str
    name:str
    state:str
    key:str
    data:object
    since:float
    note:bool
    front:bool


@dataclass(frozen=True)
class Card:
    cat:str
    entity:str
    source:str
    role:str
    item:Record
    ticket:int=0

    @property
    def identity(self):
        return self.cat,self.entity,self.source,self.role

    @property
    def meaning(self):
        # An application window does not own the machine's counters.
        if self.cat in ('PC','Gaming') and self.role in ('Health',*TEMPS,*RATES):return 'system',self.role
        if self.cat=='Printing':
            return 'printer','aggregate' if self.role=='fleet' else familiars.printer_id(self.item),self.role
        if self.cat=='Personal':return 'widget',self.role
        if self.cat=='Productivity':
            return self.cat,self.entity.casefold(),self.item.data.get('at'),self.role
        return self.identity


def rotate(items,step):
    if not items:return []
    start=step%len(items)
    return items[start:]+items[:start]


def valid(data,key):
    v=data.get(key)
    return type(v) in (float,int) and math.isfinite(v)


def coalesce(rows):
    """Prefer a task over foreground detection. Keep distinct task IDs separate."""
    services={r.name.casefold() for r in rows if r.state!='Focused'}
    unique={}
    for r in rows:
        if r.state=='Focused' and r.name.casefold() in services:continue
        key=(r.name.casefold(),r.key)
        if r.cat=='Productivity':
            key=(r.name.casefold(),r.data.get('at'),r.state)
        if r.cat in ('AI','Creation') and r.data.get('task'):
            key=(r.name.casefold(),r.data['task'])
        unique.setdefault(key,r)
    # Focusing a known service promotes its real task without inventing an extra job.
    focused={r.name.casefold() for r in rows if r.state=='Focused' and r.front}
    result=[]
    labels=defaultdict(int)
    for r in unique.values():
        name=r.name.casefold()
        if name in focused and r.state not in FINAL:r=replace(r,front=True)
        labels[name]+=1
        if labels[name]>1 and r.cat in ('Creation','AI'):
            # Never expose private session IDs, even when two identical agents are working.
            r=replace(r,data=dict(r.data,_ordinal=labels[name]))
        result.append(r)
    return result


def candidates(groups,cfg,turn,now,pins):
    pools=defaultdict(list)
    explicit={split_pin(v) for v in pins if v}
    reminders={r.data.get('at') for r in groups.get('Productivity',()) if r.data.get('at')}
    for cat,rows in groups.items():
        def offer(x,role,entity=None,source=None):
            pools[cat].append((x,role,entity or x.name,source or x.key or cat+':'+x.name))

        if cat=='Printing':
            # Capacity is computed over all eligible cards. Re-plan for the actual budget below.
            for x,role in familiars.plan(rows,5,turn,cfg,now):
                if role=='fleet':offer(x,role,'fleet','aggregate')
                else:offer(x,role)
        elif cat=='Personal':
            idle=next((r for r in rows if r.name=='Idle'),Activity('Personal','Idle'))
            names=list(dict.fromkeys([*cfg['widgets'],*LOCAL]))
            for name in dict.fromkeys([*names,*(r for c,r in sorted(explicit) if c==cat and r)]):
                src=[x for x in rows if x.name==name and x.state not in ('Stale','Unavailable','Disconnected')]
                row=src[0] if src else idle
                ok=name in LOCAL or bool(str(cfg['profile'].get(name,'')).strip())
                if name=='Weather':
                    row=next((v for v in src if valid(v.data,'temp')),idle)
                    ok=valid(row.data,'temp')
                if name in ('Tasks','Calendar'):
                    # Remove just the occurrence already represented by a reminder.
                    due=reminders
                    items=[v for r in src for v in r.data.get('rows',())
                           if v.get('at') not in due and (name=='Tasks' or not v.get('end') or v['end']>time.time())]
                    ok=any('rows' in x.data for x in src) and (items or not due)
                    if src:row=replace(row,data=dict(row.data,rows=items))
                if ok or (cat,name) in explicit:
                    offer(row,name,name,row.key or 'local')
        elif cat in ('AI','Creation','Productivity'):
            tasks=coalesce(rows)
            urgent=[x for x in tasks if x.note or x.state in ATTENTION]
            ordinary=[x for x in tasks if x not in urgent]
            ordered=([x for x in urgent if x.note]+rotate([x for x in urgent if not x.note],turn)
                     +rotate(ordinary,turn))
            for x in ordered:offer(x,'status')
            for x in ordered:
                if cat=='Productivity' or x.note or x.state in FINAL or x.state in ('Focused','Unavailable','Stale','Disconnected','Idle'):continue
                if x.data.get('thumb') is not None and valid(x.data,'progress'):offer(x,'progress')
                if x.state in ('Working','Thinking','Waiting for input','Rendering','Baking','Slicing','Exporting') or x.data.get('progress_src') or x.data.get('task') or valid(x.data,'progress'):
                    offer(x,'duration')
                if valid(x.data,'frame') and x.data['frame']>=0:offer(x,'frames')
        elif cat=='Gaming':
            x=next((r for r in rows if r.front),rows[0])
            if x.state=='Unavailable':
                offer(x,'status')
                if x.front:offer(x,'game')
                continue
            order=cfg['game_widgets'].get(x.name) or (['Session','CPU','GPU','Since load'] if x.name=='Diablo IV' else ['Session','GPU','CPU','RAM'])
            keys=list(dict.fromkeys([*order,'Session','Loads','Since load','Last gap','fps']))
            for key in keys:
                if key in VITALS:
                    if 'PC' not in groups and any(valid(x.data,m) for m in VITALS) and not any(v[1]=='Health' for v in pools[cat]):
                        offer(x,'Health','system','local')
                elif key=='Session' or key in ('Loads','Since load','Last gap','fps') and valid(x.data,key) and x.data[key]>=0:
                    offer(x,key)
            if len(pools[cat])<max(2,cfg['protect']):offer(x,'game')
        elif cat=='PC':
            for x in sorted(rows,key=lambda v:v.state!='Alert'):
                if any(valid(x.data,m) for m in VITALS):offer(x,'Health','system','local')
                for m in (*TEMPS,*RATES):
                    if valid(x.data,m):offer(x,m,'system','local')
                if not pools[cat] and (x.state in ('Unavailable','Stale','Disconnected','Alert') or any(c==cat for c,_ in explicit)):
                    offer(x,'status')
        else:
            ordered=[r for r in rows if r.note]+rotate([r for r in rows if not r.note],turn)
            for x in ordered:
                if cat=='Infrastructure' and not x.data.get('count') and not any(c==cat for c,_ in explicit) and x.state not in ('Unavailable','Unconfirmed','Stale'):continue
                offer(x,'status')
    return pools

def assign(groups,requested,cfg,now,turn,previous=(),override=False,pools=None,phase=None):
    """Consume category budgets. Reserve exact matches first, then maximize retained positions."""
    views={}
    def snapshot(x):
        if id(x) not in views:
            views[id(x)]=Record(x.cat,x.name,x.state,x.key,freeze(x.data),x.since,x.note,x.front)
        return views[id(x)]
    if override:
        alarm=snapshot(groups['Home'][0])
        return tuple(Card('Home',alarm.name,alarm.key,'emergency',alarm) for _ in range(5))
    pins=cfg['pins'] if cfg['automatic'] else cfg['manual']
    if pools is None:pools=candidates(groups,cfg,turn,now,pins)
    target=list(requested)
    selected=[]
    occupied=set()
    def place(cat,spec):
        x,role,entity,key=spec
        card=Card(cat,entity,key,role,snapshot(x),x.data.get('_ticket',0))
        if card.meaning in occupied:return False
        occupied.add(card.meaning)
        selected.append(card)
        return True

    # An exact pin can draw a view outside the ordinary detail window.
    locked={}
    for i,pin in enumerate(pins):
        cat,role=split_pin(pin)
        if not role or requested[i]!=cat:continue
        if cat=='Printing' and requested.count(cat)==1 and (phase or len(groups[cat])>1):
            # A mode pin must not freeze the source of the protected gaming portrait.
            continue
        if cat=='PC' and requested.count(cat)==1 and any(x.state=='Alert' for x in groups[cat]) and role!='Health':
            continue
        if cat in ('AI','Creation') and role!='status' and requested.count(cat)==1 and any(x.note or x.state in ATTENTION for x in groups[cat]):continue
        if cat=='Printing' and role!='portrait':
            spare=requested.count(cat)-sum(c.cat==cat and c.role!='portrait' for c in selected)
            if spare<=1 and any(x.state in ACTIVE or x.data.get('protected') for x in groups[cat]):continue
        options=pools[cat]
        if cat=='Printing':
            options=[(x,role,'fleet','aggregate') if role=='fleet' else (x,role,x.name,x.key or x.name) for x in groups[cat]
                     if role in familiars.details(x) or role=='portrait' or role=='fleet' and len(groups[cat])>1]
        for v in options:
            if v[1]==role and place(cat,v):
                locked[i]=selected[-1]
                break

    def fill(cat,cap):
        free=cap-sum(c.cat==cat for c in selected)
        if free<=0:return
        rows=groups[cat]
        options=pools[cat]
        if cat=='Printing':
            options=[(r,role,'fleet','aggregate') if role=='fleet' else (r,role,r.name,r.key or r.name)
                     for r,role in familiars.plan(rows,cap,turn,cfg,now,phase)]
            if cap>1:options+=pools[cat]
        elif cat=='Personal':
            idle=[v for v in options if v[1] in cfg['widgets']]
            extra=[v for v in options if v[1] not in cfg['widgets']]
            options=(rotate(idle,turn) if len(idle)>cap else idle)+extra
        elif cat=='PC':
            important=lambda v:v[1]=='Health' or v[1] in v[0].data.get('hot',())
            options=[v for v in options if important(v)]+rotate([v for v in options if not important(v)],turn)
        for spec in options:
            if not free:break
            if place(cat,spec):free-=1

    for cat in dict.fromkeys(requested):
        fill(cat,requested.count(cat))
    # A filtered feed, conflicting pin or small detail pool can leave a hole.
    if cfg['automatic']:
        for cat in sorted(groups,key=lambda c:(c=='Personal',-int(any(r.front for r in groups[c])))):
            if len(selected)==5:break
            if cat=='Printing' and 'Gaming' in requested:continue
            cap=min(cfg['requests'][cat],len(pools[cat]),max(r.want or 5 for r in groups[cat]))
            if cat=='Gaming':cap=min(4,cap)
            fill(cat,min(cap,5-len(selected)+sum(card.cat==cat for card in selected)))
    fill('Personal',5-len(selected)+sum(card.cat=='Personal' for card in selected))
    out=[locked.get(i) for i in range(5)]
    remaining=[r for r in selected if r not in locked.values()]
    # First preserve exact card positions. Explicit category pins constrain the match.
    for i,old in enumerate(previous):
        if out[i] or pins[i] and target[i]!=old.cat:continue
        if sum(1 for j,v in enumerate(target) if v==old.cat and pins[j] and not out[j] and i!=j)>=sum(c.cat==old.cat for c in remaining):
            continue
        match=next((r for r in remaining if r.identity==old.identity),None)
        if match:
            out[i]=match
            remaining.remove(match)
    for i in sorted(range(5),key=lambda j:(not pins[j],j)):
        if out[i]:continue
        match=next((r for r in remaining if r.cat==target[i]),None)
        if match:
            out[i]=match
            remaining.remove(match)
    for i,v in enumerate(out):
        if not v:out[i]=remaining.pop(0)
    return tuple(out)


def validate(cards,override):
    if len(cards)!=5:raise ValueError('Five LCD assignments required')
    if override:
        if any(c.role!='emergency' for c in cards):raise ValueError('Invalid emergency')
    elif len({c.meaning for c in cards})!=5:raise ValueError('Duplicate card')
    return cards


def finalize(layout,cfg,now,turn,previous=(),pools=None,phase=None):
    if layout.cards:
        if tuple(layout.slots)!=tuple(c.cat for c in layout.cards):raise ValueError('Mismatched slots')
        validate(layout.cards,layout.override)
        return layout
    if 'Personal' not in layout.groups and not layout.override:
        layout=replace(layout,groups=dict(layout.groups,Personal=[Activity('Personal','Idle')]))
    cards=validate(assign(layout.groups,layout.slots,cfg,now,turn,previous,layout.override,pools,phase),layout.override)
    # Freeze background rows too: the fleet overview and personal cards use them.
    known={(v.cat,v.item.key):v.item for v in cards}
    def record(x):
        if (x.cat,x.key) in known and x.key:return known[x.cat,x.key]
        return Record(x.cat,x.name,x.state,x.key,freeze(x.data),x.since,x.note,x.front)
    groups=MappingProxyType({cat:tuple(record(x) for x in rows)
                             for cat,rows in layout.groups.items() if cat in {v.cat for v in cards}})
    return Layout([c.cat for c in cards],groups,layout.color,layout.override,cards,turn,layout.wall)
