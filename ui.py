"""Persian desktop interface for a fixed-week priority reservation plan."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import threading
import httpx
from PySide6.QtCore import QObject, Signal, QTimer, Qt, QTime
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLineEdit, QPushButton, QComboBox, QTableWidget, QTableWidgetItem, QLabel, QTextEdit,
    QTimeEdit, QMessageBox, QInputDialog, QHeaderView, QAbstractItemView, QListWidget,
    QListWidgetItem, QSpinBox)
from auth import save_credentials, forget_credentials
from client import Client
from models import WeeklyJob, PortalError, AccountChoice
from priority import WeeklyScheduler
from preferences import TEHRAN, today, week_days, day_name, short_name, TIMEOUTS, DELAYS

class Bridge(QObject):
    done = Signal(object, object, object)
    log = Signal(str)

class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('UT Dining Desktop | رزرو هفتگی'); self.resize(1000, 800)
        self.client = Client(); self.pool = ThreadPoolExecutor(max_workers=1)
        self.bridge = Bridge(); self.bridge.done.connect(self.completed); self.bridge.log.connect(self.log)
        self.busy = False; self.authenticated = False; self.pending = None; self.stop = threading.Event()
        root = QWidget(); self.setCentralWidget(root); root.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        layout = QVBoxLayout(root)
        intro = QLabel('رزرو هفتگی سلف مکمل دانشگاه تهران'); intro.setStyleSheet('font-size: 20px; font-weight: bold;'); layout.addWidget(intro)
        form = QFormLayout(); self.username = QLineEdit(); self.password = QLineEdit(); self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.username.setLayoutDirection(Qt.LayoutDirection.LeftToRight); self.password.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        form.addRow('نام کاربری', self.username); form.addRow('رمز عبور', self.password); layout.addLayout(form)
        row = QHBoxLayout(); self.save = QPushButton('ذخیره امن'); self.login = QPushButton('ورود به سامانه'); self.forget = QPushButton('حذف اطلاعات ورود')
        for w in (self.save,self.login,self.forget): row.addWidget(w)
        layout.addLayout(row); self.save.clicked.connect(self.save_login); self.login.clicked.connect(self.sign_in); self.forget.clicked.connect(self.forget_login)
        row = QHBoxLayout(); self.group = QComboBox(); self.wallet = QComboBox(); self.week = QComboBox()
        self.week.addItem('هفته آینده','next'); self.week.addItem('هفته جاری','current')
        for label,w in [('وعده',self.group),('کیف پول',self.wallet),('هفته',self.week)]: row.addWidget(QLabel(label)); row.addWidget(w,1)
        layout.addLayout(row)
        self.group.currentIndexChanged.connect(self.group_changed); self.week.currentIndexChanged.connect(self.reset_table)
        row=QHBoxLayout(); self.restaurants=QListWidget(); self.restaurants.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.restaurants.setDefaultDropAction(Qt.DropAction.MoveAction); row.addWidget(self.restaurants,3)
        buttons=QVBoxLayout(); buttons.addWidget(QLabel('رستوران‌های دلخواه را تیک بزنید.\nترتیب بالا به پایین، اولویت رزرو است.'))
        self.up=QPushButton('↑ اولویت بالاتر'); self.down=QPushButton('↓ اولویت پایین‌تر'); self.reload=QPushButton('دریافت رستوران‌ها')
        self.up.clicked.connect(lambda:self.move(-1)); self.down.clicked.connect(lambda:self.move(1)); self.reload.clicked.connect(self.group_changed)
        for w in (self.up,self.down,self.reload): buttons.addWidget(w)
        row.addLayout(buttons,2); layout.addLayout(row,2)
        row=QHBoxLayout(); self.timeout=QComboBox(); self.delay=QComboBox(); self.attempts=QSpinBox(); self.attempts.setRange(1,20); self.attempts.setValue(7)
        for label,value in TIMEOUTS.items(): self.timeout.addItem(label,value)
        for label,value in DELAYS.items(): self.delay.addItem(label,value)
        self.timeout.setCurrentText('صبور'); self.delay.setCurrentText('سریع')
        for label,w in [('انتظار پاسخ سایت',self.timeout),('فاصله تلاش مجدد',self.delay),('تعداد تلاش',self.attempts)]: row.addWidget(QLabel(label));row.addWidget(w)
        layout.addLayout(row)
        self.table=QTableWidget(7,4); self.table.setHorizontalHeaderLabels(['روز','رستوران','وضعیت','توضیحات']); self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);layout.addWidget(self.table,3)
        row=QHBoxLayout(); self.schedule_day=QComboBox(); self.schedule_time=QTimeEdit(QTime(datetime.now(TEHRAN).hour,datetime.now(TEHRAN).minute)); self.schedule_time.setDisplayFormat('HH:mm:ss')
        self.queue=QPushButton('زمان‌بندی');self.now=QPushButton('رزرو هفته');self.preview=QPushButton('پیش‌نمایش');self.cancel=QPushButton('توقف / لغو صف')
        row.addWidget(QLabel('زمان اجرا (تهران)')); row.addWidget(self.schedule_day);row.addWidget(self.schedule_time)
        for w in (self.preview,self.queue,self.now,self.cancel):row.addWidget(w)
        self.preview.clicked.connect(self.preview_plan);self.queue.clicked.connect(lambda:self.enqueue(False));self.now.clicked.connect(lambda:self.enqueue(True));self.cancel.clicked.connect(self.cancel_all);layout.addLayout(row)
        self.status=QLabel('ورود لازم است.');layout.addWidget(self.status);self.logs=QTextEdit();self.logs.setReadOnly(True);layout.addWidget(self.logs,2)
        self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.start(500)
        self.reset_table();self.refresh_schedule_days();self.controls()
    def log(self,msg):
        self.logs.append(datetime.now(TEHRAN).strftime('%H:%M:%S')+'  '+str(msg).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;'))
    def controls(self):
        free=not self.busy and self.pending is None
        for w in (self.save,self.login,self.forget):w.setEnabled(free)
        for w in (self.group,self.wallet,self.week,self.restaurants,self.up,self.down,self.reload,self.timeout,self.delay,self.attempts,self.schedule_day,self.schedule_time,self.queue,self.now,self.preview):
            w.setEnabled(free and self.authenticated)
        self.cancel.setEnabled(self.busy or self.pending is not None)
    def work(self,fn,callback=None):
        if self.busy:return
        self.busy=True;self.controls();future=self.pool.submit(fn)
        def finish(f):
            try: value=f.result();error=None
            except Exception as e:value=None;error=e
            self.bridge.done.emit(callback,value,error)
        future.add_done_callback(finish)
    def completed(self,callback,value,error):
        self.busy=False
        if isinstance(error,AccountChoice) and callback==self.got_catalog:
            labels=[f'{i+1}: {s}' for i,s in enumerate(error.labels)]
            choice,ok=QInputDialog.getItem(self,'حساب تغذیه','حساب مورد نظر:',labels,0,False)
            if ok:self.work(lambda:(self.client.auth.choose(labels.index(choice)),self.client.catalog())[1],self.got_catalog)
        elif error:
            self.log(str(error) if isinstance(error,PortalError) else 'خطای شبکه یا برنامه: '+type(error).__name__)
            self.status.setText('عملیات کامل نشد؛ وضعیت سایت را بررسی کنید.')
        elif callback:callback(value)
        self.controls()
    def save_login(self):
        try:save_credentials(self.username.text().strip(),self.password.text());self.client.auth.reset();self.authenticated=False;self.password.clear();self.log('اطلاعات در Keyring ذخیره شد.')
        except Exception:self.log('ذخیره امن اطلاعات ناموفق بود.')
        self.controls()
    def forget_login(self):
        try:forget_credentials();self.client.auth.reset();self.authenticated=False;self.username.clear();self.password.clear();self.log('اطلاعات ورود حذف شد.')
        except Exception:self.log('حذف اطلاعات ناموفق بود.')
        self.controls()
    def sign_in(self):
        self.authenticated=False;self.work(lambda:(self.client.auth.begin(),self.client.catalog())[1],self.got_catalog)
    def got_catalog(self,value):
        groups,wallets=value; self.authenticated=True
        self.group.blockSignals(True);self.group.clear()
        for ident,name in groups:
            if 'مکمل' in name and ('ناهار' in name or 'شام' in name):self.group.addItem('ناهار' if 'ناهار' in name else 'شام',ident)
        self.group.blockSignals(False);self.wallet.clear();self.wallet.addItem('کیف پول را انتخاب کنید',None)
        for ident,name in wallets:self.wallet.addItem(name,ident)
        if len(wallets)==1:self.wallet.setCurrentIndex(1)
        self.status.setText('وارد شدید. رستوران‌ها را انتخاب کنید.');self.group_changed()
    def group_changed(self,*_):
        if self.busy:return
        self.restaurants.clear();g=self.group.currentData()
        if g is not None:self.work(lambda:self.client.restaurants(g),self.show_restaurants)
    def show_restaurants(self,rows):
        self.restaurants.clear()
        for ident,label in rows:
            item=QListWidgetItem(short_name(label));item.setData(Qt.ItemDataRole.UserRole,ident);item.setToolTip(label)
            item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsDragEnabled);item.setCheckState(Qt.CheckState.Unchecked);self.restaurants.addItem(item)
    def move(self,offset):
        i=self.restaurants.currentRow();j=i+offset
        if i>=0 and 0<=j<self.restaurants.count():self.restaurants.insertItem(j,self.restaurants.takeItem(i));self.restaurants.setCurrentRow(j)
    def refresh_schedule_days(self):
        previous=self.schedule_day.currentData();self.schedule_day.clear()
        for i in range(7):
            day=today()+timedelta(days=i);self.schedule_day.addItem(day_name(day)+(' (امروز)' if i==0 else ''),day)
        index=self.schedule_day.findData(previous)
        if index>=0:self.schedule_day.setCurrentIndex(index)
    def reset_table(self,*_):
        for i,day in enumerate(week_days(self.week.currentData())):
            for j,text in enumerate((day_name(day),'—','در انتظار','')):self.table.setItem(i,j,QTableWidgetItem(text))
    def get_plan(self):
        rests=tuple((item.data(Qt.ItemDataRole.UserRole),item.text()) for i in range(self.restaurants.count()) if (item:=self.restaurants.item(i)).checkState()==Qt.CheckState.Checked)
        g,w=self.group.currentData(),self.wallet.currentData()
        if not g or not w or not rests:self.log('وعده، کیف پول و حداقل یک رستوران انتخاب کنید.');return
        return WeeklyJob(g,w,rests,week_days(self.week.currentData()),self.timeout.currentData(),self.delay.currentData(),self.attempts.value())
    def preview_plan(self):
        plan=self.get_plan()
        if plan is None:return
        self.stop.clear();self.client.http.timeout=httpx.Timeout(plan.timeout);self.reset_table()
        self.work(lambda:WeeklyScheduler(self.client,self.bridge.log.emit,self.stop).preview(plan),self.show_preview)
    def show_preview(self,results):
        self.show_results(results)
        self.status.setText('پیش‌نمایش؛ هیچ رزروی ارسال نشده است. ظرفیت و اعتبار ممکن است تغییر کنند.')
    def enqueue(self,now):
        plan=self.get_plan()
        if plan is None:return
        rests=plan.restaurants
        when=datetime.now(TEHRAN).timestamp()
        if not now:
            day=self.schedule_day.currentData();t=self.schedule_time.time()
            when=datetime(day.year,day.month,day.day,t.hour(),t.minute(),t.second(),tzinfo=TEHRAN).timestamp()
            if when<=datetime.now(TEHRAN).timestamp():self.log('زمان آینده انتخاب کنید.');return
            if datetime.fromtimestamp(when,TEHRAN).date()>plan.dates[-1]:self.log('زمان اجرا پس از هفته انتخابی است.');return
        msg='رزرو خودکار حداکثر یک وعده در هر روز با اولویت:\n'+' ← '.join(label for _,label in rests)+'\nکیف پول: '+self.wallet.currentText()+'\nرزروهای قبلی در رستوران‌های دیگر را قبل از شروع بررسی کنید. در زمان اجرا رزرو دستی نکنید. برنامه را باز نگه دارید.'
        if QMessageBox.question(self,'تأیید رزرو',msg)!=QMessageBox.StandardButton.Yes:return
        self.pending=(when,plan);self.status.setText('در صف اجرا');self.reset_table();self.controls();self.tick()
    def tick(self):
        if self.busy or self.pending is None or self.pending[0]>datetime.now(TEHRAN).timestamp():return
        _,plan=self.pending;self.pending=None;self.stop.clear();self.client.http.timeout=httpx.Timeout(plan.timeout);self.status.setText('رزرو در حال اجرا…')
        self.work(lambda:WeeklyScheduler(self.client,self.bridge.log.emit,self.stop).run(plan),self.show_results)
    def show_results(self,results):
        for i,(day,result) in enumerate(results.items()):
            for j,text in enumerate((day_name(day),result.restaurant or '—',result.status,result.reason)):self.table.setItem(i,j,QTableWidgetItem(text))
        self.status.setText(f'پایان عملیات | {sum(r.status=="رزرو شده" for r in results.values())} روز رزرو شده')
    def cancel_all(self):
        self.pending=None;self.stop.set();self.status.setText('توقف درخواست شد؛ درخواست جاری ممکن است تکمیل شود.');self.controls()
    def closeEvent(self,event):
        if self.busy:self.cancel_all();event.ignore();return
        self.pool.shutdown(wait=False);self.client.http.close();event.accept()
