"""Validated profile and per-user installation."""
import json,os,re,sys
from pathlib import Path
from urllib.parse import urlsplit
from .core import *
from .ai import HOME
from .sources import existing
from .runtime import PRINT_TYPES,PERSONAL_TYPES
FILE=HOME/'studio.json'
from . import frigate
TYPES=PRINT_TYPES+PERSONAL_TYPES+[frigate.TYPE]+['Uptime Kuma']+['AI bridge','Creative bridge','PC bridge']

def initial():
    c=defaults()
    try:
        profiles=existing()
        for k,src in profiles.items():
            name=next((n for n in PRINTERS if n.lower().replace(' ','-')==k),None)
            if name:
                u=urlsplit(src['url'])
                if u.username or u.password or u.query or u.fragment:continue
                c['services'][name]=dict(type='Moonraker',url=src['url'],enabled=False,period=10)
    except Exception:pass
    return c

def check(c):
    if not isinstance(c,dict):raise ValueError('Configuration object required')
    if any(not isinstance(k,str) or not k.strip() or len(k)>80 or not isinstance(v,str)
           or not re.fullmatch('[A-Za-z0-9_-]{0,30}',v) for k,v in c.get('familiars',{}).items()):
        raise ValueError('Check the printer and Familiar names')
    if type(c.get('familiar_fps')) is not int or c['familiar_fps'] not in (4,8,12):
        raise ValueError('Familiar rate must be 4, 8 or 12')
    if set(c)-set(defaults())-{'agents','libre','read_desktop','agent_timeout'}:raise ValueError('Unknown setting')
    if not all(isinstance(v,str) for v in c.get('agents',{}).values()):raise ValueError('Agent executable names')
    if not all(isinstance(v,bool) for v in c['enabled'].values()):raise ValueError('Check activity switches')
    for key,base in defaults().items():
        if type(c.get(key))!=type(base):raise ValueError(key)
    for k in ('games','apps','office','profile','game_colors','colors'):
        if not all(isinstance(v,str) and len(v)<=256 for v in c[k].values()):raise ValueError(k)
    for color in [*c['colors'].values(),*c['game_colors'].values(),c['accent']]:
        if not re.fullmatch('#[0-9A-Fa-f]{6}',color):raise ValueError('Hex color required')
    for section in ('requests','enabled','colors'):
        c[section].setdefault('Infrastructure',defaults()[section]['Infrastructure'])
    for k in CATS:
        if not 1<=c['requests'][k]<=5 or not 0<=c['priority'].get(k,0)<=4:raise ValueError(k)
    from .planner import pin_options
    for k in ('manual','pins'):
        if len(c[k])!=5 or any(v not in CATS+('',)+tuple(pin_options(c)) for v in c[k]):raise ValueError('Five slots required')
    if not all(type(v)==int and 0<=v<=86400 for v in c['timing'].values()):raise ValueError('Invalid timer')
    if any(not isinstance(x,str) or not x for x in c['widgets']):raise ValueError('Widget list')
    if any(not isinstance(x,list) or not x or not all(isinstance(y,str) for y in x) for x in c['game_widgets'].values()):
        raise ValueError('Game widgets')
    for k in ('brightness','light','intensity','dim'):
        if not 0<=c[k]<=100:raise ValueError('Output range')
    if not 1<=c['fps']<=12 or not 3<=c['interval']<=120:raise ValueError('Refresh range')
    if len(c['services'])>64:raise ValueError('Too many services')
    if not all(isinstance(a,str) and type(b)==int and 0<=b<=120 for a,b in c['alerts'].items()):raise ValueError('Alert threshold')
    if not c['widgets'] or not isinstance(c['widgets'],list):raise ValueError('Choose at least one idle widget')
    if set(defaults()['timing'])-set(c['timing']):raise ValueError('Missing timer')
    if any(v<1 for v in c['timing'].values()):raise ValueError('Minimum timer is one second')
    for name,s in c['services'].items():
        if not re.fullmatch('[A-Za-z0-9 _.-]{1,44}',name) or name.startswith('_') or name.endswith('.'):raise ValueError('Source name')
        if s['type'] not in TYPES or not 2<=s.get('period',10)<=86400:raise ValueError('Service interval')
        if s['type']==frigate.TYPE:
            frigate.validate(s)
            if s['enabled']:
                if sum(v.get('type')==frigate.TYPE and v.get('enabled',False) for v in c['services'].values())>1:
                    raise ValueError('Only one active event feed')
                if not any(v.get('type') in ('Home Assistant','HA Bambu','HA Weather','HA Calendar')
                           and v.get('url','').rstrip('/')==s['url'].rstrip('/') for v in c['services'].values()):
                    raise ValueError('Use the existing Home Assistant address')
            continue
        if s['type']=='Uptime Kuma':
            from .kuma import validate
            validate(s)
            continue
        if s['type']=='SDCP':
            from .resin import endpoint
            endpoint(s['url'])
        if 'enabled' in s and type(s['enabled'])!=bool:raise ValueError('Use a boolean for enabled')
        if 'file' in s and ('://' in s['file'] or s['file'].startswith(('\\\\','//'))):raise ValueError('Local data file required')
        if s['type']=='HA Bambu':
            from .bambu_ha import validate
            validate(s)
            if set(s)-{'url','type','enabled','period','entities','monitor_idle'}:
                raise ValueError('Unexpected HA Bambu setting')
        elif set(s)-set('url id type enabled period entity match continuous file project unit lat lon inventory spool monitor_idle'.split()):
            raise ValueError('Unexpected service option. Store keys separately.')
        for k in ('url','inventory'):
            if k in s:
                u=urlsplit(s[k])
                if u.username or u.password or u.query or u.fragment or not u.hostname:raise ValueError('Use a base address without credentials')
    if len(c['emergency']) and any(not key.startswith('source:') or c['services'].get(key[7:],{}).get('type')!='Home Assistant' for key in c['emergency']):
        raise ValueError('Designate only specific Home Assistant sources')
    return c

def read():
    if not FILE.is_file():return initial()
    c=defaults()
    c.update(json.loads(FILE.read_text(encoding='utf-8-sig')))
    return check(c)

def persist(c):
    check(c)
    FILE.parent.mkdir(exist_ok=True,parents=True)
    tmp=FILE.with_suffix('.new')
    tmp.write_text(json.dumps(c,indent=2,ensure_ascii=False),encoding='utf8')
    os.replace(tmp,FILE)

def startup(enable):
    import winreg
    exe=Path(sys.executable)
    import subprocess
    args=[str(exe)]
    if not getattr(sys,'frozen',False):args.append(str(Path(__file__).resolve().parents[1]/'studio_app.py'))
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as k:
        if enable:winreg.SetValueEx(k,'TimesGateStudio',0,winreg.REG_SZ,subprocess.list2cmdline(args+['--tray']))
        else:
            try:winreg.DeleteValue(k,'TimesGateStudio')
            except FileNotFoundError:pass

