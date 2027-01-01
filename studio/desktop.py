"""Windows client metadata only. No injection, window titles, or process memory."""
import ctypes as ct
from ctypes import wintypes as wt
import os,re,time,psutil
from pathlib import Path

class Input(ct.Structure):
    _fields_=[('size',wt.UINT),('tick',wt.DWORD)]

def foreground():
    u=ct.windll.user32
    u.GetForegroundWindow.restype=wt.HWND
    hwnd=u.GetForegroundWindow()
    pid=wt.DWORD()
    u.GetWindowThreadProcessId(wt.HWND(hwnd),ct.byref(pid))
    inp=Input(ct.sizeof(Input),0)
    idle=((ct.windll.kernel32.GetTickCount()-inp.tick)&0xffffffff)/1000 if u.GetLastInputInfo(ct.byref(inp)) else 0
    try:proc=psutil.Process(pid.value).name().casefold()
    except psutil.Error:proc=''
    return proc,idle

def detect(cfg,exe,processes,idle):
    target=None
    running=set()
    for cat,group in [('Gaming','games'),('Creation','apps'),('Productivity','office'),('AI','agents')]:
        if not cfg['enabled'].get(cat,True):continue
        for name,patterns in cfg.get(group,{}).items():
            match={v.strip().casefold() for v in patterns.split('|') if v.strip()}
            if match & processes and cat=='Gaming':running.add(name)
            if exe in match and idle<cfg['timing']['idle'] and not target:target=cat,name
    return target,running

def window_read(cfg):
    exe,idle=foreground()
    processes={p.info['name'].casefold() for p in psutil.process_iter(['name']) if p.info.get('name')}
    return detect(cfg,exe,processes,idle),idle,processes

class Loads:
    def __init__(self):
        self.file=Path(os.environ['ProgramFiles(x86)'])/'Diablo IV'/'FenrisDebug.txt'
        self.pos=None
        from collections import deque
        self.events=deque(maxlen=8192)
        self.started=None
        self.partial=b''

    def sample(self,now,start):
        if self.started!=start:
            self.__init__()
            self.started=start
        if not self.file.is_file():return {}
        with self.file.open('rb') as f:
            size=f.seek(0,2)
            if self.pos is None or size<self.pos:
                self.pos=size
                self.partial=b''
            f.seek(self.pos)
            chunk=f.read(262144)
            self.pos=f.tell()
        lines=(self.partial+chunk).split(b'\n')
        self.partial=lines.pop()[-2048:]
        for line in lines:
            if b'Showing loading screen' in line:self.events.append(now)
        return {'Loads':len(self.events),'Since load':now-self.events[-1] if self.events else None,
                'Last gap':self.events[-1]-self.events[-2] if len(self.events)>1 else None}

def game_data(name,session,now,reader,system):
    data=dict(system,Session=now-session)
    if name=='Diablo IV':data.update(reader.sample(now,session))
    return data

