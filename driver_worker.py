"""Runs all driver communication on one background thread, with stop commands first."""
from __future__ import annotations

import queue
import threading
import time
from collections import deque

from motor_controller import Interrupted

INTERFACE_SILENCE = 2.0  # seconds


class DriverWorker:
    """Executes tasks one by one, so only this thread uses the serial port.

    An urgent task drops all waiting tasks and interrupts the running one before its next
    message to the driver. Callbacks run in the thread that calls dispatch(), which the
    interface must do regularly from its own timer.
    """
    def __init__(self, controller, keep_alive_failed=None):
        self.controller = controller
        self.keep_alive_failed = keep_alive_failed
        self._condition = threading.Condition()
        self._urgent, self._normal = deque(), deque()
        self._results = queue.SimpleQueue()
        self._running = False
        self._running_urgent = False
        self._closing = False
        self._last_dispatch = self._last_keep_alive = time.monotonic()
        controller.interrupt_check = self._check_interrupt
        self._thread = threading.Thread(target=self._loop, name="driver", daemon=True)
        self._thread.start()

    # -- called by the interface ---------------------------------------------------------------
    def submit(self, task, done=None, failed=None):
        """Queue a task; done(result) or failed(error) follows through dispatch()."""
        with self._condition:
            self._normal.append((task, done, failed))
            self._condition.notify()

    def submit_urgent(self, task, done=None, failed=None):
        with self._condition:
            while self._normal:
                self.post(self._normal.popleft()[2], Interrupted())
            self._urgent.append((task, done, failed))
            self._condition.notify()

    def dispatch(self):
        """Run the callbacks of finished tasks."""
        self._last_dispatch = time.monotonic()
        while True:
            try:
                callback, argument = self._results.get_nowait()
            except queue.Empty:
                return
            callback(argument)

    @property
    def idle(self):
        with self._condition:
            return not (self._running or self._urgent or self._normal or not self._results.empty())

    def close(self, last_task=None, timeout=4):
        """Interrupt everything, run last_task, close the port and return the task's result."""
        outcome = []

        def finish():
            try:
                if last_task:
                    outcome.append(last_task())
            finally:
                self.controller.close()
        with self._condition:
            self._normal.clear()
            self._urgent.append((finish, None, None))
            self._closing = True
            self._condition.notify()
        self._thread.join(timeout)
        return outcome[0] if outcome else None

    # -- called by tasks -------------------------------------------------------------------------
    def post(self, callback, argument):
        """Let the interface thread call callback(argument), for example to show progress."""
        if callback:
            self._results.put((callback, argument))

    # -- background thread -----------------------------------------------------------------------
    def _check_interrupt(self):
        if self._urgent and not self._running_urgent and threading.current_thread() is self._thread:
            raise Interrupted()

    def _keep_alive_wait(self):
        """Return the seconds until the driver needs a message, or None when it needs none.

        The driver stops the motor when it hears nothing. That must also happen when the
        interface hangs, because the stop button does not work then either.
        """
        timeout = self.controller.comm_timeout
        if not self.controller.client or not timeout:
            return None
        now = time.monotonic()
        if now - self._last_dispatch > INTERFACE_SILENCE:
            return 0.1
        last = max(self.controller.last_request, self._last_keep_alive)
        return max(0.0, last + timeout / 3 - now)

    def _next(self):
        """Wait for work; return (urgent, task) or None when a keep-alive message is due."""
        with self._condition:
            while True:
                if self._urgent or self._normal:
                    self._running_urgent = bool(self._urgent)
                    self._running = True
                    return (self._urgent or self._normal).popleft()
                wait = self._keep_alive_wait()
                if wait == 0:
                    self._running = True
                    return None
                self._condition.wait(wait)

    def _loop(self):
        while True:
            job = self._next()
            if job is None:
                self._last_keep_alive = time.monotonic()
                job = (self.controller.keep_alive, None, self.keep_alive_failed)
            task, done, failed = job
            try:
                result = task()
            except (Exception, Interrupted) as exc:
                self.post(failed, exc)
            else:
                self.post(done, result)
            with self._condition:
                self._running = self._running_urgent = False
                if self._closing and not self._urgent:
                    return
