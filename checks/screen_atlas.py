"""Offline screen atlas. Fixtures only. Run as python -m checks.screen_atlas."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from studio.sim import cases, scenario, printer
from studio.core import Engine, defaults
from studio.hud import render
import base64, io, html, sys

def scenes():
    yield 'Detail rotation / single print', [printer(0)]
    for name in cases:
        yield name, None

def build(tag):
    dest=Path('docs/allocation')
    dest.mkdir(exist_ok=True,parents=True)
    rows=[]
    sheet=Image.new('RGB',(1344,4*176+58),'#07101B')
    pen=ImageDraw.Draw(sheet)
    font=ImageFont.truetype('segoeuib.ttf',17)
    pen.text((20,12),'TIMES GATE STUDIO     /     '+tag.upper()+'      •      SIMULATED INPUTS          0 s                                             15 s',fill='white',font=font)
    for i,(title,jobs) in enumerate(scenes()):
        e=Engine(defaults()) if jobs else scenario(title)
        if jobs:e.put(jobs[0],0)
        e.cfg['timing']['rotate']=15
        rows.append('<article><h2>'+html.escape(title)+'</h2>')
        for j,t in enumerate((0,15,30,45,60,75)):
            layout=e.layout(t)
            frames=render(layout,e.cfg,t,.25)
            assert len(frames)==5
            rows.append('<section><b>'+str(t)+' s</b>')
            if i in (0,5,11,28) and j<2:
                y=48+(0,5,11,28).index(i)*176
                pen.text((20,y),title,fill='#67EDE1',font=font)
                for k,img in enumerate(frames):sheet.paste(img,(20+657*j+k*130,y+28))
            for k,img in enumerate(frames):
                buf=io.BytesIO()
                img.save(buf,format='PNG')
                role=layout.cards[k].role if hasattr(layout,'cards') else ''
                rows.append('<figure><img width="128" height="128" src="data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode()+'"><figcaption>'+str(k+1)+' '+html.escape(layout.slots[k]+' '+role)+'</figcaption></figure>')
            rows.append('</section>')
        rows.append('</article>')
    sheet.save(dest/(tag+'.png'))
    title='Times Gate Studio / '+tag
    page='''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>body{background:#06121f;color:#deefff;font:16px Segoe UI,sans-serif;margin:2em auto;max-width:790px}h2,b{color:#6aeee4}section{display:flex;align-items:center;margin-bottom:16px}b{width:55px}figure{margin:0 5px;width:128px}figcaption{font-size:12px;text-align:center}article{overflow:auto;border-top:1px solid #426787}</style>'''
    (dest/(tag+'.html')).write_text(page+'<title>'+title+'</title><h1>'+title+'</h1><p>Offline rendering • five LCDs from left to right • one print and 36 Simulator presets • 15 second rotation</p>'+''.join(rows),encoding='utf8')
    print(len(list(scenes())),len(rows),'elements')
def sequences(dest):
    """Decode production payloads offline. Times are simulated, not measurements."""
    from .frigate_panels import prepare
    from studio.recovery import Recovery
    from studio.output import payload, moving_panels
    photo,target=prepare()
    rows=[('CAMERA   /   '+label,row) for label,row in zip(
        ('Baseline','Snapshot on LCD '+str(target+1),'Card restored'),photo)]
    engine=scenario(next(n for n in cases if n.startswith('Familiars') and n.endswith('Fleet')))
    engine.cfg.update(familiar_live=True,intensity=1)
    link=Recovery()
    link.fail()
    prior=[None]*5
    for t in range(0,193,24):
        if t:link.heartbeat()
        cfg=engine.cfg.copy()
        if not link.limit:cfg['intensity']=0
        elif link.limit<5:cfg['_trial']=(link.animated,link.limit)
        images=payload(engine.layout(t),cfg,t,12)[0]
        moving=moving_panels(images)
        assert len(moving)==max(0,t//24-3), (t,moving)
        link.complete(t,{i for i in range(5) if images[i]!=prior[i]},moving)
        prior=images
        if t in (0,96,144,192):
            rows.append((f'LINK   /   {t} s     {len(moving)} moving',images))
    sheet=Image.new('RGB',(904,len(rows)*158+58),'#07101B')
    draw=ImageDraw.Draw(sheet)
    font=ImageFont.truetype('segoeuib.ttf',17)
    draw.text((18,12),'STUDIO    /    SIMULATED DELIVERY      +      ANIMATION RECOVERY      /      24 s INTERVAL',fill='white',font=font)
    for j,(title,images) in enumerate(rows):
        y=46+158*j
        draw.text((15,y+45),title.replace('   /   ','\n'),fill='#67EDE1',font=font)
        for i,data in enumerate(images):
            with Image.open(io.BytesIO(data)) as img:
                assert img.size==(128,128)
                sheet.paste(img.convert('RGB'),(218+135*i,y))
                draw.text((221+135*i,y+128),str(img.n_frames)+' frame'+('s' if img.n_frames>1 else ''),fill='white',font=font,stroke_width=2,stroke_fill='#07101B')
    sheet.save(dest/'delivery.png')

if __name__=="__main__":
    build("after")
    sequences(Path("docs/allocation"))
