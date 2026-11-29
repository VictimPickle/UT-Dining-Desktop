"""Global priority passes: one restaurant, all remaining days, then the next."""
from dataclasses import dataclass
from datetime import timedelta
from threading import Event
from models import Job, TemporaryError, UncertainWrite, StopJob, WeeklyJob
from preferences import today, week_start, day_name
from scheduler import money_error

@dataclass(frozen=True)
class DayResult:
    status: str
    restaurant: str = ''
    reason: str = ''

class WeeklyScheduler:
    def __init__(self, client, log=print, stop=None, clock=today):
        self.client, self.log = client, log
        self.stop = stop or Event()
        self.clock = clock

    def wait(self, seconds):
        if self.stop.wait(seconds):
            raise StopJob('عملیات متوقف شد.')

    def mode(self, plan):
        now = self.clock()
        start = week_start(now)
        if plan.dates[0] == start: return 'current'
        if plan.dates[0] == start + timedelta(days=7): return 'next'
        raise StopJob('هفته انتخابی دیگر در بازه قابل بررسی نیست.')

    def load(self, plan, rest, refresh=False):
        for i in range(3):
            if self.stop.is_set(): raise StopJob('عملیات متوقف شد.')
            try:
                if refresh: self.client.catalog()
                menu = self.client.menu(plan.group, rest, self.mode(plan))
                if any(m.key.day not in plan.dates or m.key.restaurant != rest for m in menu.meals.values()):
                    raise StopJob('هفته پاسخ سایت با هفته انتخابی مطابقت ندارد.')
                return menu
            except TemporaryError:
                if i == 2: raise
                self.wait(min(60, plan.retry_delay * 2**i))

    def attempt(self, plan, rest, label, day, menu):
        for n in range(1, plan.attempts + 1):
            if self.stop.is_set(): raise StopJob('عملیات متوقف شد.')
            if day < self.clock(): return DayResult('گذشته', label), menu
            options = [m for m in menu.meals.values() if m.key.day == day and m.key.restaurant == rest]
            if any(m.reserved for m in options): return DayResult('رزرو شده', label), menu
            options = [m for m in options if m.enabled and m.supported and m.price is not None]
            if not options: return DayResult('ناموجود', label), menu
            # Choose the first supported single-quantity offer in portal order.
            meal = next((m for m in options if m.price <= menu.balance), None)
            if meal is None: return DayResult('اعتبار ناکافی', label), menu
            job = Job(plan.group, rest, meal.key, meal.name, meal.price, plan.wallet)
            self.log(f'{day_name(day)} | {label} | تلاش {n}/{plan.attempts}')
            try:
                result = self.client.submit(job, meal)
            except UncertainWrite:
                result = None
            if result is not None:
                if any(m.key.day not in plan.dates or m.key.restaurant != rest for m in result.meals.values()):
                    return DayResult('نیازمند بررسی', label, 'پاسخ سایت خارج از بازه یا رستوران انتخابی بود.'), None
                if result.meals.get(job.key) and result.meals[job.key].reserved:
                    return DayResult('رزرو شده', label), result
                if result.outcome == 'false' and money_error(result.message):
                    return DayResult('اعتبار ناکافی', label), result
                if result.outcome == 'false':
                    if n < plan.attempts:
                        self.wait(min(60, plan.retry_delay * 2**(n-1)))
                    # Explicit failure: reload the restaurant context before continuing.
                    try: menu = self.load(plan, rest, refresh=True)
                    except TemporaryError: return DayResult('خطای موقت', label), None
                    if n == plan.attempts:
                        if any(m.reserved and m.key.day == day for m in menu.meals.values()):
                            return DayResult('رزرو شده', label), menu
                        return DayResult('ناموفق', label), menu
                    continue
            # An ambiguous write is not proof of failure. Reconcile, then continue other days.
            refreshed = None
            for delay in (plan.retry_delay, plan.retry_delay * 2):
                try:
                    self.wait(delay)
                    refreshed = self.load(plan, rest, refresh=True)
                except TemporaryError: continue
                except StopJob: break
                if any(m.reserved and m.key.day == day and m.key.restaurant == rest for m in refreshed.meals.values()):
                    return DayResult('رزرو شده', label), refreshed
            return DayResult('نیازمند بررسی', label, 'نتیجه قطعی نیست؛ برای این روز ارسال مجدد نشد.'), refreshed
        return DayResult('ناموفق', label), menu

    def run(self, plan: WeeklyJob):
        if not plan.restaurants or not 1 <= plan.attempts <= 20:
            raise StopJob('تنظیمات رزرو معتبر نیست.')
        if len(plan.dates)!=7 or plan.dates != tuple(plan.dates[0]+timedelta(days=i) for i in range(7)) or plan.dates[0].weekday()!=5:
            raise StopJob('بازه باید یک هفته کامل شنبه تا جمعه باشد.')
        groups, wallets = self.client.catalog()
        if plan.group not in dict(groups) or plan.wallet not in dict(wallets):
            raise StopJob('گروه یا کیف پول معتبر نیست.')
        self.mode(plan)
        results = {d: DayResult('گذشته' if d < self.clock() else 'بررسی نشده') for d in plan.dates}
        terminal = {'رزرو شده', 'گذشته', 'نیازمند بررسی'}
        try:
            for rest, label in plan.restaurants:
                if self.stop.is_set(): break
                if all(r.status in terminal for r in results.values()): break
                self.log(f'بررسی هفتگی: {label}')
                try: menu = self.load(plan, rest)
                except TemporaryError:
                    self.log(f'خطای دریافت منوی {label}؛ ادامه با اولویت بعدی')
                    for d,r in results.items():
                        if r.status not in terminal: results[d]=DayResult('خطای موقت',label)
                    continue
                self.log(f'اعتبار اعلام‌شده سایت: {menu.balance:,} ریال')
                for day in plan.dates:
                    if self.stop.is_set(): break
                    if results[day].status in terminal: continue
                    if menu is None:
                        try: menu = self.load(plan, rest)
                        except TemporaryError:
                            results[day]=DayResult('خطای موقت',label); continue
                    previous = results[day]
                    outcome, menu = self.attempt(plan, rest, label, day, menu)
                    if outcome.status == 'ناموجود' and previous.status in {'اعتبار ناکافی','خطای موقت','ناموفق'}:
                        results[day] = previous
                    else:
                        results[day] = outcome
                    self.log(f'{day_name(day)} | {results[day].status}')
        except StopJob as exc:
            self.log(str(exc))
        if self.stop.is_set():
            for day, result in results.items():
                if result.status not in terminal: results[day] = DayResult('متوقف شد', result.restaurant, result.reason)
        return results

    def preview(self, plan: WeeklyJob):
        self.mode(plan)
        results = {d: DayResult('گذشته' if d < self.clock() else 'ناموجود') for d in plan.dates}
        for rest, label in plan.restaurants:
            if self.stop.is_set(): break
            if all(r.status in {'گذشته','قابل رزرو','رزرو شده'} for r in results.values()): break
            try: menu = self.load(plan, rest)
            except TemporaryError:
                self.log(f'دریافت منو ناموفق: {label}'); continue
            self.log(f'{label} | اعتبار سایت: {menu.balance:,} ریال')
            for day, old in results.items():
                if old.status in {'گذشته','قابل رزرو','رزرو شده'}: continue
                options = [m for m in menu.meals.values() if m.key.day == day]
                if any(m.reserved for m in options):
                    results[day]=DayResult('رزرو شده',label); continue
                meal = next((m for m in options if m.enabled and m.supported and m.price is not None and m.price <= menu.balance),None)
                if meal:
                    results[day]=DayResult('قابل رزرو',label,f'{meal.name} | {meal.price:,} ریال')
        return results
