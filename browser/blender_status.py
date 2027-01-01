"""Install as a Blender legacy add-on. Exports frame counts only."""
bl_info={"name":"Times Gate Studio render activity","author":"Times Gate Studio","version":(1,0,0),"blender":(3,6,0),"category":"Render"}
import os,json,bpy,time
from pathlib import Path
from bpy.app.handlers import persistent

def send(scene,status):
    path=Path(os.environ['LOCALAPPDATA'])/'TimesGateStudio'
    path.mkdir(exist_ok=True,parents=True)
    total=max(1,1+(scene.frame_end-scene.frame_start)//max(1,scene.frame_step))
    frame=1+(scene.frame_current-scene.frame_start)//max(1,scene.frame_step)
    data=dict(state=status,frame=scene.frame_current,total=total,time=time.time())
    if total>1 and 0<frame<=total:data['progress']=frame/total
    tmp=path/('render-'+str(os.getpid())+'.tmp')
    tmp.write_text(json.dumps(data))
    os.replace(tmp,path/'blender.json')

@persistent
def started(scene,*args):send(scene,'Rendering')
@persistent
def done(scene,*args):send(scene,'Completed')
@persistent
def cancel(scene,*args):send(scene,'Failed')
pairs=[('render_init',started),('render_pre',started),('render_complete',done),('render_cancel',cancel)]
def register():
    for name,fn in pairs:getattr(bpy.app.handlers,name).append(fn)
def unregister():
    for name,fn in pairs:
        group=getattr(bpy.app.handlers,name)
        if fn in group:group.remove(fn)

