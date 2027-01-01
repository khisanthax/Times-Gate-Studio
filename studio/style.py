SHEET="""
QWidget { color:#e6ecf6; font: 14px 'Segoe UI'; }
QMainWindow,QDialog,#body,QScrollArea,QTabWidget::pane { background:#0c1019; border:none }
QScrollArea>QWidget>QWidget {background:#0c1019}
QFrame#rail { background:#101521; border-right:1px solid #242d40 }
QFrame#card {background:#151c2a;border:1px solid #293347;border-radius:13px}
QFrame#deck {background:#080b12;border:1px solid #344157;border-radius:20px}
QLabel { background:transparent;border:none; }
#section { font-size:16px;font-weight:650; }
#headline {font-size:26px;font-weight:700;letter-spacing:-.6px}
#brand{font-size:18px;font-weight:700;letter-spacing:-.3px}
#meta{color:#94a5c0;font-size:12px}
#micro{color:#879ab9;font-weight:650;font-size:11px;letter-spacing:1.4px}
#link{font-size:12px;font-weight:600;color:#6aedcf;background:#112c2c;padding:6px 12px;border:1px solid #215051;border-radius:12px}
#sim{font-size:12px;font-weight:600;color:#d1afff;background:#2b2041;padding:6px 12px;border-radius:12px}
QPushButton,QComboBox,QSpinBox,QLineEdit,QPlainTextEdit{background:#1b2434;border:1px solid #324056;border-radius:7px;padding:8px 12px;selection-background-color:#18655e}
QPlainTextEdit{font:13px Consolas;padding:12px}
QPushButton:hover,QComboBox:hover{background:#263349;border-color:#566982}
QPushButton:disabled{color:#697992}
QPushButton#primary{background:#4be6ce;color:#082427;border:none;font-weight:650;padding:10px 17px}
QPushButton#primary:hover{background:#90f9e4}
QPushButton#nav{border:none;background:transparent;text-align:left;color:#a4b2ca;padding:11px 13px;font-weight:500}
QPushButton#nav:hover{color:white;background:#181f2c}
QPushButton#nav:checked{background:#153438;color:#6df1d9;font-weight:650}
QPushButton#small{font-size:12px;padding:6px 10px}
QComboBox::drop-down{border:0;width:22px}
QComboBox QAbstractItemView,QMenu{background:#182032;color:white;selection-background-color:#27524e;padding:5px}
QTabBar::tab{background:#151d2a;padding:10px 16px;color:#aabcce}
QTabBar::tab:selected{border-bottom:2px solid #45e5c8;color:white}
QCheckBox{spacing:9px;padding:3px}
QSlider::groove:horizontal{height:4px;background:#2d394d;border-radius:2px}
QSlider::sub-page:horizontal{background:#4be6ce}
QSlider::handle:horizontal{background:white;border-radius:6px;margin:-4px 0;width:12px}
QScrollBar:vertical{width:8px;background:#10151d}
QScrollBar::handle:vertical{background:#354155;border-radius:4px;min-height:22px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QScrollBar::add-page,QScrollBar::sub-page{background:none}
QToolTip{background:#202d3f;color:white;border:1px solid #495d76}
"""

