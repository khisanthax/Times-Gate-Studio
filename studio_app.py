"""Packaged GUI and opt-in local signal client."""
import sys,os
from pathlib import Path
import time
from studio.ai import HOME,emit,native

def entry(args):
    if args and args[0].startswith('chrome-extension://'):
        if sys.stdin is None or sys.stdout is None:
            import msvcrt,ctypes
            from ctypes import wintypes
            handle=ctypes.windll.kernel32.GetStdHandle
            handle.restype=wintypes.HANDLE
            sys.stdin=open(msvcrt.open_osfhandle(handle(-10),os.O_RDONLY|os.O_BINARY),'rb')
            sys.stdout=open(msvcrt.open_osfhandle(handle(-11),os.O_WRONLY|os.O_BINARY),'wb')
            sys.stdin=type('Pipe',(),dict(buffer=sys.stdin))()
            sys.stdout=type('Pipe',(),dict(buffer=sys.stdout))()
        native()
        return 0
    if args and args[0]=='--signal':
        emit(*args[1:4])
        return 0
    if args and args[0]=='--watch':
        import subprocess
        tool,job,*cmd=args[1:]
        emit(tool,'Working',job)
        try:rc=subprocess.call(cmd)
        except OSError:rc=1
        emit(tool,'Failed' if rc else 'Completed',job)
        return rc
    if args==['--check-feeds']:
        from studio.verify_inputs import verify
        return verify()
    if args==['--readback']:
        from studio.device import Link
        HOME.mkdir(exist_ok=True,parents=True)
        state,rgb=Link().probe()
        assert len(state)==5 and all(v[0]>0 for v in state)
        (HOME/'readback.ok').write_text('5 screens verified · '+str(os.getpid()))
        return 0
    from PySide6.QtWidgets import QApplication,QMessageBox
    from PySide6.QtCore import QLockFile
    from studio.ui import Studio
    app=QApplication(sys.argv[:1])
    HOME.mkdir(exist_ok=True,parents=True)
    lock=QLockFile(str(HOME/'session.lock'))
    if not lock.tryLock(100):
        (HOME/'show').touch()
        return 0
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName('Times Gate Studio')
    try:win=Studio()
    except (KeyError,TypeError,ValueError,AttributeError,IndexError):
        QMessageBox.warning(None,'Times Gate Studio','Settings could not be loaded. Review studio.json in the local TimesGateStudio settings folder. The original is preserved.')
        return 2
    if '--familiar-check' in args:
        import io
        from PIL import Image
        from studio.sim import scenario,cases
        from studio.familiars import MAPPING,load_pack
        from studio.output import payload
        from studio.core import defaults
        cfg=defaults()
        count=0
        for item in MAPPING.values():load_pack(item)
        for name in cases:
            if not name.startswith('Familiars'):continue
            e=scenario(name,cfg,now=0)
            imgs=payload(e.layout(1),e.cfg,1,12,simulated=True)[0]
            for b in imgs:
                with Image.open(io.BytesIO(b)) as im:
                    if im.size!=(128,128):return 4
                    count+=int(im.n_frames==24)
                    im.seek(im.n_frames-1)
                    im.load()
        if count<10:return 5
        (HOME/'cast.ok').write_text('sprite check '+str(os.getpid())+' '+str(count))
        win.quit()
        return 0
    if '--smoke' in args:
        from PySide6.QtCore import QTimer
        win.show()
        def confirm():
            if len(win.frames)==5 and not hasattr(win,'error'):
                (HOME/'smoke.ok').write_text('ready '+str(os.getpid()))
            win.quit()
        QTimer.singleShot(1800,confirm)
    elif '--tray' not in args or not win.tray.isVisible():win.show()
    def wake():
        marker=HOME/'show'
        if marker.exists():
            marker.unlink(missing_ok=True)
            win.showNormal()
            win.raise_()
            win.activateWindow()
    from PySide6.QtCore import QTimer
    timer=QTimer()
    timer.timeout.connect(wake)
    timer.start(900)
    app.aboutToQuit.connect(win.quit)
    return app.exec()

if __name__=='__main__':
    try:sys.exit(entry(sys.argv[1:]))
    except Exception as error:
        import traceback
        HOME.mkdir(exist_ok=True,parents=True)
        lines=traceback.extract_tb(error.__traceback__)
        (HOME/'failure.txt').write_text(type(error).__name__+' '+str([(Path(x.filename).name,x.lineno) for x in lines]))
        sys.exit(1)

