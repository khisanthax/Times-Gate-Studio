"""Private calendar, home, weather and to-do adapters."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import quote,urlencode
import re,json,time
from .sources import get,secret,home_key
from .core import Activity

def stamp(v):
    return datetime.fromisoformat(v.replace('Z','+00:00')).astimezone().timestamp()

def due(entries,now,lead,private=True,task=False):
    rows=[]
    for item in entries:
        if item.get('status',0) or item.get('completedTime'):continue
        def part(k):
            x=item.get(k)
            return x.get('dateTime') or x.get('date') if isinstance(x,dict) else x
        name='Task' if task else 'Appointment'
        begin=part('dueDate') if task else part('start')
        at=stamp(begin) if begin else None
        end=stamp(part('end')) if part('end') else (at+3600 if at else None)
        if not task and (not at or end<=now):continue
        text=name if private else str(item.get('title') or item.get('summary') or name)[:36]
        rows.append(dict(at=at,end=end,title=text,remind=bool(at and at-lead*60<=now and (task or now<end))))
    return sorted(rows,key=lambda r:r['at'] or float('inf'))

def personal_source(name,s,cfg,now):
    src=s['type']
    if src in ('Home Assistant','HA Calendar','HA Weather'):
        token=secret(home_key(s['url'])) or secret(name)
    else:
        token=secret(name)
    private=not cfg['show_titles']
    if src=='Weather':
        query=urlencode(dict(latitude=float(s['lat']),longitude=float(s['lon']),current='temperature_2m,weather_code,wind_speed_10m',temperature_unit=s.get('unit','fahrenheit')))
        data=get('https://api.open-meteo.com','/v1/forecast?'+query,public='api.open-meteo.com')['current']
        code=data['weather_code']
        sky='Clear' if code==0 else 'Clouds' if code<4 else 'Fog' if code<50 else 'Storm' if code>=95 else 'Snow' if 71<=code<=77 or 85<=code<=86 else 'Rain'
        return Activity('Personal','Weather','Reporting',dict(temp=data['temperature_2m'],unit='C' if s.get('unit')=='celsius' else 'F',wind=data.get('wind_speed_10m'),sky=sky))
    if src=='HA Weather':
        entity=s['entity']
        if not re.fullmatch(r'weather[.][a-z0-9_]+',entity):
            raise ValueError('Invalid weather entity')
        response=get(s['url'],'/api/states/'+entity,token)
        state=response['state']
        attributes=response.get('attributes',{})
        temp=attributes.get('temperature')
        unit=attributes.get('temperature_unit','')[-1:]
        if state in ('unknown','unavailable') or type(temp) not in (float,int) or unit not in ('F','C'):
            raise ConnectionError()
        wind=attributes.get('wind_speed')
        scale={'km/h':1,'mph':1.609344,'m/s':3.6,'kn':1.852}.get(attributes.get('wind_speed_unit'))
        speed=wind*scale if scale and type(wind) in (float,int) else None
        sky={'sunny':'Clear','clear-night':'Clear','partlycloudy':'Part cloudy',
             'lightning-rainy':'Storm','snowy-rainy':'Sleet'}.get(state,state.replace('-',' ').title())
        return Activity('Personal','Weather','Reporting',dict(temp=temp,unit=unit,wind=speed,sky=sky))
    if src=='Home Assistant':
        ent=s['entity']
        if not re.fullmatch('[a-z0-9_]+[.][a-z0-9_]+',ent):raise ValueError('Invalid entity')
        response=get(s['url'],'/api/states/'+ent,token)
        state=response['state']
        if state in ('unknown','unavailable'):raise ConnectionError()
        match=state in s.get('match',['on','open','unlocked','triggered'])
        if not match and not s.get('continuous'):return None
        event='Emergency' if match and 'source:'+name in cfg['emergency'] else 'Alert' if match else 'Active'
        device=response.get('attributes',{}).get('device_class')
        if device in ('door','opening','garage_door','window','sliding_door'):
            state={'on':'Open','off':'Closed'}.get(state,state)
        elif device=='occupancy':
            state={'on':'Detected','off':'Clear'}.get(state,state)
        return Activity('Home',name,event,dict(value=state[:16] if re.fullmatch('[a-zA-Z0-9_. -]{1,20}',state) else 'Active'),want=1)
    task=src in ('TickTick','Tasks')
    if src=='TickTick':
        if not re.fullmatch('[A-Za-z0-9_-]+',s['project']):raise ValueError('Invalid project')
        items=get('https://api.ticktick.com','/open/v1/project/'+s['project']+'/data',token,public='api.ticktick.com')['tasks']
    elif src=='HA Calendar':
        dt=datetime.fromtimestamp(now,timezone.utc)
        q=urlencode(dict(start=(dt-timedelta(days=1)).isoformat(),end=(dt+timedelta(days=8)).isoformat()))
        items=get(s['url'],'/api/calendars/'+quote(s['entity'],safe='')+'?'+q,token)
    elif src in ('Calendar','Tasks'):
        path=Path(s['file'])
        if path.suffix.lower()!='.json' or path.stat().st_size>2000000:raise ValueError('Calendar input')
        items=json.loads(path.read_text(encoding='utf-8-sig'))
    else:raise ValueError('Unrecognized source')
    rows=due(items,now,cfg['reminder'],private,task)
    return Activity('Personal','Tasks' if task else 'Calendar','Synced',dict(rows=rows),key='source:'+name)

def reminders(engine,now,wall):
    active=set()
    for key,x in list(engine.jobs.items()):
        if x.cat!='Personal' or 'rows' not in x.data:continue
        if x.state=='Stale':continue
        for i,r in enumerate(x.data['rows']):
            if not r['at'] or r['at']-wall>engine.cfg['reminder']*60 or r['end']<=wall and x.name=='Calendar':continue
            ident='reminder:'+key+':'+str(r['at'])
            active.add(ident)
            if ident in engine.last_reminders:continue
            engine.last_reminders.add(ident)
            engine.put(Activity('Productivity',r['title'],'Due soon' if r['at']>wall else 'Due',
                dict(at=r['at']),key=ident,note=True,until=now+min(engine.cfg['timing']['notice'],max(1,r['end']-wall)) if x.name=='Calendar' else now+engine.cfg['timing']['notice']),now)
    for key in list(engine.jobs):
        if key.startswith('reminder:') and key not in active:engine.drop(key)
    engine.last_reminders.intersection_update(active)

