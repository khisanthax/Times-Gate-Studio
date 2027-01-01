"""Export every simulator scene at T+1 and T+16 using production widgets."""
from studio.ui import *
from studio.sim import *
from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
import json
target=Path('previews')
target.mkdir(exist_ok=True)
names=list(cases)
dicts={}
for i,title in enumerate(names):
    s=scenario(title)
    rows=[]
    for sec in (1,16):
        layout=s.layout(sec)
        ims=render(layout,s.cfg,sec,.31)
        rows.append((layout,ims))
    dicts[title]=rows
for j in range(0,len(names),6):
    group=names[j:j+6]
    sheet=Image.new('RGB',(1480,153*len(group)+50),'#080c13')
    d=ImageDraw.Draw(sheet)
    font=ImageFont.truetype('segoeuib.ttf',16)
    d.text((156,12),'T + 1 s  /  128 px',font=font,fill='#44EFD6')
    d.text((816,12),'T + 16 s  /  128 px',font=font,fill='#44EFD6')
    for i,name in enumerate(group):
        y=44+i*153
        d.text((9,y+22),str(i+j+1).zfill(2),font=font,fill='#44EFD6')
        bits=name.split()
        for r,word in enumerate(bits):d.text((9,y+47+r*20),word,fill='white',font=font)
        for col,(_,ims) in enumerate(dicts[name]):
            for index,img in enumerate(ims):
                sheet.paste(img,(156+col*662+index*131,y))
    sheet.save(target/f'Matrix-{1+j//6}.png')
(target/'results.json').write_text(json.dumps({name:[layout.slots for layout,_ in views] for name,views in dicts.items()},indent=1))

