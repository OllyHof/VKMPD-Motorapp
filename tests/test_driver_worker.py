import threading
import time
import unittest

import driver_tasks
from driver_worker import INTERFACE_SILENCE, DriverWorker
from motor_controller import Interrupted, MotorController
from motor_learning import MotorLearning
from simulated_driver import SimulatedDriver, connected_to


class WorkerTest(unittest.TestCase):
    def setUp(self):
        self.driver = SimulatedDriver()
        patch = connected_to(self.driver)
        patch.start()
        self.addCleanup(patch.stop)
        self.controller = MotorController()
        self.controller.connect("COM1", 1)
        self.learning = MotorLearning(self.controller)
        self.problems = []
        self.worker = DriverWorker(self.controller, self.problems.append)
        self.addCleanup(self.worker.close)

    def wait_for(self, condition, seconds=4, dispatch=True):
        end = time.monotonic() + seconds
        while not condition():
            self.assertLess(time.monotonic(), end, "timed out")
            if dispatch:
                self.worker.dispatch()
            time.sleep(0.002)

    def finish(self):
        self.wait_for(lambda: self.worker.idle)

    def stop(self, done=None, failed=None):
        self.worker.submit_urgent(lambda: driver_tasks.stop(self.controller, self.learning), done, failed)

    def move(self, target=90):
        return self.controller.move_to(target, 3600, 3600, 600, 1500, "graden")

    def test_callbacks_run_in_the_dispatching_thread(self):
        seen = []
        self.worker.submit(threading.get_ident, lambda worker: seen.append((worker, threading.get_ident())))
        self.worker.submit(lambda: 1 / 0, failed=lambda exc: seen.append(type(exc)))
        self.finish()
        self.assertNotEqual(seen[0][0], seen[0][1])
        self.assertEqual((seen[0][1], seen[1]), (threading.get_ident(), ZeroDivisionError))

    def test_stop_drops_a_waiting_move(self):
        self.driver.reply_delay = 0.02
        errors = []
        self.worker.submit(self.controller.read_settings, failed=errors.append)
        self.worker.submit(self.move, failed=errors.append)
        time.sleep(0.05)
        self.driver.writes.clear()
        self.stop()
        self.finish()
        self.assertEqual(self.driver.writes, [(0x0040, 0)])
        self.assertEqual([type(error) for error in errors], [Interrupted] * 2)

    def test_stop_interrupts_a_running_move_before_it_starts(self):
        """Wherever the stop arrives, nothing may follow it."""
        for delay in (0.0, 0.02, 0.05, 0.08, 0.11, 0.14, 0.17):
            with self.subTest(delay=delay):
                self.driver.reply_delay = 0.02
                self.driver.writes.clear()
                self.worker.submit(self.move)
                time.sleep(delay)
                self.stop()
                self.finish()
                self.assertEqual(self.driver.writes[-1], (0x0040, 0))
                self.assertEqual(self.driver.writes.count((0x0040, 0)), 1)

    def test_stop_waits_for_one_message_at_most(self):
        self.driver.reply_delay = 0.05
        self.worker.submit(self.controller.read_settings)  # about 0.7 s of messages
        time.sleep(0.08)
        started, sent = time.monotonic(), []
        self.stop(lambda _result: sent.append(time.monotonic() - started))
        self.wait_for(lambda: sent)
        self.assertLess(sent[0], 0.2)

    def test_stop_is_repeated_when_no_answer_comes(self):
        answers, real = [], self.driver.answer
        self.driver.answer = lambda frame: answers.append(frame) or (real(frame) if len(answers) > 2 else b"")
        done = []
        self.stop(done.append)
        self.wait_for(lambda: done)
        self.assertEqual(len(answers), 3)
        self.assertEqual(self.driver.writes[-1], (0x0040, 0))

    def test_stop_during_the_start_of_learning_always_ends_it(self):
        for delay in (0.0, 0.03, 0.06, 0.09, 0.12, 0.15):
            with self.subTest(delay=delay):
                self.driver.reply_delay = 0.02
                self.driver.learning_seconds = 60
                self.driver.writes.clear()
                self.worker.submit(self.learning.start)
                time.sleep(delay)
                self.stop()
                self.finish()
                self.assertFalse(self.controller.learning)
                if (0x00E1, 1) in self.driver.writes:
                    self.assertEqual(self.driver.writes[-2:], [(0x0040, 0), (0x00E1, 0)])
                else:
                    self.assertEqual(self.driver.writes, [(0x0040, 0)])

    def test_two_word_values_are_never_split(self):
        for delay in (0.0, 0.03, 0.05, 0.07, 0.09):
            self.driver.reply_delay = 0.02
            self.driver.writes.clear()
            self.worker.submit(lambda: self.controller.write_pid("Positieregeling", 6, 0.2, 0.02))
            time.sleep(delay)
            self.stop()
            self.finish()
            pid = [address for address, _value in self.driver.writes if address != 0x0040]
            self.assertEqual(len(pid) % 2, 0, pid)

    def test_connecting_is_never_left_half_done(self):
        for delay in (0.0, 0.05, 0.1, 0.2):
            with self.subTest(delay=delay):
                self.driver.reply_delay = 0.01
                self.driver.set_position(1000)
                errors = []
                self.worker.submit(lambda: driver_tasks.connect(
                    self.controller, "COM1", 1, 9600, "E", "graden"), failed=errors.append)
                time.sleep(delay)
                self.stop()
                self.finish()
                self.assertEqual(self.controller.raw_zero, 1000)
                self.assertIn((0x0040, 0), self.driver.writes)

    def test_scan_can_be_stopped(self):
        self.driver.online = False
        self.driver.reply_delay = 0.001
        errors = []
        self.worker.submit(lambda: driver_tasks.scan(self.controller, ["COM1"], None, "graden"), failed=errors.append)
        time.sleep(0.2)
        self.stop()
        self.wait_for(lambda: errors, seconds=1)
        self.assertIsInstance(errors[0], Interrupted)
        self.assertIsNone(self.controller.client)

    def test_keeps_the_driver_awake_without_any_task(self):
        self.worker.submit(lambda: self.controller.apply_settings({0x0095: 10}))
        self.finish()
        self.driver.counts_per_second = 10
        self.worker.submit(self.move)
        self.wait_for(lambda: self.driver.moving)
        self.driver.request_times.clear()
        end = time.monotonic() + 1.5
        self.wait_for(lambda: time.monotonic() > end)
        times = self.driver.request_times
        self.assertGreaterEqual(len(times), 3)
        self.assertLess(max(b - a for a, b in zip(times, times[1:])), 0.8)

    def test_motor_stops_when_the_interface_hangs(self):
        self.worker.submit(lambda: self.controller.apply_settings({0x0095: 10}))
        self.finish()
        self.driver.request_times.clear()
        self.worker.dispatch()
        hung = time.monotonic()
        time.sleep(INTERFACE_SILENCE + 1)  # no dispatch: the window does not respond
        self.assertLess(self.driver.request_times[-1] - hung, INTERFACE_SILENCE + 0.2)
        self.worker.dispatch()  # the window responds again
        count = len(self.driver.request_times)
        self.wait_for(lambda: len(self.driver.request_times) > count, seconds=1)

    def test_close_runs_the_last_task_and_closes_the_port(self):
        self.driver.reply_delay = 0.02
        self.worker.submit(self.controller.read_settings)
        time.sleep(0.03)
        started = time.monotonic()
        self.assertEqual(self.worker.close(lambda: self.controller.stop() or "klaar"), "klaar")
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertEqual(self.driver.writes[-1], (0x0040, 0))
        self.assertIsNone(self.controller.client)


if __name__ == "__main__":
    unittest.main()
