"""Local Divoom diagnostic. Default operation only reads state."""
import argparse
import contextlib
import ipaddress
import io
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image, ImageDraw, ImageFont

folder = Path(os.environ["LOCALAPPDATA"]) / "DivoomLAN"
root = Path(__file__).resolve().parent
colors = ["#c32232", "#08743e", "#154aca", "#a35000", "#8126af"]


def pictures():
    font = ImageFont.truetype("arialbd.ttf", 108)
    files = {}
    for index, color in enumerate(colors):
        image = Image.new("RGB", (128, 128), color)
        ImageDraw.Draw(image).text((64, 59), str(index + 1), font=font, anchor="mm")
        files[f"/{index}.gif"] = [image]
    frames = []
    for i in range(12):
        image = Image.new("RGB", (128, 128), "#081831")
        draw = ImageDraw.Draw(image)
        for y in range(20, 114, 18):
            draw.line((8, y, 120, y), "#20375a")
        draw.polygon([(6, 111), (48, 51), (70, 81), (94, 36), (122, 111)], "#14aea4")
        x = 14 + 9*i
        draw.ellipse((x-10, 12, x+10, 32), "#ffbe45")
        frames.append(image)
    files["/image.gif"] = frames[:1]
    files["/motion.gif"] = frames
    result = {}
    for path, images in files.items():
        data = io.BytesIO()
        images[0].save(data, "GIF", save_all=True, append_images=images[1:], duration=180, loop=0)
        result[path] = data.getvalue()
    return result


@contextlib.contextmanager
def assets(host):
    files = pictures()
    prefix = "/" + secrets.token_hex(8)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
        route.connect((host, 9000))
        address = route.getsockname()[0]
    if not ipaddress.ip_address(address).is_private:
        raise ValueError("LAN address required")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.client_address[0] != host or not self.path.startswith(prefix + "/"):
                return self.send_error(404)
            path = self.path[len(prefix):]
            if path == "/live":
                data = json.dumps({"DispData": time.strftime("%H:%M:%S")}).encode()
                mime = "application/json"
            elif path in files:
                data, mime = files[path], "image/gif"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            print("Served", path, time.strftime("%H:%M:%S"), flush=True)

    with ThreadingHTTPServer((address, 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://{address}:{server.server_port}{prefix}"
        finally:
            server.shutdown()


def credential(host):
    command = r"""
    $cred = Import-Clixml -Path "$env:LOCALAPPDATA\DivoomLAN\timegate.xml"
    if ($cred.UserName -eq $env:TEST_GATE_HOST) { $cred.GetNetworkCredential().Password }
    """
    value = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", command],
                                    env=dict(os.environ, TEST_GATE_HOST=host), stderr=subprocess.DEVNULL).strip()
    if not value.isdigit() or not 0 < int(value) <= 2147483647:
        raise SystemExit("Run setup.ps1 for this device first.")
    return int(value)


@contextlib.contextmanager
def connect(host, hardware, token):
    cfg = json.loads(subprocess.check_output(["codex", "mcp", "get", "divoom-lan", "--json"]))
    transport = cfg["transport"]
    if not cfg["enabled"] or Path(transport["args"][0]).resolve() != root / "mcp-divoom-lan/dist/index.js":
        raise SystemExit("Check Codex MCP registration.")
    with subprocess.Popen([transport["command"], *transport["args"]], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True, encoding="utf-8") as proc:
        def rpc(method, params, ident):
            message = dict(jsonrpc="2.0", method=method, params=params)
            if ident:
                message["id"] = ident
            print(json.dumps(message), file=proc.stdin, flush=True)
            if ident:
                return json.loads(proc.stdout.readline())["result"]

        def call(name, **args):
            args["target"] = dict(host=host, hardware=hardware, model="timegate", timeoutMs=10000)
            if name != "get_device_info":
                args["localToken"] = token
            response = rpc("tools/call", dict(name="timegate_"+name, arguments=args), 2)
            if response.get("isError"):
                raise RuntimeError(name + " failed, effect unknown")
            print(name, args.get("lcdIndex", ""), "OK", flush=True)
            return json.loads(response["content"][0]["text"])
        try:
            rpc("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                clientInfo=dict(name="gate-test", version="1")), 1)
            rpc("notifications/initialized", {}, None)
            yield call
        finally:
            proc.stdin.close()
            proc.wait(timeout=5)


def exercise(call, host, hardware, clock, brightness):
    if brightness <= 0:
        raise SystemExit("Screen off or brightness unavailable")
    print("Original clock", clock, "brightness", brightness, flush=True)
    with assets(host) as base:
        try:
            for i in range(5):
                call("play_gif", lcdArray=[int(j == i) for j in range(5)], urls=[base+f"/{i}.gif"])
                time.sleep(3)
            time.sleep(5)
            call("play_gif", lcdArray=[1,0,0,0,0], urls=[base+"/image.gif"])
            time.sleep(5)
            call("play_gif", lcdArray=[0,1,0,0,0], urls=[base+"/motion.gif"])
            time.sleep(7)
            for screen, kind, value in [(2,22,"HELLO"), (3,23,base+"/live"), (2,22,"UPDATED")]:
                item = dict(TextId=0, type=kind, x=0, y=48, font=2, TextWidth=128,
                            Textheight=32, color="#ffffff", align=3 if hardware==402 else 2,
                            TextString=value)
                if kind == 23:
                    item["update_time"] = 3
                if value == "UPDATED":
                    call("send_items", lcdIndex=screen, items=[item], mode="append")
                else:
                    call("send_items", lcdIndex=screen, items=[item], mode="replace",
                         backgroundGif=base+f"/{screen}.gif")
                time.sleep(6)
            try:
                target = brightness - 10 if brightness > 20 else brightness + 10
                call("set_brightness", brightness=target)
                time.sleep(3)
                print("Brightness expected", target, "read", call("get_brightness")["brightness"])
            finally:
                call("set_brightness", brightness=brightness)
        finally:
            call("select_clock", clockId=clock)
            time.sleep(2)
            print("Final brightness", call("get_brightness")["brightness"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", type=int, choices=[400,402])
    parser.add_argument("--test-whole-clock", type=int, choices=None, metavar="ORIGINAL_ID")
    parser.add_argument("--offline", action="store_true")
    options = parser.parse_args()
    if options.offline:
        for name, data in pictures().items():
            gif = Image.open(io.BytesIO(data))
            assert gif.size == (128,128)
            print(name, gif.n_frames)
        raise SystemExit
    if not (folder/"host.txt").exists():
        raise SystemExit("No IP saved. Run .\\setup.ps1 first.")
    host = (folder/"host.txt").read_text().strip()
    if ipaddress.ip_address(host) not in ipaddress.ip_network("192.168.1.0/24"):
        raise SystemExit("Unexpected LAN")
    print("Device", host)
    for port in (9000,80):
        try:
            with socket.create_connection((host,port),timeout=2):
                print(port,"open")
        except OSError:
            print(port,"unreachable")
    if options.hardware:
        with connect(host, options.hardware, credential(host)) as call:
            call("get_device_info")
            state = call("get_brightness")
            settings = state["response"]
            print("Settings fields", list(settings), "brightness", state["brightness"])
            for key in ("ClockId", "LcdIndependence", "Hardware", "Firmware", "Version", "OnOff"):
                if isinstance(settings.get(key), int):
                    print(key, settings[key])
            clock = options.test_whole_clock
            if clock is not None:
                if clock <= 0 or state["response"].get("ClockId") != clock:
                    raise SystemExit("Cannot verify original clock")
                if options.hardware != 402:
                    raise SystemExit("Full preset verification requires the 402 profile")
                from panels import screens
                expected = [(clock,state["brightness"])] * 5
                token = credential(host)
                if screens(host,token) != expected:
                    raise SystemExit("Mixed panel settings. Refusing whole-clock test.")
                try:
                    exercise(call,host,options.hardware,clock,state["brightness"])
                finally:
                    observed = screens(host,token)
                    print("Final panel clock and brightness", observed)
                    if observed != expected:
                        raise RuntimeError("Check preset and brightness in app")

