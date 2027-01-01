"""Native visual evidence. Pure fixtures. No registration, network or device accesses."""
import io,math,json,time
from pathlib import Path
from PIL import Image,ImageDraw,ImageSequence
from studio.hud import Art,render
from studio.familiars import STATES,EXTRAS,BAMBU,MAPPING,draw
from studio.output import frame_delays,payload
from studio.core import defaults,Layout
from studio.sim import portrait,cases,scenario
from studio.device import full_gif

DEST=Path('previews/Familiars')


def filmstrip(images):
    base=Image.new('RGB',(128*len(images),128))
    for j,frame in enumerate(images):base.paste(frame,(j*128,0))
    return base


def verify(raw):
    with Image.open(io.BytesIO(raw)) as im:
        assert im.n_frames==24 and im.size==(128,128) and im.info['loop']==0
        ms=0
        for frame in ImageSequence.Iterator(im):
            frame.load()
            assert frame.dispose_extent==(0,0,128,128)
            assert frame.disposal_method==1
            ms+=frame.info['duration']
        assert ms==2000


def render_all():
    DEST.mkdir(parents=True,exist_ok=True)
    cfg=defaults()
    cfg.update(familiar_live=True)
    names=list(MAPPING)
    cards=[portrait(n,'Printing') for n in names]
    for n,x in enumerate(cards):
        x.data.update(progress=.23+n*.14,eta=[11423,6510,4516,1260,419][n])
    layout=Layout(['Printing']*5,{'Printing':cards},'#27DFEF')
    delays=frame_delays(cfg['familiar_fps'])
    rows=[render(layout,cfg,0,i/len(delays)) for i in range(len(delays))]
    strip=[filmstrip(v) for v in rows]
    strip[0].save(DEST/'Lineup.png')
    strip[0].save(DEST/'Lineup.gif',save_all=True,loop=0,duration=delays,append_images=strip[1:])
    for j,(name,raw) in enumerate(zip(names,payload(layout,cfg,0,12)[0])):
        verify(raw)
        rows[0][j].save(DEST/(MAPPING[name]+'.png'))
        (DEST/(MAPPING[name]+'.gif')).write_bytes(raw)
    gallery=Image.new('RGB',(640,128*12))
    coverage={}
    for row,pose in enumerate(STATES):
        for col,name in enumerate(names):
            x=portrait(name,pose)
            if pose in STATES[1:6]:x.data.update(eta=None,progress=None)
            if pose=='Canceled':x.data.update(eta=None)
            batch=[]
            for frame in range(24):
                a=Art(cfg['colors'][name],frame/24,cfg)
                a.now=frame/12
                a.palette=cfg['colors']
                a.cfg=cfg
                draw(a,x,MAPPING[name],frame/24)
                batch.append(a.im)
            gallery.paste(batch[7],(col*128,row*128))
            raw=full_gif(batch,delays)
            verify(raw)
            coverage[MAPPING[name]+'/'+pose]=len(raw)
    gallery.save(DEST/'States.png')
    for key in [k for k in cases if k.startswith('Familiars')]:
        e=scenario(key,cfg)
        lay=e.layout(1)
        img=filmstrip(render(lay,cfg,1))
        img.save(DEST/(key.split('/')[-1].strip()+'.png'))
        for data in payload(lay,cfg,1,12)[0]:
            with Image.open(io.BytesIO(data)) as im:
                assert im.size==(128,128)
                im.seek(im.n_frames-1)
                im.load()
    for stage in EXTRAS:
        x=portrait(BAMBU,stage)
        layout=Layout(['Printing']*5,{'Printing':[x]},'#38DDFF')
        frames=payload(layout,cfg,0,12)[0]
        verify(frames[0])
        coverage[MAPPING[BAMBU]+'/'+stage]=len(frames[0])
        (DEST/(MAPPING[BAMBU]+'-'+stage+'.gif')).write_bytes(frames[0])
    (DEST/'coverage.json').write_text(json.dumps(coverage,indent=2))
    print(len(coverage),'loops decoded, all at 128px / 2s / 24 frames.')
    print('Largest',max(coverage.values()))


if __name__=='__main__':render_all()

