"""Native Familiar sprites. Packs are local declarative art, never executable code."""
from functools import lru_cache
from pathlib import Path
import json,math,re
from PIL import Image,ImageColor,ImageFilter
from .ai import HOME

BUILTIN=Path(__file__).resolve().parents[1]/'assets'/'familiars'
CUSTOM=HOME/'familiars'
MAPPING=json.loads((BUILTIN/'defaults.json').read_bytes())
STATES='Ready Homing Probing Leveling Nozzle Bed Printing Paused Complete Canceled Error Offline'.split()
LABELS=('Ready','Homing','Probing','Leveling','Nozzle heat','Bed heat','Printing','Paused','Complete','Canceled','Error','Offline')
FIFTH=list(MAPPING.values())[-1]
EXTRAS=('AMS','Change','HMS')
BAMBU=next(n for n in MAPPING if n.startswith('Bambu'))


def norm(name):
    title=re.sub(r'\.local$','',str(name or '').strip(),flags=re.I)
    return re.sub('[^a-z0-9]','',title.lower())


def identity(name,cfg,job=None):
    choices=cfg['familiars']
    if name in choices:return choices[name]
    alias={norm(n):k for n,k in choices.items()}
    for value in (name,(job or {}).get('host','')):
        if norm(value) in alias:return alias[norm(value)]
    return ''


def select(x):
    if x.state in ('Disconnected','Stale','Unavailable'):return 'Offline'
    if x.state=='Error':return 'HMS' if x.data.get('pose')=='HMS' else 'Error'
    return x.data.get('pose') or {'Completed':'Complete','Canceled':'Canceled','Filament change':'Printing',
        'Starting':'Ready','Idle':'Ready','Ready':'Ready'}.get(x.state,x.state if x.state in STATES else 'Ready')


def read_json(path,size):
    if path.is_symlink() or path.stat().st_size>size:raise ValueError('Invalid art metadata')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def catalog():
    packs={}
    for root in (BUILTIN,CUSTOM):
        if not root.is_dir():continue
        for folder in sorted(root.iterdir()):
            if not folder.is_dir() or not re.fullmatch(r'[A-Za-z0-9_-]{1,30}',folder.name) or folder.is_symlink():continue
            if folder.name in packs or folder.resolve().parent!=root.resolve():continue
            try:
                spec=read_json(folder/'pack.json',4096)
                if spec['format']!=1 or spec['states']!=STATES:continue
                if not re.fullmatch('#[0-9a-fA-F]{6}',spec['accent']):continue
                if not all((folder/file).is_file() and not (folder/file).is_symlink()
                           for file in ['motion.json','effects.png']+['pose'+str(j)+'.png' for j in range(4)]):continue
                packs[folder.name]=(folder,spec['accent'])
            except (OSError,ValueError,TypeError,KeyError,AssertionError):continue
    return packs


_asset_stamp=None


def ensure_assets(version):
    global _asset_stamp
    if version!=_asset_stamp:
        load_pack.cache_clear()
        sprite.cache_clear()
        _asset_stamp=version


def asset_version(names):
    """Observe the selected local pack files without reopening their PNGs on a hit."""
    state=[]
    for name in sorted(set(names)):
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,30}',name):continue
        for base in (BUILTIN,CUSTOM):
            folder=base/name
            if not folder.is_dir() or folder.is_symlink():continue
            for file in ('pack.json','motion.json','effects.png','pose0.png','pose1.png','pose2.png','pose3.png'):
                try:
                    st=(folder/file).lstat()
                    state.append((str(folder),file,st.st_mtime_ns,st.st_size,st.st_ino,st.st_mode))
                except OSError:state.append(None)
            break
    return tuple(state)


@lru_cache(20)
def load_pack(name):
    root,accent=catalog()[name]
    cues=read_json(root/'motion.json',32768)
    if len(cues)!=12 or any(len(row)!=8 for row in cues):raise ValueError('Expected twelve 8-step loops')
    for row in cues:
        for pose,dx,dy in row:
            if not all(type(n) is int for n in (pose,dx,dy)) or pose not in range(4) or not 0<=dx<=11 or not 0<=dy<=10:
                raise ValueError('Motion bounds')
    def png(path,w,h,exact=False):
        with Image.open(root/path,formats=['PNG']) as im:
            if im.width>w or im.height>h or exact and im.size!=(w,h):raise ValueError('Image bounds')
            return im.convert('RGBA')
    poses=[png('pose'+str(q)+'.png',2048,2048) for q in range(4)]
    for im in poses:im.thumbnail((85,69),Image.Resampling.LANCZOS)
    effects=png('effects.png',1312,1344,True)
    return poses,effects,cues,accent


@lru_cache(600)
def sprite(name,k,i):
    poses,atlas,cues,accent=load_pack(name)
    p,dx,dy=cues[k][i]
    pose=poses[p]
    effects=atlas.crop((164*i,112*k,164*(i+1),112*(k+1))).resize((110,75),Image.Resampling.LANCZOS)
    frame=Image.new('RGBA',(110,75))
    frame.alpha_composite(pose,((110-pose.width)//2+round((dx-5)*.7),(75-pose.height)//2+round((dy-5)*.6)))
    frame.alpha_composite(effects)
    return frame


def fraction(x):
    v=x.data.get('progress')
    return min(1,max(0,v)) if type(v) in (int,float) and math.isfinite(v) else None


def timer(sec):
    if type(sec) not in (int,float) or not math.isfinite(sec) or not 0<=sec<10**8:return ''
    mins=int(math.ceil(sec/60))
    return f'{mins//60}h{mins%60:02}' if mins>=60 else f'{mins}m'


def draw(a,x,theme,phase):
    from .hud import WHITE,shade
    animation=select(x)
    k=STATES.index(animation) if animation in STATES else 10 if animation=='HMS' else 6
    rows=load_pack(theme)
    c=rows[3]
    tone=['#8CFFD9',c,c,c,'#FFAE4C','#FF874E',c,'#FFBF52','#5BFF97','#FF9365','#FF4258','#93B6DE'][k]
    state=LABELS[k]
    if animation in EXTRAS:state={'AMS':'AMS load','Change':'Filament','HMS':'HMS fault'}[animation]
    elif x.state=='Filament change':state='Swap'
    elif k==7:state='Paused'
    elif x.state=='Starting' and k==0:state='Starting'
    elif x.state=='Stale':state='Stale'
    idx=int(phase*8)%8
    p=fraction(x)
    # Match the arc to the visible percentage so fractional changes reuse the GIF.
    if p is not None:p=round(p*100)/100
    eta=timer(x.data.get('remaining_now',x.data.get('eta'))) if k in (1,2,3,4,5,6,7) else ''
    # Leave independent legible strips for the name, counters, and status.
    a.d.rectangle((0,0,127,127),fill='#030610')
    a.d.rounded_rectangle((4,1,123,16),6,fill=shade(a.c,.17))
    a.d.rectangle((8,6,10,11),fill=a.c)
    a.label(65,9,x.name.upper(),12,WHITE,102)
    ring=(20,18,108,106)
    a.d.arc(ring,125,415,shade(c,.26),width=3)
    if p:a.d.arc(ring,125,125+max(0,min(290,round(p*290))),tone,width=3)
    if p is None:
        z=int(245*phase)
        a.d.arc(ring,125+z,165+z,tone,width=3)
    # Continuous orbit between the source beats makes cadence visible.
    u=math.radians(125+290*(phase*2%1))
    px=64+46*math.cos(u)
    py=62+46*math.sin(u)
    a.d.ellipse((px-2,py-2,px+2,py+2),fill='#E6FFFF',outline=tone)
    for j in range(11):
        angle=math.radians(125+j*29)
        a.d.line([(64+r*math.cos(angle),62+r*math.sin(angle)) for r in (46,48)],fill=shade(c,.65))
    # The compositor uses the separate pose and FX layers from the 1.1 generator.
    img=sprite(theme,k,idx)
    # Position the sprite along the release's eight native keyframes.
    i=phase*8%1
    extra=0 if i==0 else round(2*(math.sin(phase*math.tau)-math.sin(idx*math.pi/4)))
    if k==8:extra=round(3*(math.cos(phase*math.tau*2)-math.cos(idx*math.pi/2)))
    a.im.paste(img,(9,17+extra),img)
    if theme==FIFTH and animation in EXTRAS:
        # Use the physical slot number when the active tray is known.
        if animation=='Change':
            for z in (-1,1):
                x1=64+z*50
                a.d.line((x1,43,x1+z*6,56,x1-2*z,63),fill=tone,width=2)
        if animation=='HMS':a.d.arc((17,15,111,111),193,340,'#FF435A',3)
        count=7 if 'ams' in x.data else 4
        for j in range(count):
            x0=40+j*(7 if count==7 else 13)
            current=x.data.get('active_slot') if count==7 else x.data.get('tray')
            active=current==j+1 if count==7 else j==(current%4 if isinstance(current,int) else idx%4)
            a.d.rounded_rectangle((x0,79,x0+(5 if count==7 else 9),84),2,fill='#032840',outline='#5EEBFF' if active else '#366183')
        a.d.line((40,86,40+idx*7,86),fill='#94F8FF',width=1)
    text=f'{round(p*100)}%' if p is not None else '—'
    if k==0 and p is None:text=theme
    a.d.rounded_rectangle((37,86,91,105),8,fill='#050914',outline=shade(tone,.56))
    a.label(64,96,text,16 if p is not None else 12,WHITE,49)
    a.d.line((6,108,121,108),shade(tone,.46))
    if eta:
        a.label(5,117,state,12,tone,73,'lm')
        a.label(123,117,eta,12,WHITE,41,'rm')
    else:a.label(64,117,state.upper(),13,tone,120)


def detail(a,x,kind):
    """Secondary panels only. Keep the printer's own color on its HUD."""
    from .hud import WHITE,SOFT,val,duration,shade
    a.c=a.palette.get(x.name,a.c)
    if kind=='model':a.top('Model preview' if hasattr(x.data.get('thumb'),'width') else 'Generic icon')
    elif kind!='diagnosis':a.top(x.name)
    d=x.data
    if kind=='diagnosis':
        color='#FF5069' if x.state in ('Disconnected','Error','Stale','Unavailable') else '#FFB24F'
        a.c=color
        a.top('Diagnostic')
        a.d.polygon([(12,23),(22,23),(34,45),(3,45)],outline=color,width=2)
        a.d.line((18,29,18,36),fill=color,width=3)
        a.d.ellipse((17,39,19,41),fill=color)
        caption={'HMS':'HMS fault','Change':'Filament','AMS':'Loading'}.get(select(x),x.state)
        a.label(79,32,caption.upper(),14,color,92)
        msg='Check link' if select(x)=='Offline' else d.get('reason') or d.get('feed') or 'Inspect printer'
        if d.get('hms'):msg=str(d['hms'])+' '+str(msg)
        parts=[]
        for w in str(msg).split()[:16]:
            if not parts or len(parts[-1]+' '+w)>17:parts.append(w)
            else:parts[-1]+=' '+w
        for i,line in enumerate(parts[:3]):a.label(64,60+i*15,line,12,WHITE,117)
        for j in range(3):
            start=5+40*j
            a.d.line((start,100,start+18+int(10*a.phase),100),fill=color,width=2)
        a.bottom(x.name,a.palette.get(x.name,a.c))
    elif kind=='job':
        p=fraction(x)
        if x.state=='Filament change':
            a.label(64,42,'AMS' if select(x) in EXTRAS else 'FEED',22,a.c)
            a.label(64,68,d.get('feed') or 'Changing',14,WHITE,118)
            a.bar(90,p)
        else:
            pose=select(x)
            label=LABELS[STATES.index(pose)] if pose in STATES else x.state
            if p is None:
                a.label(64,58,timer(d.get('remaining_now',d.get('eta'))),27)
                a.label(64,85,'TIME LEFT',12,a.c)
            else:a.dial(p,val(p*100,'%'),label.upper())
        a.bottom('ETA  '+duration(d.get('remaining_now',d.get('eta'))) if p is not None and timer(d.get('remaining_now',d.get('eta'))) else x.name)
    elif kind=='thermal':
        if d.get('nozzle') is None and d.get('bed') is not None:
            a.label(64,47,val(d['bed'],'°'),28)
            a.label(64,74,'BED',12,a.c)
            if d.get('chamber') is not None:a.bottom('Case '+val(d['chamber'],'°'))
        elif d.get('chamber') is not None and d.get('nozzle') is None:
            a.label(64,47,val(d['chamber'],'°'),28)
            a.label(64,74,'CHAMBER',12,a.c)
            a.bottom(x.state)
        else:
            a.label(64,39,val(d.get('nozzle'),'°'),26)
            a.label(64,55,'NOZZLE',10,a.c)
            a.graph(d.get('history',[]))
            thermal='Bed '+val(d['bed'],'°C') if d.get('bed') is not None else ''
            if d.get('chamber') is not None:thermal+='  Case '+val(d['chamber'],'°')
            a.bottom(thermal or x.state)
    elif kind=='model':
        # Reserve separate strips for provenance, the machine and the job.
        if hasattr(d.get('thumb'),'width'):
            im=d['thumb'].convert('RGBA')
            im.thumbnail((112,76),Image.Resampling.LANCZOS)
            a.im.paste(im,((128-im.width)//2,58-im.height//2),im)
        else:a.machine()
        if d.get('job'):
            a.d.rectangle((3,96,124,107),fill='#06101D')
            a.label(64,101,d['job'],10,SOFT,116)
        a.bottom(x.name,a.c)
    elif kind=='material':
        a.label(64,36,'MATERIAL',10,a.c)
        material=d.get('material') or d.get('feed') or ('AMS' if 'ams' in d else val(d.get('grams'),' g'))
        a.label(64,58,material,22)
        a.label(64,82,d.get('feed') if d.get('material') and d.get('feed') else x.state,12,SOFT)
        if d.get('ams_temp') is not None and d.get('ams_humidity') is None:
            a.bottom('AMS '+val(d.get('ams_temp'),'°C'))
        elif d.get('ams_humidity') is not None:
            slot=d.get('active_slot')
            remaining=d['ams'].get(slot,{}).get('remain') if slot and hasattr(d.get('ams'),'get') else None
            status='RH '+val(d['ams_humidity'],'%')+'   Left '+val(remaining,'%')
            if d.get('ams_temp') is not None and a.now%10>=5:status='AMS '+val(d['ams_temp'],'°C')
            a.bottom(status)
        else:a.bottom(val(d.get('grams'),' g') if d.get('grams') is not None else x.name)
    else:
        layer,maximum=d.get('layer'),d.get('layers')
        title='TOTAL LAYERS' if layer is None else 'LAYER'
        reading=str(maximum) if layer is None else str(layer)+(' / '+str(maximum) if maximum else '')
        a.label(64,46,reading,21)
        a.label(64,69,title,11,a.c)
        a.bar(88,fraction(x))
        eta=timer(d.get('remaining_now',d.get('eta')))
        a.bottom('Remaining '+eta if eta else x.state)


def printer_id(x):
    # Explicit hardware IDs or equivalent aliases only. Several Klipper instances
    # can share the same host and must not be collapsed by server address.
    return str(x.data.get('printer_id') or x.name).casefold().removesuffix('.local')


def details(x):
    """Only offer supported views. Keep the job title even without a slicer image."""
    d=x.data
    def has(*fields):
        return any(usable(k) for k in fields)
    def usable(k):
        v=d.get(k)
        if k=='thumb':return hasattr(v,'width') and hasattr(v,'height')
        if k in ('job','feed','material','reason'):
            return isinstance(v,str) and v.strip().lower() not in ('','—','unknown','unavailable','none','n/a','-')
        return type(v) in (int,float) and math.isfinite(v) and v>=0
    if x.state in ('Disconnected','Unavailable','Stale','No data') or select(x)=='Offline':return []
    kinds=[]
    if x.state in ('Error','Failed','Paused','Filament change') or d.get('hms') or has('reason'):
        kinds.append('diagnosis')
    if x.state in ('Ready','Idle','Canceled','Completed'):
        order=['model','layers','material']
    elif x.state=='Filament change' or select(x) in ('AMS','Change'):
        order=['material','thermal','job','layers','model']
    elif x.state=='Starting' or 'heat' in select(x).lower():
        order=['thermal','job','model','material','layers']
    else:
        order=['job','thermal','model','material','layers']
    available={'job':fraction(x) is not None or bool(timer(d.get('remaining_now',d.get('eta')))),
               'thermal':has('nozzle','bed','chamber'),
               'model':has('thumb','job'),
               'material':has('feed','material','grams','ams_humidity','ams_temp'),
               'layers':has('layer','layers')}
    return kinds+[role for role in order if available[role]]


def plan(rows,n,step,cfg,now,phase=None):
    """Use a fixed candidate ring for the entire turn, independent of append count."""
    from .core import ATTENTION,ACTIVE
    if n<1 or not rows:return []
    rows=[x for x in rows if x.state in ACTIVE or x.data.get('protected') or
          x.state in ('Completed','Canceled','Filament change','Failed')] or rows
    # Source aliases can report the same machine. The fault wins over a healthy alias.
    machines={}
    for x in sorted(rows,key=lambda r:(r.state not in ATTENTION,r.since,r.key)):
        alias=printer_id(x)
        machines.setdefault(alias,x)
    rows=sorted(machines.values(),key=lambda r:(r.name,r.key))
    urgent=[x for x in rows if x.state in ATTENTION or select(x) in ('Offline','Error','HMS')]
    others=[x for x in rows if x not in urgent]
    def rotate(q,turn):
        offset=turn%len(q) if q else 0
        return q[offset:]+q[:offset]

    if n==1:
        if phase:
            focus,step=phase
            # Start with the new incident, then alternate healthy and urgent turns.
            urgent.sort(key=lambda x:printer_id(x)!=focus)
            if urgent and not others:return [(rotate(urgent,step)[0],'portrait')]
        if urgent and others:
            pool=urgent if step%2==0 else others
            return [(rotate(pool,step//2)[0],'portrait')]
        return [(rotate(rows,step)[0],'portrait')]
    if urgent:
        # When incidents exceed capacity, include healthy protected jobs periodically.
        if others and len(urgent)>=n:
            ordered=rotate(urgent,step)[:n-1]+rotate(others,step)
        else:ordered=rotate(urgent,step)+rotate(others,step if len(rows)>n else 0)
    elif len(rows)>n:
        ordered=rotate(rows,step)
    else:
        ordered=sorted(rows,key=lambda r:(r.state!='Completed',r.name))
    cards=[(x,'portrait') for x in ordered[:n]]
    spare=n-len(cards)
    if not spare:return cards
    if urgent and 'diagnosis' in details(ordered[0]):
        cards.insert(1,(ordered[0],'diagnosis'))
        spare-=1
    if not spare:return cards
    # Interleave machines before taking another detail from the same job.
    queue=[]
    if len(rows)>1:queue.append((ordered[0],'fleet'))
    sources=rows
    choices=[[(x,r) for r in details(x) if not (r=='diagnosis' and x is ordered[0] and urgent)]
             for x in sources]
    for i in range(max(map(len,choices),default=0)):
        queue.extend(q[i] for q in choices if i<len(q))
    if len(queue)>spare:
        # Both the stride and modulus are constants for the whole selection.
        stride=spare if len(rows)==1 else 1
        queue=rotate(queue,step*stride)
    return cards+queue[:spare]
