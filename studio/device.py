"""LAN output worker. Only the explicit ownership session can schedule writes."""
import contextlib
from .recovery import Recovery
from collections import deque
import io
import secrets
import socket
import time
import threading
import ipaddress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image
import gate
import panels


def full_gif(frames,ms):
    """One shared color table and independent frames for the five LCD decoders."""
    from PIL import GifImagePlugin
    if not frames or any(im.size!=(128,128) for im in frames):raise ValueError('Native 128px images required')
    delays=ms if isinstance(ms,list) else [ms]*len(frames)
    if len(delays)!=len(frames):raise ValueError('Length of the frame timeline')
    # Sample every frame so the warning color, status and accents never remap mid-loop.
    strip=Image.new('RGB',(128,128*len(frames)))
    for index,frame in enumerate(frames):strip.paste(frame,(0,128*index))
    table=strip.quantize(128,method=Image.Quantize.MEDIANCUT,dither=Image.Dither.NONE)
    palette=table.getpalette()[:384]
    result=io.BytesIO()
    for i,delay in enumerate(delays):
        row=table.crop((0,i*128,128,(i+1)*128))
        row.putpalette(palette)
        if not i:
            parts,_=GifImagePlugin.getheader(row,info={'loop':0,'optimize':False})
            result.writelines(parts)
        result.writelines(GifImagePlugin.getdata(row,duration=delay,disposal=1,include_color_table=False))
    result.write(b';')
    return result.getvalue()


def encode(frames, ms=250):
    buf = io.BytesIO()
    if not frames or any(f.size != (128,128) for f in frames):
        raise ValueError("Native 128px images required")
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], loop=0, duration=ms)
    return buf.getvalue()


@contextlib.contextmanager
def gallery(host):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect((host,9000))
        address = s.getsockname()[0]
    if not ipaddress.ip_address(address).is_private:
        raise ValueError("Local route required")
    prefix = "/" + secrets.token_hex(16) + "/"
    class Transfers(set):
        def __init__(self):
            super().__init__()
            self.started=set()
            self.failed=set()

        def discard(self,key):
            super().discard(key)
            self.started.discard(key)
            self.failed.discard(key)

    cache,fetched={},Transfers()

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(4)
            super().setup()
        def log_message(self, *args):
            pass

        def do_GET(self):
            key = self.path[len(prefix):]
            data = cache.get(key)
            if self.client_address[0] != host or not self.path.startswith(prefix) or not data:
                return self.send_error(404)
            fetched.started.add(key)
            try:
                self.send_response(200)
                self.send_header("Content-Type","image/gif")
                self.send_header("Content-Length",str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                self.wfile.flush()
                fetched.add(key)
            except OSError:
                # Do not log a signed URL or the requesting device.
                fetched.failed.add(key)

    with ThreadingHTTPServer((address,0),Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            yield f"http://{address}:{server.server_port}{prefix}", cache, fetched
        finally:
            server.shutdown()


def transfer_order(displayed,cards):
    """Vacate a moved card before reusing it where possible. Never insert blank frames."""
    if not cards:return range(5)
    waiting=set(range(5))
    order=[]
    while waiting:
        occupied={displayed[j] for j in waiting if displayed[j] is not None}
        def cost(i):
            moving=cards[i].meaning!=displayed[i] and cards[i].meaning in occupied
            fault=getattr(cards[i],'cat',None)=='Printing' and cards[i].role=='portrait' and cards[i].item.state in ('Error','Failed')
            return moving,not fault,not cards[i].ticket,i
        index=min(waiting,key=cost)
        order.append(index)
        waiting.remove(index)
    return order


class Link:
    def __init__(self,*,testing=False):
        self.testing=testing
        self.status = "Preview only"
        self.lock=threading.Lock()
        self.generation=0
        self.confirmed=deque()
        self.displayed=[None]*5
        self._desired=None
        self.halt = threading.Event()
        self.thread = None
        self.sent = 0
        self.downloads = 0
        self.restore = None
        self.stills_only = False
        self.recovery=Recovery()
        self.blocked=False
        from .ai import HOME
        self.journal=HOME/'display-restore.json'
        if not testing and self.journal.is_file():
            self.status='Restore required'
            try:
                import json
                record=json.loads(self.journal.read_text())
                current=(gate.folder/'host.txt').read_text().strip()
                if record['address']==current:
                    self.restore=tuple(record['preset'])
                    self.host=current
            except Exception:pass

    @property
    def desired(self):
        return self._desired

    @desired.setter
    def desired(self,value):
        # Compatibility with the explicit panel diagnostics.
        self.invalidate()
        self._desired=value

    def invalidate(self):
        with self.lock:
            self.generation+=1
            self._desired=None
            return self.generation

    def publish(self,generation,images,level,light,cards):
        if len(images)!=5 or len(cards)!=5:raise ValueError('Incomplete output')
        with self.lock:
            if self.blocked or generation!=self.generation or self.halt.is_set():return False
            self._desired=(tuple(images),level,dict(light),tuple(cards))
            return True

    def receipt(self,version,cards):
        # HTTP fetch evidence only. No pixel or decoder readback is available.
        with self.lock:
            if version!=self.generation:return
            self._desired=None
            self.confirmed.append((version,tuple(c.ticket for c in cards if c.ticket),time.monotonic()))

    def drain(self,engine):
        while self.confirmed:
            version,tickets,at=self.confirmed.popleft()
            if version==self.generation:engine.acknowledge(tickets,at)

    def probe(self):
        self.host = (gate.folder/"host.txt").read_text().strip()
        if ipaddress.ip_address(self.host) not in ipaddress.ip_network('192.168.1.0/24'):
            raise ValueError('Expected saved LAN')
        self.token = gate.credential(self.host)
        state = panels.screens(self.host,self.token)
        rgb = panels.lighting(self.host,self.token)
        return state,rgb

    def start(self):
        if self.testing:raise RuntimeError('Offline test window')
        if self.thread and self.thread.is_alive():
            return
        self.halt.clear()
        self.stills_only=False
        self.recovery=Recovery()
        self.blocked=False
        self.desired = None
        self.displayed=[None]*5
        self.confirmed.clear()
        self.status = "Connecting"
        self.thread = threading.Thread(target=self.run,daemon=True)
        self.thread.start()

    def stop(self):
        self.halt.set()
        if self.thread:
            self.thread.join(45)
        if self.thread and self.thread.is_alive():
            raise TimeoutError("Restoration pending")

    def command(self, key, **fields):
        if key not in ("Device/PlayGif","Channel/SetBrightness","Channel/SetRGBInfo","Channel/Set5LcdWholeClockId"):
            raise ValueError("Unsupported operation")
        return panels.request(self.host,self.token,key,**fields)

    def restore_preset(self):
        if not hasattr(self,'token'):self.probe()
        clock,level,rgb = self.restore
        errors = []
        for cmd,fields in [("Channel/Set5LcdWholeClockId",dict(ClockId=clock)),
                           ("Channel/SetBrightness",dict(Brightness=level)),("Channel/SetRGBInfo",rgb)]:
            try:
                self.command(cmd, **fields)
            except Exception:
                errors.append(cmd)
        time.sleep(2)
        if errors or panels.screens(self.host,self.token)!=[(clock,level)]*5 or panels.lighting(self.host,self.token)!=rgb:
            raise RuntimeError("Restore unconfirmed")
        self.journal.unlink(missing_ok=True)
        self.restore = None

    def run(self):
        self.sent = self.downloads = 0
        changed = False
        try:
            state,rgb = self.probe()
            clock,level = state[0]
            if len(set(state))!=1 or not clock or not level or self.restore:
                self.status = "Check original preset"
                return
            if self.journal.exists():
                self.status='Restore required'
                return
            import json
            self.journal.parent.mkdir(exist_ok=True,parents=True)
            self.restore = clock,level,rgb
            temp=self.journal.with_suffix('.tmp')
            temp.write_text(json.dumps(dict(address=self.host,preset=self.restore)))
            temp.replace(self.journal)
            report=None if self.testing else self.journal.with_name('display-link.json')
            with gallery(self.host) as (base, cache, fetched):
                previous = {}
                # Keep the two most recent URLs per panel available for delayed decoder reads.
                recent = [[] for _ in range(5)]
                current = (level,rgb)
                heartbeat = time.monotonic()+20
                delay = 2
                self.status = "Connected"
                recovery=self.recovery
                while not self.halt.wait(.15):
                    stage='heartbeat'
                    started=time.monotonic()
                    index=None
                    key=None
                    size=0
                    try:
                        if time.monotonic()>=heartbeat:
                            panels.lighting(self.host,self.token)
                            recovery.heartbeat()
                            heartbeat=time.monotonic()+20
                        with self.lock:
                            batch=self._desired
                            version=self.generation
                        if batch is None:continue
                        images,brightness,light=batch[:3]
                        transferred=set()
                        animated=()
                        if recovery.mode=='probation':
                            from .output import moving_panels
                            animated=moving_panels(images)
                            if len(animated)>recovery.limit:
                                self.invalidate()
                                continue
                        cards=batch[3] if len(batch)>3 else ()
                        # Prefer clearing a prior occupant before moving it. Cyclic swaps
                        # cannot be atomic on sequential LCDs. Never blank or force reload.
                        indices=transfer_order(self.displayed,cards)
                        for i in indices:
                            if version!=self.generation:break
                            data=images[i]
                            index=i
                            size=len(data)
                            if self.halt.is_set():
                                break
                            if previous.get(i)==data:
                                if cards:self.displayed[i]=cards[i].meaning
                                continue
                            key = secrets.token_hex(9)+".gif"
                            cache[key]=data
                            recent[i].append(key)
                            if len(recent[i])>2:
                                expired=recent[i].pop(0)
                                cache.pop(expired,None)
                                fetched.discard(expired)
                            if version!=self.generation:break
                            changed=True
                            stage='PlayGif'
                            started=time.monotonic()
                            self.command("Device/PlayGif", LcdArray=[int(j==i) for j in range(5)], FileName=[base+key])
                            self.sent+=1
                            stage='fetch'
                            command_ms=time.monotonic()-started
                            pull=time.monotonic()
                            started=pull
                            # Wait for the original URL; never send a second PlayGif on a slow pull.
                            for _ in range(100):
                                if key in fetched or self.halt.wait(.1):break
                            if self.halt.is_set():break
                            if key not in fetched:raise TimeoutError('Missing GIF transfer')
                            self.downloads+=1
                            transferred.add(i)
                            elapsed=time.monotonic()-pull
                            if elapsed>=6 or command_ms>=4:
                                recovery.record(report,stage,'late',panel=i,elapsed=elapsed,
                                                size=size,fetched=True,command=command_ms)
                            previous[i]=data
                            if cards:self.displayed[i]=cards[i].meaning
                            # Downloads finish before the clock has decoded the GIF.
                            if self.halt.wait(1.0):break
                        if self.halt.is_set():
                            break
                        if version!=self.generation:continue
                        index=None
                        stage='brightness'
                        started=time.monotonic()
                        target = dict(rgb, **light)
                        if brightness!=current[0]:
                            changed=True
                            self.command("Channel/SetBrightness",Brightness=brightness)
                        if current[1]!=target:
                            changed=True
                            if version!=self.generation:continue
                            stage='lighting'
                            started=time.monotonic()
                            self.command("Channel/SetRGBInfo",**target)
                        current=brightness,target
                        if version!=self.generation:continue
                        if cards:self.receipt(version,cards)
                        delay=2
                        prior=recovery.mode
                        if len(previous)==5:
                            recovery.complete(time.monotonic(),transferred,animated)
                        self.stills_only=recovery.limit==0
                        if prior!=recovery.mode:
                            recovery.record(report,'policy','resumed' if recovery.mode=='normal' else 'stable')
                        self.status={'stills':'Live stills · stabilizing',
                                     'probation':'Connected · animation trial',
                                     'normal':'Connected'}[recovery.mode]
                    except Exception as error:
                        if self.halt.is_set():break
                        self.blocked=True
                        self.stills_only=True
                        recovery.fail()
                        self.invalidate()
                        kind=type(error).__name__
                        if stage=='fetch':
                            if key in getattr(fetched,'failed',()):kind='body write failed'
                            elif key in getattr(fetched,'started',()):kind='incomplete download'
                            else:kind='no GET'
                        recovery.record(report,stage,kind,panel=index,elapsed=time.monotonic()-started,
                                        size=size,fetched=key in fetched,command=command_ms if stage=='fetch' else None)
                        self.displayed=[None]*5
                        self.desired=None
                        self.status='Offline / '+recovery.last_error
                        # Keep the last URLs alive. Read-only probes cannot restore motion alone.
                        while not self.halt.wait(delay):
                            try:
                                panels.screens(self.host,self.token)
                                now=panels.lighting(self.host,self.token)
                                previous.clear()
                                # A pending animated layout may have been queued during the outage.
                                self.desired=None
                                self.blocked=False
                                heartbeat=time.monotonic()+20
                                self.status='Reconnected · awaiting stills'
                                current=(None,now)
                                break
                            except Exception as issue:
                                recovery.record(report,'reconnect',type(issue).__name__)
                                delay=min(delay*2,60)
                        delay=min(60,delay*2)
        except (Exception,SystemExit):
            self.status="Check LAN setup"
        finally:
            if changed:
                try:
                    self.restore_preset()
                    self.status="Restored"
                except Exception:
                    self.status="Restore required"
            elif self.restore:
                self.journal.unlink(missing_ok=True)
                self.restore=None

