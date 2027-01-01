"""Use Studio's existing source editor. Monitor data stays in memory."""
from concurrent.futures import ThreadPoolExecutor
import json
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QComboBox,QTableWidget,
    QTableWidgetItem,QHeaderView,QDialogButtonBox,QMessageBox,QCheckBox)
from PySide6.QtCore import Qt,QTimer
from .kuma import TYPE,snapshot,validate


def monitor_settings(owner):
    editor=owner.edits['services']
    try:
        items=json.loads(editor.toPlainText())
        sources=[n for n,s in items.items() if s['type']==TYPE]
        if not sources:raise ValueError('Add an Uptime Kuma source, then enter its connection details.')
    except (ValueError,KeyError,TypeError,AttributeError) as exc:
        QMessageBox.information(owner,TYPE,str(exc) if isinstance(exc,ValueError) else 'Check the source JSON.')
        return
    dialog=QDialog(owner)
    dialog.setWindowTitle('Uptime Kuma  /  Infrastructure')
    dialog.resize(688,594)
    box=QVBoxLayout(dialog)
    pick=QComboBox()
    pick.addItems(sources)
    box.addWidget(pick)
    label=QLabel('Reading enabled monitors…')
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    box.addWidget(label)
    table=QTableWidget(0,5)
    table.setHorizontalHeaderLabels(['Show','ID','Monitor','State','Outage group'])
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    for j in (2,4):table.horizontalHeader().setSectionResizeMode(j,QHeaderView.Stretch)
    table.verticalHeader().hide()
    box.addWidget(table)
    future=QCheckBox('Include future monitors automatically when every row is selected')
    box.addWidget(future)
    box.addWidget(QLabel('Give related services the same group name. Leave blank for native groups or individual alerts.'))
    buttons=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel)
    box.addWidget(buttons)
    buttons.rejected.connect(dialog.reject)
    apply=buttons.button(QDialogButtonBox.Apply)
    pool=ThreadPoolExecutor(1,thread_name_prefix='inventory')
    timer=QTimer(dialog)
    work=None

    def load():
        nonlocal work
        apply.setEnabled(False)
        table.setRowCount(0)
        pick.setEnabled(False)
        label.setText('Reading Kuma status…')
        work=pool.submit(snapshot,items[pick.currentText()])
        timer.start(150)

    def finish():
        if not work.done():return
        timer.stop()
        pick.setEnabled(True)
        source=items[pick.currentText()]
        try:rows=work.result()
        except Exception:
            label.setText('No snapshot. Check the local route, authorization or published page. Your selection is unchanged.')
            return
        saved={i:g for g,ids in source.get('groups',{}).items() for i in ids}
        future.setChecked(source['monitors']==['*'])
        states={1:'Up',0:'Down',2:'Pending',3:'Maintenance'}
        table.setRowCount(len(rows))
        for row,(ident,sample) in enumerate(rows.items()):
            cells=['',ident,sample.title,states.get(sample.status,'Stale'),saved.get(ident,'')]
            for col,value in enumerate(cells):
                field=QTableWidgetItem(value)
                if col!=4:field.setFlags(field.flags() & ~Qt.ItemIsEditable)
                if col==0:
                    field.setFlags(field.flags()|Qt.ItemIsUserCheckable)
                    enabled=source['monitors']==['*'] or ident in source['monitors']
                    field.setCheckState(Qt.Checked if enabled else Qt.Unchecked)
                table.setItem(row,col,field)
        label.setText(f'{len(rows)} monitors   /   Maintenance is muted. Apply here, then Save settings in Connections.')
        apply.setEnabled(bool(rows))

    def save():
        alias=pick.currentText()
        src=items[alias]
        groups={}
        enabled=[]
        available=set()
        for row in range(table.rowCount()):
            ident=table.item(row,1).text()
            available.add(ident)
            if table.item(row,0).checkState()==Qt.Checked:enabled.append(ident)
            group=table.item(row,4).text().strip()
            if group:groups.setdefault(group,[]).append(ident)
        for group,monitors in src.get('groups',{}).items():
            for ident in monitors:
                if ident not in available:groups.setdefault(group,[]).append(ident)
        previously=src['monitors']
        if previously!=['*']:enabled.extend(i for i in previously if i not in available)
        if future.isChecked() and len(enabled)==len(available) and set(enabled)==available:enabled=['*']
        result=dict(src,groups=groups,monitors=enabled)
        try:validate(result)
        except ValueError as err:
            QMessageBox.information(dialog,TYPE,str(err))
            return
        items[alias]=result
        editor.setPlainText(json.dumps(items,indent=2,ensure_ascii=False))
        dialog.accept()

    timer.timeout.connect(finish)
    pick.currentTextChanged.connect(load)
    apply.clicked.connect(save)
    load()
    try:dialog.exec()
    finally:
        timer.stop()
        pool.shutdown(wait=False,cancel_futures=True)

