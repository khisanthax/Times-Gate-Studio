"""Explicit, short, offline-data physical acceptance trial using the real output worker."""
import time
from studio import widgets
from studio.device import Link
from studio.output import payload
from studio.sim import scenario,cases
from studio.hud import render
import panels
device=Link()
before=device.probe()
assert len(set(before[0]))==1
scene=scenario(list(cases)[-1])
layout=scene.layout(1)
scene.cfg.update(brightness=81,light=52)
data=payload(layout,scene.cfg,1,11)
device.start()
try:
    device.desired=data
    for _ in range(45):
        if device.downloads==5 or device.status not in ('Connecting','Connected'):break
        time.sleep(.5)
    time.sleep(3)
    print('Display status',device.status,device.sent,device.downloads)
    rgb=panels.lighting(device.host,device.token)
    print('Brightness',panels.screens(device.host,device.token)[0][1], 'RGB',rgb['Brightness'],rgb['Color'])
    assert device.sent==5 and device.downloads==5
    assert rgb['Brightness']==52 and rgb['Color'].lower()==layout.color.lower()
finally:
    device.stop()
    print('Restore status',device.status)
    assert device.probe()==before

