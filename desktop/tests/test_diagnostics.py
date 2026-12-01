"""Request timing and global cooldown regression tests (no live requests)."""
import unittest
from unittest.mock import patch
import httpx
from client import Client
from models import UncertainWrite, TemporaryError, StopJob
from watcher import Watcher, POLL_SECONDS
from test_watcher import Portal, task, DAYS, START
from test_recovery import FakeAuth

class RequestLogTests(unittest.TestCase):
    def test_request_log_excludes_form_query_response_and_headers(self):
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text='secret-response'))) as http:
            c=Client(FakeAuth(http)); logs=[]; c.request_log=logs.append
            with patch('client.monotonic', side_effect=[10, 12.5]):
                c.request('POST','/Reserves/Index?secret-query=1',{'key':'secret-body'},write=True)
            self.assertIn('POST /Reserves/Index | 200 | 2.5s',logs[-1])
            self.assertNotIn('secret', '\n'.join(logs))
    def test_timeout_types_and_no_automatic_write_replay(self):
        for error in (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout):
            with self.subTest(error=error.__name__):
                calls=[]; logs=[]
                def handler(req):
                    calls.append(req); raise error('secret-exception')
                with httpx.Client(transport=httpx.MockTransport(handler)) as http:
                    c=Client(FakeAuth(http)); c.request_log=logs.append
                    with self.assertRaisesRegex(UncertainWrite,error.__name__):
                        c.request('POST','/Reserves/Index',write=True)
                self.assertEqual(len(calls),1)
                self.assertIn(error.__name__, logs[-1]); self.assertNotIn('secret', '\n'.join(logs))
    def test_read_timeout_is_temporary(self):
        def handler(req): raise httpx.ReadTimeout('no response')
        with httpx.Client(transport=httpx.MockTransport(handler)) as http:
            c=Client(FakeAuth(http))
            with self.assertRaisesRegex(TemporaryError,'ReadTimeout'):
                c.request('GET','/Reserves')
    def test_rate_limit_logged_and_stops(self):
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(429))) as http:
            c=Client(FakeAuth(http)); logs=[]; c.request_log=logs.append
            with self.assertRaises(StopJob): c.request('GET','/Reserves')
            self.assertIn('429',logs[-1])

class CooldownTests(unittest.TestCase):
    def test_first_uncertain_write_pauses_all_groups_without_immediate_reads(self):
        p=Portal(); p.available={('l','a',d) for d in DAYS[:2]}|{('d','a',DAYS[0])}
        p.failures[('l','a',DAYS[0])]=['lost']
        w=Watcher(p,lambda _:None,clock=lambda:START)
        pauses=[]
        def pause(seconds):
            pauses.append(seconds)
            if len(pauses)==1:
                self.assertEqual(seconds,POLL_SECONDS)
                self.assertEqual(p.submits,[('l','a',DAYS[0])])
                self.assertEqual(p.reads,[('l','a','current')])
                p.booked.add(('l','a',DAYS[0]))
            w.check_stop()
        w.pause=pause
        lunch=task(days=(0,1),rests=('a',)); dinner=task('d',days=(0,),rests=('a',))
        w.run([lunch,dinner],wait=False)
        self.assertEqual(p.submits,[('l','a',DAYS[0]),('l','a',DAYS[1]),('d','a',DAYS[0])])
        self.assertEqual(pauses,[POLL_SECONDS])
        self.assertEqual(lunch.results[DAYS[0]].status,'رزرو شده')
    def test_failed_followup_does_not_send_other_writes(self):
        p=Portal(); p.available={('l','a',d) for d in DAYS[:2]}|{('d','a',DAYS[0])}
        p.failures[('l','a',DAYS[0])]=['lost']
        w=Watcher(p,lambda _:None,clock=lambda:START); pauses=[]
        def pause(seconds):
            pauses.append(seconds)
            if len(pauses)<=2:
                self.assertEqual(p.submits,[('l','a',DAYS[0])]); p.offline=(len(pauses)==1)
            if len(pauses)==2: p.booked.add(('l','a',DAYS[0]))
            if len(pauses)>10: self.fail('unexpected extra polls')
        w.pause=pause
        w.run([task(days=(0,1),rests=('a',)),task('d',days=(0,),rests=('a',))])
        self.assertEqual(pauses,[POLL_SECONDS,POLL_SECONDS]); self.assertEqual(len(p.submits),3)
