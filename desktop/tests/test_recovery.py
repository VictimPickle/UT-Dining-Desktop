"""Regression tests for real-world timeout / expired-session sequences."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from auth import Auth
from client import Client, parse_menu
from models import PortalError, StopJob, TemporaryError, UncertainWrite
from recovery import LocalJournal
from watcher import Watcher, POLL_SECONDS, MAX_RECOVERY_FAILURES, MAX_VERIFY_CYCLES
from test_core import html, job
from test_watcher import Portal, task, DAYS, START


class FakeAuth:
    def __init__(self, http, on_login=lambda: None):
        self.http = http
        self.logins = 0
        self.on_login = on_login

    def reauthenticate(self):
        self.logins += 1
        self.on_login()


class SessionTests(unittest.TestCase):
    def test_expiry_during_next_restarts_entire_menu(self):
        paths = []
        def handler(req):
            path = req.url.path
            paths.append(path)
            if path.endswith('GetNextReservePage') and paths.count(path) == 1:
                return httpx.Response(401)
            return httpx.Response(200, text=html())
        with httpx.Client(transport=httpx.MockTransport(handler)) as http:
            auth = FakeAuth(http)
            result = Client(auth).menu('283', '173', 'next')
        self.assertEqual(len(result.meals), 1)
        self.assertEqual(auth.logins, 1)
        self.assertEqual(paths, ['/Reserves/GetReservePage', '/Reserves/GetCurrentReservePage',
                                 '/Reserves/GetNextReservePage', '/Reserves',
                                 '/Reserves/GetReservePage', '/Reserves/GetCurrentReservePage',
                                 '/Reserves/GetNextReservePage'])

    def test_repeated_expiry_becomes_temporary_error(self):
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(401))) as http:
            auth = FakeAuth(http)
            with self.assertRaises(TemporaryError): Client(auth).catalog()
        self.assertEqual(auth.logins, 1)

    def test_authentication_transport_error_becomes_temporary(self):
        def offline(): raise httpx.ReadTimeout('login response lost')
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(401))) as http:
            auth = FakeAuth(http, offline)
            with self.assertRaises(TemporaryError): Client(auth).catalog()
        self.assertEqual(auth.logins, 1)

    def test_authentication_rejection_stops(self):
        def rejected(): raise PortalError('Login rejected')
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(401))) as http:
            auth = FakeAuth(http, rejected)
            with self.assertRaisesRegex(PortalError, 'Login rejected'): Client(auth).catalog()
        self.assertEqual(auth.logins, 1)

    def test_expired_write_is_never_replayed(self):
        writes = []
        def handler(req):
            writes.append(req.url.path)
            return httpx.Response(401)
        with httpx.Client(transport=httpx.MockTransport(handler)) as http:
            auth = FakeAuth(http)
            meal = next(iter(parse_menu(html()).meals.values()))
            with self.assertRaises(UncertainWrite): Client(auth).submit(job(), meal)
        self.assertEqual(auth.logins, 0)
        self.assertEqual(writes, ['/Reserves/Index'])

    def test_rate_limit_on_read_stops_without_login(self):
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(429))) as http:
            auth = FakeAuth(http)
            with self.assertRaises(StopJob): Client(auth).catalog()
        self.assertEqual(auth.logins, 0)

    def test_fresh_login_preserves_account_identity(self):
        with httpx.Client() as http:
            auth = Auth(http)
            auth.account_hash = 'previous-account'
            http.cookies.set('old_session', 'fake')
            def begin():
                self.assertFalse(http.cookies)
                self.assertEqual(auth.account_hash, 'previous-account')
                auth._selection_confirmed = True
            with patch.object(auth, 'begin', side_effect=begin): auth.reauthenticate()
        self.assertEqual(auth.account_hash, 'previous-account')

    def test_fresh_login_cannot_silently_change_account(self):
        with httpx.Client() as http:
            auth = Auth(http)
            auth.account_hash = 'previous-account'
            with patch.object(auth, 'begin'):
                with self.assertRaisesRegex(PortalError, 'could not be confirmed'): auth.reauthenticate()


class RecoveryTests(unittest.TestCase):
    def watcher(self, portal, journal=None, on_pause=lambda s, w: None):
        pauses = []
        w = Watcher(portal, lambda _: None, clock=lambda: START, journal=journal)
        def pause(seconds):
            pauses.append(seconds)
            if len(pauses) > 40: raise AssertionError('unbounded recovery')
            on_pause(seconds, w)
            w.check_stop()
        w.pause = pause
        return w, pauses

    def test_two_uncertain_writes_then_outage_then_recovery(self):
        class UnstablePortal(Portal):
            def submit(self, job, meal):
                try:
                    return super().submit(job, meal)
                finally:
                    if len(self.submits) == 2: self.offline = True
        p = UnstablePortal()
        p.available = {('l','a',d) for d in DAYS[:3]} | {('d','a',DAYS[0])}
        p.failures[('l','a',DAYS[0])] = ['lost']
        p.failures[('l','a',DAYS[1])] = ['lost']
        def recover(s, w):
            if s == POLL_SECONDS and p.offline:
                p.offline = False
                p.booked.add(('l','a',DAYS[1]))
        with tempfile.TemporaryDirectory() as td:
            j = LocalJournal(Path(td)/'state.json')
            w, pauses = self.watcher(p, j, recover)
            lunch, dinner = task(days=(0,1,2), rests=('a',)), task('d',days=(0,),rests=('a',))
            w.run([lunch,dinner],wait=False)
            self.assertEqual(p.submits, [('l','a',DAYS[0]),('l','a',DAYS[1]),('l','a',DAYS[2]),('d','a',DAYS[0])])
            self.assertEqual(lunch.results[DAYS[0]].status, 'نیازمند بررسی')
            self.assertEqual(lunch.results[DAYS[1]].status, 'رزرو شده')
            self.assertEqual(lunch.results[DAYS[2]].status, 'رزرو شده')
            self.assertEqual(dinner.results[DAYS[0]].status, 'رزرو شده')
            self.assertIsNotNone(j.get('l',DAYS[0]))
            self.assertIsNone(j.get('l',DAYS[1]))
            self.assertIn(POLL_SECONDS,pauses)

    def test_now_recovers_without_restarting_plan(self):
        p=Portal(); p.offline=True; p.available.add(('l','a',DAYS[0]))
        w, pauses=self.watcher(p,on_pause=lambda s,w:setattr(p,'offline',False))
        w.run([task(days=(0,),rests=('a',))],wait=False)
        self.assertEqual(pauses,[POLL_SECONDS]); self.assertEqual(len(p.submits),1)

    def test_now_has_bounded_outage_recovery(self):
        p=Portal(); p.offline=True
        w, pauses=self.watcher(p); selected=task(days=(0,))
        w.run([selected],wait=False)
        self.assertEqual(pauses,[POLL_SECONDS]*(MAX_RECOVERY_FAILURES-1))
        self.assertEqual(selected.results[DAYS[0]].status,'خطای موقت')
        self.assertFalse(p.submits)

    def test_unknown_persists_after_restart_and_changed_priority(self):
        p=Portal(); p.available={('l','a',DAYS[0]),('l','b',DAYS[0])}
        p.failures[('l','a',DAYS[0])]=['lost']
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'state.json'
            w,pauses=self.watcher(p,LocalJournal(path))
            w.run([task(days=(0,),rests=('a',))],wait=False)
            self.assertEqual(pauses.count(POLL_SECONDS),MAX_VERIFY_CYCLES)
            j=LocalJournal(path); self.assertEqual(j.get('l',DAYS[0]),['a','A'])
            w,_=self.watcher(p,j); second=task(days=(0,),rests=('b',))
            w.run([second],wait=False)
            self.assertEqual(p.submits,[('l','a',DAYS[0])])
            self.assertEqual(second.results[DAYS[0]].status,'نیازمند بررسی')
            p.booked.add(('l','a',DAYS[0]))
            w,_=self.watcher(p,LocalJournal(path)); third=task(days=(0,),rests=('b',))
            w.run([third],wait=False)
            self.assertEqual(third.results[DAYS[0]].status,'رزرو شده')
            self.assertIsNone(LocalJournal(path).get('l',DAYS[0]))
            self.assertEqual(len(p.submits),1)

    def test_journal_is_written_before_submit(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'state.json'
            class CrashPortal(Portal):
                def submit(self, job, meal):
                    self.assertion = LocalJournal(path).get(job.group,meal.key.day)
                    raise RuntimeError('simulated unexpected failure')
            p=CrashPortal(); p.available.add(('l','a',DAYS[0]))
            w,_=self.watcher(p,LocalJournal(path))
            with self.assertRaises(RuntimeError): w.run([task(days=(0,),rests=('a',))])
            self.assertEqual(p.assertion,['a','A'])
            self.assertEqual(LocalJournal(path).get('l',DAYS[0]),['a','A'])

    def test_journal_write_failure_prevents_payment(self):
        with tempfile.TemporaryDirectory() as td:
            j=LocalJournal(Path(td)/'state.json')
            p=Portal(); p.available.add(('l','a',DAYS[0]))
            w,_=self.watcher(p,j)
            with patch.object(j,'put',side_effect=StopJob('cannot save')):
                w.run([task(days=(0,),rests=('a',))],wait=False)
            self.assertFalse(p.submits)

    def test_corrupt_journal_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'state.json'; path.write_text('{bad',encoding='utf-8')
            with self.assertRaises(StopJob): LocalJournal(path)

    def test_preview_does_not_create_journal(self):
        p=Portal(); p.available.add(('l','a',DAYS[0]))
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'state.json'; j=LocalJournal(path)
            w,_=self.watcher(p,j); w.run([task(days=(0,),rests=('a',))],wait=False,preview=True)
            self.assertFalse(path.exists()); self.assertFalse(p.submits)

    def test_rate_limit_during_verification_keeps_pending(self):
        p=Portal(); p.available.add(('l','a',DAYS[0])); p.failures[('l','a',DAYS[0])]=['lost']
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'state.json'
            w,pauses=self.watcher(p,LocalJournal(path),lambda s,w:setattr(p,'rate_limit',True))
            selected=task(days=(0,),rests=('a',)); w.run([selected],wait=False)
            self.assertEqual(len(p.submits),1)
            self.assertEqual(selected.results[DAYS[0]].status,'نیازمند بررسی')
            self.assertIsNotNone(LocalJournal(path).get('l',DAYS[0]))
            self.assertEqual(pauses,[POLL_SECONDS])


if __name__ == '__main__': unittest.main()
