"""SDCP v3: single-host identity query and a single status read."""
import ipaddress
import json
import re
import socket
import time
import uuid
from urllib.parse import urlsplit
from websockets.sync.client import connect
from .core import Activity


def endpoint(url):
    address=urlsplit(url)
    if address.scheme!='ws' or address.port!=3030 or address.path!='/websocket' or address.username is not None or address.query or address.fragment:
        raise ValueError('Expected the SDCP LAN websocket')
    host=ipaddress.IPv4Address(address.hostname)
    if not any(host in ipaddress.ip_network(net) for net in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
        raise ValueError('Use a local printer address')
    return str(host)


def identify(host):
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.settimeout(3)
        sock.connect((host,3000))
        sock.send(b'M99999')
        device=json.loads(sock.recv(4096))['Data']
    board=device['MainboardID']
    if not re.fullmatch('[0-9a-fA-F]{8,64}',board) or not device['ProtocolVersion'].startswith('V3.'):
        raise ValueError('Unrecognized SDCP device')
    return board


def status(url):
    host=endpoint(url)
    board=identify(host)
    request=dict(Id=uuid.uuid4().hex,Topic='sdcp/request/'+board,
                 Data=dict(Cmd=0,Data={},RequestID=uuid.uuid4().hex,
                           MainboardID=board,TimeStamp=int(time.time()),From=0))
    with connect('ws://'+host+':3030/websocket',proxy=None,open_timeout=3,
                 close_timeout=1,max_size=256000,ping_interval=None) as ws:
        ws.send(json.dumps(request))
        end=time.monotonic()+4
        for _ in range(12):
            msg=json.loads(ws.recv(timeout=max(0,end-time.monotonic())))
            if msg.get('Topic')=='sdcp/status/'+board and msg.get('MainboardID')==board:
                return msg['Status']
    raise ConnectionError('No matching status')


def resin_data(name,snapshot):
    info=snapshot['PrintInfo']
    code=info['Status']
    error=info.get('ErrorNumber',0)
    states={0:'Idle',1:'Starting',2:'Printing',3:'Printing',4:'Printing',5:'Paused',
            6:'Paused',7:'Printing',8:'Idle',9:'Completed',10:'Starting'}
    state=states.get(code,'Unavailable')
    # The last print substate can persist even when the machine is idle.
    if 1 in snapshot['CurrentStatus']:
        if error:
            state='Error'
        elif code in (0,8,9):
            state='Printing'
    elif code!=9:
        state='Idle'
    layer=info.get('CurrentLayer')
    total=info.get('TotalLayer')
    fraction=layer/total if type(total) is int and type(layer) is int and 0<=layer<=total and total else None
    elapsed=info.get('CurrentTicks')
    duration=info.get('TotalTicks')
    eta=None
    if type(duration) is int and type(elapsed) is int and 0<=elapsed<duration:
        eta=(duration-elapsed)//1000
    data=dict(progress=1 if state=='Completed' else fraction,layer=layer,layers=total,
              eta=eta,reason='SDCP '+str(error) if error else None)
    return Activity('Printing',name,state,data)

