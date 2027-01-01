import sys,time,json,threading,traceback,os
from PySide6.QtGui import QImage,QPixmap,QIcon,QPainter,QColor,QAction,QDesktopServices
from PySide6.QtCore import QTimer,QUrl,Qt,QSize,QLockFile
from PySide6.QtWidgets import *
from . import widgets
from .core import *
from .runtime import Live
from .hud import render
from .device import Link
from .output import payload,presentation,output_due,output_period
from .style import SHEET
from .settings import Settings,button,label,box,combo,warning
from .config import read,persist,FILE
from .sim import cases,scenario,printer
from .ai import HOME
from concurrent.futures import ThreadPoolExecutor

def icon():
    pm=QPixmap(64,64)
    pm.fill(Qt.transparent)
    painter=QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor('#173D43'))
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(0,0,64,64,14,14)
    for i,h in enumerate([19,32,44,32,19]):
        painter.setBrush(QColor(['#1E99AE','#24CBBE','#81FFE1','#24CBBE','#1E99AE'][i]))
        painter.drawRoundedRect(10+9*i,32-h//2,7,h,3,3)
    painter.end()
    return QIcon(pm)

def pix(im,width):
    raw=im.tobytes('raw','RGB')
    img=QImage(raw,128,128,384,QImage.Format_RGB888)
    return QPixmap.fromImage(img).scaledToWidth(width,Qt.SmoothTransformation)

def clear(layout):
    while layout.count():
        item=layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        if item.layout():clear(item.layout())

class Studio(QMainWindow):
    def __init__(self,testing=False):
        super().__init__()
        self.testing=testing
        self.setWindowTitle('Times Gate Studio')
        self.setMinimumSize(1020,735)
        self.resize(1280,836)
        self.setWindowIcon(icon())
        self.setStyleSheet(SHEET)
        self.cfg=defaults() if testing else read()
        self.cfg.setdefault('agents',{'Codex':'Codex.exe','ChatGPT':'ChatGPT.exe','Claude':'Claude.exe'})
        self.live=Live(self.cfg)
        self.link=Link(testing=testing)
        self.encoder=ThreadPoolExecutor(1)
        self.pending=None
        self.probing=None
        self.last_override=False
        self.refresh_at=0
        self.exiting=False
        self.record=None
        self.last_frame=-1
        self.delta=0
        self.simulating=True
        self.demo_name=list(cases)[-1]
        self.reset_sim()
        self.make()
        self.apply_rules()
        self.tray=QSystemTrayIcon(self.windowIcon(),self)
        self.tray.setToolTip('Times Gate Studio')
        menu=QMenu(self)
        menu.addAction('Open Studio',self.showNormal)
        menu.addAction('Restore and exit',self.quit)
        self.tray_menu=menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason:self.showNormal() if reason==QSystemTrayIcon.Trigger else None)
        if not testing and QSystemTrayIcon.isSystemTrayAvailable():self.tray.show()
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.update_view)
        self.timer.start(50)
        self.update_view()
    def reset_sim(self):
        self.base=time.monotonic()
        self.delta=0
        self.engine=scenario(self.demo_name,self.cfg,0)
        self.engine.cfg['emergency']=['safe']
    def make(self):
        body=QWidget()
        body.setObjectName('body')
        self.setCentralWidget(body)
        root=QHBoxLayout(body)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(0)
        side=QFrame()
        side.setObjectName('rail')
        side.setFixedWidth(195)
        root.addWidget(side)
        nav=QVBoxLayout(side)
        nav.setContentsMargins(14,25,14,22)
        nav.setSpacing(6)
        brand=QHBoxLayout()
        mark=label('')
        mark.setPixmap(self.windowIcon().pixmap(34,34))
        brand.addWidget(mark)
        brand.addWidget(label('Times Gate','brand'))
        brand.addStretch()
        nav.addLayout(brand)
        nav.addSpacing(22)
        nav.addWidget(label('   WORKSPACE','micro'))
        self.tabs=[]
        self.stack=QStackedWidget()
        for title,sym in [('Dashboard','▦'),('Simulator','▷'),('Activity log','≡'),('Display','▣')]:
            i=len(self.tabs)
            btn=button(sym+'    '+title,lambda i=i:self.page(i),'nav')
            btn.setCheckable(True)
            self.tabs.append(btn);nav.addWidget(btn)
        nav.addSpacing(17)
        nav.addWidget(label('   CONFIGURE','micro'))
        for s,mark in zip(['Allocation','Connections','Detection','Appearance','Preferences'],['⇄','⌁','◎','◈','⚙']):
            nav.addWidget(button(mark+'    '+s,lambda s=s:self.settings(s),'nav'))
        nav.addStretch()
        self.sidebar=label('','meta')
        self.sidebar.setWordWrap(True)
        nav.addWidget(self.sidebar)
        nav.addWidget(button('Exit Studio',self.quit,'small'))
        main=QVBoxLayout()
        root.addLayout(main,1)
        main.setContentsMargins(28,24,28,19)
        main.setSpacing(15)
        head=QHBoxLayout()
        self.head=label('Dashboard','headline')
        head.addWidget(self.head)
        head.addStretch()
        self.badge=label('Simulation','sim')
        head.addWidget(self.badge)
        self.mode=button('Use live inputs',self.switch)
        head.addWidget(self.mode)
        self.output=button('Connect display',self.connect_device,'primary')
        head.addWidget(self.output)
        main.addLayout(head)
        group=box(main)
        title=QHBoxLayout()
        title.addWidget(label('Times Gate II','section'))
        title.addSpacing(8)
        self.status=label('Preview only','meta')
        title.addWidget(self.status)
        title.addStretch()
        self.rgb=label('')
        title.addWidget(self.rgb)
        title.addWidget(label('  5 × 128 px','meta'))
        group.addLayout(title)
        frame=QFrame()
        frame.setObjectName('deck')
        strip=QHBoxLayout(frame)
        strip.setContentsMargins(14,15,14,15)
        strip.setSpacing(10)
        self.images=[]
        self.names=[]
        for i in range(5):
            img=label('')
            img.setMinimumSize(112,112)
            img.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            img.setAlignment(Qt.AlignCenter)
            strip.addWidget(img,1)
            self.images.append(img)
        group.addWidget(frame)
        tags=QHBoxLayout()
        tags.setContentsMargins(14,0,14,0)
        for j in range(5):
            w=label('','meta')
            w.setAlignment(Qt.AlignCenter)
            tags.addWidget(w,1)
            self.names.append(w)
        group.addLayout(tags)
        main.addWidget(self.stack,1)
        self.dash()
        self.laboratory()
        self.records()
        self.hardware()
        self.page(0)
        self.apply_rules()
    def page(self,i):
        for j,b in enumerate(self.tabs):b.setChecked(j==i)
        self.stack.setCurrentIndex(i)
        self.head.setText(['Dashboard','Simulator','Activity log','Display'][i])
    def section(self):
        w=QWidget()
        lay=QHBoxLayout(w)
        lay.setContentsMargins(0,0,0,0)
        lay.setSpacing(15)
        self.stack.addWidget(w)
        return lay
    def dash(self):
        page=self.section()
        a=box(page)
        top=QHBoxLayout()
        top.addWidget(label('Active sources','section'))
        top.addStretch()
        top.addWidget(button('View history',lambda:self.page(2),'small'))
        a.addLayout(top)
        self.rows=QVBoxLayout()
        self.rows.setSpacing(13)
        a.addLayout(self.rows)
        a.addStretch()
        b=box(page)
        top=QHBoxLayout()
        top.addWidget(label('Screen allocation','section'))
        top.addStretch()
        self.auto=button('Auto',self.toggle,'small')
        top.addWidget(self.auto)
        b.addLayout(top)
        self.bars=QHBoxLayout()
        self.bars.setSpacing(4)
        b.addLayout(self.bars)
        self.summary=label('','meta')
        self.summary.setWordWrap(True)
        b.addWidget(self.summary)
        b.addSpacing(4)
        self.tuning=QHBoxLayout()
        b.addLayout(self.tuning)
        self.hint=label('','meta')
        self.hint.setWordWrap(True)
        b.addWidget(self.hint)
        b.addStretch()
        self.case=combo(list(cases),self.demo_name,self.select_case)
        b.addWidget(self.case)
        self.cta=button('Edit simulation  →',lambda:self.page(1))
        b.addWidget(self.cta)
        self.rebuild_slots()
    def rebuild_slots(self):
        clear(self.tuning)
        auto=self.cfg['automatic']
        self.auto.setText('Automatic' if auto else 'Manual')
        key='pins' if auto else 'manual'
        for i in range(5):
            entry=combo(['Auto']+list(CATS),self.cfg[key][i] or 'Auto',lambda v,j=i:self.pin(j,v))
            entry.setToolTip('Screen '+str(i+1))
            entry.setMinimumWidth(38)
            entry.setStyleSheet('QComboBox{padding:7px 5px;font-size:12px} QComboBox::drop-down{width:4px;}')
            entry.setMinimumContentsLength(3)
            entry.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            self.tuning.addWidget(entry,1)
        self.hint.setText('Select a category to pin it. Protected allocations take precedence.' if auto else 'Manual assignments yield to safety and protected screens.')
    def pin(self,j,v):
        self.cfg['pins' if self.cfg['automatic'] else 'manual'][j]=v if v!='Auto' else ''
        persist(self.cfg)
        self.apply_rules()
    def toggle(self):
        self.cfg['automatic']=not self.cfg['automatic']
        self.rebuild_slots()
        persist(self.cfg)
        self.apply_rules()
    def apply_rules(self):
        if self.simulating:
            c=self.engine.cfg
            for key,value in self.cfg.items():
                if key=='emergency' or key=='pins' and self.demo_name=='Pinned clock':continue
                if self.demo_name=='Night mode' and key in ('night','start','end'):continue
                c[key]=value.copy() if isinstance(value,(list,dict)) else value
        self.engine.changed=-1e9
        self.refresh_at=0
        self.record=None
    def laboratory(self):
        p=self.section()
        a=box(p)
        a.addWidget(label('Scenario library','section'))
        self.preset=combo(list(cases),self.demo_name,self.select_case)
        a.addWidget(self.preset)
        row=QHBoxLayout()
        for seconds in (5,10,15,30,300):
            row.addWidget(button('+'+str(seconds)+'s',lambda s=seconds:self.jump(s),'small'))
        a.addLayout(row)
        self.elapsed=label('','meta')
        a.addWidget(self.elapsed)
        a.addWidget(button('Reset timeline',lambda:self.select_case(self.demo_name)))
        a.addStretch()
        b=box(p)
        b.addWidget(label('Inject an event','section'))
        self.choices={}
        for events in cases.values():
            for x in events:self.choices[x.cat+'  /  '+x.name+'  /  '+x.state]=x
        self.eventbox=combo(sorted(self.choices),next(iter(self.choices)),lambda _:None)
        b.addWidget(self.eventbox)
        b.addWidget(button('Add to current scene',self.inject,'primary'))
        self.removebox=QComboBox()
        b.addWidget(self.removebox)
        b.addWidget(button('End selected activity',lambda:self.engine.drop(self.removebox.currentData()) if self.simulating else None))
        b.addStretch()
    def jump(self,s):
        if self.simulating:self.delta+=s
    def inject(self):
        if not self.simulating:return
        import copy
        x=copy.deepcopy(self.choices[self.eventbox.currentText()])
        if x.cat=='Printing' and x.state in ACTIVE:x.data.pop('existing',None)
        if x.cat=='Gaming':
            x.data.update(Session=840,CPU=38,GPU=79,RAM=64,Loads=2)
        self.engine.put(x,self.now())
    def select_case(self,name):
        if not self.simulating:return
        self.demo_name=name
        self.reset_sim()
        self.apply_rules()
        for w in (self.preset,self.case):
            w.blockSignals(True);w.setCurrentText(name);w.blockSignals(False)
        self.record=None
    def records(self):
        page=self.section()
        a=box(page)
        a.addWidget(label('Event history','section'))
        self.events=QListWidget()
        self.events.setStyleSheet('QListWidget{border:0;background:transparent} QListWidget::item{padding:6px;border-bottom:1px solid #263349}')
        a.addWidget(self.events)
        b=box(page)
        b.addWidget(label('Data sources','section'))
        self.connections=QListWidget()
        self.connections.setStyleSheet(self.events.styleSheet())
        b.addWidget(self.connections)
        b.addWidget(button('Configure connections',lambda:self.settings('Connections')))
    def hardware(self):
        page=self.section()
        a=box(page)
        a.addWidget(label('Times Gate II   /   LAN','section'))
        self.device_info=label('Saved LAN route · hardware profile 402','meta')
        self.device_info.setWordWrap(True)
        a.addWidget(self.device_info)
        a.addWidget(button('Read display settings',self.probe))
        a.addWidget(button('Discover on LAN',self.discover))
        a.addWidget(button('Configure address and token…',self.setup))
        a.addStretch()
        b=box(page)
        b.addWidget(label('Output levels','section'))
        self.sliders={}
        for k,title in [('brightness','LCD brightness'),('light','Ambient light'),('intensity','Animation strength')]:
            line=QHBoxLayout()
            line.addWidget(label(title))
            slider=QSlider(Qt.Horizontal)
            slider.setRange(1 if k=='brightness' else 0,100)
            slider.setValue(self.cfg[k])
            caption=label(str(slider.value())+'%')
            slider.valueChanged.connect(lambda v,w=caption:w.setText(str(v)+'%'))
            slider.sliderReleased.connect(self.save_sliders)
            self.sliders[k]=slider
            line.addWidget(slider,1);line.addWidget(caption)
            b.addLayout(line)
        b.addWidget(button('Theme and night mode',lambda:self.settings('Appearance')))
        b.addStretch()
    def save_sliders(self):
        for k,w in self.sliders.items():self.cfg[k]=w.value()
        persist(self.cfg)
        self.apply_rules()
    def settings(self,s):
        dialog=Settings(self,s)
        if not dialog.exec():return
        self.live.shutdown()
        self.cfg=dialog.cfg
        from .familiars import load_pack,sprite
        load_pack.cache_clear()
        sprite.cache_clear()
        self.live=Live(self.cfg)
        if self.simulating:self.reset_sim()
        else:self.engine=self.live
        for k,w in self.sliders.items():w.setValue(self.cfg[k])
        self.rebuild_slots()
        self.apply_rules()
    def connected(self):
        return self.link.thread and self.link.thread.is_alive()
    def setup(self):
        if self.connected() or self.link.restore:return warning(self,'Restore the display before pairing.')
        import subprocess
        script=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1]))/'setup.ps1'
        subprocess.Popen(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(script)],creationflags=0x08000000)
    def probe(self):
        if self.connected() or self.probing or self.link.restore:return
        self.device_info.setText('Reading five screens…')
        self.probing=self.encoder.submit(Link().probe)
    def discover(self):
        if self.connected() or self.probing or self.link.restore:return
        from .discovery import find
        self.device_info.setText('Checking saved address and local neighbors…')
        self.probing=self.encoder.submit(find)
    def switch(self):
        if self.connected() or self.link.restore:
            return warning(self,'Disconnect and verify restoration before changing input mode.')
        self.simulating=not self.simulating
        if self.simulating:
            self.live.shutdown()
            self.live=Live(self.cfg)
            self.reset_sim()
        else:self.engine=self.live
        self.stack.widget(1).setEnabled(self.simulating)
        self.last_frame=-1
        self.apply_rules()
        self.case.setVisible(self.simulating)
        self.case.setEnabled(self.simulating)
        self.cta.setVisible(self.simulating)
        self.badge.setText('Simulation' if self.simulating else 'Live inputs')
        self.badge.setObjectName('sim' if self.simulating else 'link')
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)
        self.mode.setText('Use live inputs' if self.simulating else 'Use simulation')
        self.status.setToolTip('Disconnect to restore the saved device preset.')
        self.page(0)
        self.last_frame=-1
        self.record=None
        self.refresh_at=0
    def connect_device(self):
        if self.connected():
            self.link.halt.set()
            self.link.status='Restoring'
            return
        if self.link.restore:
            self.link.status='Restoring'
            def retry():
                try:self.link.restore_preset();self.link.status='Restored'
                except Exception:self.link.status='Restore required'
            self.link.thread=threading.Thread(target=retry,daemon=True)
            self.link.thread.start()
            return
        if self.simulating:
            self.page(3)
            return warning(self,'Simulation stays offline. Switch to live inputs first.')
        if QMessageBox.question(self,'Display output','Temporarily replace the current five screens and follow live activity? Disconnecting will reselect the saved whole-device preset. Custom backgrounds cannot be recovered. Use only with a restorable preset.',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.refresh_at=0
            self.link.start()
    def now(self):
        return time.monotonic()-self.base+self.delta if self.simulating else time.monotonic()
    def update_view(self):
        if self.exiting:return
        try:self.paint_frame()
        except Exception as e:
            self.status.setText('Preview paused · '+type(e).__name__)
            self.error=type(e).__name__
            if self.connected():self.link.halt.set()
            if self.testing:raise
    def paint_frame(self):
        now=self.now()
        eng=self.engine
        cfg=eng.cfg
        moving=any(item.cat=='Printing' for item in eng.jobs.values()) and cfg['familiars']
        rate=(max(cfg['fps'],cfg['familiar_fps']) if moving else cfg['fps']) if self.isVisible() and not self.isMinimized() else 1
        if 0<=now-self.last_frame<1/rate:return
        self.last_frame=now
        if not self.simulating:eng.pulse(now)
        elif self.demo_name=='Restart' and not getattr(eng,'rehydrated',False):
            eng.rehydrated=True
            for x in eng.jobs.values():x.data.pop('intro',None)
        elif self.demo_name=='Alt-Tab' and now>=cfg['timing']['grace']:eng.drop('Gaming:Diablo IV')
        if self.simulating and self.demo_name=='Alt-Tab' and now<cfg['timing']['grace']:
            self.elapsed.setToolTip('Game retains its slots during the grace period.')
        layout=eng.layout(now)
        hour=23 if self.simulating and self.demo_name=='Night mode' else time.localtime().tm_hour
        level,_=presentation(layout,cfg,hour)
        phase=(int(now*cfg['fps'])%cfg['fps'])/cfg['fps']
        if 'Printing' in layout.slots and cfg['familiars']:
            hz=cfg['familiar_fps']
            phase=(int(now*hz)%(2*hz))/(2*hz) if cfg['intensity'] and cfg['theme']!='Quiet' else 0
        self.frames=render(layout,cfg,now,phase)
        for i,(w,im,c) in enumerate(zip(self.images,self.frames,layout.slots)):
            w.setPixmap(pix(im,min(max(w.width()-6,110),206)))
            self.names[i].setText('0'+str(i+1)+'   /   '+c)
        self.rgb.setText('●   '+str(level)+'%')
        self.rgb.setStyleSheet('color:'+layout.color+';font-weight:bold')
        if self.simulating:
            self.elapsed.setText('Simulation    '+str(int(now))+'s   ·   '+str(len(eng.jobs))+' sources')
        else:
            enabled=[n for n,s in cfg['services'].items() if s.get('enabled')]
            online=sum(eng.status.get(n,'').startswith('Connected') for n in enabled)
            self.elapsed.setText(f'Live inputs    {online} / {len(enabled)} connected')
        status='Display offline' if self.simulating and self.demo_name=='Display offline' else self.link.status
        self.status.setText(status+'    /    '+str(self.link.downloads)+' downloads' if self.link.sent else status)
        if self.simulating and self.demo_name=='Display offline':
            self.status.setText('Simulated link loss  ·  preview continues')
        self.output.setText('Disconnect' if self.connected() else 'Retry restore' if self.link.restore else 'Display setup' if self.simulating else 'Connect display')
        self.sidebar.setText(('Preview only' if self.simulating else status)+'\nVersion  0.10.2')
        if self.probing and self.probing.done():
            try:
                info=self.probing.result()
                if isinstance(info,str):self.device_info.setText(info)
                else:self.device_info.setText('Five screens · preset '+str(info[0][0][0])+' · brightness '+str(info[0][0][1])+'% · RGB '+str(info[1]['Brightness'])+'%')
            except (Exception,SystemExit):self.device_info.setText('No readback. Check LAN address and saved key.')
            self.probing=None
        if not self.simulating and self.connected() and not self.link.halt.is_set():
            if self.pending and self.pending.done():
                self.link.desired=self.pending.result()
                self.pending=None
            if not self.pending and output_due(now,self.refresh_at,layout.override,self.last_override):
                self.last_override=layout.override
                output_cfg=dict(cfg,intensity=0) if self.link.stills_only else cfg
                self.pending=self.encoder.submit(payload,layout,output_cfg,now,hour)
                self.refresh_at=now+output_period(cfg)
        else:self.pending=None
        signature=(eng.revision,tuple(layout.slots),int(now),self.width(),status)
        if self.record==signature:return
        force=not self.record or self.record[:2]!=signature[:2]
        self.record=signature
        if force:
            clear(self.bars)
            for c in layout.slots:
                bar=label('')
                bar.setFixedHeight(7)
                bar.setStyleSheet('background:'+cfg['colors'][c]+';border-radius:3px')
                self.bars.addWidget(bar,1)
            self.summary.setText('    /    '.join(str(layout.slots.count(c))+' '+c for c in dict.fromkeys(layout.slots)))
            self.removebox.clear()
            for key,x in eng.jobs.items():self.removebox.addItem(x.name,key)
            self.events.clear()
            for item in eng.history:self.events.addItem('     '.join(item))
        self.connections.clear()
        if self.simulating:self.connections.addItem('Simulation  ·  external polling off')
        else:
            for s,v in {**{k:'Disabled' if not z.get('enabled') else 'Pending' for k,z in cfg['services'].items()},**eng.status}.items():
                self.connections.addItem(s+'   /   '+v)
        rows=sorted(eng.jobs.values(),key=lambda x:(x.state not in ATTENTION,not x.front,x.cat,x.name))
        if force or len(self.labels)!=min(6,len(rows)):
            clear(self.rows)
            self.labels=[]
            for x in rows[:6]:
                r=QHBoxLayout()
                dot=label('●')
                dot.setStyleSheet('color:'+cfg['colors'].get(x.name,cfg['colors'][x.cat]))
                r.addWidget(dot)
                title=label(x.name[:24])
                title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
                r.addWidget(title,1)
                state=label('','meta');r.addWidget(state)
                self.labels.append((title,state))
                self.rows.addLayout(r)
            if not rows:self.rows.addWidget(label('Waiting for activity','meta'))
        for (title,state),x in zip(self.labels,rows):
            title.setText(title.fontMetrics().elidedText(x.name,Qt.ElideRight,max(90,title.width()-6)))
            title.setToolTip(x.name)
            prog=x.data.get('progress')
            if x.cat=='Infrastructure':
                from .kuma import summary
                state.setText(summary(x,now))
                continue
            state.setText(x.state+('  '+str(round(prog*100))+'%' if prog is not None else ''))
    def closeEvent(self,e):
        if not self.exiting and self.cfg['tray'] and self.tray.isVisible():
            self.hide();e.ignore();return
        self.quit()
        if not self.exiting:e.ignore()
        else:e.accept()
    def quit(self):
        if self.exiting:return
        self.exiting=True
        self.timer.stop()
        try:self.link.stop()
        except TimeoutError:
            self.exiting=False;self.timer.start();return warning(self,'Restoration still pending.')
        if self.link.restore and QMessageBox.question(self,'Restoration pending','Could not verify restoration. Exit and restore the original preset in Divoom manually?',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            self.exiting=False;self.timer.start();return
        self.live.shutdown()
        self.encoder.shutdown(wait=False,cancel_futures=True)
        self.tray.hide()
        QApplication.instance().quit()

