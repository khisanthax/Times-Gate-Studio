"""Native artwork. Preview and GIF export use the same pixels."""
from PIL import Image,ImageDraw,ImageFont,ImageColor,ImageFilter
from functools import lru_cache
from datetime import datetime,timedelta
from pathlib import Path
from math import cos,sin,pi
import os
from .core import ACTIVE, ATTENTION

WHITE='#F1F7FF'
SOFT='#A4B6CF'
@lru_cache(64)
def font(size,bold=True):
    try:return ImageFont.truetype(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/('segoeuib.ttf' if bold else 'segoeui.ttf')),size)
    except OSError:return ImageFont.load_default(size=size)

def shade(c,v):
    return tuple(int(ch*v) for ch in ImageColor.getrgb(c))
def duration(value):
    if value is None:return '—'
    seconds=max(0,int(value))
    return f'{seconds//3600}:{seconds//60%60:02}h' if seconds>=3600 else f'{seconds//60:02}:{seconds%60:02}'
def val(n,suffix=''):
    return '—' if n is None else str(round(n) if isinstance(n,float) else n)+suffix

@lru_cache(60)
def surface(c,theme):
    im=Image.new('RGB',(128,128),'#040710')
    d=ImageDraw.Draw(im)
    for y in range(128):
        for x in range(128):
            p=max(0,1-((x-62)**2+(y-52)**2)**.5/104)
            d.point((x,y),tuple(4+i+int(a*p*p*.15) for a,i in zip(ImageColor.getrgb(c),(0,3,10))))
    if theme=='Grid':
        for v in range(0,128,12):
            d.line((v,0,v,127),fill=shade(c,.10))
            d.line((0,v,127,v),fill=shade(c,.10))
    if theme!='Quiet':
        for x in range(5,128,9):
            for y in range(8,128,9):d.point((x,y),shade(c,.21))
    d.line([(0,28),(0,9),(9,0),(42,0)],fill=shade(c,.85))
    d.line([(85,127),(118,127),(127,118),(127,98)],fill=shade(c,.85))
    for x in range(102,121,5):d.line((x,7,x-3,11),fill=shade(c,.8))
    return im

class Art:
    def __init__(self,color,phase,cfg):
        self.c=color
        self.im=surface(color,cfg['theme']).copy()
        self.d=ImageDraw.Draw(self.im)
        self.phase=phase
        if cfg['intensity'] and cfg['theme']!='Quiet':
            y=int(phase*127)
            self.d.line((1,y,125,y),fill=shade(color,.15*cfg['intensity']/100))
    def label(self,x,y,value,size=12,col=WHITE,width=122,anchor='mm'):
        s=str(value if value is not None and value!='' else '—')
        while size>10 and font(size).getlength(s)>width:size-=1
        if font(size).getlength(s)>width:
            while s and font(size).getlength(s+'…')>width:s=s[:-1]
            s+='…'
        self.d.text((x,y),s,font=font(size),fill=col,anchor=anchor)
    def top(self,s):
        self.label(7,12,str(s).upper(),12,self.c,91,'lm')
    def bottom(self,s,col=SOFT):
        self.label(64,114,s,13,col,116)
    def icon(self,kind,y,size,color):
        # Draw in LCD coordinates so symbols do not depend on the Windows font.
        r=size//2
        x=64
        w=max(2,size//7)
        if kind=='complete':
            self.d.line([(x-r,y),(x-r//4,y+r*2//3),(x+r,y-r*2//3)],fill=color,width=w,joint='curve')
        elif kind=='offline':
            for side in (-1,1):
                self.d.line((x-r,y-side*r,x+r,y+side*r),fill=color,width=w)
        elif kind=='spark':
            self.d.polygon([(x+dx,y+dy) for dx,dy in
                            [(0,-r),(2,-2),(r,0),(2,2),(0,r),(-2,2),(-r,0),(-2,-2)]],fill=color)
        elif kind=='warning':
            self.d.rounded_rectangle((x-w//2,y-r,x+w//2,y+r//3),w//2,fill=color)
            self.d.ellipse((x-w//2,y+r-w,x+w//2,y+r),fill=color)
        else:raise ValueError('Unknown status icon')

    def dial(self,n,title,caption):
        for a in range(132,410,6):
            theta=a*pi/180
            r=40 if a%18==6 else 43
            self.d.line((64+r*cos(theta),67+r*sin(theta),64+46*cos(theta),67+46*sin(theta)),fill=shade(self.c,.65 if n is not None and (a-132)/278<n else .24))
        self.d.arc((27,30,101,104),132,408,shade(self.c,.23),5)
        if n is not None and n>0:
            end=132+276*min(n,1)
            self.d.arc((27,30,101,104),132,end,self.c,5)
            self.d.arc((27,30,101,104),max(132,end-12),end,'#D4FFFF',2)
        self.label(64,64,title,29,WHITE,69)
        self.label(64,87,caption,11,self.c,68)
    def bar(self,y,pct):
        for j in range(22):
            x=9+j*5
            self.d.rectangle((x,y,x+3,y+5),fill=self.c if pct is not None and (j+.5)/22<=pct else shade(self.c,.2))
    def machine(self):
        d=self.d;c=self.c
        for i in range(5):
            x=50+i*7
            d.line((x,27,x+6,23,x+9,23),fill=c,width=2)
        for x in (26,94):
            d.rectangle((x,32,x+7,93),fill='#394963',outline=shade(c,.72))
            d.line((x+3,35,x+3,88),fill='#8DABC6')
        d.rectangle((22,28,105,36),fill='#26384F',outline=c)
        d.polygon([(20,94),(32,78),(96,78),(109,94)],fill='#152D44',outline=c)
        for i in range(5):d.line((29+16*i,81,24+19*i,93),fill=shade(c,.45))
        for y in range(9):
            w=16+abs(4-y)
            d.rounded_rectangle((64-w,84-3*y,64+w,87-3*y),2,fill=shade(c,.35+y*.06),outline=shade(c,.9))
        d.rectangle((32,43,96,46),fill='#97A5BC')
        x=52+round(24*self.phase)
        d.line((87,25,91,20,x,20,x,47),fill=c,width=2)
        d.rectangle((x-9,40,x+9,54),fill='#223650',outline=c)
        d.polygon([(x-4,55),(x+4,55),(x,61)],fill='#FFBB69')
        d.rectangle((18,94,110,101),fill='#24314D',outline='#526881')
        d.line((83,97,98,97),fill=c,width=2)
    def graph(self,values):
        if len(values)<2:
            self.label(64,81,'Sampling…',12,SOFT)
            return
        low,high=min(values)-1,max(values)+1
        pts=[(7+i*113/(len(values)-1),97-int(32*(v-low)/(high-low))) for i,v in enumerate(values)]
        self.d.polygon([(7,99),*pts,(120,99)],fill=shade(self.c,.15))
        self.d.line(pts,fill=self.c,width=2)
    def finish(self,scale):
        if scale:
            halo=self.im.filter(ImageFilter.GaussianBlur(3))
            from PIL import ImageChops
            return ImageChops.add(self.im,halo,scale=1,offset=0) if scale>95 else Image.blend(self.im,ImageChops.add(self.im,halo),scale/300)
        return self.im

def fleet(a,rows,step):
    urgent=[x for x in rows if x.state in ATTENTION]
    a.top('Fleet  /  '+str(len(rows)))
    for j in range(4):
        if j>=len(rows):break
        row=rows[(step*4+j)%len(rows)]
        a.label(7,33+20*j,row.name,12,a.palette.get(row.name,a.c),76,'lm')
        a.label(121,33+20*j,val(row.data.get('progress')*100,'%' ) if row.state=='Printing' and row.data.get('progress') is not None else row.state[:5],12,WHITE,38,'rm')
    a.bottom(str(len(urgent))+' need attention' if urgent else 'Fleet status')


def printing(a,x):
    # A printer without a pack still gets its own primary portrait.
    data=x.data
    a.c=a.palette.get(x.name,a.c)
    a.top(x.name)
    p=data.get('progress')
    state=x.state
    eta=data.get('remaining_now',data.get('eta'))
    if state=='Printing':
        a.machine()
        # This is a printer avatar. A separate data-backed progress dial
        # remains distinguishable when no Familiar pack is assigned.
        if p is not None:a.bar(103,p)
        a.bottom(('Printing  '+val(100*p,'%')) if p is not None else state)
        return
    if state in ('Stale','Disconnected','Unavailable','No data'):
        a.icon('offline',61,28,SOFT)
        a.bottom(state)
    elif state in ATTENTION or state=='Completed':
        alert='#42E596' if state=='Completed' else '#FF4365' if state=='Error' else '#FFAB45'
        radius=int(25+6*a.phase)
        a.d.ellipse((64-radius,55-radius,64+radius,55+radius),outline=alert,width=3)
        a.icon('complete' if state=='Completed' else 'warning',55,26,alert)
        a.label(64,94,state.upper(),14,alert)
        a.bottom(data.get('reason') or data.get('feed') or data.get('job'))
    else:
        a.dial(p,val(p*100,'%') if p is not None else '—', 'NEAR END' if p is not None and p>=.95 else state.upper())
        a.bottom('ETA  '+duration(eta) if eta is not None else 'ETA unavailable')


def render(layout,cfg,now,phase=0,printer_only=False):
    """Paint an already selected plan. Frame phase never selects a different entity."""
    from . import familiars as fam
    from .planner import finalize
    from .widgets import paint
    layout=finalize(layout,cfg,now,0)
    result=[]
    for i,card in enumerate(layout.cards):
        cat,x,role=card.cat,card.item,card.role
        if printer_only and cat!='Printing':continue
        color=cfg['colors'].get(x.name,cfg['colors'].get(cat,cfg['accent']))
        if cat=='Gaming':color=cfg['game_colors'].get(x.name,color)
        if layout.override:color='#FF354F'
        a=Art(color,phase,cfg)
        a.palette=cfg['colors']
        a.now=now
        a.wall=layout.wall
        a.cfg=cfg
        a.printing='Printing' in layout.slots
        if layout.override:
            a.top('EMERGENCY')
            if i in (0,4):a.icon('warning',58,34,WHITE)
            else:a.label(64,58,x.name,42,WHITE,122)
            a.d.line((0,94,127,94),fill=color,width=4+int(phase*4))
            a.bottom('HOME ALERT')
        elif card.role=='snapshot':
            result.append(Image.frombytes('RGB',(128,128),x.data['pixels']))
            continue
        elif cat=='Printing':
            who=fam.identity(x.name,cfg,x.data) if cfg.get('familiars') else None
            if role=='fleet':
                fleet(a,layout.groups[cat],layout.turn)
            elif role=='portrait':
                if who:
                    try:fam.draw(a,x,who,phase)
                    except (OSError,KeyError,IndexError,TypeError,ValueError):printing(a,x)
                else:printing(a,x)
            else:fam.detail(a,x,role)
            result.append(a.im)
            continue
        else:
            paint(a,card,layout.groups[cat],layout.turn)
        result.append(a.finish(cfg['intensity']))
    return result

WIDGETS={}
