from PySide6.QtWidgets import *
from PySide6.QtCore import Qt
from .config import *
from .sources import protect,home_key
from .ai import register
import copy
def label(s,kind=''):
    w=QLabel(s)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(kind)
    return w
def button(text,callback,kind=''):
    w=QPushButton(text)
    w.setObjectName(kind)
    w.setCursor(Qt.PointingHandCursor)
    w.clicked.connect(lambda:callback())
    return w
def combo(entries,current,fn):
    w=QComboBox()
    w.addItems(entries)
    w.setCurrentText(str(current))
    w.currentTextChanged.connect(fn)
    return w
def box(parent=None,way=QVBoxLayout):
    w=QFrame()
    w.setObjectName('card')
    l=way(w)
    l.setContentsMargins(16,14,16,14)
    l.setSpacing(10)
    if parent is not None:parent.addWidget(w)
    return l
def warning(window,message):
    QMessageBox.information(window,'Times Gate Studio',message)
class Settings(QDialog):
    def __init__(self,parent,section):
        super().__init__(parent)
        self.setWindowTitle(section+'   /   Times Gate Studio')
        self.resize(760,690)
        self.cfg=copy.deepcopy(parent.cfg)
        cfg=self.cfg
        self.master=QVBoxLayout(self)
        self.master.addWidget(label(section,'headline'))
        tabs=QTabWidget()
        self.master.addWidget(tabs)
        self.pages={}
        self.edits={}
        def page(name):
            body=QWidget()
            layout=QVBoxLayout(body)
            scroll=QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(body)
            tabs.addTab(scroll,name)
            self.pages[name]=layout
            return layout
        def group(page,title):
            outer=box(page)
            outer.addWidget(label(title,'section'))
            form=QFormLayout()
            form.setRowWrapPolicy(QFormLayout.WrapLongRows)
            form.setSpacing(10)
            outer.addLayout(form)
            return form
        def flag(f,title,k,obj=cfg):
            w=QCheckBox(title)
            w.setChecked(obj.get(k,False))
            w.toggled.connect(lambda val:obj.update({k:val}))
            f.addRow(w)
        def spin(f,title,k,lo=0,hi=100,obj=cfg):
            w=QSpinBox()
            w.setRange(lo,hi)
            w.setValue(obj[k])
            w.valueChanged.connect(lambda v:obj.update({k:v}))
            f.addRow(title,w)
        def color(f,title,k,obj):
            w=button(obj[k],lambda:pick())
            def paint():
                w.setStyleSheet('border-left:6px solid '+obj[k]+';text-align:left;')
                w.setText(obj[k])
            def pick():
                col=QColorDialog.getColor(QColor(obj[k]),self)
                if col.isValid():
                    obj[k]=col.name()
                    paint()
            paint()
            f.addRow(title,w)
        def edit(p,key,tip):
            p.addWidget(label(tip))
            field=QPlainTextEdit(json.dumps(cfg[key],indent=2,ensure_ascii=False))
            field.setMinimumHeight(92)
            p.addWidget(field,1)
            self.edits[key]=field
        if section=='Allocation':
            p=page('Rules')
            f=group(p,'Protected screens')
            flag(f,'Automatic layout','automatic')
            spin(f,'Print floor', 'print_min',1,3)
            spin(f,'Game floor','protect',2,4)
            flag(f,'Do not disturb • mute ordinary notices','dnd')
            from .planner import pin_options
            choices=['']+list(CATS)+pin_options(cfg)
            f.addRow(label('Category follows its rotation. Category:widget fixes one view.'))
            for i in range(5):
                row=QHBoxLayout()
                for key in ['pins','manual']:
                    row.addWidget(combo(choices,cfg[key][i],lambda v,k=key,j=i:cfg[k].__setitem__(j,v)))
                f.addRow('Auto / manual    '+str(i+1),row)
            f=group(p,'Demand and priority   /   0 follows current activity')
            for cat in CATS:
                row=QHBoxLayout()
                cfg['priority'].setdefault(cat,0)
                for key,lo,hi in [('requests',1,5),('priority',0,4)]:
                    w=QSpinBox()
                    w.setRange(lo,hi)
                    w.setValue(cfg[key][cat])
                    w.valueChanged.connect(lambda v,k=key,c=cat:cfg[k].__setitem__(c,v))
                    row.addWidget(w)
                f.addRow(cat,row)
            p=page('Timers')
            f=group(p,'Transitions in seconds')
            for k in cfg['timing']:spin(f,k.capitalize(),k,1,86400,cfg['timing'])
            spin(f,'Reminder lead (min)','reminder',1,1440)
            spin(f,'Sustained overload (s)','sustained',1,600)
            for k in cfg['alerts']:spin(f,k,k,1,125,cfg['alerts'])
        elif section=='Appearance':
            p=page('Display')
            f=group(p,'Panel output')
            f.addRow('Theme',combo(['Ion','Quiet','Grid'],cfg['theme'],lambda v:cfg.update(theme=v)))
            for k,lo,hi in [('brightness',1,100),('light',0,100),('intensity',0,100),('fps',1,12),('interval',12,60)]:
                spin(f,{'brightness':'LCD brightness','light':'RGB level','intensity':'Animation strength','fps':'Preview FPS','interval':'LCD refresh (12 s minimum)'}[k],k,lo,hi)
            flag(f,'Follow activity color','rgb')
            flag(f,'Allow printer lighting during games','interrupt')
            flag(f,'Dim on schedule','night')
            for k in ['start','end']:spin(f,k.capitalize()+' hour',k,0,23)
            spin(f,'Night brightness','dim',1,100)
            p=page('Familiars')
            from .familiars import catalog,CUSTOM
            from .runtime import PRINT_TYPES
            choices=['']+list(catalog())
            info=label('Assign a character by source name. A blank choice uses the standard HUD. Use a host alias in the editor for unnamed printers.')
            info.setWordWrap(True)
            p.addWidget(info)
            f=group(p,'Printer portraits')
            flag(f,'Show ready printers','familiar_idle')
            f.addRow('Familiar frames/s',combo(['4','8','12'],cfg['familiar_fps'],lambda v:cfg.update(familiar_fps=int(v))))
            flag(f,'Send Familiar GIFs in live mode','familiar_live')
            names=list(dict.fromkeys([*cfg['familiars'],*[k for k,s in cfg['services'].items() if s.get('type') in PRINT_TYPES]]))
            from .familiars import identity
            for printer in names:
                cur=identity(printer,cfg)
                f.addRow(printer,combo(choices+([cur] if cur not in choices else []),cur,
                                        lambda value,name=printer:self.set_cast(name,value)))
            edit(p,'familiars','Printer or hostname   /   Character pack ID')
            tip=label('Additional packs: '+str(CUSTOM)+'   ·   Restart after installing. Save and preview before connecting output.')
            tip.setWordWrap(True)
            p.addWidget(tip)
            p=page('Palette')
            f=group(p,'Identity colors')
            color(f,'Accent','accent',cfg)
            for k in cfg['colors']:color(f,k,k,cfg['colors'])
            p=page('Widgets')
            edit(p,'widgets','Idle order   /   Clock, Weather, Calendar, Tasks, Date, Pixels or your own label')
            edit(p,'profile','Personal text widgets   /   { "Build": "Rev 4" }')
            edit(p,'game_widgets','Per-game order   /   { "Diablo IV": ["Session","Loads","CPU","GPU"] }')
            edit(p,'game_colors','Per-game color   /   { "Diablo IV": "#BC68FF" }')
        elif section=='Detection':
            p=page('Categories')
            f=group(p,'Activity sources')
            for c in CATS:flag(f,c,c,cfg['enabled'])
            flag(f,'Check foreground and system idle','read_desktop')
            flag(f,'Read Libre Hardware Monitor WMI','libre')
            flag(f,'Allow task titles and project labels','show_titles')
            p=page('Games')
            edit(p,'games','Game name to executable. Separate alternate executables with |')
            p=page('Creative & office')
            edit(p,'apps','Creative apps')
            edit(p,'office','Productivity apps')
            p=page('AI')
            cfg.setdefault('agents',{'Codex':'Codex.exe','ChatGPT':'ChatGPT.exe','Claude':'Claude.exe'})
            edit(p,'agents','Foreground AI apps. Lifecycle uses hooks or the optional extension.')
            p.addWidget(button('Register local browser host…',self.browser))
        elif section=='Connections':
            p=page('Sources')
            info=label('Enable a source with "enabled": true. Use LAN addresses without passwords. Keys are encrypted separately. Home Assistant entities at the same URL share one key. See SETUP.md for the available fields.')
            info.setWordWrap(True)
            p.addWidget(info)
            self.source=QComboBox()
            self.source.addItems(TYPES)
            line=QHBoxLayout()
            line.addWidget(self.source)
            line.addWidget(button('Add example',self.add_source))
            line.addWidget(button('Store access key…',self.credential))
            line.addWidget(button('Kuma monitors…',self.kuma_selection))
            p.addLayout(line)
            edit(p,'services','Read-only integrations   /   JSON')
            if cfg['services']:
                toggles=QGridLayout()
                for index,(source_name,src) in enumerate(cfg['services'].items()):
                    mark=QCheckBox(source_name)
                    mark.setToolTip('Update this source in the editor')
                    mark.setChecked(src.get('enabled',False))
                    mark.clicked.connect(lambda checked,n=source_name:self.enable_source(n,checked))
                    toggles.addWidget(mark,index//3,index%3)
                p.addLayout(toggles)
            edit(p,'emergency','Safety overrides   /   ["source:Smoke alarm"] only for configured safety entities')
        else:
            p=page('Windows')
            f=group(p,'Desktop preferences')
            flag(f,'Launch in tray at sign-in','startup')
            flag(f,'Keep running in tray on close','tray')
            p.addWidget(label('Starts in preview. Physical output requires an explicit connection.'))
            p.addStretch()
        row=QHBoxLayout()
        row.addStretch()
        row.addWidget(button('Cancel',self.reject))
        row.addWidget(button('Save settings',self.submit,'primary'))
        self.master.addLayout(row)
    def set_cast(self,name,value):
        field=self.edits['familiars']
        try:
            mapping=json.loads(field.toPlainText())
            mapping[name]=value
            field.setPlainText(json.dumps(mapping,indent=2,ensure_ascii=False))
        except Exception:warning(self,'Check the Familiar assignments.')
    def submit(self):
        try:
            for k,w in self.edits.items():self.cfg[k]=json.loads(w.toPlainText())
            check(self.cfg)
            if self.cfg['startup']!=self.parent().cfg['startup']:startup(self.cfg['startup'])
            persist(self.cfg)
            self.accept()
        except Exception:warning(self,'Check configuration JSON, allowed options and writable settings folder. Use the key dialog for tokens.')
    def browser(self):
        val,ok=QInputDialog.getText(self,'Browser integration','Unpacked extension ID · Chrome or Edge')
        if ok:
            try:register(val.strip());warning(self,'Native messaging registered for this account.')
            except Exception:warning(self,'Use the portable build and a valid extension ID.')
    def kuma_selection(self):
        from .kuma_ui import monitor_settings
        monitor_settings(self)
    def credential(self):
        try:
            names=list(json.loads(self.edits['services'].toPlainText()))+['Inventory']
            name,ok=QInputDialog.getItem(self,'Store credential','Alias',names,0,False)
            if not ok or not re.fullmatch('[A-Za-z0-9 ._-]{1,44}',name):return
            token,ok=QInputDialog.getText(self,'Windows DPAPI','Key or access token for '+name,QLineEdit.Password)
            if ok and token:
                source=json.loads(self.edits['services'].toPlainText()).get(name,{})
                if source.get('type')=='Uptime Kuma':
                    if source.get('mode')!='metrics':return warning(self,'This route uses no metrics key.')
                    name='_kuma_'+home_key(source['url'])
                if source.get('type') in ('Home Assistant','HA Calendar','HA Weather','HA Bambu','Frigate snapshot'):
                    name=home_key(source['url'])
                protect(name,token.strip())
        except Exception:warning(self,'Check service aliases and Windows account.')
    def enable_source(self,name,checked):
        field=self.edits['services']
        try:
            items=json.loads(field.toPlainText())
            items[name]['enabled']=checked
            field.setPlainText(json.dumps(items,indent=2,ensure_ascii=False))
        except Exception:warning(self,'Check the source name and JSON.')
    def add_source(self):
        w=self.edits['services']
        try:
            rows=json.loads(w.toPlainText())
            t=self.source.currentText()
            sample=dict(type=t,enabled=False,period=5,url='http://127.0.0.1:7125')
            if t in PERSONAL_TYPES:sample.update(period=60)
            if t=='Frigate snapshot':
                from .frigate import sample as camera_template
                sample=camera_template(rows)
            if t=='Uptime Kuma':sample.update(mode='metrics',url='http://127.0.0.1:3001',period=60,monitors=['*'],groups={},muted=[])
            if t=='SDCP':sample.update(url='ws://192.168.0.100:3030/websocket',period=15)
            if t=='Bambuddy':sample.update(id=1,period=8)
            if t=='HA Bambu':
                from .bambu_ha import template
                sample=template(rows)
            if t in ('HA Bambu','Bambuddy') and not any(s['type']==t for s in rows.values()):
                from .familiars import BAMBU
                if BAMBU not in rows:
                    rows[BAMBU]=sample
                    w.setPlainText(json.dumps(rows,indent=2))
                    return
            if t=='HA Weather':sample.update(entity='weather.home',url='http://127.0.0.1:8123',period=600)
            if t in ('Home Assistant','HA Calendar'):sample.update(entity='binary_sensor.door' if t=='Home Assistant' else 'calendar.personal',url='http://127.0.0.1:8123')
            if t in ('Calendar','Tasks','TickTick','Weather'):
                sample.pop('url')
                if t=='Weather':sample.update(lat=0,lon=0,period=900)
                elif t=='TickTick':sample.update(project='YOUR_PROJECT')
                else:sample.update(file='C:/Data/'+t+'.json')
            rows[t+' '+str(len(rows)+1)]=sample
            w.setPlainText(json.dumps(rows,indent=2))
        except Exception:warning(self,'Enter a JSON object first.')

