"""Offline, synthetic, still-only transport fixtures. No live hardware writes."""
import io
from PIL import Image,ImageDraw
from .test_frigate import baseline
from studio.frigate import simulate
from studio.device import encode
from studio.output import payload



def prepare():
    eng=baseline()
    eng.cfg.update(intensity=0,rgb=False)
    home=eng.layout(0)
    eng.overlay.begin(*simulate(0),1,10)
    sim=eng.layout(24)
    target=next(k for k,c in enumerate(sim.cards) if c.role=='snapshot')
    sent=sim.cards[target].ticket
    eng.acknowledge((sent,),31)
    restored=eng.layout(49)
    eng.acknowledge((restored.cards[target].ticket,),55)
    assert [c.identity for c in restored.cards]==[c.identity for c in home.cards]
    original=payload(home,eng.cfg,0,12)[0]
    cropped=payload(sim,eng.cfg,24,12)[0]
    assert [i for i in range(5) if original[i]!=cropped[i]]==[target]
    # The non-camera stations use synthetic instrumentation, fixed throughout the test.
    base=list(original)
    for i in range(5):
        if i==target:continue
        im=Image.open(io.BytesIO(base[i])).convert('RGB')
        d=ImageDraw.Draw(im)
        d.rectangle((95,0,127,13),fill='#081F32')
        d.text((98,0),'SIM',fill='#FFDD80')
        base[i]=encode([im])
    notice=base[:]
    notice[target]=cropped[target]
    result=[base,notice,base]
    for row in result:
        for data in row:
            with Image.open(io.BytesIO(data)) as im:
                assert im.n_frames==1 and im.size==(128,128)
                im.load()
    assert len({v for row in result for v in row})==6
    return result,target
