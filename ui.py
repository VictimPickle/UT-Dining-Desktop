"""Local, Persian desktop reservation assistant (no server-side storage)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from threading import Event
import httpx
from PySide6.QtCore import QObject, Signal, Qt, QSettings
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QFormLayout, QLineEdit, QPushButton, QComboBox, QTableWidget, QTableWidgetItem, QLabel,
    QTextEdit, QMessageBox, QInputDialog, QHeaderView, QAbstractItemView, QListWidget,
    QListWidgetItem, QSpinBox, QCheckBox, QGroupBox, QSystemTrayIcon, QMenu, QStyle)
from auth import save_credentials, forget_credentials
from client import Client
from models import WeeklyJob, PortalError, AccountChoice
from preferences import TEHRAN, week_days, day_name, short_name, TIMEOUTS, DELAYS
from watcher import Watcher, Task

MEALS = ('ناهار', 'شام')

class Bridge(QObject):
    done = Signal(object, object, object)
    log = Signal(str)
    status = Signal(str)
    notify = Signal(str)
    update = Signal(object)

class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('UT Dining Desktop v0.3'); self.resize(1020, 850)
        self.client = Client(); self.pool = ThreadPoolExecutor(max_workers=1)
        self.bridge = Bridge(); self.bridge.done.connect(self.completed)
        self.bridge.log.connect(self.log); self.bridge.status.connect(self.set_status)
        self.bridge.notify.connect(self.notify); self.bridge.update.connect(self.show_results)
        self.busy = False; self.authenticated = False; self.quitting = False; self.shutdown_done = False; self.stop = Event()
        self.settings = QSettings('UTDining', 'Desktop'); self.loading = True
        try:
            self.prefs = json.loads(self.settings.value('preferences', '{}', type=str))
            if not isinstance(self.prefs, dict): self.prefs = {}
        except (ValueError, TypeError): self.prefs = {}
        self.groups = {}; self.lists = {}; self.enabled = {}; self.panels = {}; self.days = []
        root = QWidget(); self.setCentralWidget(root); root.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        layout = QVBoxLayout(root)
        header = QLabel('رزرو هفتگی سلف مکمل دانشگاه تهران'); header.setStyleSheet('font-size: 20px; font-weight: bold;'); layout.addWidget(header)
        form = QFormLayout(); self.username = QLineEdit(); self.password = QLineEdit(); self.password.setEchoMode(QLineEdit.EchoMode.Password)
        for w in (self.username, self.password): w.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        form.addRow('نام کاربری', self.username); form.addRow('رمز عبور', self.password); layout.addLayout(form)
        row = QHBoxLayout(); self.save = QPushButton('ذخیره امن'); self.login = QPushButton('ورود / دریافت رستوران‌ها'); self.forget = QPushButton('حذف اطلاعات ورود')
        for w in (self.save, self.login, self.forget): row.addWidget(w)
        self.save.clicked.connect(self.save_login); self.login.clicked.connect(self.sign_in); self.forget.clicked.connect(self.forget_login); layout.addLayout(row)
        row = QHBoxLayout(); self.week = QComboBox(); self.week.addItem('هفته آینده','next'); self.week.addItem('هفته جاری','current'); self.wallet = QComboBox()
        for label, w in [('هفته',self.week),('کیف پول',self.wallet)]: row.addWidget(QLabel(label)); row.addWidget(w,1)
        layout.addLayout(row)
        dayrow = QHBoxLayout(); dayrow.addWidget(QLabel('روزهای دلخواه:'))
        stored_days = self.prefs.get('days', list(range(7)))
        if not isinstance(stored_days, list): stored_days = list(range(7))
        for i, d in enumerate(week_days('current')):
            cb = QCheckBox(day_name(d)); cb.setChecked(i in stored_days); self.days.append(cb); dayrow.addWidget(cb); cb.toggled.connect(self.persist)
        layout.addLayout(dayrow)
        row = QHBoxLayout()
        for name in MEALS:
            box = QGroupBox(name); col = QVBoxLayout(box); cb = QCheckBox('رزرو '+name); cb.setChecked(bool(self.prefs.get(name,{}).get('enabled',name==MEALS[0])) if isinstance(self.prefs.get(name,{}),dict) else name==MEALS[0]); self.enabled[name] = cb; col.addWidget(cb)
            lst = QListWidget(); lst.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove); lst.setDefaultDropAction(Qt.DropAction.MoveAction); self.lists[name] = lst; col.addWidget(lst)
            buttons = QHBoxLayout()
            for title, offset in [('↑ بالاتر',-1),('↓ پایین‌تر',1)]:
                b = QPushButton(title); b.clicked.connect(lambda _, n=name, delta=offset: self.move(n,delta)); buttons.addWidget(b)
            col.addLayout(buttons); row.addWidget(box); self.panels[name] = box
            lst.itemChanged.connect(self.persist); lst.model().rowsMoved.connect(self.persist); cb.toggled.connect(self.persist)
        layout.addLayout(row,2)
        layout.addWidget(QLabel('رستوران‌های موردنظر را تیک بزنید؛ ترتیب بالا به پایین، اولویت رزرو است.'))
        row = QHBoxLayout(); self.timeout = QComboBox(); self.delay = QComboBox(); self.attempts = QSpinBox(); self.attempts.setRange(1,20)
        for label,value in TIMEOUTS.items(): self.timeout.addItem(label,value)
        for label,value in DELAYS.items(): self.delay.addItem(label,value)
        self.select_value(self.week,self.prefs.get('week','next')); self.select_value(self.timeout,self.prefs.get('timeout',80)); self.select_value(self.delay,self.prefs.get('delay',5))
        value=self.prefs.get('attempts',7); self.attempts.setValue(value if isinstance(value,int) and 1<=value<=20 else 7)
        for label,w in [('انتظار پاسخ',self.timeout),('فاصله تلاش',self.delay),('تعداد تلاش',self.attempts)]: row.addWidget(QLabel(label)); row.addWidget(w)
        layout.addLayout(row)
        for w in (self.week,self.wallet,self.timeout,self.delay): w.currentIndexChanged.connect(self.persist)
        self.attempts.valueChanged.connect(self.persist)
        self.table=QTableWidget(0,5); self.table.setHorizontalHeaderLabels(['وعده','روز','رستوران','وضعیت','توضیحات']); self.table.horizontalHeader().setSectionResizeMode(4,QHeaderView.ResizeMode.Stretch); self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); layout.addWidget(self.table,3)
        row=QHBoxLayout(); self.preview=QPushButton('پیش‌نمایش'); self.now=QPushButton('رزرو اکنون'); self.wait_button=QPushButton('انتظار برای رزرو'); self.cancel=QPushButton('توقف')
        for w in (self.preview,self.now,self.wait_button,self.cancel): row.addWidget(w)
        self.preview.clicked.connect(lambda:self.start('preview')); self.now.clicked.connect(lambda:self.start('now')); self.wait_button.clicked.connect(lambda:self.start('wait')); self.cancel.clicked.connect(self.cancel_all); layout.addLayout(row)
        self.status=QLabel('ورود لازم است.'); layout.addWidget(self.status); self.logs=QTextEdit(); self.logs.setReadOnly(True); layout.addWidget(self.logs,2)
        self.tray=None
        if QSystemTrayIcon.isSystemTrayAvailable():
            icon=self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon); self.setWindowIcon(icon)
            self.tray=QSystemTrayIcon(icon,self); self.tray.setToolTip('UT Dining Desktop'); menu=QMenu(self)
            menu.addAction('نمایش برنامه',self.reveal); menu.addAction('توقف عملیات',self.cancel_all); menu.addAction('خروج کامل',self.quit_app); self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda reason:self.reveal() if reason in (QSystemTrayIcon.ActivationReason.Trigger,QSystemTrayIcon.ActivationReason.DoubleClick) else None)
            self.tray.show(); QApplication.instance().setQuitOnLastWindowClosed(False)
        self.loading=False; self.controls()

    @staticmethod
    def select_value(w,value):
        i=w.findData(value)
        if i>=0: w.setCurrentIndex(i)

    def persist(self,*_):
        if self.loading:return
        data={'week':self.week.currentData(),'timeout':self.timeout.currentData(),'delay':self.delay.currentData(),'attempts':self.attempts.value(),'days':[i for i,c in enumerate(self.days) if c.isChecked()]}
        if self.wallet.currentData() is not None: data['wallet']=self.wallet.currentData()
        elif 'wallet' in self.prefs: data['wallet']=self.prefs['wallet']
        for name,lst in self.lists.items():
            old=self.prefs.get(name,{})
            rows=[{'id':lst.item(i).data(Qt.ItemDataRole.UserRole),'checked':lst.item(i).checkState()==Qt.CheckState.Checked} for i in range(lst.count())]
            if (not self.authenticated or name not in self.groups) and isinstance(old,dict): rows=old.get('restaurants',[])
            data[name]={'enabled':self.enabled[name].isChecked(),'restaurants':rows}
        self.prefs=data; self.settings.setValue('preferences',json.dumps(data,ensure_ascii=False)); self.settings.sync()

    def move(self,name,offset):
        lst=self.lists[name]; i=lst.currentRow(); j=i+offset
        if i>=0 and 0<=j<lst.count(): lst.insertItem(j,lst.takeItem(i)); lst.setCurrentRow(j); self.persist()

    def log(self,msg):
        text=str(msg).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;'); self.logs.append(datetime.now(TEHRAN).strftime('%H:%M:%S')+'  '+text)

    def set_status(self,msg):
        self.status.setText(msg)
        if self.tray:self.tray.setToolTip('UT Dining — '+msg)

    def notify(self,msg):
        self.log(msg)
        if self.tray and QSystemTrayIcon.supportsMessages(): self.tray.showMessage('UT Dining',msg,QSystemTrayIcon.MessageIcon.Information,5000)

    def controls(self):
        free=not self.busy and not self.quitting
        for w in (self.username,self.password,self.save,self.login,self.forget): w.setEnabled(free)
        for w in (self.week,self.wallet,self.timeout,self.delay,self.attempts,self.preview,self.now,self.wait_button,*self.days,*self.panels.values()): w.setEnabled(free and self.authenticated)
        self.cancel.setEnabled(self.busy)

    def work(self,fn,callback):
        if self.busy:return
        self.busy=True; self.controls(); f=self.pool.submit(fn)
        def finish(future):
            try: value=future.result(); err=None
            except Exception as exc: value=None; err=exc
            self.bridge.done.emit(callback,value,err)
        f.add_done_callback(finish)

    def completed(self,callback,value,error):
        self.busy=False
        if self.quitting: self.shutdown(); return
        if isinstance(error,AccountChoice) and callback==self.got_catalog:
            labels=[f'{i+1}: {s}' for i,s in enumerate(error.labels)]; choice,ok=QInputDialog.getItem(self,'حساب تغذیه','حساب مورد نظر:',labels,0,False)
            if ok:self.work(lambda:(self.client.auth.choose(labels.index(choice)),self.load_catalog())[1],self.got_catalog)
        elif error:
            self.log(str(error) if isinstance(error,PortalError) else 'خطای شبکه یا برنامه: '+type(error).__name__); self.notify('عملیات کامل نشد.'); self.set_status('خطا؛ گزارش را بررسی کنید.')
        else: callback(value)
        self.controls()

    def save_login(self):
        try: save_credentials(self.username.text().strip(),self.password.text()); self.password.clear(); self.client.auth.reset(); self.authenticated=False; self.log('اطلاعات ورود در Keyring ذخیره شد.')
        except Exception: self.log('ذخیره امن ناموفق بود.')
        self.controls()

    def forget_login(self):
        try: forget_credentials(); self.client.auth.reset(); self.authenticated=False; self.username.clear(); self.password.clear(); self.log('اطلاعات ورود حذف شد.')
        except Exception: self.log('حذف اطلاعات ناموفق بود.')
        self.controls()

    def sign_in(self):
        self.authenticated=False; self.stop.clear(); self.work(lambda:(self.client.auth.begin(),self.load_catalog())[1],self.got_catalog)

    def load_catalog(self):
        groups,wallets=self.client.catalog(); found={}
        for name in MEALS:
            matches=[ident for ident,label in groups if 'مکمل' in label and name in label]
            if len(matches)==1: found[name]=(matches[0],self.client.restaurants(matches[0]))
        return found,wallets

    def got_catalog(self,value):
        found,wallets=value; self.loading=True; self.groups={}; self.wallet.clear(); self.wallet.addItem('کیف پول را انتخاب کنید',None)
        for ident,name in wallets:self.wallet.addItem(name,ident)
        self.select_value(self.wallet,self.prefs.get('wallet'))
        if len(wallets)==1:self.wallet.setCurrentIndex(1)
        for name,lst in self.lists.items():
            lst.clear()
            if name not in found: continue
            ident,rows=found[name]; self.groups[name]=ident; remaining=dict(rows)
            old=self.prefs.get(name,{}); saved=old.get('restaurants',[]) if isinstance(old,dict) else []
            ordered=[]
            if isinstance(saved,list):
                for item in saved:
                    if isinstance(item,dict) and isinstance(item.get('id'),str) and item['id'] in remaining: ordered.append((item['id'],remaining.pop(item['id']),bool(item.get('checked'))))
            ordered.extend((i,label,False) for i,label in remaining.items())
            for i,label,checked in ordered:
                item=QListWidgetItem(short_name(label)); item.setToolTip(label); item.setData(Qt.ItemDataRole.UserRole,i); item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsDragEnabled); item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked); lst.addItem(item)
        self.authenticated=bool(found); self.loading=False; self.persist(); self.set_status('رستوران‌ها دریافت شدند.' if found else 'گروه سلف مکمل یافت نشد.')

    def get_tasks(self):
        dates=week_days(self.week.currentData()); selected=tuple(d for i,d in enumerate(dates) if self.days[i].isChecked()); wallet=self.wallet.currentData(); tasks=[]
        if not selected or not wallet: self.log('روز و کیف پول را انتخاب کنید.'); return []
        for name,lst in self.lists.items():
            if not self.enabled[name].isChecked():continue
            rests=tuple((item.data(Qt.ItemDataRole.UserRole),item.text()) for i in range(lst.count()) if (item:=lst.item(i)).checkState()==Qt.CheckState.Checked)
            if not rests or name not in self.groups: self.log('برای '+name+' حداقل یک رستوران معتبر انتخاب کنید.'); return []
            plan=WeeklyJob(self.groups[name],wallet,rests,dates,self.timeout.currentData(),self.delay.currentData(),self.attempts.value()); tasks.append(Task(plan,selected,name))
        if not tasks:self.log('ناهار یا شام را انتخاب کنید.')
        return tasks

    def start(self,mode):
        tasks=self.get_tasks()
        if not tasks:return
        if mode!='preview':
            message='رزرو خودکار '+str(sum(len(t.selected) for t in tasks))+' وعده انتخابی؟\nدر زمان اجرا رزرو دستی نکنید. برنامه و اتصال را باز نگه دارید. نتیجه‌های مبهم را در سامانه بررسی کنید.'
            if QMessageBox.question(self,'تأیید رزرو',message)!=QMessageBox.StandardButton.Yes:return
        self.stop.clear(); self.persist(); self.client.http.timeout=httpx.Timeout(tasks[0].plan.timeout); self.table.setRowCount(0)
        self.set_status('بررسی وضعیت سامانه…'); worker=Watcher(self.client,self.bridge.log.emit,self.stop,update=self.bridge.update.emit,notify=self.bridge.notify.emit,status=self.bridge.status.emit)
        self.work(lambda:worker.run(tasks,wait=mode=='wait',preview=mode=='preview'),lambda results:self.finished(results,mode))

    def show_results(self,results):
        rows=[(label,day_name(day),r.restaurant or '—',r.status,r.reason) for label,items in results for day,r in items.items()]; self.table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,text in enumerate(row):self.table.setItem(i,j,QTableWidgetItem(text))

    def finished(self,results,mode):
        self.show_results(results)
        count=sum(r.status=='رزرو شده' for _,items in results for r in items.values())
        msg='پیش‌نمایش؛ هیچ رزروی ارسال نشد.' if mode=='preview' else f'پایان بررسی | {count} وعده رزرو شده؛ گزارش را بررسی کنید.'
        self.set_status(msg)
        if mode!='preview':self.notify(msg)

    def cancel_all(self):
        if self.busy:self.stop.set(); self.set_status('توقف درخواست شد؛ درخواست جاری ممکن است تکمیل شود.')

    def reveal(self):self.showNormal(); self.raise_(); self.activateWindow()

    def quit_app(self):
        if self.busy and QMessageBox.question(self,'خروج','عملیات متوقف شود و پس از پایان درخواست جاری برنامه بسته شود؟')!=QMessageBox.StandardButton.Yes:return
        self.quitting=True; self.persist(); self.stop.set(); self.controls()
        if not self.busy:self.shutdown()
        else:self.set_status('در حال توقف برای خروج…')

    def shutdown(self):
        self.shutdown_done=True
        if self.tray:self.tray.hide()
        self.pool.shutdown(wait=False); self.client.http.close(); QApplication.instance().quit()

    def closeEvent(self,event):
        if self.shutdown_done: event.accept(); return
        if self.tray and not self.quitting: event.ignore(); self.hide(); self.notify('برنامه در کنار ساعت فعال می‌ماند.'); return
        event.ignore(); self.quit_app()
