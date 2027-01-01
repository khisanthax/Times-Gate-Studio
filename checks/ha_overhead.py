"""Local HTTP fixture and deterministic scheduler probe using synthetic responses."""
import os,sys
if os.getenv('QT_QPA_PLATFORM')!='offscreen' or '0112' not in os.environ.get('LOCALAPPDATA',''):
    raise SystemExit('Use isolated QA profile')
import json,statistics,time
from pathlib import Path
from unittest.mock import patch
from studio import sim,bambu_ha as ha
from studio.core import defaults
import psutil
from http.server import BaseHTTPRequestHandler,HTTPServer
from threading import Thread
from studio import runtime

def run(folder):
    calls=[]
    durations=[]
    target=['on']
    class Offline(BaseHTTPRequestHandler):
        def log_message(self,*unused):pass
        def do_GET(self):
            entity=self.path.rsplit('/',1)[-1]
            calls.append(entity)
            state=target[0] if entity.endswith('online') else 'running' if entity.endswith('print_status') else 'off' if entity.startswith('binary_sensor.') else '30'
            body=json.dumps(dict(entity_id=entity,state=state,attributes={})).encode()
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    report={}
    with HTTPServer(('127.0.0.1',0),Offline) as mock:
        t=Thread(target=mock.serve_forever,daemon=True)
        t.start()
        try:
            s=ha.template({})
            s.update(enabled=True,url='http://127.0.0.1:'+str(mock.server_port))
            for k in ha.FIELDS:s['entities'][k]=('binary_sensor.' if k in ha.BINARY else 'sensor.')+'test_'+k
            with patch.object(ha,'secret',return_value='fixture'):
                before=psutil.Process().num_threads()
                start=time.process_time_ns()
                for n in range(20):
                    tick=time.perf_counter_ns()
                    ha.poll('Test',s)
                    durations.append(round((time.perf_counter_ns()-tick)/1e6,3))
                report.update(profile_slots=len(ha.FIELDS),period=s['period'],pulls=len(calls),unique=len(set(calls)),
                              ms=statistics.median(durations),p95=sorted(durations)[18],
                              cpu_ms=(time.process_time_ns()-start)/1e6,threads=before)
                calls.clear()
                target[0]='off'
                ha.poll('Test',s)
                report['offline']=len(calls)
        finally:
            mock.shutdown()
            t.join(2)

    # Exercise the actual per-service scheduler against an immediate, deterministic executor.
    from concurrent.futures import Future
    cfg=defaults()
    cfg['enabled'].update(AI=False,PC=False)
    cfg.update(read_desktop=False,services={'fixture':s})
    eng=runtime.Live(cfg)
    class Direct:
        def submit(self,fn):
            f=Future()
            f.set_result(fn())
            return f
    eng.pool.shutdown()
    eng.pool=Direct()
    schedule=[]
    def result(*args):
        schedule.append(tick)
        return sim.printer(0)
    with patch.object(runtime,'read_source',side_effect=result),patch.object(runtime,'reminders'):
        for tick in range(6000):eng.pulse(tick/20)
    assert schedule==list(range(0,6000,s['period']*20)),schedule
    report['dispatches']=len(schedule)
    # Timed independently. Fixed synthetic callbacks and no actual Home Assistant I/O.
    t0=time.process_time_ns()
    with patch.object(runtime,'read_source',new=lambda *args:sim.printer(0)),patch.object(runtime,'reminders',new=lambda *args:None):
        for i in range(6000,66000):eng.pulse(i/20)
    report['scheduler_cpu_ms']=round((time.process_time_ns()-t0)/1e6,3)
    report['threads_including_server']=before
    print(report)
    folder.mkdir(exist_ok=True)
    (folder/'ha.json').write_text(json.dumps(report))
if __name__=='__main__':run(Path(sys.argv[1]))
