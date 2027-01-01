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
                zones={'demo_cam':['entry']},labels=['person'],score=.75,cooldown=60,repeat=300,hold=10)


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
    for k,minimum in [('cooldown',1),('repeat',1),('hold',1)]:
        if type(s[k])!=int or not minimum<=s[k]<=3600:raise ValueError('Check camera timing')


@dataclass(frozen=True)
class Event:
    code:str
    camera:str
    label:str
    confidence:float
    stamp:float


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
        if zones and not any(isinstance(x.get(k),list) and any(z in x[k] for z in zones) for k in ('entered_zones','current_zones')):return
        snap=x.get('snapshot') or {}
        t=snap.get('frame_time',x.get('frame_time'))
        score=snap.get('score',x.get('top_score',x.get('score')))
        if type(t) not in (float,int) or not -5<=wall-t<=MAX_AGE:return
        if type(score) not in (float,int) or not s['score']<=score<=1:return
        return Event(x['id'],cam,x['label'],score,t)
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


class Filter:
    """Single producer; hold only bounded metadata and low-resolution fingerprints."""
    def __init__(self,settings):
        validate(settings)
        self.cfg=settings
        self.seen=OrderedDict()
        self.pending=OrderedDict()
        self.cool={}
        self.recent=OrderedDict()
        self.total=0
        self.fetched=0
        self.repeated=0

    def accept(self,msg,now,wall):
        event=parse(msg,self.cfg,wall)
        if not event:return
        while self.seen and next(iter(self.seen.values()))<=now:self.seen.popitem(last=False)
        if event.code in self.seen:return
        self.seen[event.code]=now+max(300,self.cfg['repeat'])
        if len(self.seen)>2048:self.seen.popitem(last=False)
        if now<self.cool.get(event.camera,0) or event.camera in self.pending:return
        if len(self.pending)<MAX_PENDING:
            self.pending[event.camera]=event
            self.total+=1

    def consume(self,fetch,now,wall):
        while self.pending:
            camera,event=self.pending.popitem(last=False)
            if wall-event.stamp>MAX_AGE or now<self.cool.get(camera,0):continue
            self.cool[camera]=now+self.cfg['cooldown']
            self.fetched+=1
            crop=snapshot(fetch(event))
            mask,mini=fingerprint(crop)
            for k,expires in list(self.recent.items()):
                if expires<=now:self.recent.pop(k)
            for cam,old,patch in self.recent:
                if cam!=camera:continue
                if mini==patch or ((mask^old).bit_count()<=5 and sum(abs(v-q) for v,q in zip(mini,patch))<=len(mini)*6):
                    self.repeated+=1
                    return None
            self.recent[camera,mask,mini]=now+self.cfg['repeat']
            if len(self.recent)>64:self.recent.popitem(last=False)
            return event,frame(crop,self.cfg['cameras'][camera],event.label,event.confidence,event.stamp).tobytes()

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

    def begin(self,event,rgb,now,hold=10):
        if self.active or self.restore or len(rgb)!=128*128*3:return False
        self.serial+=1
        self.active=(event,rgb,hold)
        self.until=now+MAX_AGE
        self.release_at=None
        return True

    def confirm(self,ticket,at):
        if self.active and ticket==-2*self.serial and self.slot is not None and self.release_at is None:
            self.release_at=at+self.active[2]
        elif self.restore and ticket==1-2*self.serial:
            self.restore=False
            self.slot=None
            self.displaced=None
            self.ready_at=at

    def clear(self):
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

    def apply(self,layout,cfg,now,physical):
        from .planner import Card,Record,validate
        pos=self.pick(layout,cfg)
        self.wanted=pos is not None and not self.active and not self.restore
        if not (self.active or self.restore):return layout
        if cfg['dnd'] or not cfg['enabled'].get('Home',True):
            self.clear()
            return layout
        if layout.override:return layout
        if self.active and (self.release_at is not None and self.release_at<=now or
                            self.release_at is None and now>=self.until):
            self.active=None
            self.restore=physical and self.slot is not None
        cards=list(layout.cards)
        if self.restore:
            # Recompute the dashboard from current activity. Keep a restoration barrier
            # until the next regular batch replaces the photo, even if the job ended.
            c=cards[self.slot]
            if c.ticket:return layout
            cards[self.slot]=replace(c,ticket=1-2*self.serial)
            return replace(layout,cards=tuple(cards))
        if not self.active or pos is None:return layout
        if self.slot is not None and self.slot!=pos:
            # Don't move the same photo to another LCD on a priority switch.
            self.active=None
            self.restore=physical
            return layout
        event,pixels,hold=self.active
        self.slot=pos
        if self.displaced is None:self.displaced=cards[pos].identity
        if not physical and self.release_at is None:self.release_at=now+hold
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
                            if msg.get('id')==1 and msg.get('type')=='event' and self.permit.is_set():
                                self.rules.accept(msg['event'],time.monotonic(),time.time())
                        except TimeoutError:pass
                        if not self.permit.is_set():
                            self.rules.pending.clear()
                            continue
                        if self.inbox.empty() and self.rules.pending:
                            try:
                                found=self.rules.consume(lambda ev:event_image(s['url'],key,ev),time.monotonic(),time.time())
                                self.status='Connected / events'
                                if found and self.permit.is_set() and not self.stop.is_set():
                                    self.inbox.put_nowait(found)
                                    self.permit.clear()
                            except Exception:
                                self.status='Crop unavailable'
            except Exception:
                self.status='Event feed offline'
                if self.stop.wait(delay):return
                delay=min(60,delay*2)

    def pulse(self,engine,now):
        from queue import Empty
        view=engine.overlay
        if not view.wanted:
            self.permit.clear()
            return
        try:
            item,rgb=self.inbox.get_nowait()
            if time.time()-item.stamp<=MAX_AGE:
                view.begin(item,rgb,now,self.rules.cfg['hold'])
        except Empty:self.permit.set()
