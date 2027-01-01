"""Role-based widget collection. All labels use the same fitting rules."""
import math,time,hashlib
from datetime import datetime
from .hud import Art, WIDGETS, WHITE, SOFT, duration, val, shade
from .core import ATTENTION,FINAL

def glow(a):
    for j in range(3):
        r=12+int((j+a.phase)*10)
        a.d.arc((64-r,61-r,64+r,61+r),j*90+int(a.phase*360),j*90+165+int(a.phase*360),shade(a.c,1-j*.21),3)
    a.d.ellipse((56,53,72,69),fill=a.c)
    a.d.ellipse((61,58,67,64),fill=WHITE)

def clock(a,dt):
    a.top(dt.strftime('%A'))
    h,m=dt.strftime('%H %M').split()
    a.label(34,58,h,37,WHITE,50)
    a.label(94,58,m,37,a.c,50)
    for y in (53,66):a.d.ellipse((62,y,66,y+4),fill=a.c)
    a.bar(92,dt.second/60)
    a.bottom(dt.strftime('%d %b  %Y'))

def pixels(a):
    # Five independent crops of one procedural skyline.
    a.top('Afterglow')
    for y in range(24,91):
        w=int(max(0,33**2-(y-57)**2)**.5)
        if y<61 or y%6>1:
            a.d.line((64-w,y,64+w,y),fill=(250,156-(y-24)*2,100+y))
    for i in range(16):
        top=55+(i*79+17)%43
        a.d.rectangle((8*i,top,8*i+8,113),fill='#080D1D',outline=shade(a.c,.29))
        for y in range(top+3,112,6):
            if (i+y)%5<2:a.d.line((8*i+2,y,8*i+4,y),fill=a.c)
    for j in range(3):
        x=(j*43+int(128*a.phase))%128
        a.d.line((x-12,38+j*9,x,38+j*9),fill=WHITE,width=1)
    a.bottom('✦',a.c)

def personal(a,rows,k,n,step):
    cfg=a.cfg
    widgets=cfg['widgets'] or ['Clock']
    dt=datetime.now()
    name=widgets[(k+(step*n if n<len(widgets) else 0))%len(widgets)]
    if name=='Clock':return clock(a,dt)
    if name=='Pixels':return pixels(a)
    if name=='Date':
        a.top(dt.strftime('%B'))
        a.label(64,58,dt.strftime('%d'),54)
        a.bottom(dt.strftime('%A'))
        return
    data=next((x.data for x in rows if x.name==name and x.state!='Stale'),{})
    a.top(name)
    if name=='Weather':
        if 'temp' not in data:
            a.label(64,61,'—',35)
            a.bottom('No weather feed')
            return
        for i in range(0,360,45):
            x=math.cos(i*math.pi/180);y=math.sin(i*math.pi/180)
            a.d.line((64+x*15,39+y*15,64+x*20,39+y*20),fill='#FFCD61',width=2)
        a.d.ellipse((53,28,75,50),fill='#FFCD61')
        if data['sky']!='Clear':
            for x,y in ((38,42),(52,37),(66,43)):
                a.d.ellipse((x,y,x+20,y+15),fill='#C4E9FF')
        a.label(64,80,val(data['temp'],'°'+data['unit']),30)
        a.bottom(data['sky']+('  '+val(data['wind'],' km/h') if data.get('wind') is not None else ''))
    elif name in ('Tasks','Calendar'):
        items=[i for x in rows if x.name==name and x.state!='Stale' for i in x.data.get('rows',[]) if not i['end'] or name=='Tasks' or i['end']>time.time()]
        items.sort(key=lambda i:i['at'] or 1e20)
        a.label(64,43,('Next' if name=='Calendar' else str(len(items))+' open') if items or data else '—',25)
        if items:
            r=items[step%len(items) if name=='Tasks' else 0]
            a.label(64,76,r['title'],15,a.c)
            a.bottom(datetime.fromtimestamp(r['at']).strftime('%a %H:%M') if r['at'] else 'Unscheduled')
        else:a.bottom('All clear' if data else 'No feed')
    else:
        a.label(64,59,cfg['profile'].get(name,'—'),28)
        a.bottom(dt.strftime('%H:%M'))

def metric(a,name,value,suffix,points=None,system=False):
    a.top('System '+name if system else name)
    if isinstance(value,(int,float)) and suffix=='%':
        a.dial(value/100,val(value,'%'),'LOAD')
    else:
        a.label(64,43,val(value,suffix),29)
        if points:a.graph(points)
        else:a.bar(86,value if isinstance(value,float) and 0<=value<=1 else None)

def active(a,rows,k,n,step):
    choices=[x for x in rows if x.state in ATTENTION or x.note] or rows
    # Keep each task's detail panels adjacent. Advance by full groups on rotation.
    x=choices[(step*n+k)%len(choices)]
    if any(r.front for r in rows) and len(choices)==len(rows):
        x=next(v for v in rows if v.front) if k==0 else x
    data=x.data
    if len(rows)>1 and x.cat!='Gaming':k=0
    if x.state in ('Disconnected','Unavailable','Stale','No data'):
        a.top(x.cat);a.label(64,55,x.name,17);a.bottom(x.state,'#FFAD54');return
    if x.cat=='Gaming':
        a.c=a.cfg['game_colors'].get(x.name,a.c)
        names=a.cfg['game_widgets'].get(x.name) or (['Session','CPU','GPU','Since load'] if x.name=='Diablo IV' else ['Session','GPU','CPU','RAM'])
        key=names[k%len(names)]
        if key in ('Session','Since load','Last gap'):
            a.top(x.name)
            elapsed=data.get(key,a.now-x.since if key=='Session' else None)
            if key=='Session':
                # A custom crest, with a distinct rune for each game.
                for off in (0,5):
                    a.d.polygon([(64,23+off),(91-off,36),(84-off,57),(64,72-off),(44+off,57),(37+off,36)],outline=a.c,width=2)
                a.label(64,45,'IV' if x.name=='Diablo IV' else ''.join(p[0] for p in x.name.split())[:3],19)
            a.label(64,88,duration(elapsed),22)
            a.bottom(key.upper(),a.c)
        else:
            metric(a,key,data.get(key),'%' if key in ('CPU','GPU','RAM') else '°' if '°' in key else '')
            a.bottom(x.name)
    elif x.cat=='PC':
        order=data.get('hot',[])+['CPU','GPU','RAM','CPU °C','GPU °C','Down','Up','Disk']
        order=list(dict.fromkeys(order))
        key=order[k if data.get('hot') and k<len(data['hot']) else (step*n+k)%len(order)]
        if key in data.get('hot',[]):a.c='#FF7950'
        metric(a,key,data.get(key),'%' if key in ('CPU','GPU','RAM') else '°' if '°' in key else ' MB/s',data.get('history',{}).get(key))
        a.bottom('Unavailable' if key not in data else 'High usage' if key in data.get('hot',[]) else 'SYSTEM')
    elif x.cat in ('AI','Creation'):
        if k<2:a.top(x.name)
        if k==0:
            if 'thumb' in data:
                pic=data['thumb']
                a.im.paste(pic,(64-pic.width//2,62-pic.height//2),pic)
            elif data.get('progress') is not None:
                a.dial(data['progress'],val(data['progress']*100,'%'),'PROGRESS')
            elif x.state in FINAL or x.state in ATTENTION:
                a.label(64,59,'✓' if x.state=='Completed' else '!',53,'#55EEA9' if x.state=='Completed' else '#FF984F')
            else:glow(a)
            if x.cat=='Creation' and data.get('frame') and int(a.now//4)%2:
                a.bottom('Frame '+str(data['frame'])+' / '+str(data.get('total') or '—'),a.c)
            elif len(rows)>1 and int(a.now//4)%2:
                a.bottom(str(len(rows))+' tasks  /  '+x.state,a.c)
            else:a.bottom(x.state,a.c)
        elif k==1:
            elapsed=a.now-data.get('start',x.since)
            if x.cat=='AI' and a.printing:
                elapsed_text=f'{int(elapsed//60)} min' if elapsed>=60 else '<1 min'
            else:
                elapsed_text=duration(elapsed)
            a.label(64,54,elapsed_text,25)
            a.label(64,79,'DURATION',11,a.c)
            a.bottom(data.get('project') or x.state)
        else:
            name=('CPU','GPU','RAM','Disk')[k-2]
            metric(a,name,data.get(name),'%' if name!='Disk' else ' MB/s',system=x.cat=='AI')
            if x.cat=='Creation':
                a.bottom('Frame '+str(data['frame']) if data.get('frame') else x.name)
    else:
        a.top(x.cat)
        a.label(64,48,x.name,18)
        a.label(64,77,x.state,16,a.c)
        a.bottom(data.get('value') or (datetime.fromtimestamp(data['at']).strftime('%H:%M') if data.get('at') else time.strftime('%H:%M')))

WIDGETS.update(dict.fromkeys(('Gaming','PC','Home','AI','Creation','Productivity'),active))
def infrastructure(a,rows,k,n,step):
    from .kuma import span
    x=rows[(step*n+k)%len(rows)]
    info=x.data
    if not info.get('count'):
        a.top('UPTIME KUMA')
        a.label(64,61,'No incident',17)
        a.bottom('INFRASTRUCTURE')
        return
    restored=x.state=='Recovered'
    color='#5DFFBC' if restored else '#FFA844' if x.state=='Unconfirmed' else '#FF526A'
    count=info['count']
    a.c=color
    a.top('Kuma   /   '+str(count))
    a.label(64,34,x.name,16,WHITE)
    a.label(64,57,span(info['duration'] if restored else a.now-info['start']),24,color)
    state='RECOVERED' if restored else 'CHECK FEED' if x.state=='Unconfirmed' else str(count)+' DOWN'
    a.label(64,80,state,14,color)
    a.bar(93,1 if restored else .65+.30*math.cos(a.phase*math.tau))
    member=info['members'][int(a.now//4)%count]
    if info.get('back_until',0)>a.now and not restored and int(a.now//4)%2:
        member=str(info['recovered'])+' back up'
    a.bottom(member if count>1 or member!=x.name else 'UPTIME KUMA')

WIDGETS['Infrastructure']=infrastructure
WIDGETS['Personal']=personal

