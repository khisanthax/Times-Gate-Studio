"""TimeGate LAN-only checks supplementing the MCP's global brightness read."""
import http.client
import json
import time
from gate import credential, folder
from ipaddress import ip_address, ip_network

def request(host, token, command, **fields):
    if ip_address(host) not in ip_network("192.168.1.0/24"):
        raise ValueError("Expected local device")
    conn = http.client.HTTPConnection(host, 9000, timeout=5)
    try:
        payload = dict(Command=command, LocalToken=token, ReturnCode=0, **fields)
        conn.request("POST", "/divoom_api", json.dumps(payload), {"Content-Type":"application/json"})
        response = conn.getresponse()
        data = json.loads(response.read(32768))
        if response.status != 200 or data.get("ReturnCode") != 0:
            raise RuntimeError(command + " rejected")
        return data
    finally:
        conn.close()


def screens(host, token):
    result = []
    for index in range(5):
        data = request(host, token, "Channel/GetClockInfo", LcdIndex=index, LcdIndependence=0)
        if data.get("LcdIndex") != index:
            raise ValueError("Unexpected screen")
        result.append((data["ClockId"], data["Brightness"]))
    return result


def lighting(host, token):
    data = request(host, token, "Channel/GetRGBInfo")
    return {key:data[key] for key in ("OnOff","KeyOnOff","Brightness","SelectLightIndex",
                                       "ColorCycle","Color","LightList")}


def test_rgb(host, token):
    original = lighting(host, token)
    print("Original lighting", original, flush=True)
    level = original["Brightness"]
    if not original["OnOff"] or not 1 <= level <= 100:
        raise ValueError("Lighting unavailable")
    trial = dict(original, Brightness=level-25 if level>25 else level+15)
    try:
        request(host, token, "Channel/SetRGBInfo", **trial)
        time.sleep(3)
        print("RGB test readback", lighting(host, token), flush=True)
    finally:
        request(host, token, "Channel/SetRGBInfo", **original)
        time.sleep(2)
        if lighting(host, token) != original:
            raise RuntimeError("Check lighting in app")
        print("RGB settings restored")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-rgb", action="store_true")
    args = parser.parse_args()
    host = (folder/"host.txt").read_text().strip()
    token = credential(host)
    print("Clock and brightness", screens(host, token))
    if args.test_rgb:
        test_rgb(host, token)
    else:
        print("Lighting", lighting(host, token))
