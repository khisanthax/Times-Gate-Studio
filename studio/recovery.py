"""Transport-only evidence. There is no decoder or pixel acknowledgement."""
from collections import deque
from datetime import datetime, timezone
import json
import time


class Recovery:
    """Single-writer state machine driven by existing link traffic, never a retry timer."""
    def __init__(self):
        self.history=deque(maxlen=24)
        self.last_error=''
        self.failures=0
        self.limit=5
        self.animated=()
        self.reset_window()

    def reset_window(self):
        self.since=None
        self.cycles=0
        self.heartbeats=0
        self.last_sample=None

    @property
    def mode(self):
        return ('normal' if self.limit==5 else 'stills' if not self.limit else 'probation')

    @property
    def dwell(self):
        # A relapse makes the next trial less frequent. Cap at fifteen minutes.
        return min(900,60*(2**min(4,max(0,self.failures-1))))

    def fail(self):
        self.failures+=1
        self.animated=()
        self.limit=0
        self.reset_window()

    def heartbeat(self):
        if self.since is not None:self.heartbeats+=1

    def complete(self,now,changed,animated):
        """Called only for a current, fully settled batch with five known images."""
        if self.limit==5:return
        if self.limit==0:
            # Require at least one real post-reconnect transfer before starting.
            if self.since is None:
                if not changed or animated:return
                self.since=now
            if self.last_sample is None or now-self.last_sample>=12:
                self.cycles+=1
                self.last_sample=now
            if self.cycles>=3 and self.heartbeats>=2 and now-self.since>=self.dwell:
                self.limit=1
            return
        if animated:
            # A real GIF must have been fetched on this link. A static dashboard
            # cannot promote itself from a probe solely by accumulating heartbeats.
            if any(i in changed for i in animated) or set(animated).intersection(self.animated):
                self.limit=min(5,len(animated)+1)
        self.animated=tuple(animated)

    def record(self,path,stage,kind,*,panel=None,elapsed=0,size=0,fetched=None,command=None):
        """Allowlisted local diagnostics. Never include a URL, payload, exception text or address."""
        row=dict(utc=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                 stage=stage,result=kind,mode=self.mode,elapsed_ms=round(elapsed*1000))
        if panel is not None:row.update(panel=panel+1,bytes=size,downloaded=bool(fetched))
        if command is not None:row['play_ms']=round(1000*command)
        self.history.append(row)
        if kind not in ('ok','late','stable','resumed'):
            self.last_error=stage+' / '+kind+(' / LCD '+str(panel+1) if panel is not None else '')
        if path is None:return
        try:
            tmp=path.with_suffix('.tmp')
            tmp.write_text(json.dumps(list(self.history),indent=2),encoding='utf8')
            tmp.replace(path)
        except OSError:
            # The clock worker and preset restoration never depend on diagnostics I/O.
            pass
