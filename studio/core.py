"""One event store and allocator. All time inputs are monotonic seconds."""
from dataclasses import dataclass,field,replace
from collections import Counter,defaultdict,deque
import time

CATS=("Printing","Gaming","AI","Creation","PC","Home","Productivity","Personal","Infrastructure")
COLORS=dict(zip(CATS,('#22E7FF','#AA7DFF','#BC8BFF','#FF955F','#66D5FF','#FFCC61','#A0EA8F','#2DE9D6','#FFA55B')))
PRINTERS=dict(zip(('Bambu P3C','Mercury Two','Mercury One','SV08','SV07','Ender 5 Plus','Ender 5','Ender 3 V3 Plus','Saturn 4 Ultra'),
                   ('#16E1FA','#BC76FF','#4CE89B','#FF9239','#FF66B4','#FFE047','#488AFF','#1DD1BC','#C8D2DF')))
GAMES={'Diablo IV':'Diablo IV.exe','Little Nightmares III':'LittleNightmaresIII.exe','World of Warcraft':'Wow.exe','Space Marine 2':'Warhammer 40000 Space Marine 2 - Retail.exe','Escape First Alchemist':'EscapeFirstAlchemist.exe','World War Z':'wwzRetail.exe',"Tiny Tina’s Wonderlands":'Wonderlands.exe'}
APPS={'Blender':'blender.exe','OrcaSlicer':'orca-slicer.exe','Bambu Studio':'bambu-studio.exe','Premiere Pro':'Adobe Premiere Pro.exe','Photoshop':'Photoshop.exe','DaVinci Resolve':'Resolve.exe'}
TIMES=dict(activation=5,grace=30,hold=15,rotate=15,detail=20,notice=10,completion=30,idle=300,cooldown=15,stale=45)
GAMES[list(GAMES)[4]]='EscapeFirstAlchemist.exe'
GAMES[list(GAMES)[-1]]='Wonderlands.exe'
GAMES[list(GAMES)[3]]+='|Warhammer 40000 Space Marine 2.exe'
def defaults():
    from .familiars import MAPPING
    return dict(timing=TIMES.copy(),colors={**COLORS,**PRINTERS},games=GAMES.copy(),apps=APPS.copy(),
        office={'Calendar':'olk.exe','Word':'WINWORD.EXE','TickTick':'TickTick.exe'},
        requests=dict(zip(CATS,[5,4,5,5,3,1,2,5,1])),priority={},enabled=dict.fromkeys(CATS,True),
        pins=['']*5,manual=['Personal']*5,automatic=True,protect=2,print_min=1,brightness=85,light=65,
        night=False,start=22,end=7,dim=16,rgb=True,interrupt=False,accent='#38E8D5',theme='Ion',
        fps=6,intensity=65,interval=6,dnd=False,alerts={'CPU':95,'GPU':96,'RAM':93,'CPU °C':90,'GPU °C':88},
        sustained=20,reminder=15,services={},emergency=[],show_titles=False,widgets=['Clock','Weather','Calendar','Tasks','Pixels'],
        game_colors={},game_widgets={},profile={},startup=False,tray=True,
        familiars=MAPPING.copy(),familiar_live=False,familiar_idle=False,familiar_fps=12)

@dataclass
class Activity:
    cat:str
    name:str
    state:str='Active'
    data:dict=field(default_factory=dict)
    front:bool=False
    priority:int=0
    want:int=0
    minimum:int=0
    widgets:tuple=()
    until:float=0
    seen:float=0
    since:float=0
    key:str=''
    note:bool=False

ACTIVE={'Printing','Paused','Error','Filament change','Starting'}
ATTENTION={'Outage','Paused','Error','Failed','Alert','Waiting for input','Filament change'}
FINAL={'Completed','Failed','Dismissed','Idle'}
@dataclass(frozen=True)
class Layout:
    slots:list
    groups:dict
    color:str
    override:bool=False
    cards:tuple=()
    turn:int=0
    wall:float=field(default_factory=time.time)

class Engine:
    def __init__(self,cfg):
        self.cfg=cfg
        self.last_reminders=set()
        self.jobs={}
        self.history=deque(maxlen=100)
        self.last={}
        self.prev=['Personal']*5
        self.changed=-1e9
        self.origin=None
        self.last_fore=None
        self.candidate=None
        self.grace_until=0
        self.revision=0
        self.previous_cards=()
        self.physical=False
        self.rejoined=False
        self.epoch=0
        self.tickets={}
        self.serial=0
        from .frigate import Overlay
        self.overlay=Overlay()
        self.signals={}
        self.notice_turn=0
        self.received={}
        self.turn=0
        self.faults={}
        self.fault_focus=None
        self.fault_at=0
        self.category_turn=0
        self.next_category=None
        self.next_turn=None

    def output_mode(self,connected):
        """A preview cannot acknowledge physical downloads."""
        if self.physical==connected:return
        self.physical=connected
        self.rejoined=connected
        self.epoch+=1
        self.next_turn=None
        self.next_category=None
        # Already delivered tickets keep their original reading deadline across a
        # disconnect. An unsent token still requires the current generation's receipt.
        if connected:
            for x in tuple(self.jobs.values()):
                if x.note and not self.cfg['dnd'] and x.state!='Emergency' and not x.data.get('_ticket'):
                    self.enqueue(x)

    # Reading time still starts at receipt. These are retention limits for unsent work.
    NOTICE_LIMIT=20
    RECONNECT_LIMIT=5
    MAX_WAIT=180

    @staticmethod
    def protected_notice(x):
        return (x.state=='Emergency' or x.priority>=5 or
                x.cat=='Printing' and (x.state in ATTENTION or x.data.get('protected')) or
                x.cat=='Infrastructure' and x.state in ATTENTION and not x.data.get('_banner'))

    def discard_notice(self,token):
        x=self.tickets.pop(token)
        self.received.pop(token,None)
        if self.jobs.get(x.key) is x:
            if x.data.pop('_banner',False):
                x.data.pop('_ticket',None)
                x.data.pop('_queued',None)
                x.data.pop('back_until',None)
            else:self.drop(x.key)

    def trim_notices(self,now,reconnect=False):
        """Bound pending ordinary work independently of acknowledged reading windows."""
        waiting=[]
        for token,x in list(self.tickets.items()):
            if token in self.received or self.protected_notice(x):continue
            if now-x.data.get('_queued',x.since)>=self.MAX_WAIT:
                self.discard_notice(token)
            else:waiting.append(token)
        limit=self.RECONNECT_LIMIT if reconnect else self.NOTICE_LIMIT
        for token in waiting[:-limit]:self.discard_notice(token)

    def enqueue(self,x,now=None):
        # Merge only the same pending occurrence. Distinct IDs get distinct receipts.
        def event(v):
            return v.key,v.state,v.data.get('job'),v.data.get('event_id',v.data.get('value'))
        for token,old in self.tickets.items():
            if token not in self.received and event(old)==event(x):
                x.data['_queued']=old.data.get('_queued',old.since)
                x.data['_ticket']=token
                self.tickets[token]=x
                return
        self.serial+=1
        x.data['_queued']=x.since if now is None else now
        x.data['_ticket']=self.serial
        self.tickets[self.serial]=x
        if len(self.tickets)>self.NOTICE_LIMIT:self.trim_notices(x.seen)

    def acknowledge(self,tickets,now):
        if tickets:self.epoch+=1
        for ticket in tickets:
            if ticket<0:
                self.overlay.confirm(ticket,now)
                continue
            x=self.tickets.get(ticket)
            if not x or ticket in self.received:continue
            self.received[ticket]=now
            ttl='completion' if x.cat=='Printing' else 'notice'
            deadline=now+max(1,self.cfg['timing'][ttl])
            if x.data.get('_banner'):
                x.data['back_until']=deadline
                x.data.pop('_ticket',None)
                x.data.pop('_queued',None)
                self.tickets.pop(ticket,None)
                self.received.pop(ticket,None)
            else:x.until=deadline
            self.revision+=1

    def eligible(self,now):
        self.trim_notices(now,self.rejoined)
        self.rejoined=False
        # One ticket per event, independently of the poller's current key.
        for token,x in list(self.tickets.items()):
            if x.data.get('_banner') and self.jobs.get(x.key) is not x:
                self.tickets.pop(token,None)
                continue
            if token in self.received and x.until<=now:
                self.tickets.pop(token)
                self.received.pop(token)
                if self.jobs.get(x.key) is x:self.drop(x.key)
            elif self.cfg['dnd'] or not self.cfg['enabled'].get(x.cat,True):
                self.tickets.pop(token)
                self.received.pop(token,None)
                if self.jobs.get(x.key) is x:
                    if x.data.pop('_banner',False):
                        x.data.pop('_ticket',None)
                        x.data.pop('_queued',None)
                        x.data.pop('back_until',None)
                    else:self.drop(x.key)
        for key,x in list(self.jobs.items()):
            # Simulator-only time is virtual: ordinary fixture expiry is deterministic.
            if x.data.get('_ticket') in self.tickets:continue
            if x.until and x.until<=now:
                self.drop(key)
                continue
            yield x
        # Keep a delivered notice in its place for the full reading window.
        seen=set()
        for x in self.tickets.values():
            if x.key not in seen:
                seen.add(x.key)
                yield x

    def drop(self,key):
        if self.jobs.pop(key,None):
            self.epoch+=1
            self.revision+=1

    def put(self,x,now):
        if not x.cat or not x.name:raise ValueError('Missing activity identity')
        key=x.key or x.cat+':'+x.name
        x=replace(x,key=key,seen=now,since=now,data=dict(x.data))
        if x.cat=='AI' and x.state not in FINAL:
            x.data['start']=self.jobs.get(key,x).data.get('start',now)
        old=self.jobs.get(key)
        t=self.cfg['timing']
        if x.cat=='Printing' and old and x.state==old.state and any(x.data.get(k)!=old.data.get(k) for k in ('pose','hms','feed')):
            self.revision+=1
        if x.state in ('Idle','Dismissed'):
            self.drop(key)
            return
        same=bool(old and x.cat==old.cat and old.state==x.state and old.name==x.name and old.data.get('job')==x.data.get('job'))
        if x.cat=='Home' and old and x.data.get('value')!=old.data.get('value'):same=False
        if same and x.data.get('event_id')!=old.data.get('event_id'):same=False
        if x.cat=='AI' and not same and old and old.state in FINAL and x.state not in FINAL:
            x.data['start']=now
        if same:
            x.since=old.since
            x.until=old.until or x.until
            for fieldname in ('intro','history','thumb','start','deadline'):
                if fieldname in old.data and fieldname not in x.data:
                    x.data[fieldname]=old.data[fieldname]
        if x.cat=='Printing':
            if x.state=='Ready':x.data.update(pose='Ready',progress=None,eta=None)
            if x.state in ('Printing','Starting') and (not old or old.data.get('job')!=x.data.get('job')) and not x.data.get('existing'):
                x.data['intro']=now+t['detail']
            if x.state in ('Completed','Canceled') and not x.until:
                x.until=now+t['completion']
            if x.data.get('nozzle') is not None:
                x.data['history']=((old.data.get('history',[]) if old else [])+[x.data['nozzle']])[-42:]
        if x.cat=='AI' and x.state in ('Completed','Failed') and not x.until:
            x.until=now+t['notice']
        if x.state=='Emergency':
            if x.cat!='Home' or key not in self.cfg['emergency']:
                x.state='Alert'
        x.note = x.cat!='PC' and (x.note or x.state in ('Completed','Canceled','Failed','Alert'))
        if x.cat=='PC' and x.state=='Alert':x.until=0
        if x.note and not x.until and x.state!='Emergency':
            x.until=now+t['notice']
        ident=(key,x.state,x.data.get('job',''),x.data.get('event_id',x.data.get('value','')) if x.note else '')
        if not same and x.state!='Emergency' and x.note and now-self.last.get(ident,-1e6)<t['cooldown']:
            return
        if (x.cat=='Infrastructure' and x.data.get('recovered') and not x.note
                and self.physical and not self.cfg['dnd']):
            # Partial recovery shares an active outage; do not expire that outage.
            x.data['back_until']=float('inf')
            x.data['_banner']=True
            self.enqueue(x,now)
        if x.cat=='Printing' and x.state in ACTIVE and old and old.note:
            # Never queue a previous job's celebration over a new protected job.
            token=old.data.get('_ticket')
            self.tickets.pop(token,None)
            self.received.pop(token,None)
        if self.physical and x.note and x.state!='Emergency' and not self.cfg['dnd']:
            if same and old.data.get('_ticket') in self.tickets:
                token=old.data['_ticket']
                x.data['_ticket']=token
                x.data['_queued']=old.data.get('_queued',old.since)
                self.tickets[token]=x
            else:self.enqueue(x,now)
        if x.state in ATTENTION and x.cat not in ('Printing','Personal') and not x.note and not same:
            x.data['attention_until']=now+t['notice']
        if same and old.data.get('attention_until',0)>now:x.data['attention_until']=old.data['attention_until']
        if x.cat=='Printing' and x.state in ('Disconnected','Stale','Unavailable') and old and (old.state in ACTIVE or old.data.get('protected')):
            x.data['protected']=True
        if not same or old.front!=x.front:
            self.revision+=1
            detail=x.state
            if x.cat=='Infrastructure' and 'count' in x.data:
                from .kuma import summary
                detail=summary(x,now)
            self.history.appendleft((time.strftime('%H:%M:%S'),x.cat,x.name,detail))
            self.last[ident]=now
        if len(self.last)>1024:
            self.last={item:t0 for item,t0 in self.last.items() if now-t0<t['cooldown']}
        while len(self.last)>1024:self.last.pop(next(iter(self.last)))
        self.jobs[key]=x
        self.epoch+=1

    def focus(self,target,now,running):
        # target is (category, display name), never a raw window title.
        if self.candidate!=target:
            self.candidate=target
            self.entered=now
        t=self.cfg['timing']
        if self.last_fore and self.last_fore[0]=='Gaming':
            if self.last_fore[1] not in running:
                self.last_fore=None
            elif target==self.last_fore:
                self.grace_until=now+t['grace']
            elif now<self.grace_until and (not target or target[0]!='Gaming'):
                return
        if target!=self.last_fore and (not target or now-self.entered>=t['activation']):
            self.last_fore=target
            if target and target[0]=='Gaming':
                self.grace_until=now+t['grace']
        if self.last_fore:
            c,n=self.last_fore
            self.put(Activity(c,n,'Playing' if c=='Gaming' else 'Focused',front=True,key='focus'),now)
        else:
            self.drop('focus')

    def printer_phase(self,rows,now,period):
        """Restart only the protected portrait ring on a new incident, never on a poll."""
        from .familiars import printer_id
        faults={printer_id(x):(x.state,str(x.data.get('hms') or '')) for x in rows
                if x.state in ('Error','Failed') or x.data.get('pose')=='HMS'
                or x.data.get('protected') and x.state in ('Disconnected','Stale','Unavailable')}
        fresh=[key for key,value in faults.items() if self.faults.get(key)!=value]
        self.faults=faults
        if not faults:
            self.fault_focus=None
            return None
        if fresh or self.fault_focus not in faults:
            self.fault_focus=(fresh or list(faults))[0]
            self.fault_at=now
        return self.fault_focus,max(0,int((now-self.fault_at)//period))

    def layout(self,now):
        cfg=self.cfg
        t=cfg['timing']
        from .planner import finalize,split_pin,candidates,coalesce
        period=max(1,t['rotate'])
        if self.physical:
            from .output import output_period
            period=max(period,output_period(cfg))
        if self.next_turn is None:self.next_turn=now+period
        # A snapshot owns only its slot. Printer and category turns continue.
        if now>=self.next_turn:
            # Never skip unseen jobs when the app slept or polling was delayed.
            self.turn+=1
            self.next_turn=now+period
        tick=self.turn
        # Layout hold is separate from widget rotation and preview animation.
        if self.next_category is None:self.next_category=now+max(period,t['hold'])
        if now>=self.next_category:
            self.category_turn+=1
            self.next_category=now+max(period,t['hold'])
        groups=defaultdict(list)
        if self.physical and not self.cfg['dnd']:
            for item in tuple(self.jobs.values()):
                if item.note and not item.data.get('_ticket') and item.state!='Emergency' and (not item.until or item.until>now):
                    self.enqueue(item)
        for x in self.eligible(now):
            if not cfg['enabled'].get(x.cat,True) and x.cat not in ('Gaming','Printing') and x.state!='Emergency':
                continue
            if (x.note or x.cat=='Infrastructure') and cfg['dnd'] and x.state!='Emergency':continue
            if x.cat=='Printing' and x.state in ('Stale','Disconnected') and not x.data.get('protected'):
                x.want=1
            groups[x.cat].append(x)
        emergency=next((x for x in groups['Home'] if x.state=='Emergency' and x.key in cfg['emergency']),None)
        if emergency:
            self.overlay.wanted=False
            # An interruption invalidates any incomplete reading window.
            self.received.clear()
            self.prev=['Home']*5
            return finalize(Layout(self.prev[:],{'Home':[emergency]},'#FF364E',True),cfg,now,tick)
        personal='Personal'
        groups[personal].append(Activity(personal,'Idle'))
        raw=cfg['pins'] if cfg['automatic'] else cfg['manual']
        pins=[split_pin(v)[0] for v in raw]
        for key in pins:
            if key and key not in groups and (not cfg['automatic'] or key=='PC' or any(p.startswith(key+':') for p in raw)):
                groups[key]=[Activity(key,'No signal','Unavailable')]
        def score(x):
            return min(4,max(1,x.priority or cfg['priority'].get(x.cat,0) or
                    (4 if x.state in ATTENTION or x.note else 3 if x.front else 1 if x.cat==personal else 2)))
        groups={c:sorted(rows,key=lambda a:(-score(a),a.data.get('_ticket',1e12),a.key)) for c,rows in groups.items() if rows}
        for category in ('AI','Creation','Productivity'):
            if category in groups:groups[category]=coalesce(groups[category])
        pools=candidates(groups,cfg,tick,now,raw)
        groups={c:rows for c,rows in groups.items() if pools[c] or c in pins or c=='Personal'}
        active=any(x.state in ACTIVE or x.data.get('protected') for x in groups.get('Printing',[]))
        game=any(x.front for x in groups.get('Gaming',[]))
        reserve={'Printing':max(1,min(3,cfg['print_min'])) if active else 0,'Gaming':max(2,min(4,cfg['protect'])) if game else 0}
        for c,rows in groups.items():
            if game and c=='Printing' and cfg['automatic']:continue
            reserve[c]=max(reserve.get(c,0),max(x.minimum for x in rows))
        if active and cfg['automatic'] and not game:
            # Protect one portrait per running machine before expanding the focused app.
            printers=sum(1 for x in groups['Printing'] if x.state in ACTIVE or x.data.get('protected'))
            pinned=Counter(pin for pin in pins if pin and pin!='Printing' and (pin in groups or pin=='PC'))
            required=Counter(reserve) | pinned
            space=5-sum(total for cat,total in required.items() if cat!='Printing')
            reserve['Printing']=max(reserve['Printing'],min(3,printers,space,cfg['requests'].get('Printing',5)))
        if reserve['Printing']+reserve['Gaming']>5:
            # Ordinary notices can never consume an oversubscribed protected slot.
            reserve['Printing']=max(1,5-reserve['Gaming'])
        if sum(reserve.values())>5:
            reserve={'Printing':int(active),'Gaming':2 if game else 0}
        for c in list(reserve):
            if c in groups:reserve[c]=min(reserve[c],len(pools[c]))
        slots=[None]*5
        used=Counter()
        def claim(c,i):
            slots[i]=c
            used[c]+=1
        for c in sorted(reserve,key=lambda c:(c!='Gaming',c)):
            choices=[i for i in range(5) if slots[i] is None]
            choices.sort(key=lambda i:(pins[i]!=c,self.prev[i]!=c,bool(pins[i]),i))
            for i in choices[:reserve[c]]:claim(c,i)
        def add(c,cap=5):
            free=[i for i,v in enumerate(slots) if not v]
            if not free or used[c]>=cap:return
            claim(c,min(free,key=lambda i:(pins[i]!=c,self.prev[i]!=c,bool(pins[i]),i)))
        def weight(c):return max(map(score,groups[c]))
        def rotate(cs):
            cs=sorted(cs)
            if not cs:return []
            offset=self.category_turn%len(cs)
            return cs[offset:]+cs[:offset]
        def demand(c):
            cap=min(4 if c=='Gaming' else 5,cfg['requests'].get(c,5),len(pools[c]),max(x.want or 5 for x in groups[c]))
            if c=='Printing' and game:return reserve[c] or 1
            return cap
        if cfg['automatic']:
            def needs_panel(c):
                return any(x.note or x.state=='Alert' or x.data.get('attention_until',0)>now
                           or x.data.get('_banner') and x.data.get('back_until',0)>now for x in groups[c])

            def notice_order(c):
                # Acknowledged cards keep their reading window. Pending events share
                # scarce positions with ongoing pressure and ordinary warnings.
                reading=any(x.data.get('_ticket') in self.received for x in groups[c])
                return not reading,-weight(c)

            for c in sorted(rotate([c for c in groups if needs_panel(c)]),key=notice_order):
                add(c,1)
        for i,c in enumerate(pins):
            if cfg['automatic'] and game and c=='Printing' and used[c]>=max(1,reserve[c]):continue
            if not slots[i] and c and c in groups and used[c]<len(pools[c]) and (c!='Gaming' or used[c]<4):
                claim(c,i)
                groups.setdefault(c,[Activity(c,'No signal','Unavailable')])
        if cfg['automatic']:
            fg=sorted([c for c in groups if any(x.front for x in groups[c])],key=lambda c:(c!='Gaming',-weight(c),c))
            if not fg and any(x.state=='Completed' for x in groups.get('Printing',[])) and not game:
                fg=['Printing']
            if not fg and active:
                fg=['Printing']
                if 'AI' in groups and not any(x.state in ATTENTION for x in groups['Printing']):
                    add('AI',1)
            if not fg and 'AI' in groups and 'Creation' not in groups:
                add('AI',1)
            if not fg and not active:
                fg=[c for c in groups if c not in ('Personal','PC') and any(v.data.get('expand') for v in groups[c])]
            if not game and active and any(v.data.get('intro',0)>now for v in groups['Printing']):
                fg=['Printing']+[c for c in fg if c!='Printing']
            for c in dict.fromkeys(fg):
                cap=demand(c)
                if c=='Gaming' and active and any(k not in ('Gaming','Printing',personal) for k in groups):
                    cap=min(cap,max(reserve[c],3))
                if c=='Printing' and not any(x.data.get('intro',0)>now for x in groups[c]):
                    others=[z for z in groups if z not in (personal,'PC','Printing') and any(not y.note for y in groups[z])]
                    if others and not game:cap=min(cap,4)
                for _ in range(cap):add(c,cap)
            bg=[c for c in groups if c not in fg and c!=personal and (not game or c!='Printing') and any(not x.note for x in groups[c])]
            for _ in range(5):
                for c in sorted(rotate(bg),key=lambda c:-weight(c)):
                    add(c,demand(c))
        slots=[s or personal for s in slots]
        if cfg['automatic'] and game and active and 'Printing' not in pins:
            # Protected minimum remains authoritative. Release only extra automatic print panels.
            extras=[i for i,c in enumerate(slots) if c=='Printing'][reserve['Printing']:]
            for i in extras:slots[i]=personal
        if not active and not game and cfg['automatic'] and not any(pins):
            # Use all available idle screens, while preserving personal widgets on PC idle.
            if set(groups)=={personal,'PC'} and not any(x.state=='Alert' for x in groups['PC']):
                slots=['PC']*min(demand('PC'),2)+[personal]*(5-min(demand('PC'),2))
        # Hold ordinary switches only while old allocations remain eligible.
        if (now-self.changed<t['hold'] and all(c in groups for c in self.prev)
            and all(self.prev.count(c)>=n for c,n in reserve.items())
            and all(self.prev.count(c)<=demand(c) for c in set(self.prev) if c!=personal)
            and not (game and self.prev.count('Printing')>reserve['Printing'])
            and not any(x.note or x.state=='Alert' or x.front or x.data.get('intro',0)>now or x.data.get('attention_until',0)>now for v in groups.values() for x in v)
            and pins==['']*5 and self.prev!=['Home']*5 and not (active and not game and self.prev.count('Printing')<slots.count('Printing'))):
            slots=self.prev
        if slots!=self.prev:
            self.changed=now
            self.prev=slots[:]
        first=next((c for c in slots if c!='Personal'),personal)
        if any(z.front for z in groups.get('Creation',[])):first='Creation'
        rgb=cfg['colors'].get(first,cfg['accent'])
        if game:rgb=cfg['game_colors'].get(groups['Gaming'][0].name,cfg['colors']['Gaming'])
        if 'AI' in slots and not game and 'Printing' not in slots:
            agent=groups['AI'][0]
            rgb={'Failed':'#FF3348','Completed':'#52F3A1','Waiting for input':'#FFB350'}.get(agent.state,cfg['colors']['AI'])
        if 'Printing' in slots and (not game or cfg['interrupt']):
            x=groups['Printing'][0]
            if x.state in ('Error','Failed'):rgb='#FF354F'
            elif x.state in ('Paused','Filament change'):rgb='#FF903D'
            elif x.state=='Completed':rgb='#43F987'
            elif first=='Printing':rgb=cfg['colors'].get(x.name,rgb)
        if not game and 'PC' in slots and any(x.state=='Alert' for x in groups['PC']) and not any(x.state in ATTENTION for x in groups.get('Printing',[])):
            rgb='#FF8240'
        protected=groups.get('Printing',()) if game and slots.count('Printing')==1 else ()
        phase=self.printer_phase(protected,now,period)
        result=finalize(Layout(slots,groups,rgb),cfg,now,tick,self.previous_cards,pools,phase)
        visible=self.overlay.apply(result,cfg,now,self.physical,pools,self.previous_cards)
        self.previous_cards=result.cards
        self.prev=result.slots[:]
        return visible


def night(cfg,hour):
    a,b=cfg['start'],cfg['end']
    return cfg['night'] and (a<=hour<b if a<=b else hour>=a or hour<b)

