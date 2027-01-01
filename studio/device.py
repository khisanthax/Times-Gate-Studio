"""LAN output worker. Only the explicit ownership session can schedule writes."""
import contextlib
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
    cache, fetched = {}, set()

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
            self.send_response(200)
            self.send_header("Content-Type","image/gif")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            fetched.add(key)

    with ThreadingHTTPServer((address,0),Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            yield f"http://{address}:{server.server_port}{prefix}", cache, fetched
        finally:
            server.shutdown()


class Link:
    def __init__(self,*,testing=False):
        self.testing=testing
        self.status = "Preview only"
        self.desired = None
        self.halt = threading.Event()
        self.thread = None
        self.sent = 0
        self.downloads = 0
        self.restore = None
        self.stills_only = False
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
        self.desired = None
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
            with gallery(self.host) as (base, cache, fetched):
                previous = {}
                # Keep the two most recent URLs per panel available for delayed decoder reads.
                recent = [[] for _ in range(5)]
                current = (level,rgb)
                heartbeat = time.monotonic()+20
                delay = 2
                self.status = "Connected"
                while not self.halt.wait(.15):
                    try:
                        if time.monotonic()>=heartbeat:
                            panels.lighting(self.host,self.token)
                            heartbeat=time.monotonic()+20
                        if self.desired is None:
                            continue
                        images,brightness,light = self.desired
                        for i,data in enumerate(images):
                            if self.halt.is_set():
                                break
                            if previous.get(i)==data:
                                continue
                            key = secrets.token_hex(9)+".gif"
                            cache[key]=data
                            recent[i].append(key)
                            if len(recent[i])>2:
                                expired=recent[i].pop(0)
                                cache.pop(expired,None)
                                fetched.discard(expired)
                            changed=True
                            self.command("Device/PlayGif", LcdArray=[int(j==i) for j in range(5)], FileName=[base+key])
                            self.sent+=1
                            if not any(key in fetched or self.halt.wait(.1) for _ in range(60)):
                                raise TimeoutError("GIF not fetched")
                            self.downloads+=int(key in fetched)
                            previous[i]=data
                            # Downloads finish before the clock has decoded the GIF.
                            if self.halt.wait(1.0):break
                        if self.halt.is_set():
                            break
                        target = dict(rgb, **light)
                        if brightness!=current[0]:
                            changed=True
                            self.command("Channel/SetBrightness",Brightness=brightness)
                        if current[1]!=target:
                            changed=True
                            self.command("Channel/SetRGBInfo",**target)
                        current=brightness,target
                        delay=2
                        self.status="Live stills" if self.stills_only else "Connected"
                    except Exception as error:
                        self.stills_only=True
                        self.desired=None
                        self.status="Offline · checking link"
                        # Keep recently advertised URLs alive while the clock retries a pull.
                        if isinstance(error,TimeoutError):
                            self.status="Clock timed out - checking link"
                        while not self.halt.wait(delay):
                            try:
                                panels.screens(self.host,self.token)
                                now=panels.lighting(self.host,self.token)
                                previous.clear()
                                # A pending animated layout may have been queued during the outage.
                                self.desired=None
                                current=(None,now)
                                break
                            except Exception:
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

