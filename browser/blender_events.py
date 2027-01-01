"""Opt-in Blender add-on: publish only lifecycle, numeric frames and time."""
bl_info={'name':'Times Gate Studio render monitor','author':'Times Gate Studio','version':(1,0,0),'blender':(3,6,0),'category':'Render'}
import bpy,time,os,json
from pathlib import Path
from bpy.app.handlers import persistent

def publish(scene,state):
    root=Path(os.environ['LOCALAPPDATA'])/'TimesGateStudio'
    root.mkdir(exist_ok=True,parents=True)
    step=max(1,scene.frame_step)
    total=max(1,(scene.frame_end-scene.frame_start)//step+1)
    number=(scene.frame_current-scene.frame_start)//step+1
    event=dict(state=state,time=time.time(),frame=scene.frame_current,total=total)
    if total>1 and 0<number<=total:event['progress']=number/total
    tmp=root/('blender-'+str(os.getpid())+'.tmp')
    tmp.write_text(json.dumps(event))
    os.replace(tmp,root/'blender.json')
@persistent
def step(scene,*args):publish(scene,'Rendering')
@persistent
def finish(scene,*args):publish(scene,'Completed')
@persistent
def aborted(scene,*args):publish(scene,'Failed')
callbacks=[('render_init',step),('render_pre',step),('render_complete',finish),('render_cancel',aborted)]
def register():
    for key,fn in callbacks:
        rows=getattr(bpy.app.handlers,key)
        if fn not in rows:rows.append(fn)
def unregister():
    for key,fn in callbacks:
        rows=getattr(bpy.app.handlers,key)
        if fn in rows:rows.remove(fn)

