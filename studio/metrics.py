import os,time,subprocess,psutil
from pathlib import Path
from .core import Activity

def sensors(libre=False):
    values={}
    exe=Path(os.environ['WINDIR'])/'System32/nvidia-smi.exe'
    if exe.is_file():
        try:
            raw=subprocess.check_output([str(exe),'--query-gpu=utilization.gpu,temperature.gpu','--format=csv,noheader,nounits'],timeout=4,creationflags=0x08000000,stderr=subprocess.DEVNULL).decode().splitlines()[0]
            for key,v in zip(('GPU','GPU °C'),raw.split(',')):
                if v.strip().isdigit():values[key]=int(v)
        except (OSError,IndexError,subprocess.SubprocessError):pass
    if libre:
        import pythoncom,win32com.client
        pythoncom.CoInitialize()
        try:
            provider=win32com.client.GetObject(r'winmgmts:root\LibreHardwareMonitor')
            for row in provider.ExecQuery("SELECT Name,Value FROM Sensor WHERE SensorType='Temperature'"):
                if row.Name in ('CPU Package','CPU Core (Tctl/Tdie)','GPU Core') and row.Value is not None:
                    values['GPU °C' if row.Name.startswith('GPU') else 'CPU °C']=round(row.Value)
        except Exception:pass
        finally:pythoncom.CoUninitialize()
    return values

class Monitor:
    def __init__(self):
        self.previous=None
        self.high={}
        self.history={}
        self.extra={}
    def measure(self,now,cfg):
        net,disk=psutil.net_io_counters(),psutil.disk_io_counters()
        data={'CPU':psutil.cpu_percent(),'RAM':psutil.virtual_memory().percent,**self.extra}
        if self.previous:
            prev,n,d=self.previous
            secs=max(.01,now-prev)
            for k,diff in [('Down',net.bytes_recv-n.bytes_recv),('Up',net.bytes_sent-n.bytes_sent),
                           ('Disk',disk.read_bytes+disk.write_bytes-d.read_bytes-d.write_bytes)]:
                data[k]=round(max(0,diff)/secs/1048576,1)
        self.previous=now,net,disk
        for k,v in data.items():
            self.history[k]=(self.history.get(k,[])+[v])[-36:]
        hot=[]
        for k,v in cfg['alerts'].items():
            if data.get(k,-100)>=v:
                if now-self.high.setdefault(k,now)>=cfg['sustained']:hot.append(k)
            else:self.high.pop(k,None)
        data['hot']=hot
        data['history']=self.history.copy()
        return Activity('PC','System','Alert' if hot else 'Monitoring',data,want=3 if hot else 1,key='pc')

