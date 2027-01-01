"""Minimal event producer for local creative automation (Python 3)."""
import json,sys,time,os
from pathlib import Path

def publish(state,percent=None,frame=None,total=None):
    if state not in ('Rendering','Slicing','Exporting','Completed','Failed','Idle'):raise ValueError('Unknown state')
    folder=Path(os.environ['LOCALAPPDATA'])/'TimesGateStudio'
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/'creation.json'
    status=dict(state=state,time=time.time())
    if percent is not None:status['progress']=max(0,min(float(percent)/100,1))
    if frame is not None:status['frame']=frame
    if total is not None:status['total']=total
    tmp=target.with_suffix('.'+str(os.getpid()))
    tmp.write_text(json.dumps(status))
    os.replace(tmp,target)
if __name__=='__main__':publish(*sys.argv[1:])

