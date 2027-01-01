"""Release acceptance for the built app. No output, registry, network or configuration changes."""
import os,time,struct,subprocess,json
from pathlib import Path
from studio.ai import HOME,INBOX
from studio.sim import cases
from studio.config import initial,check
from studio import ui
from PySide6.QtWidgets import QApplication
from PIL import Image

exe=Path('dist/TimesGateStudio/TimesGateStudio.exe').resolve()
def packaged():
    started=time.time()
    p=subprocess.Popen([str(exe),'--smoke'])
    p.wait(timeout=22)
    file=HOME/'smoke.ok'
    assert p.returncode==0 and file.stat().st_mtime>=started-0.01 and str(p.pid) in file.read_text()
    msg=dict(service='ChatGPT',state='Idle',task='check'+str(p.pid),front=False)
    data=json.dumps(msg).encode()
    path=INBOX/('ChatGPT-'+msg['task']+'.json')
    assert not path.exists()
    try:
        r=subprocess.run([str(exe),'chrome-extension://'+('a'*32)+'/'],input=struct.pack('<I',len(data))+data,capture_output=True,timeout=15)
        assert r.returncode==0 and r.stdout==struct.pack('<I',2)+b'{}'
        assert json.loads(path.read_bytes())['state']=='Idle'
    finally:
        path.unlink(missing_ok=True)
    print('Portable launch, five frames, close and native bridge: PASS')

def desktop():
    app=QApplication([])
    w=ui.Studio(True)
    w.timer.stop()
    w.apply_rules()
    w.show()
    app.processEvents()
    for i in range(4):
        w.page(i)
        app.processEvents()
    w.page(0)
    for title in cases:
        w.select_case(title)
        w.jump(6)
        w.paint_frame()
        assert len(w.frames)==5
        assert not w.connected()
        assert not w.live.pending
    assert not hasattr(w,'error')
    for page in ('Allocation','Appearance','Detection','Connections','Preferences'):
        dialog=ui.Settings(w,page)
        if hasattr(dialog,'enable_source') and 'services' in dialog.edits:
            from studio.familiars import BAMBU
            from studio.bambu_ha import TYPE
            ha=dict(type='Home Assistant',enabled=True,url='http://127.0.0.1:8123',entity='binary_sensor.demo')
            dialog.edits['services'].setPlainText(json.dumps({'HA':ha}))
            dialog.source.setCurrentText(TYPE)
            dialog.add_source()
            sources=json.loads(dialog.edits['services'].toPlainText())
            assert sources[BAMBU]['url']==ha['url'] and not sources[BAMBU]['enabled']
            check(dict(dialog.cfg,services=sources))
            dialog.edits['services'].setPlainText(json.dumps({'Test':{'type':'Calendar','enabled':False,'file':'C:/Calendar.json'}}))
            dialog.enable_source('Test',True)
            assert json.loads(dialog.edits['services'].toPlainText())['Test']['enabled']
        dialog.show()
        app.processEvents()
        check(dialog.cfg)
        dialog.reject()
    w.resize(1180,790)
    w.select_case(list(cases)[-1])
    w.paint_frame()
    app.processEvents()
    w.grab().save('previews/Studio.png')
    w.quit()
    print('All pages, native frames, '+str(len(cases))+' simulations, five configuration dialogs: PASS')

if __name__=='__main__':
    desktop()
    packaged()

