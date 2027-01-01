"""Frigate via Home Assistant. Subscribe to event metadata, pull one event crop on demand."""
from collections import OrderedDict
from dataclasses import dataclass,replace
from types import MappingProxyType
from urllib.parse import urlsplit
from PIL import Image, ImageDraw, ImageOps, ImageEnhance
import io,ipaddress,json,math,re,socket,threading,time

from .sources import get,home_key,secret

TYPE='Frigate snapshot'
MAX_PENDING=12
MAX_AGE=75
NAME=r'[A-Za-z0-9_-]{1,80}'
ID=r'[0-9]{9,13}(?:\.[0-9]{1,9})?-[A-Za-z0-9_-]{1,64}'


def sample(services):
    ha=next((v['url'] for v in services.values() if v.get('type') in
             ('Home Assistant','HA Bambu','HA Weather','HA Calendar') and v.get('enabled')), 'http://127.0.0.1:8123')
    return dict(type=TYPE,url=ha,enabled=False,topic='frigate/events',cameras={'demo_cam':'GATE 01'},
                zones={'demo_cam':['entry']},labels=['person'],score=.75,cooldown=60,repeat=300,hold=10,
                label_cooldowns={},camera_priority={},zone_priority={},encounters={},encounter_seconds=3)


def validate(s):
    if set(s)-set(sample({})) or s.get('type')!=TYPE:raise ValueError('Use the Frigate template')
    if type(s.get('enabled'))!=bool:raise ValueError('Invalid Frigate switch')
    u=urlsplit(s['url'])
    if u.scheme not in ('http','https') or not u.hostname or u.username is not None or u.password is not None or u.query or u.fragment or u.path.rstrip('/'):
        raise ValueError('Use the existing local Home Assistant origin')
    if u.port==0:raise ValueError('Invalid port')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}/events',s['topic']):raise ValueError('One event topic required')
    cameras=s['cameras']
    if not isinstance(cameras,dict) or not 1<=len(cameras)<=64:raise ValueError('Select cameras')
    for camera,name in cameras.items():
        if not re.fullmatch(NAME,camera) or not re.fullmatch(r'[A-Za-z0-9 _-]{1,20}',name) or not name.strip():
            raise ValueError('Use short display aliases')
    if not isinstance(s['zones'],dict) or set(s['zones'])-set(cameras):raise ValueError('Check zones')
    for items in [s['labels'],*s['zones'].values()]:
        if type(items)!=list or len(items)>64 or not all(type(v)==str and re.fullmatch(NAME,v) for v in items):raise ValueError('Check object or zone filter')
    if not s['labels'] or type(s['score']) not in (float,int) or not 0<=s['score']<=1:raise ValueError('Check detection score')
    def numbers(mapping,allowed,maximum):
        if (type(mapping)!=dict or set(mapping)-set(allowed) or
            any(type(v)!=int or not 0<=v<=maximum for v in mapping.values())):
            raise ValueError('Invalid Frigate override')
    numbers(s.get('label_cooldowns',{}),s['labels'],3600)
    numbers(s.get('camera_priority',{}),cameras,100)
    weights=s.get('zone_priority',{})
    if type(weights)!=dict or set(weights)-set(cameras):raise ValueError('Check zone priorities')
    for cam,table in weights.items():numbers(table,s['zones'].get(cam,()),100)
    links=s.get('encounters',{})
    window=s.get('encounter_seconds',3)
    if (type(links)!=dict or set(links)-set(cameras) or
        any(type(g)!=str or not re.fullmatch(NAME,g) for g in links.values()) or
        type(window)!=int or not 1<=window<=10):raise ValueError('Check overlapping cameras')
    for k,minimum in [('cooldown',1),('repeat',1),('hold',1)]:
        if type(s[k])!=int or not minimum<=s[k]<=3600:raise ValueError('Check camera timing')


@dataclass(frozen=True)
class Event:
    code:str
    camera:str
    label:str
    confidence:float
    stamp:float
    zones:tuple=()
    new:bool=False


def parse(packet,s,wall):
    """Never retain the broker message or an event-supplied URL."""
    try:
        if packet.get('topic')!=s['topic'] or packet.get('retain',True):return
        raw=packet['payload']
        if not isinstance(raw,str) or len(raw)>65536:return
        msg=json.loads(raw)
        if msg.get('type') not in ('new','update','end'):return
        x=msg['after']
        cam=x['camera']
        if cam not in s['cameras'] or x['label'] not in s['labels']:return
        if x['false_positive'] is not False or x.get('has_snapshot') is not True:return
        if not re.fullmatch(ID,x['id']):return
        previous=msg.get('before') or {}
        if previous.get('id',x['id'])!=x['id'] or previous.get('camera',cam)!=cam:return
        zones=s['zones'].get(cam,[])
        snap=x.get('snapshot') or {}
        t=snap.get('frame_time',x.get('frame_time'))
        score=snap.get('score',x.get('top_score',x.get('score')))
        if type(t) not in (float,int) or not -5<=wall-t<=MAX_AGE:return
        if type(score) not in (float,int) or not s['score']<=score<=1:return
        matches=tuple(z for z in zones if any(isinstance(x.get(k),list) and z in x[k]
                                             for k in ('entered_zones','current_zones')))
        if zones and not matches:return
        # The first usable snapshot often arrives on an update, after tracking started.
        tracked=msg['type']=='new' or type(x.get('start_time')) in (float,int)
        return Event(x['id'],cam,x['label'],score,t,matches,tracked)
    except (KeyError,TypeError,AttributeError,ValueError,OverflowError,RecursionError):return


def snapshot(raw,box=None):
    """Decode the event crop. Only local full-frame fixtures supply original pixel boxes."""
    if len(raw)>2_000_000:raise ValueError('Snapshot size limit')
    with Image.open(io.BytesIO(raw)) as pic:
        w,h=pic.size
        if pic.format!='JPEG' or min(w,h)<16 or w*h>8000000:raise ValueError('Expected event JPEG')
        if box is not None:
            x,y,right,bottom=box
            if not 0<=x<right<=w or not 0<=y<bottom<=h:raise ValueError('Invalid detection bounds')
            size=min(w,h,math.ceil(max(right-x,bottom-y)*1.45))
            if size<max(right-x,bottom-y):raise ValueError('Oversize detection')
            left=max(0,min(w-size,(x+right-size)//2))
            top=max(0,min(h-size,(y+bottom-size)//2))
            pic=pic.crop((left,top,left+size,top+size))
        elif abs(w-h)>1:
            # Frigate may ignore crop=1 if it only has a burned-in recording.
            raise ValueError('Object crop unavailable')
        return ImageOps.fit(pic.convert('RGB'),(128,128),method=Image.Resampling.LANCZOS)


def frame(img,alias,label,confidence,stamp,fixture=False):
    """Native HUD. Keep the subject clear and reserve the edges for alert metadata."""
    from .hud import font
    cyan='#37F6F6'
    amber='#FFB950'
    ink='#041024'
    out=ImageEnhance.Contrast(img.convert('RGB')).enhance(1.12)
    brush=ImageDraw.Draw(out,'RGBA')
    for y in range(20,105,4):brush.line((0,y,127,y),fill=(3,19,37,26))
    brush.rectangle((0,0,127,19),fill=ink)
    brush.rectangle((0,105,127,127),fill=ink)
    brush.line((0,19,96,19,102,15,127,15),fill=cyan,width=1)
    brush.line((0,109,16,109,22,105,127,105),fill=cyan)
    def label_at(x,y,title,pt,width,col,anchor):
        face=font(pt)
        while len(title)>1 and face.getlength(title)>width:title=title[:-1]
        brush.text((x,y),title,font=face,fill=col,anchor=anchor)
    brush.polygon([(4,9),(9,4),(14,9),(9,14)],fill=amber)
    label_at(18,9,alias.upper(),12,108,cyan,'lm')
    for x,dx in [(5,1),(122,-1)]:
        for y,dy in [(25,1),(99,-1)]:
            for color,weight in [(ink,4),(cyan,2)]:
                brush.line((x+dx*11,y,x,y,x,y+dy*11),fill=color,width=weight)
    for y in range(32,96,6):brush.line((1,y,2+(y%3==0)*2,y),fill=cyan)
    label_at(5,117,label.upper(),12,72,'white','lm')
    label_at(123,117,f'{confidence:.0%}',13,42,amber,'rm')
    badge='SIM' if fixture else time.strftime('%H:%M',time.localtime(stamp))
    brush.rectangle((82,87,116,99),fill=ink)
    label_at(99,93,badge,10,33,cyan,'mm')
    return out


def event_image(base,token,item):
    # The Frigate integration forwards these options to its event-ID snapshot endpoint.
    if not token or not re.fullmatch(ID,item.code):raise ValueError('Event reference')
    url='/api/frigate/notifications/'+item.code+'/snapshot.jpg?crop=1&bbox=0&timestamp=0&height=256'
    return get(base,url,token,binary=True)


def fingerprint(pic):
    thumb=pic.convert('L').resize((9,8),Image.Resampling.LANCZOS)
    values=thumb.tobytes()
    mask=sum((values[i]>values[i+1])<<i for i in range(72) if i%9<8)
    return mask,pic.resize((8,8)).tobytes()


@dataclass
class Pending:
    event:Event
    failures:int=0
    due:float=0


class Filter:
    """Owned by the subscriber thread. Only the one offered crop can await a receipt."""
    def __init__(self,settings):
        validate(settings)
        self.cfg=settings
        self.seen=OrderedDict()
        self.pending=OrderedDict()
        self.cool={}
        self.recent=OrderedDict()
        self.offered=None
        self.paired=set()
        self.fetched=0
        self.repeated=0

    def expire(self,now,wall):
        for mapping in (self.seen,self.cool,self.recent):
            for key,expiry in list(mapping.items()):
                if expiry<=now:del mapping[key]
        self.paired.intersection_update(old.code for old,_,_ in self.recent)
        for code,row in list(self.pending.items()):
            if wall-row.event.stamp>MAX_AGE:del self.pending[code]

    def priority(self,event):
        camera=self.cfg.get('camera_priority',{}).get(event.camera,0)
        weights=self.cfg.get('zone_priority',{}).get(event.camera,{})
        return camera+max((weights.get(z,0) for z in event.zones),default=0)

    def encounter(self,a,b):
        # Only explicitly linked overlapping views with a shared configured zone.
        links=self.cfg.get('encounters',{})
        return (a.camera!=b.camera and a.label==b.label and
                links.get(a.camera) and links[a.camera]==links.get(b.camera) and
                abs(a.stamp-b.stamp)<=self.cfg.get('encounter_seconds',3) and
                bool(set(a.zones).intersection(b.zones)))

    def accept(self,msg,now,wall):
        event=parse(msg,self.cfg,wall)
        if not event:return
        self.expire(now,wall)
        code=event.code
        if code in self.seen or self.offered and self.offered[0].code==code:return
        row=self.pending.get(code)
        if row:
            old=row.event
            if (old.camera,old.label)!=(event.camera,event.label) or old.stamp>event.stamp:return
            row.event=replace(event,new=event.new or old.new)
            return
        if not event.new and now<self.cool.get((event.camera,event.label),0) and any(
                (old.camera,old.label,old.stamp)==(event.camera,event.label,event.stamp) for old,_,_ in self.recent):
            return
        self.enqueue(event)

    def enqueue(self,event,due=0):
        if len(self.pending)>=MAX_PENDING:
            lowest=min(self.pending,key=lambda k:self.priority(self.pending[k].event))
            if self.priority(event)<=self.priority(self.pending[lowest].event):return
            del self.pending[lowest]
        self.pending[event.code]=Pending(event,due=due)

    def remember(self,event,now):
        self.seen[event.code]=now+max(300,self.cfg['repeat'])
        if len(self.seen)>2048:self.seen.popitem(last=False)

    def finish(self,delivered,now):
        if not self.offered:return
        event,mask,mini=self.offered
        self.offered=None
        if not delivered:
            self.enqueue(event,now+2)
            return
        self.remember(event,now)
        seconds=self.cfg.get('label_cooldowns',{}).get(event.label,self.cfg['cooldown'])
        self.cool[event.camera,event.label]=now+seconds
        self.recent[event,mask,mini]=now+self.cfg['repeat']
        if len(self.recent)>64:self.recent.popitem(last=False)

    def consume(self,fetch,now,wall,*,defer=False):
        """One eligible pull per permit. Standalone consumers acknowledge on return."""
        self.expire(now,wall)
        if self.offered:return
        for row in sorted(self.pending.values(),key=lambda r:-self.priority(r.event)):
            event=row.event
            if row.due>now:continue
            # One-to-one only. Multiple plausible subjects in either view are ambiguous.
            matches=[old for old,_,_ in self.recent if self.encounter(event,old)]
            if len(matches)==1 and matches[0].code not in self.paired:
                # Consume the single matching opportunity even when ambiguous. Otherwise
                # removing one candidate would make its neighbor look unique next tick.
                self.paired.add(matches[0].code)
                if sum(bool(self.encounter(r.event,matches[0])) for r in self.pending.values())==1:
                    self.remember(event,now)
                    del self.pending[event.code]
                    continue
            if now<self.cool.get((event.camera,event.label),0):continue
            self.fetched+=1
            try:
                crop=snapshot(fetch(event))
                mask,mini=fingerprint(crop)
                rgb=frame(crop,self.cfg['cameras'][event.camera],event.label,event.confidence,event.stamp).tobytes()
            except Exception:
                row.failures+=1
                if row.failures>=3:del self.pending[event.code]
                else:row.due=now+2**row.failures
                raise
            del self.pending[event.code]
            for old,prior,patch in self.recent:
                if (old.camera,old.label)!=(event.camera,event.label):continue
                # Similar pixels alone cannot identify a different tracked object.
                if event.new or old.stamp!=event.stamp:continue
                if mini==patch or ((mask^prior).bit_count()<=5 and sum(abs(v-q) for v,q in zip(mini,patch))<=len(mini)*6):
                    self.repeated+=1
                    self.remember(event,now)
                    return
            self.offered=event,mask,mini
            if not defer:self.finish(True,now)
            return event,rgb


class Overlay:
    """One short-lived lease over the normal five-card plan. Never enters the alarm allocator."""
    def __init__(self):
        self.active=None
        self.slot=None
        self.serial=0
        self.release_at=None
        self.ready_at=None
        self.displaced=None
        self.restore=False
        self.wanted=False
        self.until=0
        self.receipt=None

    def settle(self,ok):
        callback,self.receipt=self.receipt,None
        if callback:callback(ok)


    def begin(self,event,rgb,now,hold=10,receipt=None):
        if self.active or self.restore or len(rgb)!=128*128*3:return False
        self.receipt=receipt
        self.serial+=1
        self.active=(event,rgb,hold)
        self.until=now+MAX_AGE
        self.release_at=None
        return True

    def confirm(self,ticket,at):
        if self.active and ticket==-2*self.serial and self.slot is not None and self.release_at is None:
            self.release_at=at+self.active[2]
            self.settle(True)
        elif self.restore and ticket==1-2*self.serial:
            self.restore=False
            self.slot=None
            self.displaced=None
            self.ready_at=at

    def clear(self):
        self.settle(False)
        self.active=None
        self.restore=False
        self.slot=self.displaced=self.release_at=None
        self.wanted=False

    def pick(self,layout,cfg):
        if layout.override or cfg['dnd'] or not cfg['enabled'].get('Home',True) or not cfg['automatic']:return None
        count=layout.slots.count
        def allowed(i,c):
            if cfg['pins'][i] or c.ticket or c.item.note:return False
            if c.cat in ('Home','Infrastructure') or c.item.state in ('Alert','Waiting for input','Failed','Error','Paused'):return False
            if c.cat=='Gaming' and count(c.cat)<=max(2,cfg['protect']):return False
            if c.cat=='Printing':
                if count(c.cat)<=max(1,cfg['print_min']) or c.role in ('portrait','diagnosis'):return False
            return True
        slots=[i for i,c in enumerate(layout.cards) if allowed(i,c)]
        if self.slot in slots:return self.slot
        order=('Personal','PC','Productivity','Creation','AI','Gaming','Printing')
        return min(slots,key=lambda i:(order.index(layout.cards[i].cat),-i)) if slots else None

    def apply(self,layout,cfg,now,physical,pools=None,previous=()):
        from .planner import Card,Record,validate,freeze
        pos=self.pick(layout,cfg)
        self.wanted=pos is not None and self.active is None and not self.restore
        if not (self.active or self.restore):return layout
        if cfg['dnd'] or not cfg['enabled'].get('Home',True):
            self.clear()
            return layout
        if layout.override:return layout
        returning=self.restore
        if self.active and (self.release_at is not None and self.release_at<=now or
                            self.release_at is None and now>=self.until):
            self.settle(False)
            self.active=None
            returning=self.slot is not None
            self.restore=physical and returning
        cards=list(layout.cards)
        if returning:
            # Resolve only the displaced widget against live candidates. Never replay an
            # old card over newly protected work or roll back other slots' turn counters.
            i=self.slot
            c=cards[i]
            if (self.displaced and self.displaced[0]==c.cat=='Personal' and pos==i and
                    all(v.identity!=self.displaced for v in cards)):
                for row,role,entity,key in (pools or {}).get(c.cat,()):
                    if (c.cat,entity,key,role)==self.displaced and not row.note:
                        rec=Record(row.cat,row.name,row.state,row.key,freeze(row.data),row.since,row.note,row.front)
                        cards[i]=c=Card(c.cat,entity,key,role,rec)
                        break
            if physical:
                if c.ticket:return layout
                cards[i]=replace(c,ticket=1-2*self.serial)
            else:self.slot=self.displaced=None
            return replace(layout,cards=validate(tuple(cards),False))
        if not self.active:return layout
        if self.slot is not None and self.slot!=pos:
            # Don't move the same photo to another LCD on a priority switch.
            self.settle(False)
            self.active=None
            self.restore=physical
            if not physical:self.slot=self.displaced=None
            return layout
        if pos is None:return layout
        event,pixels,hold=self.active
        self.slot=pos
        if self.displaced is None:
            # Capture what occupied the LCD before this tick, even at a turn boundary.
            last=previous[pos] if len(previous)==5 else cards[pos]
            self.displaced=last.identity if last.cat==cards[pos].cat else cards[pos].identity
        if not physical and self.release_at is None:
            self.release_at=now+hold
            self.settle(True)
        # Opaque session identity; no raw MQTT identifier or camera name in display history.
        uid='snapshot:'+str(self.serial)
        record=Record('Home','Frigate','Detected',uid,MappingProxyType({'pixels':pixels}),now,True,False)
        cards[pos]=Card('Home','Frigate',uid,'snapshot',record,-2*self.serial)
        slots=list(layout.slots)
        slots[pos]='Home'
        return replace(layout,slots=slots,cards=validate(tuple(cards),False))


def simulate(which=0):
    """Synthetic zone trip and subject, including an off-center target. No external images."""
    im=Image.new('RGB',(640,360),'#121E35')
    b=ImageDraw.Draw(im)
    for y in range(360):
        b.line((0,y,639,y),fill=(13+y//12,34+y//8,62+y//6))
    for x in range(0,640,35):
        b.rectangle((x,0,x+3,283),fill='#0C1A30')
        b.rectangle((x+3,0,x+4,283),fill='#296176')
    b.rectangle((348,34,615,298),fill='#101F34',outline='#587486',width=6)
    b.rectangle((367,44,588,286),fill='#264052')
    for y in range(46,284,16):b.line((367,y,588,y),fill='#1D3040',width=3)
    b.polygon([(0,295),(639,295),(639,359),(0,359)],fill='#162842')
    if which==0:
        b.ellipse((444,97,495,152),fill='#FFAD64',outline='#FFCD8C',width=3)
        b.polygon([(444,155),(496,155),(518,185),(495,246),(453,246),(430,175)],fill='#F56941')
        b.line((450,165,469,184,488,165),fill='#FFD284',width=7)
        b.line((422,225,436,172),fill='#FE9C5F',width=18)
        b.line((514,176,532,225),fill='#FE9C5F',width=18)
        b.line((458,238,455,301),fill='#08192F',width=21)
        b.line((488,238,500,301),fill='#08192F',width=21)
        box=(410,96,537,300)
        title='person'
    else:
        b.polygon([(402,189),(426,143),(518,143),(552,189),(573,199),(573,251),(373,251),(373,207)],fill='#A8419F',outline='#FFE1B9',width=4)
        b.polygon([(413,185),(432,151),(510,151),(534,185)],fill='#0A1B3B')
        b.rectangle((386,205,558,212),fill='#FDA141')
        for cx in (408,535):
            b.ellipse((cx-21,226,cx+21,268),fill='#030F22',outline='#98F5F9',width=4)
        box=(372,143,576,269)
        title='car'
    out=io.BytesIO()
    im.save(out,'JPEG',quality=92)
    face=frame(snapshot(out.getvalue(),box),'TEST 0'+str(which+1),title,.96-which*.04,0,True)
    return Event('sim','fixture',title,.96,0),face.tobytes()

def connection(base,token,topic):
    """The existing HA MQTT integration is the only broker client required."""
    from websockets.sync.client import connect
    u=urlsplit(base)
    addr=socket.gethostbyname(u.hostname)
    address=ipaddress.ip_address(addr)
    if not token or address.version!=4 or not address.is_private or address.is_unspecified or address.is_link_local or address.is_multicast:
        raise ValueError('Use local Home Assistant')
    secure=u.scheme=='https'
    dest=('wss' if secure else 'ws')+'://'+u.netloc+'/api/websocket'
    # Check the exact route before sending an HA credential; no redirect or proxy.
    sock=socket.create_connection((addr,u.port or (443 if secure else 80)),timeout=5)
    try:
        ws=connect(dest,sock=sock,proxy=None,open_timeout=5,close_timeout=2,
                   compression=None,max_size=131072,max_queue=8,ping_interval=30,ping_timeout=15)
        try:
            if json.loads(ws.recv(5))['type']!='auth_required':raise ValueError('Expected challenge')
            ws.send(json.dumps(dict(type='auth',access_token=token)))
            if json.loads(ws.recv(5))['type']!='auth_ok':raise PermissionError('Check Studio credential')
            ws.send(json.dumps(dict(id=1,type='mqtt/subscribe',topic=topic)))
            reply=json.loads(ws.recv(6))
            if reply.get('type')!='result' or reply.get('id')!=1 or not reply.get('success'):
                raise PermissionError('MQTT subscription denied')
            return ws
        except Exception:
            ws.close()
            raise
    except Exception:
        sock.close()
        raise


class Subscriber:
    """One opt-in HA subscriber. No HA service calls, camera polling, or broker writes."""
    def __init__(self,cfg):
        from queue import Queue
        self.rules=Filter(cfg)
        self.status='Connecting'
        self.stop=threading.Event()
        self.permit=threading.Event()
        self.inbox=Queue(maxsize=1)
        self.receipts=Queue(maxsize=1)
        self.thread=threading.Thread(target=self.run,daemon=True,name='Studio event subscriber')

    def run(self):
        s=self.rules.cfg
        delay=3
        while not self.stop.is_set():
            try:
                key=secret(home_key(s['url']))
                if not key:raise PermissionError
                with connection(s['url'],key,s['topic']) as ws:
                    self.status='Connected / events'
                    delay=3
                    while not self.stop.is_set():
                        try:
                            msg=json.loads(ws.recv(timeout=.4))
                            if msg.get('id')==1 and msg.get('type')=='event':
                                self.rules.accept(msg['event'],time.monotonic(),time.time())
                        except TimeoutError:pass
                        self.service(key)
            except Exception:
                self.status='Event feed offline'
                if self.stop.wait(delay):return
                delay=min(60,delay*2)

    def service(self,key):
        """Drain display receipts even while an overlay owns the slot."""
        from queue import Empty
        s=self.rules.cfg
        now,wall=time.monotonic(),time.time()
        try:self.rules.finish(self.receipts.get_nowait(),now)
        except Empty:pass
        self.rules.expire(now,wall)
        if not self.permit.is_set() or self.stop.is_set() or self.rules.offered:return
        if self.inbox.empty() and self.rules.pending:
            try:
                found=self.rules.consume(lambda ev:event_image(s['url'],key,ev),now,wall,defer=True)
                self.status='Connected / events'
                if found:
                    if self.permit.is_set() and not self.stop.is_set() and time.time()-found[0].stamp<=MAX_AGE:
                        self.permit.clear()
                        self.inbox.put_nowait(found)
                    else:self.rules.finish(False,time.monotonic())
            except Exception:
                self.status='Crop unavailable'

    def pulse(self,engine,now):
        from queue import Empty
        view=engine.overlay
        if not view.wanted:self.permit.clear()
        try:item,rgb=self.inbox.get_nowait()
        except Empty:
            if view.wanted:self.permit.set()
            return
        self.permit.clear()
        if not view.wanted or time.time()-item.stamp>MAX_AGE or not view.begin(
                item,rgb,now,self.rules.cfg['hold'],self.receipts.put_nowait):
            self.receipts.put_nowait(False)
