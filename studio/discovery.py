"""Find saved device or protocol-compatible neighbors without transmitting a credential."""
import socket,subprocess,re,ipaddress,http.client,json
from concurrent.futures import ThreadPoolExecutor
from gate import folder

def find():
    saved=(folder/'host.txt').read_text().strip() if (folder/'host.txt').exists() else None
    raw=subprocess.check_output(['arp.exe','-a'],timeout=5,creationflags=0x08000000).decode(errors='ignore')
    ips=set(re.findall(r'(?m)^\s*(192\.168\.1\.\d{1,3})\s+[^\s]+\s+dynamic',raw))
    if saved:ips.add(saved)
    def check(host):
        conn=None
        try:
            if ipaddress.ip_address(host) not in ipaddress.ip_network('192.168.1.0/24'):return
            conn=http.client.HTTPConnection(host,9000,timeout=1.25)
            body=json.dumps(dict(Command='Channel/GetClockInfo',LcdIndex=0,LcdIndependence=0,ReturnCode=0))
            conn.request('POST','/divoom_api',body,{'Content-Type':'application/json'})
            data=json.loads(conn.getresponse().read(8192))
            if data.get('LcdIndex')==0 and 'ClockId' in data and 'Brightness' in data and data.get('ReturnCode')==0:return host
        except Exception:return
        finally:
            if conn:conn.close()
    with ThreadPoolExecutor(6) as pool:
        found=[x for x in pool.map(check,sorted(ips)) if x]
    return 'Local candidates: '+', '.join(found)+' · verify in Divoom before pairing' if found else 'No confirmed response. Set the address manually.'

