"""Metadata-only per-user inbox. No TCP listener or conversation access."""
from pathlib import Path
import json,os,time,re,secrets,sys,struct
from .core import Activity,FINAL

HOME=Path(os.environ['LOCALAPPDATA'])/'TimesGateStudio'
INBOX=HOME/'signals'
STATES=('Idle','Thinking','Working','Waiting for input','Completed','Failed')
TOOLS=('Codex','ChatGPT','Claude Code','Claude')
def emit(name,state,task='main',front=False,project=''):
    if name not in TOOLS or state not in STATES or not re.fullmatch('[a-zA-Z0-9_-]{1,48}',task):
        raise ValueError('Unknown signal')
    INBOX.mkdir(exist_ok=True,parents=True)
    file=INBOX/(name+'-'+task+'.json')
    data=dict(state=state,front=bool(front),time=time.time(),project=project[:32])
    tmp=file.with_suffix('.'+secrets.token_hex(6))
    tmp.write_text(json.dumps(data))
    os.replace(tmp,file)

def native():
    src=sys.stdin.buffer
    sink=sys.stdout.buffer
    while True:
        size=src.read(4)
        if len(size)!=4 or not 0<struct.unpack('<I',size)[0]<512:break
        try:
            msg=json.loads(src.read(struct.unpack('<I',size)[0]))
            if set(msg)!={'service','state','task','front'} or msg['service'] not in ('ChatGPT','Claude'):break
            emit(msg['service'],msg['state'],msg['task'],msg['front'])
            sink.write(struct.pack('<I',2)+b'{}')
            sink.flush()
        except (OSError,ValueError,TypeError):break

def signals(engine,now):
    for path in INBOX.glob('*.json'):
        try:
            name,task=path.stem.split('-',1)
            if name not in TOOLS or path.stat().st_size>1024:continue
            j=json.loads(path.read_bytes())
            state=j['state']
            key='ai:'+path.stem
            age=time.time()-j['time']
            if state not in STATES or age<0:continue
            if state=='Idle':
                engine.drop(key)
                continue
            finished=state in FINAL
            ttl=engine.cfg['timing']['notice'] if finished else engine.cfg.get('agent_timeout',3600) if name in ('Codex','Claude Code') else 75
            if not finished and age>engine.cfg['timing']['stale'] and name in ('ChatGPT','Claude'):
                j['front']=False
            # The same terminal file is polled repeatedly. Consume its timestamp once.
            if finished and engine.physical:
                if engine.signals.get(key)==j['time']:continue
                engine.signals[key]=j['time']
                # Bound per-session terminal event timestamps independently of file churn.
                while len(engine.signals)>1024:engine.signals.pop(next(iter(engine.signals)))
                ttl=max(ttl,engine.cfg['timing']['stale'])
            if age>=ttl:
                engine.drop(key)
                continue
            data={'project':j.get('project','') if engine.cfg['show_titles'] else ''}
            data['task']=task
            if finished:data['event_id']=j['time']
            if key in engine.jobs and engine.jobs[key].state not in FINAL:
                data['start']=engine.jobs[key].data.get('start',engine.jobs[key].since)
            engine.put(Activity('AI',name,state,data,front=j['front'] and not finished,key=key,until=now+ttl-age if finished else 0),now)
        except (OSError,KeyError,ValueError,TypeError):continue

def register(ext):
    import winreg
    if not re.fullmatch('[a-p]{32}',ext) or not getattr(sys,'frozen',False):
        raise ValueError('Use the packaged executable and a Chromium extension ID')
    HOME.mkdir(parents=True,exist_ok=True)
    name='local.timesgate.studio'
    path=HOME/'native.json'
    path.write_text(json.dumps(dict(name=name,path=sys.executable,type='stdio',description='Times Gate Studio status',
        allowed_origins=['chrome-extension://'+ext+'/'])))
    for vendor in ('Google\\Chrome','Microsoft\\Edge'):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,'Software\\'+vendor+'\\NativeMessagingHosts\\'+name) as k:
            winreg.SetValueEx(k,'',0,winreg.REG_SZ,str(path))

