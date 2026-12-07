import unittest
from datetime import date, timedelta
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from models import WeeklyJob, Meal, MealKey, Menu, TemporaryError, UncertainWrite, StopJob
from preferences import week_days
from recovery import LocalJournal
from watcher import Watcher, Task, POLL_SECONDS

START = date(2026, 11, 28)
DAYS = week_days('current', START)

class Portal:
    def __init__(self):
        self.available = set(); self.disabled = set(); self.booked = set(); self.submits=[]; self.reads=[]; self.failures={}; self.balance=10000; self.offline=False; self.wrong_week=False; self.rate_limit=False
    def catalog(self):
        if self.offline: raise TemporaryError('offline')
        if self.rate_limit: raise StopJob('429')
        return [('l','مکمل ناهار'),('d','مکمل شام')],[('1','wallet')]
    def restaurants(self,group): return [('a','A'),('b','B'),('z','Z')]
    def menu(self,group,rest,week):
        self.reads.append((group,rest,week)); meals={}
        for g,r,d in self.available|self.disabled|self.booked:
            if (g,r)!=(group,rest): continue
            k=MealKey('p',d-timedelta(days=7) if self.wrong_week else d,'1','1','1',r)
            booked=(g,r,d) in self.booked
            meals[k]=Meal(k,'id','meal',100,booked,int(booked),(g,r,d) not in self.disabled,not booked)
        return Menu(meals,self.balance,'week')
    def submit(self,job,meal):
        key=(job.group,job.restaurant,meal.key.day); self.submits.append(key)
        action=self.failures.get(key,[])
        action=action.pop(0) if action else 'ok'
        if action=='lost': raise UncertainWrite('lost')
        if action=='false': return replace(self.menu(job.group,job.restaurant,'current'),outcome='false',message='retry')
        if action=='pending': return replace(self.menu(job.group,job.restaurant,'current'),outcome='false',message='Too many reservations pending')
        self.booked.add(key); self.balance-=100
        if action=='lost-success': raise UncertainWrite('lost')
        return replace(self.menu(job.group,job.restaurant,'current'),outcome='true')

def task(group='l', days=(0,1), rests=('a','b'),attempts=7):
    return Task(WeeklyJob(group,'1',tuple((r,r.upper()) for r in rests),DAYS,80,5,attempts),tuple(DAYS[i] for i in days),group)

class WatcherTests(unittest.TestCase):
    def run_watch(self,p,ts,wait=True,preview=False,on_pause=None,clock=lambda:START,journal=None):
        self.pauses=[]; self.notifications=[]; self.snapshots=[]
        w=Watcher(p,lambda _:None,Event(),clock=clock,update=self.snapshots.append,
                  notify=self.notifications.append,journal=journal)
        def pause(seconds):
            self.pauses.append(seconds)
            if len(self.pauses)>20: raise AssertionError('unexpected endless polling')
            if on_pause:on_pause(seconds,w)
            w.check_stop()
        w.pause=pause
        return w.run(ts,wait,preview)
    def test_wait_closed_then_open(self):
        p=Portal(); t=task(days=(0,)); p.disabled.add(('l','a',DAYS[0]))
        def open_portal(s,w):
            self.assertEqual(s,300); self.assertFalse(p.submits); p.disabled.clear(); p.available.add(('l','a',DAYS[0]))
        self.run_watch(p,[t],on_pause=open_portal)
        self.assertEqual(self.pauses,[POLL_SECONDS]); self.assertEqual(p.submits,[('l','a',DAYS[0])]); self.assertEqual(len(self.notifications),1)
    def test_priority_and_selected_days(self):
        p=Portal(); p.available={('l','a',DAYS[1]),('l','b',DAYS[0]),('l','b',DAYS[1]),('l','a',DAYS[2])}
        t=task(); self.run_watch(p,[t]); self.assertEqual(p.submits,[('l','a',DAYS[1]),('l','b',DAYS[0])]); self.assertEqual(set(t.results),{DAYS[0],DAYS[1]})
    def test_two_meals_independent(self):
        p=Portal(); p.available={('l','b',DAYS[0]),('d','a',DAYS[0])}; a=task(days=(0,),rests=('b',)); b=task('d',days=(0,),rests=('a',)); self.run_watch(p,[a,b]); self.assertEqual(p.submits,[('l','b',DAYS[0]),('d','a',DAYS[0])]); self.assertEqual(len(self.notifications),1)
    def test_unselected_other_group_read_only(self):
        p=Portal(); p.available={('d','z',DAYS[0])}; t=task(days=(0,)); self.run_watch(p,[t]); self.assertFalse(p.submits); self.assertFalse(self.pauses); self.assertEqual(t.results[DAYS[0]].status,'ناموجود'); self.assertEqual(len(self.notifications),1)
    def test_no_capacity_other_meal_finishes(self):
        p=Portal(); p.available={('d','a',DAYS[0])}; a=task(days=(0,)); b=task('d',days=(0,)); self.run_watch(p,[a,b]); self.assertEqual(a.results[DAYS[0]].status,'ناموجود'); self.assertFalse(self.pauses)
    def test_preview_never_writes(self):
        p=Portal(); p.available={('l','a',DAYS[0])}; t=task(days=(0,)); self.run_watch(p,[t],wait=False,preview=True); self.assertFalse(p.submits); self.assertEqual(t.results[DAYS[0]].status,'قابل رزرو')
    def test_network_recovery(self):
        p=Portal(); p.offline=True; t=task(days=(0,)); p.available={('l','a',DAYS[0])}
        def recover(s,w): p.offline=False
        self.run_watch(p,[t],on_pause=recover); self.assertEqual(self.pauses,[300]); self.assertEqual(len(p.submits),1)
    def test_ambiguous_never_repeats(self):
        p=Portal(); p.available={('l','a',DAYS[0]),('l','b',DAYS[0]),('l','b',DAYS[1])}; p.failures[('l','a',DAYS[0])]=['lost']; t=task(); self.run_watch(p,[t]); self.assertEqual(p.submits,[('l','a',DAYS[0]),('l','b',DAYS[1])]); self.assertEqual(t.results[DAYS[0]].status,'نیازمند بررسی')
    def test_lost_success_verified(self):
        p=Portal(); p.available={('l','a',DAYS[0]),('l','b',DAYS[0])}; p.failures[('l','a',DAYS[0])]=['lost-success']; t=task(days=(0,)); self.run_watch(p,[t]); self.assertEqual(len(p.submits),1); self.assertEqual(t.results[DAYS[0]].status,'رزرو شده')

    def test_pending_failure_confirms_at_last_check_without_retry(self):
        key = ('l', 'a', DAYS[0])
        portal = Portal()
        portal.available.add(key)
        portal.failures[key] = ['pending']
        plan = task(days=(0,))

        def finish_after_150_seconds(delay, watcher):
            self.assertEqual(portal.submits, [key])
            if sum(self.pauses) == 150:
                portal.booked.add(key)

        self.run_watch(portal, [plan], on_pause=finish_after_150_seconds)
        self.assertEqual(self.pauses, [10, 20, 40, 80])
        self.assertEqual(portal.submits, [key])
        self.assertEqual(plan.results[DAYS[0]].status, 'رزرو شده')

    def test_restart_checks_pending_restaurant_before_new_selection(self):
        first = ('l', 'a', DAYS[0])
        alternative = ('l', 'b', DAYS[0])
        portal = Portal()
        portal.available.update((first, alternative))
        portal.failures[first] = ['lost']
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'pending.json'
            self.run_watch(portal, [task(days=(0,))], journal=LocalJournal(path),
                           on_pause=lambda _, watcher: watcher.stop.set())
            self.assertEqual(LocalJournal(path).get('l', DAYS[0]), ['a', 'A'])
            portal.booked.add(first)
            plan = task(days=(0,), rests=('b',))
            self.run_watch(portal, [plan], journal=LocalJournal(path))
            self.assertIsNone(LocalJournal(path).get('l', DAYS[0]))
        self.assertEqual(portal.submits, [first])
        self.assertEqual(plan.results[DAYS[0]].status, 'رزرو شده')

    def test_reserve_now_recovers_after_server_backoff(self):
        portal = Portal()
        key = ('l', 'a', DAYS[0])
        portal.available.add(key)
        catalog = portal.catalog
        tries = 0

        def temporarily_busy():
            nonlocal tries
            tries += 1
            if tries == 1:
                raise TemporaryError('busy', retry_after=90)
            return catalog()

        portal.catalog = temporarily_busy
        self.run_watch(portal, [task(days=(0,))], wait=False)
        self.assertEqual(self.pauses, [90])
        self.assertEqual(portal.submits, [key])
    def test_retry_limit_and_fallback(self):
        p=Portal(); p.available={('l','a',DAYS[0]),('l','b',DAYS[0])}; p.failures[('l','a',DAYS[0])]=['false']*3; t=task(days=(0,),attempts=3); self.run_watch(p,[t]); self.assertEqual(p.submits,[('l','a',DAYS[0])]*3+[('l','b',DAYS[0])])
    def test_wrong_week_no_write(self):
        p=Portal(); p.available={('l','a',DAYS[0])}; p.wrong_week=True; t=task(days=(0,)); self.run_watch(p,[t]); self.assertFalse(p.submits); self.assertFalse(self.pauses); self.assertEqual(t.results[DAYS[0]].status,'بررسی ناقص')
    def test_stop_during_poll(self):
        p=Portal(); t=task(days=(0,)); self.run_watch(p,[t],on_pause=lambda s,w:w.stop.set()); self.assertFalse(p.submits); self.assertEqual(t.results[DAYS[0]].status,'متوقف شد')
    def test_rate_limit_stops(self):
        p=Portal(); p.rate_limit=True; t=task(days=(0,)); self.run_watch(p,[t]); self.assertFalse(self.pauses); self.assertFalse(p.submits)
    def test_expired_day(self):
        p=Portal(); t=task(days=(0,)); self.run_watch(p,[t],clock=lambda:START+timedelta(days=1)); self.assertFalse(p.reads); self.assertEqual(t.results[DAYS[0]].status,'گذشته')
    def test_now_unavailable_finishes(self):
        p=Portal(); t=task(days=(0,)); self.run_watch(p,[t],wait=False); self.assertFalse(self.pauses); self.assertEqual(t.results[DAYS[0]].status,'ناموجود')
    def test_balance(self):
        p=Portal(); p.balance=100; p.available={('l','a',d) for d in DAYS}; t=task(); self.run_watch(p,[t]); self.assertEqual(len(p.submits),1); self.assertEqual(t.results[DAYS[1]].status,'اعتبار ناکافی')
