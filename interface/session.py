"""Everything between the screens and the driver: connection, live values and commands.

Both modes show the same session. It has no widgets: it emits signals, and the window decides
how to show them. Driver work runs in the background thread of DriverWorker.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

import driver_tasks
from app_logic import SYMMETRIC, UNLIMITED, ChartHistory, parse_register, poll_interval, unit_factor
from driver_worker import DriverWorker
from interface.fields import Fields
from interface.text import field_text
from motor_controller import Interrupted, MotorController
from motor_learning import MotorLearning

HISTORY = 3000  # samples for the graph: 5 minutes at the fastest refresh
LEARNING_BUSY = "De motor wordt ingeleerd. Wacht tot dat klaar is of stop de motor."


class Session(QObject):
    changed = Signal()                          # connection, live values or movement changed
    notice = Signal(str, str)                   # title and text that the user must see
    question = Signal(str, str, str, object)    # title, text, text of the yes button, callback
    connected = Signal(str, int, str, int)      # port, baud rate, parity, address

    def __init__(self):
        super().__init__()
        self.controller = MotorController()
        self.learning = MotorLearning(self.controller)
        self.worker = DriverWorker(self.controller, keep_alive_failed=self._poll_failed)
        self.unit = "graden"
        self.link = "off"           # off, connecting or on
        self.silent = False         # the last measurement got no answer
        self.description = ""       # port and address
        self.message = ""           # last short message; fades after a while
        self.telemetry = None
        self.move_state = None      # None, "moving" or "stopped"
        self.desired = None         # target of the last movement, in self.unit
        self.blocked = False        # a movement was cut off by a blockage and not repeated yet
        self.history = ChartHistory(HISTORY)
        self.fields = Fields()
        self.live = True
        self.always_live = False    # Operator mode needs live values to follow a movement
        self.interval = 100

        self._message_timer = QTimer(self, singleShot=True, interval=8000)
        self._message_timer.timeout.connect(self._clear_message)
        self._poll_timer = QTimer(self, singleShot=True)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_running = False
        self._dispatch_timer = QTimer(self, interval=15)
        self._dispatch_timer.timeout.connect(self.worker.dispatch)
        self._dispatch_timer.start()

    # -- messages --------------------------------------------------------------------------------
    def say(self, text, keep=False):
        """Show a short message in the header; keep=True leaves it until the next one."""
        self.message = text
        if keep:
            self._message_timer.stop()
        else:
            self._message_timer.start()
        self.changed.emit()

    def _clear_message(self):
        self.message = ""
        self.changed.emit()

    # -- background work -------------------------------------------------------------------------
    def run(self, task, done=None, title="", failed=None, interrupted=""):
        """Run a driver task in the background and pass its result to done.

        Errors go to failed, or else to a notice. A task that gives way to a stop command only
        shows a notice when interrupted says what the user should know. The task must not touch
        the interface.
        """
        def handle(exc):
            if failed:
                failed(exc)
            elif not isinstance(exc, Interrupted):
                self.notice.emit(title, str(exc))
            elif interrupted:
                self.notice.emit(title, interrupted)
        self.worker.submit(task, done, handle)

    def with_pulses(self, task):
        """Return the task with the pulses per turn applied first."""
        pulses, controller = self.fields.number("pulses"), self.controller

        def run():
            controller.pulses_per_revolution = pulses
            return task()
        return run

    # -- connecting ------------------------------------------------------------------------------
    def _may_connect(self, title):
        if self.controller.learning:
            self.notice.emit(title, LEARNING_BUSY)
        return self.link != "connecting" and not self.controller.learning

    def connect_driver(self, port, baudrate, parity, address):
        title = "Verbinding"
        if not self._may_connect(title):
            return
        try:
            address = parse_register(address, "Slave-adres")
        except ValueError as exc:
            self.notice.emit(title, str(exc))
            return
        unit = self.unit

        def done(result):
            identity, session = result
            self._start(port, baudrate, parity, address, identity, session, unit)

        def failed(exc):
            self._drop("Verbinding mislukt")
            if not isinstance(exc, Interrupted):
                self.notice.emit(title, str(exc))
        self._connecting(f"Verbinden met {port}")
        self.run(self.with_pulses(lambda: driver_tasks.connect(
            self.controller, port, address, baudrate, parity, unit)), done, failed=failed)

    def scan(self):
        title = "Driver zoeken"
        if not self._may_connect(title):
            return
        try:
            ports = MotorController.available_ports()
        except Exception as exc:
            self.notice.emit(title, f"COM-poorten ophalen mislukt: {exc}")
            return
        if not ports:
            self.notice.emit(title, "Geen COM-poorten gevonden. Sluit de USB-RS485-adapter aan.")
            return
        unit = self.unit

        def report(text):
            self.worker.post(lambda text: self.say(text, keep=True), text)

        def done(result):
            if not result:
                self._drop("")
                self.notice.emit(title, "Geen driver gevonden. Controleer de voeding, DIP-schakelaar 8 en "
                                        "de A- en B-draad.")
                return
            (port, baud, address, parity, _stopbits, identity), session = result
            self._start(port, baud, parity, address, identity, session, unit)

        def failed(exc):
            self._drop("Zoeken gestopt")
            if not isinstance(exc, Interrupted):
                self.notice.emit(title, str(exc))
        self._connecting(f"{len(ports)} COM-poort(en) gevonden, driver zoeken…")
        self.run(self.with_pulses(lambda: driver_tasks.scan(self.controller, ports, report, unit)),
                 done, failed=failed)

    def _connecting(self, message):
        self._poll_timer.stop()
        self.link = "connecting"
        self._forget_movement()
        self.say(message, keep=True)

    def _drop(self, message):
        """The session ended or did not start."""
        self._poll_timer.stop()
        self.link, self.silent = "off", False
        self._forget_movement()
        self.description = ""
        self.say(message)

    def _forget_movement(self):
        self.telemetry = self.move_state = self.desired = None
        self.blocked = False
        self.history.clear()

    def _start(self, port, baudrate, parity, address, identity, session, unit):
        self.link, self.silent = "on", False
        self._forget_movement()
        self.description = f"{port}, slave-adres {address}"
        self.connected.emit(port, baudrate, parity, address)
        notes = [f"Driver 0x{identity:04X}, nulpunt is de huidige positie"]
        if session.configuration:
            notes.append(session.configuration)
        if session.alarm_error:
            notes.append(f"alarm niet uitgezet: {session.alarm_error}")
        if unit == self.unit:
            self.telemetry = session.telemetry
            self.desired = session.telemetry.position
        self.say("; ".join(notes), keep=len(notes) > 1)
        self.schedule_poll()

    def disconnect_driver(self):
        if self.link != "on" or not self._may_connect("Verbinding"):
            return
        self.run(lambda: driver_tasks.disconnect(self.controller),
                 lambda _result: self._drop("Verbinding verbroken"), "Verbinding")

    # -- live values -----------------------------------------------------------------------------
    def schedule_poll(self):
        """Plan the next measurement; only one is ever planned or running."""
        if self.link == "on" and (self.live or self.always_live) and not self._poll_running:
            self._poll_timer.start(poll_interval(str(self.interval)))
        else:
            self._poll_timer.stop()

    def set_always_live(self, value):
        self.always_live = value
        self.schedule_poll()

    def _poll(self):
        if self.controller.learning:
            self.schedule_poll()
            return
        unit = self.unit

        def done(data):
            self._poll_running = False
            self.schedule_poll()
            if self.link == "on" and unit == self.unit:
                self._measured(data)

        def failed(exc):
            self._poll_running = False
            self.schedule_poll()
            self._poll_failed(exc)
        self._poll_running = True
        self.run(self.with_pulses(lambda: self.controller.telemetry(unit)), done, failed=failed)

    def _measured(self, data):
        self.silent = False
        self.telemetry = data
        if self.desired is None:
            self.desired = data.position
        if self.move_state == "moving" and data.stall_state:
            self.blocked = True
        self.history.add(time.monotonic(), data, self.desired)
        self.changed.emit()

    def _poll_failed(self, exc):
        if self.link == "on" and not isinstance(exc, Interrupted):
            self.silent = True
            self.say(f"Meting mislukt: {exc}")

    # -- moving ----------------------------------------------------------------------------------
    @property
    def moving(self):
        data = self.telemetry
        return self.move_state == "moving" and bool(data) and not data.move_finished and not data.stall_state

    def move_to(self, target, unit):
        self._move(lambda: target, unit)

    def step(self, distance, unit):
        """Move from here, or from the target while the motor is still on its way."""
        moving = self.move_state == "moving"
        desired = None if self.desired is None else self.desired * unit_factor(self.unit, unit)

        def target():
            data = self.controller.telemetry(unit)
            busy = moving and desired is not None and not data.move_finished and not data.stall_state
            return (desired if busy else data.position) + distance
        self._move(target, unit)

    def _move(self, target, unit):
        """Start a movement; target() runs in the driver thread and gives the goal."""
        fields, factor = self.fields, unit_factor(self.unit, unit)
        speed, acceleration = fields.number("speed") * factor, fields.number("acceleration") * factor
        mode = fields.used["limit_mode"]
        keys = ("limit", "limit") if mode == SYMMETRIC else ("limit_plus", "limit_minus")
        positive, negative = (None, None) if mode == UNLIMITED else (fields.number(key) * factor for key in keys)

        def task():
            goal = target()
            _current, rounded = self.controller.move_to(goal, positive, negative, speed, acceleration, unit)
            return goal, rounded

        def done(result):
            goal, rounded = result
            self.desired = rounded * unit_factor(unit, self.unit)
            self.move_state, self.blocked = "moving", False
            if self.telemetry:
                self.telemetry = self.telemetry._replace(move_finished=False, stall_state=0)
            if abs(rounded - goal) > 1e-4 * max(1, abs(goal)):
                self.say(f"Doel afgerond op {field_text(rounded)} {unit}, een hele puls")
            else:
                self.changed.emit()
        self.run(self.with_pulses(task), done, "Bewegen")

    def set_zero(self):
        self.run(self.controller.set_zero, lambda _result: self._zero_is_here(), "Nulpunt")

    def _zero_is_here(self):
        self.desired, self.blocked = 0.0, False
        self.history.clear()
        if self.move_state != "moving":
            self.move_state = None
        if self.telemetry:
            self.telemetry = self.telemetry._replace(position=0.0)
        self.say("Nulpunt ingesteld op de huidige positie")

    # -- stopping --------------------------------------------------------------------------------
    def stop(self):
        self._send_stop(False, "Stop verzonden", "Stop")

    def emergency_brake(self):
        self._send_stop(True, "Noodrem verzonden", "Noodrem")

    def _send_stop(self, emergency, message, title):
        """Stop ahead of everything else that is waiting or running."""
        def done(_learning_update):
            if self.move_state:
                self.move_state = "stopped"
            self.say(message)
        self.worker.submit_urgent(
            lambda: driver_tasks.stop(self.controller, self.learning, emergency), done,
            lambda exc: self.notice.emit(title, str(exc)))

    # -- closing ---------------------------------------------------------------------------------
    def close(self):
        """Stop the background work; return the update when this ended motor learning."""
        for timer in (self._poll_timer, self._message_timer, self._dispatch_timer):
            timer.stop()

        def last_task():
            if self.controller.learning:
                return self.learning.abort("Het inleren is gestopt omdat je de app sluit.")
        return self.worker.close(last_task)
