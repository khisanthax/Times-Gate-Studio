"""Read only explicitly mapped ha-bambulab states with Studio's existing HA key."""
import math
import re
from .core import Activity
from .sources import get,home_key,secret

TYPE='HA Bambu'
TRAYS=tuple('tray_'+str(i) for i in range(1,8))
BINARY={'online','hms_errors','print_error'}
FIELDS=('online','print_status','print_progress','current_layer','total_layers','remaining_time',
        'nozzle_temp','bed_temp','chamber_temp','stage','active_tray','filament_change_status',
        'ams_status','humidity','temperature','hms_errors','print_error')+TRAYS
UNKNOWN={'','unknown','unavailable','none'}
CHANGE={'changing_filament','filament_loading','filament_unloading','cutting_filament',
        'pulling_back_filament','pushing_new_filament','purging_old_filament','checking_position'}


def template(services):
    base=next((s['url'] for s in services.values() if s['type']=='Home Assistant' and s.get('enabled')), '')
    return dict(type=TYPE,enabled=False,period=15,url=base,entities=dict.fromkeys(FIELDS,''))


def validate(source):
    entities=source.get('entities')
    if not isinstance(source.get('url'),str) or not source['url'] or not isinstance(entities,dict) or set(entities)-set(FIELDS):
        raise ValueError('Check the Home Assistant address and Bambu entity mapping')
    if source.get('enabled') and not entities.get('print_status'):
        raise ValueError('Map the print status entity before enabling HA Bambu')
    ids=set()
    for key,entity in entities.items():
        domain='binary_sensor' if key in BINARY else 'sensor'
        if entity=='':continue
        if not isinstance(entity,str) or not re.fullmatch(domain+r'\.[a-z0-9_]{1,240}',entity) or entity in ids:
            raise ValueError('Check the entity ID for '+key)
        ids.add(entity)


def number(value,low=0,high=100):
    try:v=float(value)
    except (ValueError,TypeError):return None
    return v if math.isfinite(v) and low<=v<=high else None


def snapshot(name,rows):
    def state(k):
        v=str(rows.get(k,{}).get('state','')).strip().lower()
        return '' if v in UNKNOWN else v
    def attr(k):return rows.get(k,{}).get('attributes') or {}
    def temperature(k):
        value=number(state(k),-100,1000)
        unit=attr(k).get('unit_of_measurement','°C')
        if value is None:return None
        if unit in ('°F','F'):return round((value-32)*5/9,1)
        return value if unit in ('°C','C') else None
    def layer(k):
        value=number(state(k),0,1000000)
        return int(value) if value is not None and value.is_integer() else None

    status=state('print_status')
    if ('online' in rows and state('online')!='on') or status=='offline':
        return Activity('Printing',name,'Unavailable',dict(pose='Offline'))
    if not status:raise ConnectionError('Printer status unavailable')
    label={'running':'Printing','printing':'Printing','pause':'Paused','paused':'Paused',
           'failed':'Error','error':'Error','finish':'Completed','idle':'Idle',
           'prepare':'Starting','init':'Starting','slicing':'Starting','cancelled':'Canceled',
           'canceled':'Canceled'}.get(status)
    if not label:raise ValueError('Unrecognized print status')
    progress=number(state('print_progress'))
    left=number(state('remaining_time'),0,10000000)
    scale={'h':3600,'min':60,'s':1}.get(attr('remaining_time').get('unit_of_measurement','min'))
    trays={}
    for index,key in enumerate(TRAYS,1):
        if key not in rows or str(rows[key].get('state','')).lower()=='unavailable':continue
        a=attr(key)
        if not state(key) and not a.get('empty') and not a.get('type'):continue
        trays[index]=dict(empty=a.get('empty'),material=str(a.get('type') or '')[:20],active=a.get('active') is True,
                          remain=None if a.get('remain_enabled') is False or a.get('empty') else number(a.get('remain')),
                          color=str(a.get('color') or '')[:9])
    active=[i for i,t in trays.items() if t['active']]
    slot=active[0] if len(active)==1 else None
    material=trays[slot]['material'] if slot else ''
    if not material and state('active_tray'):
        material=str(attr('active_tray').get('type') or rows['active_tray']['state'])[:20]
    ams=state('ams_status') or state('filament_change_status')
    feed='AMS 3P / '+str(slot) if slot else None
    if ams and ams!='idle' and not slot:feed=ams.replace('_',' ')[:30]
    if not feed and trays:feed='AMS / '+str(len(trays))+' reported'
    data=dict(job=None,progress=progress/100 if progress is not None else None,
              eta=int(left*scale) if left is not None and scale else None,
              layer=layer('current_layer'),layers=layer('total_layers'),
              nozzle=temperature('nozzle_temp'),bed=temperature('bed_temp'),chamber=temperature('chamber_temp'),
              material=material or None,feed=feed,ams=trays,active_slot=slot,ams_status=ams or None,
              ams_temp=temperature('temperature'),ams_humidity=number(state('humidity')),
              stage=state('stage') or None,reason=None,
              hms_active=state('hms_errors')=='on' if state('hms_errors') in ('on','off') else None,
              print_error=state('print_error')=='on' if state('print_error') in ('on','off') else None)
    if label in ('Idle','Canceled'):data.update(progress=None,eta=None)
    if label=='Completed':data.update(progress=1,eta=None)
    if data['hms_active'] or data['print_error'] or label=='Error':
        key='hms_errors' if data['hms_active'] else 'print_error'
        alarm=attr(key)
        first=next((v for k,v in alarm.items() if k.lower().startswith('error') and isinstance(v,dict)),alarm)
        reason=first.get('description') or first.get('message') or ('Check HMS' if data['hms_active'] else 'Check print')
        data.update(reason=str(reason)[:80],hms=str(first.get('code') or '')[:24],
                    pose='HMS' if data['hms_active'] else 'Error')
        label='Error'
    elif label in ('Printing','Starting','Idle') and {ams,state('filament_change_status'),state('stage')} & CHANGE:
        label='Filament change'
        data.update(pose='Change',feed='AMS / Changing')
    elif label in ('Printing','Starting','Idle') and ams in ('rfid_identifying','feeding','loading','unloading'):
        label='Filament change'
        data['pose']='AMS'
    return Activity('Printing',name,label,data)


def poll(name,source):
    validate(source)
    base=source['url']
    token=secret(home_key(base))
    if not token:raise ConnectionError('Existing Home Assistant key required')
    rows={}
    for field in FIELDS:
        entity=source['entities'].get(field)
        if not entity:continue
        try:
            row=get(base,'/api/states/'+entity,token)
        except RuntimeError:
            if field in ('print_status','online'):raise
            continue
        if row.get('entity_id')!=entity:raise ValueError('Unexpected Home Assistant entity')
        rows[field]=row
        if field=='print_status' and str(row.get('state')).lower() in (UNKNOWN|{'offline'}):break
        if field=='online' and row.get('state')!='on':break
    return snapshot(name,rows)

