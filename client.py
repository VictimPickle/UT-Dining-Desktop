import re
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode
import httpx
from auth import Auth, credential_scope, soup
from config import BASE, AUTO_REAUTH, WRITE_RESPONSE_TIMEOUT
from models import Meal, MealKey, Menu, PortalError, SessionExpired, TemporaryError, UncertainWrite, StopJob
from recovery import LocalJournal

# Stable identity: ignore reservation row ID, volatile fulfillment dates and DOM UUID.
ID_RE=re.compile(r'^rr\d+fp(\d+)dd(\d{4}_\d{2}_\d{2})ppp\d{2}-\d{2}dt\d{4}_\d{2}_\d{2}ppp\d{2}-\d{2}me(\d+)dm(\d+)fo(\d+)ftf.*?rest(\d+)$')
DIGITS=str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')
def integer(s):
    s=s.translate(DIGITS).replace(',','').replace('٬','').strip()
    return int(s) if re.fullmatch(r'\d+',s) else None

def retry_after(value):
    if value.isascii() and value.isdecimal():
        return int(value)
    if value:
        try:
            target = parsedate_to_datetime(value)
            if target.tzinfo is None:
                target = target.replace(tzinfo=timezone.utc)
            return max(0, (target - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            pass
    return None

def parse_menu(html):
    s=soup(html); credit=s.select_one('#reserveCredit'); week=s.select_one('#TopDateDiv')
    if credit is None or week is None: raise PortalError('Unexpected menu response; cannot verify reservations.')
    balance=integer(credit.get_text(strip=True))
    if balance is None: raise PortalError('Balance format not recognized.')
    meals={}
    for n in s.select('input.reserveFoodCheckBox'):
        raw=n.get('id','').split('---')[0]; m=ID_RE.fullmatch(raw)
        if not m: raise PortalError('Unknown meal identifier format.')
        plan,day,meal,dist,food,rest=m.groups(); key=MealKey(plan,date.fromisoformat(day.replace('_','-')),meal,dist,food,rest)
        label=n.parent.select_one('label'); box=n.find_parent(class_='foodMainCnt')
        if label is None or box is None: raise PortalError('Meal structure changed.')
        prices=[integer(x.get_text(strip=True)) for x in label.select('span.reserveFoodType')]; prices=[x for x in prices if x is not None]
        price=prices[0] if len(prices)==1 else None
        name=label.get_text(' ',strip=True); flag=n.get('data-prechecked','').lower(); count=integer(n.get('data-precount',''))
        if flag not in ('true','false') or count is None: raise PortalError('Meal state missing.')
        reserved=flag=='true'; enabled=not n.has_attr('disabled'); supported=not n.get('data-food-options') and not box.select('select') and not reserved and count==0 and price is not None
        item=Meal(key,raw,name,price,reserved,count,enabled,supported)
        old=meals.get(key)
        if old is not None and old!=item: raise PortalError('Conflicting duplicate meal controls; stopped.')
        meals[key]=item
    pushes=[]
    for script in s.select('script'):
        pushes.extend(re.findall(r'message\.push\("([^"\r\n]*)"\)',script.get_text()))
    outcome=pushes[1] if len(pushes)==2 and pushes[1] in ('true','false') else ''
    return Menu(meals,balance,week.get_text(' ',strip=True),pushes[0] if outcome else '',outcome)

def parse_catalog(html):
    s=soup(html); g=s.select_one('#PersonGroup'); w=s.select_one('#EWalletId')
    if g is None or w is None: raise PortalError('Reservation page missing group or wallet selector.')
    return ([(n['value'],n.get_text(' ',strip=True)) for n in g.select('option[value]')],[(n['value'],n.get_text(' ',strip=True)) for n in w.select('option[value]')])

class Client:
    def __init__(self,auth=None): self.auth=auth or Auth(); self.http=self.auth.http

    def reservation_journal(self):
        scope = credential_scope(self.auth.account_hash)
        return LocalJournal(Path.home() / '.ut-dining-desktop' / f'{scope}.json')

    def request(self,method,path,data=None,write=False):
        headers={}
        if method=='POST': headers={'Origin':BASE,'Referer':BASE+'/Reserves','X-Requested-With':'XMLHttpRequest','Content-Type':'application/x-www-form-urlencoded; charset=UTF-8'}
        options = {}
        if write:
            timeouts = self.http.timeout.as_dict()
            if timeouts['read'] is not None:
                timeouts['read'] = max(timeouts['read'], WRITE_RESPONSE_TIMEOUT)
            options['timeout'] = httpx.Timeout(**timeouts)
        try:
            r = self.http.request(method, BASE + path, content=urlencode(data) if data else None,
                                  headers=headers, follow_redirects=not write, **options)
        except (httpx.TimeoutException,httpx.TransportError):
            if write: raise UncertainWrite('Reservation response lost; server may still be processing.') from None
            raise TemporaryError('Network request failed or timed out.') from None
        if r.status_code==401 or r.url.host!='dining2.ut.ac.ir' or r.url.path.lower().startswith('/account/') or 'name="Password"' in r.text and 'name="Username"' in r.text:
            if write: raise UncertainWrite('Session changed during submission.')
            raise SessionExpired('Session expired.')
        if write and 300<=r.status_code<400: raise UncertainWrite('Unexpected redirect during submission.')
        if r.status_code==429 or r.status_code>=500:
            delay = retry_after(r.headers.get('Retry-After', ''))
            if r.status_code==429 and delay is None:
                raise StopJob('Server rate limit (429); stopped. Retry manually later.')
            if write:
                raise UncertainWrite(f'HTTP {r.status_code} during submission; outcome unknown.', delay or 0)
            raise TemporaryError(f'Server HTTP {r.status_code}.', delay or 0)
        if r.status_code!=200: raise StopJob(f'Unexpected HTTP {r.status_code}; stopped.')
        return r
    def read(self,method,path,data=None):
        try: return self.request(method,path,data)
        except SessionExpired:
            if not AUTO_REAUTH: raise
            self.auth.begin(); return self.request(method,path,data)
    def catalog(self): return parse_catalog(self.read('GET','/Reserves').text)
    def restaurants(self,group):
        r=self.read('POST','/Reserves/GetRestaurantByPersonGroup',{'personGroupId':group})
        try:
            data=r.json()
            if not isinstance(data,list) or any(x.get('HasError') for x in data): raise ValueError()
            return [(str(x['id']),str(x['value'])) for x in data]
        except (ValueError,TypeError,KeyError,AttributeError): raise PortalError('Unexpected restaurant response.') from None
    def menu(self,group,restaurant,week='current'):
        data={'personGroupId':group,'restId':restaurant,'isKiosk':'false'}
        # Reset page context; Next is observed to advance one week.
        self.read('POST','/Reserves/GetReservePage',data)
        r=self.read('POST','/Reserves/GetCurrentReservePage',data)
        if week=='next': r=self.read('POST','/Reserves/GetNextReservePage',data)
        return parse_menu(r.text)
    def locate(self,job):
        # Refresh the outer reservation page exactly like the manual workflow.
        groups,wallets=self.catalog()
        if job.group not in dict(groups) or job.wallet not in dict(wallets): raise StopJob('Group or wallet no longer available.')
        if job.restaurant not in dict(self.restaurants(job.group)): raise StopJob('Restaurant no longer available.')
        for week in ('current','next'):
            menu=self.menu(job.group,job.restaurant,week)
            if job.key in menu.meals: return menu,menu.meals[job.key]
        raise StopJob('Selected meal not found in current or next week.')
    def submit(self,job,meal):
        if meal.reserved or not meal.enabled or not meal.supported or meal.key!=job.key or meal.price is None or meal.price>job.price_cap: raise StopJob('Meal cannot be submitted safely.')
        data={'DataId[]':meal.server_id+'tfco1pco0options||diet:0','type':'Index','personGroupId':job.group,'restId':job.restaurant,'firstEWalletId':job.wallet}
        r=self.request('POST','/Reserves/Index',data,write=True)
        try: return parse_menu(r.text)
        except PortalError: raise UncertainWrite('Unrecognized reservation response.') from None
