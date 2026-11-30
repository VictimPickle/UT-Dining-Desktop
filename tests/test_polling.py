"""Exercise the actual wait and run loop, without replacing Watcher.pause."""
import unittest
from threading import Event, Thread
from unittest.mock import patch
from models import StopJob
from watcher import Watcher, POLL_SECONDS
from test_watcher import Portal, task, DAYS, START


class SimulatedClock:
    def __init__(self, callback=lambda _: None):
        self.elapsed = 0.0
        self.wall = 100000.0
        self.callback = callback
        self.stopped = False
        self.waits = []

    def is_set(self):
        return self.stopped

    def wait(self, seconds):
        self.waits.append(seconds)
        self.elapsed += seconds
        self.wall += seconds
        if len(self.waits) > 1600:
            raise AssertionError('Polling did not terminate')
        self.callback(self)
        return self.stopped

    def patches(self):
        return patch.multiple('watcher', monotonic=lambda: self.elapsed,
                              time=lambda: self.wall)


class PollingTests(unittest.TestCase):
    def test_four_intervals_then_open(self):
        portal = Portal()
        logs, statuses = [], []
        def open_after_four(clock):
            if clock.elapsed >= 4 * POLL_SECONDS:
                portal.available.add(('l', 'a', DAYS[0]))
        clock = SimulatedClock(open_after_four)
        selected = task(days=(0,), rests=('a',))
        watcher = Watcher(portal, logs.append, clock, clock=lambda: START,
                          status=statuses.append)
        with clock.patches():
            watcher.run([selected])
        self.assertEqual(clock.elapsed, 1200)
        self.assertEqual(portal.submits, [('l', 'a', DAYS[0])])
        self.assertEqual(sum(m.startswith('شروع بررسی شماره ') for m in logs), 5)
        self.assertEqual(sum(m.startswith('پایان بررسی شماره ') for m in logs), 4)
        self.assertEqual(sum(m.endswith('05:00') for m in statuses), 4)
        self.assertEqual(sum(m.endswith('00:01') for m in statuses), 4)
        self.assertGreaterEqual(portal.reads.count(('l', 'a', 'current')), 5)

    def test_network_loss_then_recover(self):
        portal = Portal()
        portal.offline = True
        def recover(clock):
            if clock.elapsed >= 2 * POLL_SECONDS:
                portal.offline = False
                portal.available.add(('l', 'a', DAYS[0]))
        clock = SimulatedClock(recover)
        logs = []
        watcher = Watcher(portal, logs.append, clock, clock=lambda: START)
        with clock.patches():
            watcher.run([task(days=(0,), rests=('a',))])
        self.assertEqual(clock.elapsed, 600)
        self.assertEqual(portal.submits, [('l', 'a', DAYS[0])])
        self.assertEqual(sum(m.startswith('شروع بررسی شماره ') for m in logs), 3)

    def test_resume_from_sleep(self):
        def resume(clock):
            clock.wall += 400
        clock = SimulatedClock(resume)
        watcher = Watcher(Portal(), stop=clock)
        with clock.patches():
            watcher.pause(POLL_SECONDS)
        self.assertEqual(clock.waits, [1.0])

    def test_stop_during_countdown(self):
        def stop_after_three(clock):
            if clock.elapsed >= 3:
                clock.stopped = True
        clock = SimulatedClock(stop_after_three)
        portal = Portal()
        selected = task(days=(0,), rests=('a',))
        watcher = Watcher(portal, lambda _: None, clock, clock=lambda: START)
        with clock.patches():
            watcher.run([selected])
        self.assertEqual(clock.elapsed, 3)
        self.assertFalse(portal.submits)
        self.assertEqual(selected.results[DAYS[0]].status, 'متوقف شد')

    def test_normal_retry_delay(self):
        clock = SimulatedClock()
        statuses = []
        watcher = Watcher(Portal(), stop=clock, status=statuses.append)
        with clock.patches():
            watcher.pause(5)
        self.assertEqual(clock.waits, [5])
        self.assertFalse(statuses)

    def test_actual_thread_event_repeated_polling(self):
        portal = Portal()
        stop = Event()
        finished = Event()
        logs, failures = [], []
        def log(message):
            logs.append(message)
            if message == 'شروع بررسی شماره 4':
                portal.available.add(('l', 'a', DAYS[0]))
        watcher = Watcher(portal, log, stop, clock=lambda: START)
        def run():
            try:
                watcher.run([task(days=(0,), rests=('a',))])
            except BaseException as exc:
                failures.append(exc)
            finally:
                finished.set()
        with patch('watcher.POLL_SECONDS', 0.03):
            worker = Thread(target=run, daemon=True)
            worker.start()
            try:
                self.assertTrue(finished.wait(3), 'Worker never completed its polls')
            finally:
                stop.set()
                worker.join(1)
        self.assertFalse(failures)
        self.assertEqual(portal.submits, [('l', 'a', DAYS[0])])
        self.assertEqual(sum(m.startswith('شروع بررسی شماره ') for m in logs), 4)


if __name__ == '__main__':
    unittest.main()
