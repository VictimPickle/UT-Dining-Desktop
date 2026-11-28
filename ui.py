from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import threading
from PySide6.QtCore import QObject, Signal, QTimer, QDateTime, Qt
from PySide6.QtWidgets import (QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,QPushButton,QComboBox,QTableWidget,QTableWidgetItem,QLabel,QTextEdit,QDateTimeEdit,QMessageBox,QInputDialog,QHeaderView,QAbstractItemView)
from auth import save_credentials, forget_credentials
from client import Client
from models import Job, PortalError, AccountChoice
from scheduler import Scheduler

class Bridge(QObject):
    done=Signal(object,object,object)
    log=Signal(str)

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('UT Dining • Reservation assistant'); self.resize(1050,760)
        self.client=Client(); self.pool=ThreadPoolExecutor(max_workers=1); self.bridge=Bridge(); self.bridge.done.connect(self.completed); self.bridge.log.connect(self.log)
        self.busy=False; self.stop=threading.Event(); self.jobs=[]; self.meals=[]; self.loaded_context=None; self.authenticated=False
        root=QWidget(); self.setCentralWidget(root); layout=QVBoxLayout(root)
        intro=QLabel('University of Tehran dining  |  80 s timeout • 5 s minimum delay • 7 attempts'); intro.setStyleSheet('font-size: 17px; font-weight: bold;');layout.addWidget(intro)
        form=QFormLayout(); self.username=QLineEdit(); self.password=QLineEdit();self.password.setEchoMode(QLineEdit.EchoMode.Password);form.addRow('University username',self.username);form.addRow('Password',self.password);layout.addLayout(form)
        row=QHBoxLayout();self.save=QPushButton('Save to OS keyring');self.login=QPushButton('Sign in / load groups');self.forget=QPushButton('Forget credentials');row.addWidget(self.save);row.addWidget(self.login);row.addWidget(self.forget);layout.addLayout(row)
        self.save.clicked.connect(self.save_login);self.login.clicked.connect(self.sign_in);self.forget.clicked.connect(self.forget_login)
        row=QHBoxLayout();self.group=QComboBox();self.rest=QComboBox();self.wallet=QComboBox();self.week=QComboBox();self.week.addItem('Current week','current');self.week.addItem('Next week','next');self.load=QPushButton('Load menu');
        for label,w in [('Group',self.group),('Restaurant',self.rest),('Wallet',self.wallet),('Week',self.week)]: row.addWidget(QLabel(label));row.addWidget(w,1)
        row.addWidget(self.load);layout.addLayout(row);self.group.currentIndexChanged.connect(self.group_changed);self.rest.currentIndexChanged.connect(self.invalidate);self.week.currentIndexChanged.connect(self.invalidate);self.wallet.currentIndexChanged.connect(self.invalidate);self.load.clicked.connect(self.load_menu)
        self.balance=QLabel('Sign in to load available dining groups.');layout.addWidget(self.balance)
        self.table=QTableWidget(0,6);self.table.setHorizontalHeaderLabels(['Date (Gregorian)','Meal slot','Food / offer','Price (IRR)','State','Select']);self.table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch);self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);layout.addWidget(self.table,3)
        row=QHBoxLayout();self.when=QDateTimeEdit(QDateTime.currentDateTime());self.when.setCalendarPopup(True);self.when.setDisplayFormat('yyyy-MM-dd HH:mm:ss');self.queue=QPushButton('Schedule selected');self.now=QPushButton('Reserve selected now');self.cancel=QPushButton('Stop / clear queue');row.addWidget(QLabel('Local computer time'));row.addWidget(self.when);row.addWidget(self.queue);row.addWidget(self.now);row.addWidget(self.cancel);layout.addLayout(row);self.queue.clicked.connect(lambda:self.enqueue(False));self.now.clicked.connect(lambda:self.enqueue(True));self.cancel.clicked.connect(self.cancel_all)
        self.queue_label=QLabel('Queue: empty');layout.addWidget(self.queue_label);self.logs=QTextEdit();self.logs.setReadOnly(True);layout.addWidget(self.logs,2)
        self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.start(1000);self.controls();self.log('Ready. Save credentials or sign in with credentials already in your OS vault.')
    def log(self,msg): self.logs.append(datetime.now().strftime('%H:%M:%S')+'  '+str(msg).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;'))
    def controls(self):
        for w in (self.save,self.login,self.forget):w.setEnabled(not self.busy and not self.jobs)
        for w in (self.group,self.rest,self.wallet,self.week,self.load):w.setEnabled(not self.busy and self.authenticated)
        for w in (self.queue,self.now):w.setEnabled(not self.busy and self.loaded_context is not None)
    def work(self,fn,callback=None):
        if self.busy:return
        self.busy=True;self.controls()
        future=self.pool.submit(fn)
        def finish(f):
            try: value=f.result();error=None
            except Exception as e:value=None;error=e
            self.bridge.done.emit(callback,value,error)
        future.add_done_callback(finish)
    def completed(self,callback,value,error):
        self.busy=False
        if isinstance(error,AccountChoice):
            options=error.labels
            labels=[f'{i+1}: {s}' for i,s in enumerate(options)]
            choice,ok=QInputDialog.getItem(self,'Dining account','Choose your intended dining account:',labels,0,False)
            if ok:self.work(lambda:(self.client.auth.choose(labels.index(choice)),self.client.catalog())[1],self.got_catalog)
            else:self.log('Account selection cancelled.')
        elif error:
            self.log(str(error) if isinstance(error,PortalError) else 'Unexpected local or network error ('+type(error).__name__+'). Check configuration.')
            if self.jobs: self.jobs.clear(); self.update_queue(); self.log('Remaining queue cleared for safety.')
        elif callback: callback(value)
        self.controls()
    def save_login(self):
        u,p=self.username.text().strip(),self.password.text()
        try:save_credentials(u,p);self.client.auth.reset();self.authenticated=False;self.invalidate();self.password.clear();self.log('Credentials saved in OS keyring. Sign in again.')
        except Exception as e:self.log(str(e) if isinstance(e,PortalError) else 'Credential vault could not save credentials.')
        self.controls()
    def forget_login(self):
        try:forget_credentials();self.client.auth.reset();self.authenticated=False;self.username.clear();self.password.clear();self.invalidate();self.log('Local stored credentials removed.')
        except Exception:self.log('Credential vault operation failed.')
        self.controls()
    def sign_in(self):
        self.invalidate();self.work(lambda:(self.client.auth.begin(),self.client.catalog())[1],self.got_catalog)
    def fill(self,widget,items):
        widget.blockSignals(True);widget.clear()
        for value,label in items:widget.addItem(label,value)
        widget.blockSignals(False)
    def got_catalog(self,value):
        groups,wallets=value;self.authenticated=True;self.fill(self.group,groups);self.fill(self.wallet,wallets);self.log('Signed in. Dining groups and wallets loaded.');self.group_changed()
    def invalidate(self,*args):self.loaded_context=None;self.meals=[];self.table.setRowCount(0);self.controls()
    def group_changed(self,*args):
        self.invalidate();self.fill(self.rest,[]);g=self.group.currentData()
        if g is not None and not self.busy:self.work(lambda:self.client.restaurants(g),lambda rows:self.fill(self.rest,rows))
    def load_menu(self):
        context=(self.group.currentData(),self.rest.currentData(),self.week.currentData(),self.wallet.currentData())
        if not all(context):self.log('Select a group, restaurant and wallet.');return
        self.invalidate();self.work(lambda:self.client.menu(*context[:3]),lambda menu:self.show_menu(menu,context))
    def show_menu(self,menu,context):
        self.loaded_context=context;self.meals=sorted(menu.meals.values(),key=lambda m:(m.key.day,m.key.meal,m.name));self.balance.setText(f'Balance: {menu.balance:,} IRR  |  {menu.week}')
        self.table.setRowCount(len(self.meals))
        for i,m in enumerate(self.meals):
            state='Reserved' if m.reserved else 'Unavailable' if not m.enabled else 'Unsupported' if not m.supported else 'Available'
            for j,text in enumerate([str(m.key.day),{'1':'Lunch / ناهار','3':'Dinner / شام'}.get(m.key.meal,'Code '+m.key.meal),m.name,f'{m.price:,}' if m.price is not None else 'Unknown',state]):self.table.setItem(i,j,QTableWidgetItem(text))
            item=QTableWidgetItem();item.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsUserCheckable if m.supported else Qt.ItemFlag.NoItemFlags);item.setCheckState(Qt.CheckState.Unchecked);self.table.setItem(i,5,item)
        self.log(f'Loaded {len(self.meals)} unique meal options.')
    def enqueue(self,now):
        if self.loaded_context is None:return
        g,r,_,wallet=self.loaded_context;selected=[m for i,m in enumerate(self.meals) if self.table.item(i,5).checkState()==Qt.CheckState.Checked and m.supported and (m.enabled or not now)]
        if not selected:self.log('Select supported meals using the last column. Disabled meals can only be scheduled for later.');return
        when=datetime.now().timestamp() if now else self.when.dateTime().toSecsSinceEpoch()
        if not now and when<datetime.now().timestamp():self.log('Choose a future time.');return
        total=sum(m.price for m in selected)
        if QMessageBox.question(self,'Confirm reservation','Reserve '+str(len(selected))+' meal(s), maximum '+f'{total:,}'+' IRR total?\nKeep this application open. Only one reservation request at a time.')!=QMessageBox.StandardButton.Yes:return
        existing={(j.group,j.restaurant,j.key) for _,j in self.jobs}
        for m in selected:
            if (g,r,m.key) not in existing:self.jobs.append((when,Job(g,r,m.key,m.name,m.price,wallet)))
        self.jobs.sort(key=lambda x:x[0]);self.update_queue();self.log('Selected meals queued.');self.controls()
    def update_queue(self):self.queue_label.setText(f'Queue: {len(self.jobs)} pending' + (f' | next: {datetime.fromtimestamp(self.jobs[0][0]):%Y-%m-%d %H:%M:%S}' if self.jobs else ''))
    def tick(self):
        if self.busy or not self.jobs or self.jobs[0][0]>datetime.now().timestamp():return
        _,job=self.jobs.pop(0);self.update_queue();self.stop.clear();self.invalidate()
        def run():
            try:return Scheduler(self.client,self.bridge.log.emit,self.stop).run(job)
            except PortalError as e:return 'Stopped: '+str(e)
        self.work(run,self.job_finished)
    def job_finished(self,result):
        self.log(result)
        if result.startswith('Stopped:'):
            self.jobs.clear();self.update_queue();self.log('Remaining queue cleared for safety. Reload the menu before scheduling again.')
    def cancel_all(self):self.jobs.clear();self.stop.set();self.update_queue();self.log('Queue cleared. In-flight HTTP requests cannot be recalled.');self.controls()
    def closeEvent(self,event):
        if self.busy:
            self.cancel_all();self.log('Wait for the current network request to finish before closing.');event.ignore();return
        self.pool.shutdown(wait=False);self.client.http.close();event.accept()
