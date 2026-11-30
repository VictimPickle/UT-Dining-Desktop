"""Local polling, serialized reservations, and bounded per-offer retries."""
from dataclasses import dataclass, field
from threading import Event
from datetime import timedelta
from math import ceil
from time import monotonic, time
import httpx
from models import Job, WeeklyJob, PortalError, TemporaryError, UncertainWrite, StopJob
from preferences import today, week_start, day_name
from priority import DayResult
from scheduler import money_error

POLL_SECONDS = 300
TERMINAL = {'رزرو شده', 'گذشته', 'نیازمند بررسی'}
NETWORK = (TemporaryError, httpx.TransportError)

@dataclass
class Task:
    plan: WeeklyJob
    selected: tuple
    label: str
    results: dict = field(init=False)
    attempts: dict = field(default_factory=dict)
    rejected: set = field(default_factory=set)
    opened: bool = False
    finished: bool = False

    def __post_init__(self):
        p = self.plan
        if (len(p.dates) != 7 or p.dates[0].weekday() != 5 or
                p.dates != tuple(p.dates[0] + timedelta(days=i) for i in range(7)) or
                not self.selected or len(set(self.selected)) != len(self.selected) or
                any(d not in p.dates for d in self.selected) or not p.restaurants or
                len({r for r, _ in p.restaurants}) != len(p.restaurants) or
                not 1 <= p.attempts <= 20 or p.retry_delay < 5):
            raise ValueError('Invalid weekly plan')
        self.results = {d: DayResult('در انتظار') for d in sorted(self.selected)}

class Watcher:
    def __init__(self, client, log=print, stop=None, clock=today, update=lambda _: None,
                 notify=lambda _: None, status=lambda _: None):
        self.client, self.log, self.clock = client, log, clock
        self.stop = stop or Event()
        self.update, self.notify, self.status = update, notify, status
        self.opened = False

    def snapshot(self, tasks):
        self.update([(t.label, dict(t.results)) for t in tasks])

    def check_stop(self):
        if self.stop.is_set(): raise StopJob('توقف توسط کاربر')

    def pause(self, seconds):
        if seconds != POLL_SECONDS:
            if self.stop.wait(seconds): self.check_stop()
            return
        deadline = monotonic() + seconds
        wall_deadline = time() + seconds
        while True:
            self.check_stop()
            remaining = min(deadline - monotonic(), wall_deadline - time())
            if remaining <= 0:
                return
            left = ceil(remaining)
            self.status(f'در انتظار؛ بررسی بعدی: {left // 60:02d}:{left % 60:02d}')
            if self.stop.wait(min(1.0, remaining)):
                self.check_stop()

    def read_menu(self, task, rest, group=None):
        self.check_stop()
        p = task.plan
        start = week_start(self.clock())
        if p.dates[0] == start: mode = 'current'
        elif p.dates[0] == start + timedelta(days=7): mode = 'next'
        else: raise StopJob('هفته انتخابی خارج از بازه است.')
        self.log(f'دریافت منو | گروه {group or p.group} | رستوران {rest} | {mode}')
        menu = self.client.menu(group or p.group, rest, mode)
        self.log(f'پاسخ منو دریافت شد | رستوران {rest} | {len(menu.meals)} گزینه')
        if any(m.key.day not in p.dates or m.key.restaurant != rest for m in menu.meals.values()):
            raise StopJob('پاسخ سایت با هفته یا رستوران انتخابی مطابقت ندارد.')
        return menu

    @staticmethod
    def options(menu, day):
        return [m for m in menu.meals.values() if m.key.day == day]

    def record(self, t, day, status, label='', reason=''):
        t.results[day] = DayResult(status, label, reason)
        self.log(f'{t.label} | {day_name(day)} | {status}')

    def reconcile(self, t, day, rest, label):
        # Mark before any read: cancellation, rate limits and connection loss cannot erase ambiguity.
        self.record(t, day, 'نیازمند بررسی', label, 'پاسخ رزرو قطعی نیست؛ ارسال مجدد ممنوع است.')
        for delay in (t.plan.retry_delay, t.plan.retry_delay * 2):
            self.pause(delay)
            try:
                self.client.catalog()
                menu = self.read_menu(t, rest)
            except NETWORK:
                continue
            if any(m.reserved for m in self.options(menu, day)):
                self.record(t, day, 'رزرو شده', label)
                return menu
        return None

    def reserve(self, t, day, rest, label, menu):
        p = t.plan
        pair = (rest, day)
        while True:
            self.check_stop()
            if day < self.clock():
                self.record(t, day, 'گذشته'); return menu
            if menu is None: menu = self.read_menu(t, rest)
            options = self.options(menu, day)
            if any(m.reserved for m in options):
                self.record(t, day, 'رزرو شده', label); return menu
            if pair in t.rejected: return menu
            valid = [m for m in options if m.enabled and m.supported and m.price is not None]
            if not valid: return menu
            meal = next((m for m in valid if m.price <= menu.balance), None)
            if meal is None:
                t.rejected.add(pair); self.record(t, day, 'اعتبار ناکافی', label); return menu
            used = t.attempts.get(pair, 0)
            if used >= p.attempts:
                t.rejected.add(pair); self.record(t, day, 'ناموفق', label); return menu
            self.check_stop()
            t.attempts[pair] = used + 1
            self.log(f'{t.label} | {day_name(day)} | {label} | تلاش {used+1}/{p.attempts}')
            job = Job(p.group, rest, meal.key, meal.name, meal.price, p.wallet)
            try:
                result = self.client.submit(job, meal)
            except UncertainWrite:
                return self.reconcile(t, day, rest, label)
            except Exception:
                # A nonstandard response after entering submit may hide a committed write.
                self.record(t, day, 'نیازمند بررسی', label, 'خطای ارسال؛ وضعیت را در سامانه بررسی کنید.')
                raise
            if any(m.key.day not in p.dates or m.key.restaurant != rest for m in result.meals.values()):
                self.record(t, day, 'نیازمند بررسی', label, 'پاسخ نامعتبر'); return None
            found = result.meals.get(job.key)
            if found and found.reserved:
                self.record(t, day, 'رزرو شده', label); return result
            if result.outcome != 'false': return self.reconcile(t, day, rest, label)
            if money_error(result.message):
                t.rejected.add(pair); self.record(t, day, 'اعتبار ناکافی', label); return result
            # Explicit failure: re-read even on final attempt to confirm actual state.
            if used + 1 < p.attempts: self.pause(min(60, p.retry_delay * 2**used))
            self.client.catalog()
            menu = self.read_menu(t, rest)

    def mark_open(self):
        if not self.opened:
            self.opened = True
            self.notify("ظرفیت رزرو در هفته هدف مشاهده شد.")

    def sweep(self, t, preview=False):
        self.check_stop()
        for day, old in t.results.items():
            if day < self.clock() and old.status not in TERMINAL:
                self.record(t, day, 'گذشته')
        if all(r.status in TERMINAL for r in t.results.values()):
            t.finished = True; return
        p = t.plan
        groups, wallets = self.client.catalog()
        if p.group not in dict(groups) or p.wallet not in dict(wallets):
            raise StopJob('گروه یا کیف پول دیگر در دسترس نیست.')
        for rest, label in p.restaurants:
            pending = [d for d, r in t.results.items() if r.status not in TERMINAL and
                       (not preview or r.status != 'قابل رزرو')]
            if not pending: break
            menu = self.read_menu(t, rest)
            if not preview and any(m.enabled and not m.reserved and m.key.day >= self.clock() for m in menu.meals.values()):
                self.mark_open()
            for day in pending:
                self.check_stop()
                if day < self.clock(): self.record(t, day, 'گذشته'); continue
                if menu is None: menu = self.read_menu(t, rest)
                options = self.options(menu, day)
                if any(m.reserved for m in options):
                    self.record(t, day, 'رزرو شده', label); continue
                available = [m for m in options if m.enabled and m.supported and m.price is not None]
                if not preview and any(m.enabled and not m.reserved for m in options):
                    self.mark_open()
                if not available: continue
                if preview:
                    meal = next((m for m in available if m.price <= menu.balance), None)
                    if meal: self.record(t, day, 'قابل رزرو', label, f'{meal.name} | {meal.price:,} ریال')
                    else: self.record(t, day, 'اعتبار ناکافی', label)
                    continue
                if not t.opened:
                    t.opened = True
                    self.status(f'رزرو {t.label} در حال اجرا')
                menu = self.reserve(t, day, rest, label, menu)
        if preview or all(r.status in TERMINAL for r in t.results.values()):
            t.finished = True
            for day, old in t.results.items():
                if old.status == 'در انتظار': self.record(t, day, 'ناموجود')

    def probe(self, tasks):
        # Read-only signal from other complementary restaurants/groups, same target week.
        t = next((t for t in tasks if not t.finished), None)
        if t is None: return
        groups, _ = self.client.catalog()
        selected = {x.plan.group: {rest for rest, _ in x.plan.restaurants} for x in tasks}
        for group, name in groups:
            if group not in selected and not ('مکمل' in name and ('ناهار' in name or 'شام' in name)):
                continue
            for rest, _ in self.client.restaurants(group):
                if rest in selected.get(group, set()): continue
                menu = self.read_menu(t, rest, group=group)
                if any(m.enabled and not m.reserved and m.key.day >= self.clock()
                       for m in menu.meals.values()):
                    self.mark_open(); return

    def run(self, tasks, wait=True, preview=False):
        if not tasks or len({t.plan.group for t in tasks}) != len(tasks) or len({t.plan.dates for t in tasks}) != 1:
            raise ValueError('Select distinct meal groups')
        cycle = 0
        try:
            while not all(t.finished for t in tasks):
                self.check_stop()
                cycle += 1
                if wait and not preview:
                    self.log(f'شروع بررسی شماره {cycle}')
                completed_sweeps = []
                for t in tasks:
                    if t.finished: continue
                    self.check_stop()
                    self.status(f'بررسی {t.label}')
                    self.log(f'{t.label}: شروع دریافت وضعیت سامانه')
                    try:
                        self.sweep(t, preview)
                        completed_sweeps.append(t)
                    except NETWORK:
                        self.log(f'{t.label}: خطای موقت شبکه یا سرور؛ بررسی بعدی پس از ۵ دقیقه.')
                        if not wait or preview:
                            t.finished = True
                            for day, old in t.results.items():
                                if old.status == 'در انتظار': self.record(t, day, 'خطای موقت')
                    self.snapshot(tasks)
                if not preview and wait and not self.opened and not all(t.finished for t in tasks):
                    self.status('بررسی ظرفیت سایر رستوران‌ها')
                    self.log('شروع بررسی ظرفیت سایر رستوران‌ها')
                    try: self.probe(tasks)
                    except NETWORK: self.log('بررسی سایر رستوران‌ها ناموفق بود.')
                if self.opened and not preview:
                    for t in completed_sweeps:
                        t.finished = True
                        for day, old in t.results.items():
                            if old.status == 'در انتظار': self.record(t, day, 'ناموجود')
                    self.snapshot(tasks)
                if not wait or preview: break
                if not all(t.finished for t in tasks):
                    self.status('در انتظار؛ بررسی بعدی پس از ۵ دقیقه')
                    self.log(f'پایان بررسی شماره {cycle}؛ بررسی بعدی پس از ۵ دقیقه')
                    self.pause(POLL_SECONDS)
                    self.log('مهلت انتظار تمام شد؛ شروع بررسی مجدد')
        except PortalError as exc:
            self.log(str(exc)); self.notify('عملیات متوقف شد؛ گزارش را بررسی کنید.')
            for t in tasks:
                for day, old in t.results.items():
                    if old.status == 'در انتظار': self.record(t, day, 'متوقف شد' if self.stop.is_set() else 'بررسی ناقص')
        finally:
            for t in tasks:
                for day, old in t.results.items():
                    if old.status == 'در انتظار':
                        self.record(t, day, 'متوقف شد' if self.stop.is_set() else 'ناموجود' if not wait and not preview else 'بررسی ناقص')
            self.snapshot(tasks)
        return [(t.label, dict(t.results)) for t in tasks]
