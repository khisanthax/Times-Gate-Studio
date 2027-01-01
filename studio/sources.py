"""Bounded, read-only integrations. Secrets are looked up by local alias only."""
import math,os,io,json,base64,ipaddress,http.client,ssl,socket,subprocess,functools
from pathlib import Path
from urllib.parse import urlsplit,quote,urlencode
from PIL import Image
from .core import Activity, ACTIVE

@functools.lru_cache(maxsize=40)
def secret(alias):
    import win32crypt
    file=Path(os.environ['LOCALAPPDATA'])/'TimesGateStudio'/('key-'+alias)
    return win32crypt.CryptUnprotectData(file.read_bytes(),None,None,None,0)[1].decode() if file.exists() else ''

def protect(alias,value):
    import win32crypt
    path=Path(os.environ['LOCALAPPDATA'])/'TimesGateStudio'
    path.mkdir(exist_ok=True)
    (path/('key-'+alias)).write_bytes(win32crypt.CryptProtectData(value.encode(),None,None,None,None,0))
    secret.cache_clear()

def home_key(url):
    """Bind the shared Windows credential to exactly one Home Assistant base URL."""
    import hashlib
    return '_ha_'+hashlib.sha256(url.rstrip('/').encode()).hexdigest()

def get(base,path,token='',key='Authorization',binary=False,public=None):
    dest=urlsplit(base)
    if dest.scheme not in ('http','https') or dest.username or dest.password or dest.query or dest.fragment:
        raise ValueError('Invalid endpoint')
    if public:
        if dest.scheme!='https' or dest.hostname!=public:raise ValueError('Provider mismatch')
        conn=http.client.HTTPSConnection(public,timeout=6)
    else:
        host=dest.hostname
        if host=='localhost' or host.endswith('.local'):
            host=socket.gethostbyname(host)
        addr=ipaddress.ip_address(host)
        if addr.version!=4 or not (addr.is_private or addr.is_loopback) or addr.is_link_local or addr.is_unspecified:
            raise ValueError('Local address required')
        cls=http.client.HTTPSConnection if dest.scheme=='https' else http.client.HTTPConnection
        conn=cls(str(addr),dest.port,timeout=4)
    try:
        if key=='Basic':
            headers={'Authorization':'Basic '+token} if token else {}
        else:
            headers={key:('Bearer ' if key=='Authorization' else '')+token} if token else {}
        conn.request('GET',dest.path.rstrip('/')+path,headers=headers)
        r=conn.getresponse()
        if r.status!=200:raise RuntimeError('Unavailable')
        b=r.read(2000001)
        if len(b)>2000000:raise ValueError('Response too large')
        return b if binary else json.loads(b)
    finally:
        conn.close()

def existing():
    import sys
    root=Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve()
    for d in root.parents:
        f=d/'3d Printers'/'klipper-fleet-mcp'/'local'/'printers.json'
        if f.exists():
            return json.loads(f.read_text(encoding='utf-8-sig'))
    return {}

def printer_data(name,payload,kind='Moonraker'):
    if kind=='Moonraker':
        s=payload['result']['status']
        stats=s['print_stats']
        state=stats.get('state','unknown').lower()
        progress=s.get('display_status',{}).get('progress')
        if progress is None:progress=s.get('virtual_sdcard',{}).get('progress')
        duration=stats.get('print_duration',0)
        eta=int(duration*(1-progress)/progress) if progress and 0<progress<=1 and duration else None
        info=stats.get('info') or {}
        mmu=s.get('mmu') or s.get('AFC') or {}
        gate=mmu.get('gate')
        feed=mmu.get('action') or mmu.get('current_state')
        mat=mmu.get('gate_material') or []
        material=mat[gate] if isinstance(gate,int) and 0<=gate<len(mat) else None
        data=dict(job=stats.get('filename') or (s.get('virtual_sdcard') or {}).get('file_path'),progress=progress,eta=eta,nozzle=s.get('extruder',{}).get('temperature'),
            bed=s.get('heater_bed',{}).get('temperature'),layer=info.get('current_layer'),layers=info.get('total_layer'),
            reason=stats.get('message'),material=material,feed=('Gate '+str(gate) if isinstance(gate,int) and gate>=0 else '')+' '+str(feed or ''))
        assignments=mmu.get('gate_spool_id') or []
        if isinstance(gate,int) and 0<=gate<len(assignments):
            data['spool_id']=assignments[gate]
        slots=(s.get('mms') or {}).get('slots') or {}
        if isinstance(slots,dict) and slots:
            # A destination or occupied inlet alone doesn't establish an active spool.
            loaded=[item for item in slots.values() if item.get('is_empty') is False]
            data['feed']=f'MMS {len(loaded)}/{len(slots)} loaded'
            swap=s.get('mms swap') or {}
            if swap.get('is_running') is True:
                target=swap.get('slot_num_to')
                data['feed']='MMS swap'
                if str(target) in slots:
                    data['feed']+=' to '+str(target)
                if state=='printing':
                    state='filament change'
        if state=='printing' and any(w in str(feed).lower() for w in ['loading','changing','swapping']):
            state='filament change'
    else:
        s=payload
        if s.get('connected') is False:raise ConnectionError
        state=str(s.get('state') or '').lower()
        t=s.get('temperatures') or {}
        ams=s.get('ams') or {}
        errors=s.get('hms_errors') or []
        data=dict(job=s.get('subtask_name') or s.get('filename') or str(s.get('current_archive_id') or ''),
            progress=s['progress']/100 if s.get('progress') is not None else None,
            eta=None,layer=s.get('layer_num'),layers=s.get('total_layers'),
            nozzle=t.get('nozzle'),bed=t.get('bed'),material=s.get('filament_type'),
            feed=s.get('ams_status') or (ams.get('status') if isinstance(ams,dict) else None),
            reason=None)
        if state=='running' and 'change' in str(data['feed']).lower():state='filament change'
    label={'printing':'Printing','paused':'Paused','pause':'Paused','error':'Error','failed':'Error','cancelled':'Idle','idle':'Idle','standby':'Idle',
           'finish':'Completed','complete':'Completed','running':'Printing','prepare':'Starting','slicing':'Starting','filament change':'Filament change'}.get(state,'Unavailable')
    if kind=='Moonraker' and (s.get('print_stats') or {}).get('state') in ('standby','cancelled','canceled') and progress in (0,1):
        data['progress']=None
    if label=='Completed':data['progress']=1
    from .printer_states import moon,bambu
    result=Activity('Printing',name,label,data)
    return moon(result,s,stats) if kind=='Moonraker' else bambu(result,s)

@functools.lru_cache(maxsize=50)
def printer_alias(url,key,bucket):
    from .printer_states import alias
    return alias(get(url,'/printer/info',key,'X-Api-Key')['result'].get('hostname'))

def poll_printer(name,source):
    url=source['url']
    if source.get('type')=='SDCP':
        from .resin import status,resin_data
        return resin_data(name,status(url))
    token=secret(name)
    def read(path,raw=False):return get(url,path,token,'X-Api-Key',raw)
    kind=source.get('type','Moonraker')
    if kind=='Bambuddy':
        ident=int(source['id'])
        x=printer_data(name,read(f'/api/v1/printers/{ident}/status'),kind)
    elif kind=='Moonraker':
        x=printer_data(name,read('/printer/objects/query?print_stats&display_status&virtual_sdcard&extruder&heater_bed&webhooks=state,state_message&gcode_macro%20_KNOMI_STATUS&mmu&AFC&mms=slots&mms%20swap=is_running,slot_num_to'))
        if source.get('identify'):
            import time
            try:x.data['host']=printer_alias(url,token,int(time.monotonic()//300))
            except Exception:pass
        job=x.data.get('job')
        if x.state in ACTIVE and job and not Path(job).is_absolute() and '..' not in Path(job).parts:
            try:
                x.data.update(metadata(url,token,job))
            except Exception:pass
    else:
        payload=read('/status')
        return bridge('Printing',name,payload)
    if source.get('inventory'):
        try:
            spool_id=source.get('spool')
            if spool_id=='active' and kind=='Moonraker':
                spool_id=read('/server/spoolman/spool_id')['result']['spool_id']
            elif spool_id=='gate' and kind=='Moonraker':
                spool_id=x.data.get('spool_id')
            if not isinstance(spool_id,bool) and str(spool_id).isdigit() and int(spool_id)>0:
                spool=get(source['inventory'],'/api/v1/spool/'+str(int(spool_id)),secret('Inventory'),'X-Api-Key')
            else:
                spool=None
            if spool and spool.get('id')==int(spool_id):
                x.data['material']=spool['filament'].get('material') or x.data.get('material')
                grams=spool.get('remaining_weight')
                if type(grams) in (float,int) and math.isfinite(grams) and grams>=0:
                    x.data['grams']=grams
        except Exception:pass
    if x.data.get('job'):
        x.data['job']=Path(x.data['job']).name
    return x

@functools.lru_cache(maxsize=24)
def metadata(url,token,job):
    info=get(url,'/server/files/metadata?'+urlencode(dict(filename=job)),token,'X-Api-Key')['result']
    result={'layers':info.get('layer_count'),'material':info.get('filament_type')}
    thumbs=info.get('thumbnails',[])
    if thumbs:
        item=min(thumbs,key=lambda t:abs(t.get('width',0)-160))
        path=Path(job).parent/item['relative_path']
        if path.is_absolute() or '..' in path.parts:raise ValueError('Invalid thumbnail')
        result['thumb']=image(get(url,'/server/files/gcodes/'+quote(path.as_posix()),token,'X-Api-Key',True))
    return {k:v for k,v in result.items() if v}

def image(raw):
    with Image.open(io.BytesIO(raw)) as im:
        if max(im.size)>3000:raise ValueError('Thumbnail size')
        im.thumbnail((112,90))
        return im.convert('RGBA')

def bridge(cat,name,p):
    fields=('progress','eta','layer','layers','material','feed','reason','job','bed','nozzle','project','stage','samples','fps','frame','total','label','value')
    data={k:p[k] for k in fields if isinstance(p.get(k),(str,int,float))}
    if p.get('image'):data['thumb']=image(base64.b64decode(p['image'],validate=True))
    state=p.get('state','Working')
    if state not in ('Printing','Paused','Starting','Filament change','Completed','Error','Idle','Thinking','Working','Waiting for input','Failed','Rendering','Slicing','Exporting','Active'):
        raise ValueError('Unsupported state')
    for key in ('progress','eta','layer','layers','frame','total','fps','nozzle','bed'):
        if key in data:
            if type(data[key]) not in (float,int) or not math.isfinite(data[key]) or abs(data[key])>1e8:
                raise ValueError('Invalid measurement')
    if 'progress' in data and not 0<=data['progress']<=1:raise ValueError('Fraction required')
    return Activity(cat,name,state,data)

