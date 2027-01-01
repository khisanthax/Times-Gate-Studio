"""Explicit one-shot check of user-enabled printer, Home Assistant and Kuma inputs."""
import json
import os
import time
from .config import read
from .runtime import Live, PRINT_TYPES
from .hud import render
from .ai import HOME


def verify():
    cfg=read()
    kinds=set(PRINT_TYPES) | {'Uptime Kuma','Home Assistant','HA Calendar','HA Weather'}
    cfg['services']={n:s for n,s in cfg['services'].items()
                     if s.get('enabled') and s['type'] in kinds}
    cfg['read_desktop']=False
    cfg['enabled']['PC']=False
    cfg['enabled']['AI']=False
    live=Live(cfg)
    try:
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            now=time.monotonic()
            live.pulse(now)
            if all(n in live.status for n in cfg['services']):
                break
            time.sleep(.1)
        frames=render(live.layout(now),cfg,now)
        if len(frames)!=5 or any(frame.size!=(128,128) for frame in frames):
            raise RuntimeError('Invalid live preview')
        # Report only types and connectivity. Keep source names, job and event data private.
        results=[dict(type=s['type'],connected=live.status.get(n,'').startswith('Connected'))
                 for n,s in cfg['services'].items()]
        report=dict(pid=os.getpid(),frames=len(frames),services=results)
        HOME.mkdir(exist_ok=True,parents=True)
        tmp=HOME/('feeds-'+str(os.getpid())+'.tmp')
        tmp.write_text(json.dumps(report),encoding='utf8')
        os.replace(tmp,HOME/'feeds.json')
        if not results:return 4
        return 0 if all(row['connected'] for row in results) else 3
    finally:
        live.shutdown()

