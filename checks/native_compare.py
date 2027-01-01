"""Offline native pixel, GIF, identity and transition comparison on either revision."""
import sys,io,hashlib,json
from pathlib import Path
from dataclasses import replace
from PIL import Image
from studio import core,sim,hud,output,frigate

def compare(folder):
    dest=Path(folder)
    dest.mkdir(exist_ok=True,parents=True)
    trace=[]
    gallery=[]
    cache=output.PanelCache() if hasattr(output,'PanelCache') else None
    def sample(name,e,t,full=False,cfg=None):
        policy=cfg or e.cfg
        l=replace(e.layout(t),wall=1800000000+t)
        assert l.override or len(set(c.meaning for c in l.cards))==5
        if 'Gaming' in l.slots:assert l.slots.count('Gaming')>=2
        if any(j.cat=='Printing' and j.state in core.ACTIVE for j in e.jobs.values()) and not l.override:
            assert 'Printing' in l.slots
        pics=hud.render(l,policy,t,.25)
        digest=lambda b:hashlib.sha256(b).hexdigest()
        raw=[digest(im.tobytes()) for im in pics]
        gifs=[]
        if full:
            for imdata in output.payload(l,policy,t,13,**({'cache':cache} if cache else {}))[0]:
                with Image.open(io.BytesIO(imdata)) as im:
                    assert im.size==(128,128)
                    frames=[]
                    for j in range(im.n_frames):
                        im.seek(j)
                        frames.append([im.info.get('duration'),digest(im.convert('RGB').tobytes())])
                    gifs.append([digest(imdata),frames])
            if name in ('one','game','snapshot','fault','restore','fleet','new') and len(gallery)<12:gallery.append((name,t,pics))
        trace.append([name,t,[c.identity for c in l.cards],raw,gifs])
        return l
    for name in sim.cases:
        e=sim.scenario(name)
        for t in (0,14.99,15,30,45,60,75,90):
            sample(name,e,t,t==0)
    e=core.Engine(core.defaults())
    e.cfg.update(familiar_live=True)
    e.put(sim.printer(0),0)
    first=sample('one',e,0,True)
    row=sim.printer(0)
    row.data['progress']=.81
    e.put(row,1)
    assert [c.identity for c in sample('new',e,1,True).cards]==[c.identity for c in first.cards]
    e.put(sim.game,2)
    sample('game',e,2,True)
    e.overlay.begin(*frigate.simulate(),3,10)
    sample('snapshot',e,3,True)
    e.put(sim.printer(1,'Error'),4)
    sample('fault',e,4,True)
    sample('restore',e,14,True)
    e.drop('Gaming:'+sim.game.name)
    sample('ended',e,16,True)
    e=sim.scenario(next(n for n in sim.cases if n.startswith('Familiars') and n.endswith('Fleet')))
    e.cfg.update(familiar_live=True)
    sample('fleet',e,1,True)
    for i in range(5):
        sample('ramp',e,2+i,True,dict(e.cfg,_trial=(tuple(range(i)),i+1)))
    sheet=Image.new('RGB',(640,len(gallery)*128))
    for j,(_,_,images) in enumerate(gallery):
        for i,img in enumerate(images):sheet.paste(img,(128*i,j*128))
    sheet.save(dest/'native.png')
    dest.joinpath('identity.json').write_text(json.dumps(trace))
    print(len(trace),'plans',len(trace)*5,'LCDs',sum(len(c[1]) for row in trace for c in row[4]),'GIF frames')

if __name__=='__main__':compare(sys.argv[1])
