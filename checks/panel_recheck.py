"""Opt-in reversible panel comparison; fabricated data and a synthetic model only."""
import io,json,sys
from pathlib import Path
from PIL import Image,ImageDraw,ImageSequence
from studio.sim import portrait
from studio.familiars import MAPPING,STATES
from studio.core import Layout,defaults
from studio.output import payload
from studio.device import encode,full_gif
from checks.panel_familiars import play

def sample():
    x=portrait(list(MAPPING)[3],STATES[5])
    x.data.update(eta=None,bed=67,nozzle=230,progress=0,job='',history=[])
    im=Image.new('RGBA',(105,85))
    d=ImageDraw.Draw(im)
    for k in range(4):
        z=9+k*21
        for y in range(13):
            d.polygon([(z-7,33+y),(z+10,23+y),(z+42,40+y),(z+23,51+y)],fill=('#069B78' if y%2 else '#0BC78B'))
        d.polygon([(z-6,33),(z+10,23),(z+42,40),(z+23,51)],outline='#39FFDE',width=2)
    x.data['thumb']=im
    return x

def fixture():
    from studio.core import Activity
    x=sample()
    cfg=defaults()
    cfg.update(familiar_live=True)
    lay=Layout(['Printing']*4+['PC'],{'Printing':[x],'PC':[Activity('PC','Idle','Idle')]},'#36DAFA')
    raw=payload(lay,cfg,0,12,simulated=True)[0]
    return raw[:4]+[raw[0]]


def prepare():
    raw=fixture()
    frames=[]
    summary=[]
    for data in raw:
        im=Image.open(io.BytesIO(data))
        frames.append(im.convert('RGB'))
        spans=[(f.dispose_extent,f.info['duration']) for f in ImageSequence.Iterator(im)]
        assert all(x==(0,0,128,128) for x,t in spans)
        summary.append((im.n_frames,len(data)))
    assert [a for a,b in summary]==[24,1,1,1,24],summary
    sheet=Image.new('RGB',(640,128))
    for i,frame in enumerate(frames):sheet.paste(frame,(128*i,0))
    sheet.save('previews/Familiars/Heating.png')
    print(summary,flush=True)
    return raw


if __name__=='__main__':
    raw=prepare()
    if sys.argv[1:]==['--output']:
        results=play([('Full frames / 12',raw)],68)
        Path('previews/full-frames.json').write_text(json.dumps(results,indent=2))

