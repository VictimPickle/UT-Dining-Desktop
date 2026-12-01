import threading
from config import MIN_RETRY, MAX_ATTEMPTS
from models import TemporaryError, UncertainWrite, StopJob, PortalError

MONEY_WORDS=('موجودی','اعتبار','کیف پول','کمبود','وجه','پرداخت','balance','credit','fund','payment','money')

def money_error(message): return any(word in message.lower() for word in MONEY_WORDS)

class Scheduler:
    def __init__(self,client,log=print,stop=None):
        self.client=client; self.log=log; self.stop=stop or threading.Event(); self.lock=threading.Lock()
    def wait(self,seconds):
        if self.stop.wait(seconds): raise StopJob('Stopped by user.')
    def verify_uncertain(self,job):
        # Never blindly retry a request that may still execute on the server.
        for delay in (MIN_RETRY, 2*MIN_RETRY):
            self.wait(delay)
            try:
                _,meal=self.client.locate(job)
                if meal.reserved: return 'Reserved (verified after lost response)'
            except PortalError: pass
        raise StopJob('Uncertain transaction: not confirmed after refresh. Check portal before resubmitting.')
    def run(self,job):
        with self.lock:
            for attempt in range(1,MAX_ATTEMPTS+1):
                if self.stop.is_set(): raise StopJob('Stopped by user.')
                self.log(f'Attempt {attempt}/{MAX_ATTEMPTS}: {job.name}')
                try:
                    menu,meal=self.client.locate(job)
                except TemporaryError:
                    if attempt==MAX_ATTEMPTS: raise StopJob('Read retry budget exhausted.')
                    self.wait(min(60,MIN_RETRY*2**(attempt-1))); continue
                if meal.reserved: return 'Already reserved (verified)'
                if not meal.enabled: raise StopJob('Meal currently unavailable or disabled.')
                if not meal.supported or meal.price is None: raise StopJob('Unsupported selection or unknown price.')
                if meal.price>job.price_cap: raise StopJob('Price increased; approval required.')
                if meal.price>menu.balance: raise StopJob('Insufficient balance; no submission made.')
                if self.stop.is_set(): raise StopJob('Stopped by user.')
                try: result=self.client.submit(job,meal)
                except UncertainWrite: return self.verify_uncertain(job)
                found=result.meals.get(job.key)
                if found and found.reserved: return 'Reserved (verified in response)'
                if money_error(result.message): raise StopJob('Payment/balance error; stopped.')
                if result.outcome!='false': return self.verify_uncertain(job)
                self.log('Portal returned an explicit failure; refreshing before retry.')
                if attempt==MAX_ATTEMPTS: break
                self.wait(min(60,MIN_RETRY*2**(attempt-1)))
            raise StopJob('Maximum attempts reached; check portal before scheduling again.')
