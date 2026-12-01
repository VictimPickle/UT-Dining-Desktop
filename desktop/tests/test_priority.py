import unittest
from datetime import date, timedelta
from dataclasses import replace
from unittest.mock import patch
from models import WeeklyJob, Meal, MealKey, Menu, TemporaryError, UncertainWrite
from preferences import week_days, day_name, short_name
from priority import WeeklyScheduler

START = date(2026,11,28)
DAYS = week_days('current',START)

class Fake:
    def __init__(self):
        self.capacity={};self.booked=set();self.submits=[];self.loads=[];self.balance=1000;self.failures={};self.prices={};self.read_errors=set()
    def catalog(self):return [('283','ناهار')],[('1','wallet')]
    def menu(self,group,rest,week):
        self.loads.append(rest)
        if rest in self.read_errors:raise TemporaryError('simulated read error')
        meals={}
        for day in DAYS:
            if (rest,day) not in self.capacity and (rest,day) not in self.booked:continue
            key=MealKey('1',day,'1','1','1',rest)
            price=self.prices.get((rest,day),100)
            reserved=(rest,day) in self.booked
            meals[key]=Meal(key,'synthetic-id','Test',price,reserved,int(reserved),True,not reserved)
        return Menu(meals,self.balance,'week')
    def submit(self,job,meal):
        k=(job.restaurant,meal.key.day);self.submits.append(k)
        error=self.failures.get(k,[])
        if error:
            outcome=error.pop(0)
            if outcome=='lost-success':self.booked.add(k);self.balance-=meal.price;raise UncertainWrite('lost')
            if outcome=='lost':raise UncertainWrite('lost')
            if outcome=='false':return replace(self.menu(job.group,job.restaurant,'current'),outcome='false',message='temporary error')
        self.booked.add(k);self.balance-=meal.price
        return replace(self.menu(job.group,job.restaurant,'current'),outcome='true')

def plan(rests=('a','b'),attempts=7):return WeeklyJob('283','1',tuple((r,r.upper()) for r in rests),DAYS,80,5,attempts)

def run(c, p=None, now=START):
    s=WeeklyScheduler(c,lambda _:None,clock=lambda:now)
    with patch.object(s,'wait'):return s.run(p or plan())

class PriorityTests(unittest.TestCase):
    def test_global_order_and_friday(self):
        c=Fake();c.capacity={('a',d) for d in DAYS[1:5]}|{('b',d) for d in DAYS}
        result=run(c)
        self.assertEqual(c.submits,[('a',d) for d in DAYS[1:5]]+[('b',DAYS[0]),('b',DAYS[5]),('b',DAYS[6])])
        self.assertTrue(all(x.status=='رزرو شده' for x in result.values()))
        self.assertEqual(day_name(DAYS[-1]),'جمعه')
    def test_single_restaurant_and_missing_days(self):
        c=Fake();c.capacity={('a',DAYS[2])}
        result=run(c,plan(('a',)));self.assertEqual(c.submits,[('a',DAYS[2])]);self.assertEqual(result[DAYS[0]].status,'ناموجود')
    def test_individual_balance_fallback(self):
        c=Fake();c.balance=100;c.capacity={('a',DAYS[0]),('b',DAYS[0]),('a',DAYS[1])};c.prices[('a',DAYS[0])]=200
        result=run(c);self.assertEqual(c.submits,[('a',DAYS[1])]);self.assertEqual(result[DAYS[1]].status,'رزرو شده')
    def test_insufficient_first_rest_cheaper_second(self):
        c=Fake();c.balance=100;c.capacity={('a',DAYS[0]),('b',DAYS[0])};c.prices[('a',DAYS[0])]=200
        result=run(c);self.assertEqual(c.submits,[('b',DAYS[0])]);self.assertEqual(result[DAYS[0]].restaurant,'B')
    def test_explicit_failures_bounded_then_fallback(self):
        c=Fake();c.capacity={('a',DAYS[0]),('b',DAYS[0])};c.failures[('a',DAYS[0])]=['false']*3
        result=run(c,plan(attempts=3));self.assertEqual(c.submits,[('a',DAYS[0])]*3+[('b',DAYS[0])]);self.assertEqual(result[DAYS[0]].status,'رزرو شده')
    def test_ambiguous_continues_other_days_not_duplicate(self):
        c=Fake();c.capacity={('a',DAYS[0]),('b',DAYS[0]),('b',DAYS[1])};c.failures[('a',DAYS[0])]=['lost']
        result=run(c);self.assertEqual(c.submits,[('a',DAYS[0]),('b',DAYS[1])]);self.assertEqual(result[DAYS[0]].status,'نیازمند بررسی')
    def test_timeout_success_reconciles(self):
        c=Fake();c.capacity={('a',DAYS[0]),('b',DAYS[0])};c.failures[('a',DAYS[0])]=['lost-success']
        result=run(c);self.assertEqual(c.submits,[('a',DAYS[0])]);self.assertEqual(result[DAYS[0]].status,'رزرو شده')
    def test_read_error_next_priority(self):
        c=Fake();c.read_errors={'a'};c.capacity={('b',DAYS[0])}
        result=run(c);self.assertEqual(c.submits,[('b',DAYS[0])]);self.assertEqual(result[DAYS[0]].status,'رزرو شده')
    def test_past_days_skipped(self):
        c=Fake();c.capacity={('a',d) for d in DAYS}
        result=run(c,now=START+timedelta(days=2));self.assertEqual(result[DAYS[0]].status,'گذشته');self.assertEqual(c.submits,[('a',d) for d in DAYS[2:]])
    def test_existing_reservation_skipped(self):
        c=Fake();c.booked={('a',DAYS[0])};c.capacity={('a',DAYS[0]),('b',DAYS[0])}
        result=run(c);self.assertEqual(c.submits,[]);self.assertEqual(result[DAYS[0]].status,'رزرو شده')
    def test_short_names(self):
        self.assertEqual(short_name('رستوران مکمل دانشجویی شماره (14)-رستوران اورین (بخش خصوصی)-ناهار'),'اورین')
        self.assertEqual(short_name('رستوران مکمل-شماره (11) - کافه درنا (بخش خصوصی)- شام'),'درنا')
        self.assertEqual(short_name('رستوران مکمل-شماره (13)-بخش دانشجویی رستوران باشگاه دانشگاه تهران (بخش خصوصی)-ناهار'),'باشگاه دانشجویان')
        self.assertEqual(short_name('رستوران مکمل-شماره (5)-راسپر(بخش خصوصی)-ناهار'),'راسپر')
    def test_next_week(self):
        self.assertEqual(week_days('next',START)[0],START+timedelta(days=7));self.assertEqual(len(DAYS),7)
