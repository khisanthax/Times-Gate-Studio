from .core import Activity,PRINTERS,Engine,defaults

NAMES=list(PRINTERS)
def printer(i, status='Printing'):
    fraction=[.68,.34,.96,.52,.12,.83,.44,.71,.23][i]
    return Activity('Printing',NAMES[i],status,dict(progress=fraction,eta=int(8000*(1-fraction)),
        layer=round(206*fraction),layers=206,bed=60,nozzle=219+i,job='Helix housing',material='PLA Silk',
        feed='AMS A2' if not i else 'Gate 3',reason='Filament runout' if status=='Error' else '',
        history=[195,199,214,222,213,214,220,219,216,221,222,216,220],existing=True))
game=Activity('Gaming','Diablo IV','Playing',dict(CPU=38,GPU=83,RAM=54,Loads=4,Session=3642),front=True)
codex=Activity('AI','Codex','Working',dict(project='Times Gate'))
chat=Activity('AI','ChatGPT','Thinking')
alert=Activity('Home','Doorbell','Visitor',note=True)
fire=Activity('Home','Smoke alarm','Emergency',key='safe')
farm=[printer(i) for i in range(3)]
error=printer(1,'Error')
cases={
 'Idle':[], 'First layer':[printer(0,'Starting')], 'Print farm':farm,'Busy fleet':[printer(i) for i in range(8)],
 'Game begins':farm+[game], 'Print during game':[game,printer(0,'Starting')],
 'Fault during game':[game,error], 'Multiple faults':[game,error,printer(2,'Error')],
 'Game exits':[error], 'Thinking and printing':[chat,*farm],
 'Reply during game':[game,Activity('AI','ChatGPT','Completed')], 'AI team':[codex,chat,Activity('AI','Claude Code','Waiting for input')],
 'Co-op night':[game,*farm,codex], 'Creative work':[Activity('Creation','Blender','Rendering',dict(progress=.65),True),*farm],
 'Doorbell':[alert], 'Emergency':[fire,game,error], 'Appointment':[Activity('Productivity','Appointment','In 15 min',note=True)],
 'Alt-Tab':[game], 'Printer offline':[printer(1,'Disconnected')], 'Display offline':farm,
 'Restart':farm, 'Pinned clock':farm,'Night mode':[], 'All clear':[],
 'Finish':[printer(2,'Completed')],'Filament swap':[printer(0,'Filament change')],'Almost ready':[printer(2)],
 'PC alert':[Activity('PC','System','Alert',dict(CPU=98,RAM=70,GPU=91),want=3)],
 'Studio session':[game,error,printer(0),codex,Activity('PC','System','Monitoring',dict(CPU=36,RAM=58,GPU=81),want=1)]}
_network=Activity('Infrastructure','DNS','Outage',dict(count=2,members=['Resolver A','Resolver B'],start=-4610),want=1)
cases['Network outage']=[game,error,_network]
cases['Network recovery']=[game,printer(0),Activity('Infrastructure','DNS','Recovered',
    dict(count=2,members=['Resolver A','Resolver B'],duration=4610),note=True,want=1)]
def portrait(printer_name,phase):
    label={'Ready':'Ready','Error':'Error','Offline':'Disconnected','Complete':'Completed','Canceled':'Canceled','Paused':'Paused',
           'Printing':'Printing','Change':'Filament change','AMS':'Filament change','HMS':'Error'}.get(phase,'Starting')
    x=printer((NAMES.index(printer_name) if printer_name in NAMES else 0),label)
    x.name=printer_name
    x.data.update(pose=phase,existing=True)
    if phase in ('Ready','Offline'):x.data.update(progress=None,eta=None)
    if phase=='Complete':x.data.update(progress=1,eta=None)
    if phase in ('AMS','Change'):x.data.update(feed='AMS / '+('Loading' if phase=='AMS' else 'Changing'))
    if phase=='HMS':x.data.update(reason='AMS / filament path blocked',hms='TEST')
    return x

from .familiars import MAPPING,BAMBU
cases['Familiars  /  Fleet']=[portrait(n,'Printing') for n in MAPPING]
cases['Familiars  /  Game']=[game,*[portrait(n,'Printing') for n in MAPPING]]
cases['Familiars  /  Diagnostics']=[portrait(list(MAPPING)[0],'Error')]
cases['Familiars  /  AMS']=[portrait(BAMBU,'Change')]
cases['Familiars  /  Festival']=[portrait(n,'Complete') for n in MAPPING]
def scenario(name,cfg=None,now=0):
    import copy
    c=copy.deepcopy(cfg or defaults())
    c.update(automatic=True,emergency=['safe'],pins=['']*5,dnd=False)
    if name=='Pinned clock':c['pins'][4]='Personal:Clock'
    if name=='Night mode':c.update(night=True,start=18,end=6)
    engine=Engine(c)
    for x in cases[name]:
        engine.put(copy.deepcopy(x),now)
    for activity in engine.jobs.values():
        if activity.cat=='PC':
            activity.data['history']={k:[14,24,18,25,40,31,44,v] for k,v in activity.data.items() if isinstance(v,(int,float))}
        if activity.cat=='Gaming':
            activity.data.update(CPU=38,GPU=83,RAM=54,Loads=4,Session=3642)
    engine.layout(now)
    return engine

