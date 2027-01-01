"""Read-only Kuma snapshots. No listener, remote configuration or control commands."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import base64
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import time

from .core import Activity
from .sources import get, secret, home_key

TYPE='Uptime Kuma'
CATEGORY='Infrastructure'
# The feed requests neither monitor targets and credentials nor notification messages.
QUERY="""SELECT m.id, m.name, m.parent, h.status,
 strftime('%s','now')-strftime('%s',coalesce(h.end_time,h.time)) AS age,
 max(240,m.interval*3) AS ttl,
 CASE WHEN h.status=0 THEN
 strftime('%s','now')-strftime('%s',(
  SELECT min(b.time) FROM heartbeat b
  WHERE b.monitor_id=m.id AND b.status=0 AND b.id>coalesce((
   SELECT max(p.id) FROM heartbeat p WHERE p.monitor_id=m.id AND p.status IN (1,3)
  ),0)
 )) END AS elapsed
 FROM monitor m LEFT JOIN heartbeat h ON h.id=(
  SELECT max(id) FROM heartbeat WHERE monitor_id=m.id
 ) WHERE m.active=1 ORDER BY m.id LIMIT 1001"""

@dataclass(frozen=True)
class Reading:
    title:str
    status:int
    elapsed:float=0
    parent:str=''


def validate(s):
    fields={'type','mode','period','monitors','groups','muted','enabled'}
    fields.update(('via','node','vm','container') if s.get('mode')=='guest' else ('url','slug') if s.get('mode')=='page' else ('url',))
    if set(s)-fields or type(s.get('enabled',False))!=bool:
        raise ValueError('Unexpected Kuma setting. Keep keys out of the editor.')
    if type(s.get('period')) is not int or not 15<=s['period']<=3600:
        raise ValueError('Kuma poll interval must be 15 to 3600 seconds')
    if s.get('mode')=='guest':
        if s['period']<60:raise ValueError('Allow 60 seconds between guest reads')
        if not all(isinstance(s.get(k),str) and re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}',s[k]) for k in ('via','node','container')):
            raise ValueError('Kuma SSH aliases and container required')
        if type(s['vm']) is not int or not 100<=s['vm']<=999999999:raise ValueError('Invalid guest')
    elif s.get('mode') in ('metrics','page'):
        from urllib.parse import urlsplit
        if not s.get('url'):raise ValueError('Enter a local server address')
        endpoint=urlsplit(s['url'])
        if endpoint.scheme not in ('http','https') or not endpoint.hostname or endpoint.username is not None or endpoint.query or endpoint.fragment:
            raise ValueError('Use a local server address without keys')
        if s['mode']=='page' and not re.fullmatch('[A-Za-z0-9_-]{1,80}',s['slug']):
            raise ValueError('Enter the status page slug')
    else:raise ValueError('Select guest, metrics or page')
    def ids(v):
        if not isinstance(v,list) or not all(isinstance(k,str) and k.isascii() and k.isdigit() for k in v):
            raise ValueError('Select monitor IDs as strings')
    if s.get('monitors')!=['*']:ids(s.get('monitors'))
    ids(s.get('muted',[]))
    groups=s.get('groups',{})
    if not isinstance(groups,dict):raise ValueError('Enter named groups')
    assigned=set()
    for title,members in groups.items():
        if not re.fullmatch(r'[A-Za-z0-9 _.-]{1,30}',title) or not title.strip():raise ValueError('Group label')
        ids(members)
        if assigned.intersection(members):raise ValueError('Choose only one group per monitor')
        assigned.update(members)


def guest_rows(s):
    # Only a fixed query is accepted. Monitor labels never enter either shell.
    code='const db=new (require("@louislam/sqlite3").Database)("/app/data/kuma.db",1);db.all('+json.dumps(QUERY)+',(e,r)=>{if(e)process.exitCode=1;else console.log(JSON.stringify(r))});db.close()'
    cmd=shlex.join(['qm','guest','exec',str(s['vm']),'--','docker','exec','-w','/app',
                    s['container'],'node','-e',code])
    opts=['-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=5']
    remote=shlex.join(['ssh',*opts,s['node'],cmd])
    executable=str(Path(os.environ['SystemRoot'])/'System32'/'OpenSSH'/'ssh.exe') if os.name=='nt' else 'ssh'
    result=subprocess.run([executable,*opts,s['via'],remote],stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=24,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=True)
    if len(result.stdout)>1000000:raise ValueError('Large snapshot')
    reply=json.loads(result.stdout)
    if reply.get('exitcode')!=0 or reply.get('out-truncated'):raise ConnectionError()
    return json.loads(reply['out-data'])


def clean(title):
    return re.sub(r'https?://\S+|[\x00-\x1f]',' ',str(title)).strip()[:48] or 'Monitor'


def database(rows):
    if not isinstance(rows,list) or len(rows)>1000:raise ValueError('Invalid monitor list')
    values={}
    for r in rows:
        key=str(int(r['id']))
        status=r['status']
        if status not in (0,1,2,3) or r['age'] is None or not -10<=r['age']<=r['ttl']:
            status=-1
        values[key]=Reading(clean(r['name']),status,max(0,r['elapsed'] or 0),str(r['parent'] or ''))
    return values


LABEL=re.compile(r'([a-zA-Z_][a-zA-Z_0-9]*)="((?:[^"\\]|\\.)*)"')
def metrics(body):
    items={}
    for line in body.decode('utf8').splitlines():
        if not line.startswith('monitor_status{'):continue
        labels,v=line[15:].rsplit('}',1)
        props={k:re.sub(r'\\(.)',r'\1',s) for k,s in LABEL.findall(labels) if k in ('monitor_id','monitor_name')}
        key=str(int(props['monitor_id']))
        state=float(v.split()[0])
        if key in items or state not in (0,1,2,3):raise ValueError('Invalid series')
        items[key]=Reading(clean(props['monitor_name']),int(state))
    return items


def public_page(page,beats,wall):
    result={}
    for group in page['publicGroupList']:
        for monitor in group['monitorList']:
            key=str(int(monitor['id']))
            history=beats.get(key,[])
            state=history[-1]['status'] if history else -1
            age=0
            if state==0:
                for row in reversed(history):
                    if row['status'] not in (0,2):break
                    if row['status']==0 and row.get('time'):
                        stamp=datetime.fromisoformat(row['time'].replace('Z','+00:00'))
                        if not stamp.tzinfo:stamp=stamp.replace(tzinfo=timezone.utc)
                        age=max(0,wall-stamp.timestamp())
            result[key]=Reading(clean(monitor['name']),state,age,str(group['id']))
    return result


def snapshot(s):
    validate(s)
    if s['mode']=='guest':
        result=database(guest_rows(s))
    elif s['mode']=='page':
        slug=s['slug']
        page=get(s['url'],'/api/status-page/'+slug)
        beats=get(s['url'],'/api/status-page/heartbeat/'+slug)['heartbeatList']
        result=public_page(page,beats,time.time())
    else:
        key=secret('_kuma_'+home_key(s['url']))
        auth=base64.b64encode((':'+key).encode()).decode() if key else ''
        result=metrics(get(s['url'],'/metrics',auth,'Basic',True))
    if not result and s['mode']!='guest':raise ConnectionError('No monitor data')
    return result


class Incidents:
    """Delta state per Studio source. Only confirmed UP can emit recovery."""
    def __init__(self):
        self.down={}
        self.names={}
        self.groups={}
        self.members={}
        self.opened={}

    def update(self,engine,alias,s,rows,now):
        selected=s['monitors']
        muted=set(s.get('muted',[]))
        labels={ident:label for label,ids in s.get('groups',{}).items() for ident in ids}
        pending=0
        quiet=0
        unknown=0
        started=set()
        restored=defaultdict(list)
        unavailable=set()
        for ident in sorted(set(rows)|set(self.down)):
            if selected!=['*'] and ident not in selected:
                self.down.pop(ident,None)
                continue
            sample=rows.get(ident)
            if not sample:
                # A complete list can omit a paused, removed or unpublished monitor.
                self.down.pop(ident,None)
                unknown+=1
                continue
            if ident in muted or sample.status==3:
                self.down.pop(ident,None)
                quiet+=1
                continue
            if sample.status not in (0,1,2):
                unknown+=1
                unavailable.add(ident)
                continue
            if sample.status==2:
                pending+=1
                continue
            self.names[ident]=sample.title
            group=labels.get(ident) or ('Group '+sample.parent if sample.parent else '#'+ident)
            if sample.status==0:
                if ident not in self.down:started.add(ident)
                self.down[ident]=min(self.down.get(ident,now),now-sample.elapsed)
                self.groups[ident]=group
            elif ident in self.down:
                restored[self.groups[ident]].append((ident,self.down.pop(ident)))
        current=defaultdict(list)
        for ident in self.down:current[self.groups[ident]].append(ident)
        for group in self.members.keys() | current.keys() | restored.keys():
            key='kuma:'+alias+':'+group
            members=sorted(current[group])
            old=self.members.get(group,[])
            back=restored[group]
            if not members and not back:
                self.opened.pop(group,None)
                engine.drop(key)
                continue
            # Keep partial recoveries in the same tile as unresolved siblings.
            ids=members or [i for i,_ in back]
            name=group if not group.startswith('#') else self.names[ids[0]]
            since=min([self.down[i] for i in members] or [t for _,t in back])
            since=min(since,self.opened.get(group,since))
            if members:self.opened[group]=since
            else:self.opened.pop(group,None)
            state=('Unconfirmed' if unavailable.intersection(members) else 'Outage') if members else 'Recovered'
            changed=members!=old or bool(back)
            payload=dict(count=len(ids),members=[self.names[i] for i in ids],
                         recovered=len(back),start=since,job=','.join(ids))
            if back:
                payload['duration']=max(0,now-since)
                payload['back_until']=now+engine.cfg['timing']['notice']
            if changed and members:payload['attention_until']=now+engine.cfg['timing']['notice']
            if not changed:
                old_job=engine.jobs.get(key)
                if old_job and old_job.state==state:
                    old_job.data['start']=since
                    continue
            engine.put(Activity(CATEGORY,name,state,payload,key=key,want=1,note=not members,
                                priority=engine.cfg['priority'].get(CATEGORY,0) or (4 if state!='Unconfirmed' else 2)),now)
        self.members=dict(current)
        # Retain IDs only for open incidents. Recovery widgets carry their own labels.
        self.names={i:self.names[i] for i in self.down}
        self.groups={i:self.groups[i] for i in self.down}
        selected_count=len(rows) if selected==['*'] else len(set(selected)&rows.keys())
        return f'Connected / {selected_count} tracked / {len(self.down)} down / {quiet} muted / {pending} pending / {unknown} stale'



def span(seconds):
    m=int(max(0,seconds))
    if m>=86400:return f'{m//86400}d {m//3600%24}h'
    if m>=3600:return f'{m//3600}h {m//60%60:02}m'
    return f'{m//60:02}:{m%60:02}'


def summary(x,now):
    if 'start' not in x.data:return x.state
    length=x.data.get('duration') if x.state=='Recovered' else now-x.data['start']
    return str(x.data['count'])+' '+x.state+' / '+span(length)
