"""1.1 familiar policy translated from moonraker.cpp and pip_state.h.
Only the existing sources adapter performs reads. No commands or additional timers.
"""
import re,math
from .familiars import STATES


def flag(value):
    return value is True or value==1 or isinstance(value,str) and value.lower() in ('true','1','on')


def number(x):
    return type(x) in (int,float) and math.isfinite(x)


def alias(host):
    host=re.sub(r'\.local$','',str(host or ''),flags=re.I)
    return re.sub('[^a-zA-Z0-9 .]',' ',host).strip()[:15]


def pose_moon(s,stats):
    """Use the same precedence, text fallbacks and rounded two-degree gap as 1.1."""
    state=str(stats.get('state','')).lower()
    hooks=s.get('webhooks') or {}
    if hooks.get('state') in ('shutdown','error'):return 'Error'
    if hooks.get('state') not in (None,'ready'):return 'Offline'
    if state in ('error','failed'):return 'Error'
    if state in ('paused','pause'):return 'Paused'
    flags=s.get('gcode_macro _KNOMI_STATUS') or {}
    text=str((s.get('display_status') or {}).get('message') or '').strip().lower()
    if flag(flags.get('qgling')) or text in ('quad gantry level','qgl'):return 'Leveling'
    if flag(flags.get('probing')) or text in ('probing','bed mesh calibration'):return 'Probing'
    if flag(flags.get('homing')) or text in ('homing','homing...'):return 'Homing'
    for k,heater,attr in [('Nozzle','extruder','heating_nozzle'),('Bed','heater_bed','heating_bed')]:
        obj=s.get(heater) or {}
        actual,target=obj.get('temperature'),obj.get('target')
        if flag(flags.get(attr)) or number(actual) and number(target) and math.floor(actual+.5)+2<math.floor(target+.5):
            return k
    return {'printing':'Printing','complete':'Complete','cancelled':'Canceled','canceled':'Canceled',
            'standby':'Ready','idle':'Ready'}.get(state,'Offline')


def moon(x,s,stats):
    d=x.data
    name=pose_moon(s,stats)
    d.update(pose=name,bed_target=(s.get('heater_bed') or {}).get('target'),
             nozzle_target=(s.get('extruder') or {}).get('target'))
    if name=='Offline':x.state='Unavailable'
    elif name=='Error':
        x.state='Error'
        d['reason']=d.get('reason') or (s.get('webhooks') or {}).get('state_message')
    elif name=='Canceled':x.state='Canceled'
    elif name in STATES[1:6] and x.state in ('Completed','Idle','Unavailable'):
        x.state='Starting'
    if name=='Offline':d.update(progress=None,eta=None)
    if name=='Canceled':d.update(eta=None)
    if name in ('Homing','Probing','Leveling','Nozzle','Bed') and stats.get('state')!='printing':
        d.update(progress=None,eta=None)
    if x.state=='Idle':d.update(progress=None,eta=None)
    if x.state=='Filament change':d['pose']='Printing'
    return x


def bambu(x,s):
    """Bambuddy status plus optional extended AMS telemetry, never inferred from presence."""
    data=x.data
    feed=str(data.get('feed') or '').strip()
    if not feed and isinstance(s.get('ams'),list):
        for unit in s['ams']:
            if not isinstance(unit,dict):continue
            for slot in unit.get('tray') or unit.get('trays') or []:
                if isinstance(slot,dict) and (slot.get('state')==11 or slot.get('active') is True):
                    data['feed']='AMS '+str(unit.get('id','?'))+' / '+str(slot.get('id','?'))
                    data['material']=slot.get('tray_type') or slot.get('type') or data.get('material')
                    break
    
    issue=s.get('hms_errors') or []
    hms=next((r for r in issue if isinstance(r,dict) and r.get('severity',1) in (1,'1','error','critical','fatal')),None)
    warning=next((r for r in issue if isinstance(r,dict) and r.get('severity') in (2,'2','warning')),None)
    minutes=s.get('remaining_time')
    data.update(eta=int(minutes*60) if number(minutes) and minutes>0 else None,
                job=s.get('subtask_name') or s.get('current_print') or data.get('job'),
                reason=None,pose=None)
    if hms or warning:
        alarm=hms or warning
        data['reason']=str(alarm.get('description') or alarm.get('message') or alarm.get('code') or 'Check printer')[:96]
        data['hms']=str(alarm.get('code') or '')[:24]
    raw=str(s.get('state') or '').strip().lower()
    main=s.get('ams_status_main')
    packed=s.get('ams_status')
    if main is None and type(packed) is int and packed>=256:main=(packed>>8)&255
    if main is None and isinstance(s.get('ams'),dict):main=s['ams'].get('ams_status_main')
    if str(main) in ('2','3','4'):
        feed={2:'Reading tag',3:'Feeding',4:'Calibrating'}[int(main)]
        data['feed']='AMS / '+feed
    if str(main)=='1':data['feed']='AMS / Changing'
    current=s.get('tray_now')
    if type(current) is int and 0<=current<16:
        data['tray']=current
        if not data.get('feed'):data['feed']=f'AMS {1+current//4} / {1+current%4}'
    if raw in ('disconnected','offline','unknown'):
        x.state='Unavailable'
        data.update(pose='Offline',eta=None,progress=None)
        return x
    if hms or raw in ('failed','error','fault') or s.get('print_error') not in (None,0,'0',''):
        data['reason']=data.get('reason') or s.get('error_message') or str(s.get('print_error') or 'Print stopped')[:72]
        x.state='Error'
        data['pose']='HMS' if hms else 'Error'
    elif raw in ('paused','pause') or warning:
        x.state='Paused'
        data['pose']='Paused'
    elif raw in ('canceled','cancelled'):
        x.state='Canceled'
        data['pose']='Canceled'
    elif raw in ('running','prepare','printing','filament change','starting','slicing'):
        data['pose']='Ready' if raw in ('prepare','slicing','starting') else 'Printing'
        change=str(s.get('stage_name') or s.get('stage') or '')+' '+feed
        active=str(main)=='1' or s.get('is_filament_change') is True or bool(re.search('filament (?:change|swap)|changing filament|switching filament|changing spool|change filament',change,re.I))
        moving=str(main) in ('2','3','4') or feed.lower() in ('feeding','loading','unloading','purging','retracting','loading filament','unloading filament')
        if active or moving:
            x.state='Filament change'
            data['pose']='Change' if active else 'AMS'
        elif x.state not in ('Starting','Printing'):x.state='Printing'
    elif raw in ('finish','finished','complete','completed','success'):
        x.state='Completed'
        data.update(progress=1,eta=None,pose='Complete')
    elif raw in ('idle','standby','ready') and (str(main) in ('1','2','3','4') or feed.lower() in ('loading','unloading')):
        x.state='Filament change'
        data.update(progress=None,eta=None,pose='Change' if str(main)=='1' else 'AMS')
    elif raw in ('idle','standby','ready'):
        x.state='Idle'
        data.update(progress=None,eta=None,pose='Ready')
    return x

