"""Run in an isolated profile with Qt offscreen. No device connection or desktop telemetry."""
from unittest.mock import patch,Mock
import os

def main():
    if os.environ.get('QT_QPA_PLATFORM')!='offscreen' or '0112' not in os.environ.get('LOCALAPPDATA',''):
        raise SystemExit('Use isolated QA profile')
    from PySide6.QtWidgets import QApplication
    from studio import ui,sim
    from studio.core import Engine,defaults
    app=QApplication([])
    w=ui.Studio(testing=True)
    w.timer.stop()
    w.show()
    app.processEvents()
    try:
        e=Engine(defaults())
        e.cfg.update(intensity=0)
        e.put(sim.printer(0),0)
        w.engine=e
        step=[0]
        w.now=lambda:step[0]
        w.record=None
        with patch.object(e,'layout',wraps=e.layout) as plans,patch.object(ui,'pix',wraps=ui.pix) as paint:
            w.paint_frame()
            widgets=tuple(id(v) for pair in w.labels for v in pair)
            assert paint.call_count==5
            for i in range(1,20):
                step[0]=i*.05
                w.paint_frame()
            assert plans.call_count==1 and paint.call_count==5
            update=sim.printer(0)
            update.data['progress']=.17
            e.put(update,1)
            step[0]=1
            w.paint_frame()
            assert plans.call_count==2
            assert 5<paint.call_count<10
            assert tuple(id(v) for pair in w.labels for v in pair)==widgets
            for minimize in (True,False):
                if minimize:w.showMinimized()
                else:w.hide()
                app.processEvents()
                count=paint.call_count
                step[0]+=3
                w.paint_frame()
                assert not w.frames and paint.call_count==count
                w.showNormal()
                app.processEvents()
                step[0]+=.2
                w.paint_frame()
                assert len(w.frames)==5 and paint.call_count==count+5
        e.cfg.update(intensity=65,familiar_fps=12)
        e.put(sim.game,10)
        previous=None
        poses=set()
        for i in range(48):
            step[0]=10+i/20
            w.paint_frame()
            frame=w.frames[w.plan.slots.index('Printing')]
            poses.add(frame.tobytes())
            ids=tuple(c.identity for c in w.plan.cards)
            if previous:assert ids==previous
            previous=ids
        assert len(poses)==24,len(poses)
        w.hide()
        e.pulse=Mock()
        e.status={}
        w.simulating=False
        with patch.object(w,'connected',return_value=True),patch.object(w.delivery,'tick') as tick,patch.object(w.link,'drain') as drain:
            for i in range(10):
                step[0]+=0.05
                w.paint_frame()
            assert (tick.call_count,e.pulse.call_count,drain.call_count)==(10,10,10)
            assert not w.frames
            from studio.core import Activity
            w.link.blocked=True
            w.link.recovery.fail()
            for i in range(15):
                e.put(Activity('Home','Visitor','Arrival',dict(event_id=str(i)),key='door:'+str(i),note=True),step[0])
            step[0]+=.1
            w.paint_frame()
            queued=len(e.tickets)
            assert queued==15,queued
            w.link.blocked=False
            step[0]+=.1
            w.paint_frame()
            assert len(e.tickets)==e.RECONNECT_LIMIT,len(e.tickets)
        w.simulating=True
        print('Qt offscreen: static reuse, fresh data, hidden, minimized, restore, 24 phases, output and receipts PASS')
    finally:w.quit()

if __name__=='__main__':main()
