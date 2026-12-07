import sys, unittest, threading
from pathlib import Path
from datetime import date
from dataclasses import replace
from unittest.mock import patch
from urllib.parse import parse_qs
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from auth import Auth, guard, new_http
from client import parse_menu, parse_catalog, Client
from models import Job, Menu, PortalError, TemporaryError, UncertainWrite, StopJob, AccountChoice
from scheduler import Scheduler

RAW='rr0fp187dd2026_12_02ppp00-00dt2026_12_02ppp00-00me1dm1fo2570ftf2026_01_11ppp10-00ftt2026_01_11ppp15-59gff2026_01_11ppp10-00gft2026_01_11ppp15-59rest173'
def html(reserved=False, duplicate=True, message='', outcome='', price=350000, disabled=False):
    raw=RAW.replace('rr0','rr12345').replace('gff2026_01_11','gff2026_12_02') if reserved else RAW
    def block(suffix):return f'<div class="foodMainCnt"><div class="reserveFoodFoodDiv"><input type="checkbox" class="reserveFoodCheckBox" id="{raw}---{suffix}" data-prechecked="{reserved}" data-precount="{int(reserved)}" data-food-options="" {"disabled" if disabled else ""}><label>Test meal <span class="reserveFoodType">{price:,}</span></label></div></div>'
    script=f'<script>var message = new Array();message.push("{message}");message.push("{outcome}");</script>' if outcome else ''
    return '<div id="TopDateDiv">week</div><span id="reserveCredit">400,000</span>'+block('a')+(block('b') if duplicate else '')+script

class FakeClient:
    def __init__(self,results):self.results=iter(results);self.submits=0;self.reads=0;self.current=parse_menu(html());self.meal=next(iter(self.current.meals.values()))
    def locate(self,job):self.reads+=1;return self.current,self.current.meals[job.key]
    def submit(self,job,meal):
        self.submits+=1;result=next(self.results)
        if isinstance(result,Exception):raise result
        self.current=result;return result

def job():
    meal=next(iter(parse_menu(html()).meals.values()));return Job('283','173',meal.key,meal.name,350000,'1')

class Tests(unittest.TestCase):
    def test_duplicate_and_stable_key(self):
        a=parse_menu(html());b=parse_menu(html(True));self.assertEqual(len(a.meals),1);self.assertEqual(a.meals.keys(),b.meals.keys());self.assertTrue(next(iter(b.meals.values())).reserved)
    def test_conflicting_duplicates(self):
        with self.assertRaises(PortalError):parse_menu(html().replace('data-prechecked="False"','data-prechecked="True"',1))
    def test_empty_week(self):self.assertEqual(parse_menu('<div id="TopDateDiv">week</div><span id="reserveCredit">0</span>').meals,{})
    def test_unknown_page(self):
        with self.assertRaises(PortalError):parse_menu('<html>error</html>')
    def test_payload(self):
        def handler(req):
            self.assertEqual(req.url.path,'/Reserves/Index');self.assertEqual(parse_qs(req.content.decode())['DataId[]'],[RAW+'tfco1pco0options||diet:0']);return httpx.Response(200,text=html(True,outcome='true',message='ok'))
        with httpx.Client(transport=httpx.MockTransport(handler)) as h:
            c=Client(Auth(h));r=c.submit(job(),next(iter(parse_menu(html()).meals.values())));self.assertEqual(r.outcome,'true')
    def test_server_retry_after_protects_reads_and_uncertain_writes(self):
        requests = []
        def overloaded(request):
            requests.append(request)
            return httpx.Response(503, headers={'Retry-After': '125'})
        with httpx.Client(transport=httpx.MockTransport(overloaded)) as http:
            client = Client(Auth(http))
            with self.assertRaises(TemporaryError) as read_error:
                client.catalog()
            meal = next(iter(parse_menu(html()).meals.values()))
            with self.assertRaises(UncertainWrite) as write_error:
                client.submit(job(), meal)
        self.assertEqual(read_error.exception.retry_after, 125)
        self.assertEqual(write_error.exception.retry_after, 125)
        self.assertEqual([request.method for request in requests], ['GET', 'POST'])
        self.assertEqual(requests[1].extensions['timeout']['read'], 150)
        self.assertEqual(requests[1].extensions['timeout']['connect'], requests[0].extensions['timeout']['connect'])
    def test_retry_explicit_error_then_success(self):
        c=FakeClient([parse_menu(html(message='temporary',outcome='false')),parse_menu(html(True,outcome='true',message='ok'))]);s=Scheduler(c,lambda _:None)
        with patch.object(s,'wait') as wait:self.assertIn('Reserved',s.run(job()));wait.assert_called_once_with(5)
        self.assertEqual(c.submits,2);self.assertEqual(c.reads,2)
    def test_maximum_seven(self):
        c=FakeClient([parse_menu(html(message='temporary',outcome='false'))]*7);s=Scheduler(c,lambda _:None)
        with patch.object(s,'wait') as wait:
            with self.assertRaises(StopJob):s.run(job())
        self.assertEqual(c.submits,7);self.assertEqual([x.args[0] for x in wait.call_args_list],[5,10,20,40,60,60])
    def test_lost_response_never_resubmits(self):
        c=FakeClient([UncertainWrite('lost')]);s=Scheduler(c,lambda _:None)
        with patch.object(s,'wait'):
            with self.assertRaises(StopJob):s.run(job())
        self.assertEqual(c.submits,1);self.assertEqual(c.reads,5)
    def test_lost_response_verified(self):
        c=FakeClient([UncertainWrite('lost')]);s=Scheduler(c,lambda _:None)
        with patch.object(s,'wait',side_effect=lambda _:setattr(c,'current',parse_menu(html(True)))):self.assertIn('verified',s.run(job()))
        self.assertEqual(c.submits,1)
    def test_money_failure_stops(self):
        c=FakeClient([parse_menu(html(message='موجودی کافی نیست',outcome='false'))]);s=Scheduler(c,lambda _:None)
        with self.assertRaises(StopJob):s.run(job())
        self.assertEqual(c.submits,1)
    def test_price_increase_stops(self):
        c=FakeClient([]);c.current=parse_menu(html(price=360000));s=Scheduler(c,lambda _:None)
        with self.assertRaises(StopJob):s.run(job())
        self.assertEqual(c.submits,0)
    def test_already_reserved(self):
        c=FakeClient([]);c.current=parse_menu(html(True));self.assertIn('Already',Scheduler(c,lambda _:None).run(job()));self.assertEqual(c.submits,0)
    def test_cancel_before_request(self):
        c=FakeClient([]);event=threading.Event();event.set()
        with self.assertRaises(StopJob):Scheduler(c,lambda _:None,event).run(job())
        self.assertEqual(c.reads,0)
    def test_guard(self):
        with self.assertRaises(PortalError):guard(httpx.Request('GET','https://example.com/'))
    def test_dining_and_sign_in_skip_system_proxies(self):
        with patch.dict('os.environ', {'HTTPS_PROXY': 'http://127.0.0.1:9', 'NO_PROXY': ''}), new_http() as session:
            self.assertFalse(session.trust_env)
            for url in ('https://dining2.ut.ac.ir/Reserves', 'https://sso1.ut.ac.ir/'):
                for hook in session.event_hooks['request']:
                    hook(session.build_request('GET', url))
    def test_account_selection_and_reauth(self):
        login='<form><input name="Username"><input name="Password"><input name="ReturnUrl" value="continuation"><input name="__RequestVerificationToken" value="csrf"></form>'
        selection='<form action="/Account/OAuth2UserSelectReturn"><input name="__RequestVerificationToken" value="csrf2"><input name="oAuth2ReturnedCode" value="fresh"><div><input name="selectedUser" value="a"><label>Account A</label></div><div><input name="selectedUser" value="b"><label>Account B</label></div></form>'
        submitted=[]
        def handler(req):
            p=req.url.path
            if p=='/':return httpx.Response(302,headers={'Location':'https://sso1.ut.ac.ir/ApiContainer.SSO.RCL1/Account/Login'})
            if p.endswith('/Account/Login'):return httpx.Response(200,text=login)
            if p.endswith('/Account/login'):
                self.assertEqual(parse_qs(req.content.decode())['RememberLogin'],['true','false']);return httpx.Response(302,headers={'Location':'https://dining2.ut.ac.ir/Account/OAuth2Login'})
            if p=='/Account/OAuth2Login':return httpx.Response(200,text=selection)
            if p=='/Account/OAuth2UserSelectReturn':submitted.append(parse_qs(req.content.decode())['selectedUser'][0]);return httpx.Response(302,headers={'Location':'/UserHome/Index2'})
            return httpx.Response(200,text='home')
        with httpx.Client(transport=httpx.MockTransport(handler),follow_redirects=True) as h,patch('auth.credentials',return_value=('fake','fake')):
            a=Auth(h)
            with self.assertRaises(AccountChoice):a.begin()
            a.choose(1);a.begin();self.assertEqual(submitted,['b','b'])
if __name__=='__main__':unittest.main()
