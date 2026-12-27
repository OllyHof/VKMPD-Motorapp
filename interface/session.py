"""Everything between the screens and the driver: connection, live values and commands.

Both modes show the same session. It has no widgets: it emits signals, and the window decides
how to show them. Driver work runs in the background thread of DriverWorker.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

import driver_tasks
from app_logic import (LIMIT_SWITCH_MODES, LIMIT_SWITCHES_OFF, POSITION_LIMIT_MODES, SEPARATE, SYMMETRIC,
                       UNIT_SYMBOLS, UNLIMITED, ChartHistory, high_current_question, motion_maximums, parse_register, poll_interval,
                       setting_raw, speed_symbol, unit_factor)
from driver_settings import BY_ADDRESS
from driver_worker import DriverWorker
from interface.fields import Fields
from interface.text import field_text, read_number
from motor_controller import SAVED_GROUPS, Interrupted, MotorController
from motor_learning import MotorLearning

HISTORY = 3000  # samples for the graph: 5 minutes at the fastest refresh
PARTLY_APPLIED = ("Dit is onderbroken door een stopcommando. Mogelijk is maar een deel toegepast. "
                  "Controleer de waarden en pas ze zo nodig opnieuw toe.")
LIMIT_KEYS = ("limit", "limit_plus", "limit_minus")
LOST_AFTER = 3  # seconds without an answer before the user is asked to do something
LEARNING_BUSY = "De motor wordt ingeleerd. Wacht tot dat klaar is of stop de motor."


class Session(QObject):
    changed = Signal()                          # connection, live values or movement changed
    notice = Signal(str, str)                   # title and text that the user must see
    question = Signal(str, str, str, object)    # title, text, text of the yes button, callback
    connected = Signal(str, int, str, int)      # port, baud rate, parity, address
    limit_applied = Signal()                    # another position limit is in use

    def __init__(self):
        super().__init__()
        self.controller = MotorController()
        self.learning = MotorLearning(self.controller)
        self.worker = DriverWorker(self.controller, keep_alive_failed=self._poll_failed)
        self.unit = "graden"
        self.link = "off"           # off, connecting or on
        self.search = ""            # "busy" while searching a driver, "cancelled" after a click on cancel
        self.silent = False         # the last measurement got no answer
        self.silent_since = 0.0     # time.monotonic() of the first measurement without an answer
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
        self.alarm_off = True
        self.learned = None         # True, False, or None when unknown
        self.learning_busy = False
        self.learning_update = None  # result of the last motor learning in this connection
        self.learning_seconds = 0
        # What the driver itself says after learning was cut off: busy, unknown or ended; else None.
        self.driver_learning = None

        self._message_timer = QTimer(self, singleShot=True, interval=8000)
        self._message_timer.timeout.connect(self._clear_message)
        self._poll_timer = QTimer(self, singleShot=True)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_running = False
        self._learning_timer = QTimer(self, singleShot=True, interval=250)
        self._learning_timer.timeout.connect(self._poll_learning)
        self._watch_timer = QTimer(self, singleShot=True, interval=500)
        self._watch_timer.timeout.connect(self._watch_driver_learning)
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
        self.worker.submit(task, done, failed or (lambda exc: self.show_error(title, exc, interrupted)))

    def show_error(self, title, exc, interrupted=""):
        text = interrupted if isinstance(exc, Interrupted) else str(exc)
        if text:
            self.notice.emit(title, text)

    def with_pulses(self, task):
        """Return the task with the pulses per turn applied first."""
        pulses, controller = self.fields.number("pulses"), self.controller

        def run():
            controller.pulses_per_revolution = pulses
            return task()
        return run

    # -- connecting ------------------------------------------------------------------------------
    def learning_blocks(self, title):
        if self.controller.learning:
            self.notice.emit(title, LEARNING_BUSY)
        return self.controller.learning

    def _may_connect(self, title):
        return not self.learning_blocks(title) and self.link != "connecting"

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
            self.worker.post(show, text)

        def show(text):
            if self.search == "busy":
                self.say(text, keep=True)

        def done(result):
            cancelled, self.search = self.search == "cancelled", ""
            if cancelled:
                if result:  # found just before the click
                    self.run(self.controller.close, lambda _result: self._drop("Zoeken geannuleerd"), title)
                else:
                    self._drop("Zoeken geannuleerd")
                return
            if not result:
                self._drop("")
                self.notice.emit(title, "Geen driver gevonden. Controleer de voeding, DIP-schakelaar 8 en "
                                        "de A- en B-draad.")
                return
            (port, baud, address, parity, _stopbits, identity), session = result
            self._start(port, baud, parity, address, identity, session, unit)

        def failed(exc):
            cancelled, self.search = self.search == "cancelled", ""
            self._drop("Zoeken geannuleerd" if cancelled else "Zoeken gestopt")
            if not isinstance(exc, Interrupted):
                self.notice.emit(title, str(exc))
        self.search = "busy"
        self._connecting(f"{len(ports)} COM-poort(en) gevonden, driver zoeken…")
        self.run(self.with_pulses(lambda: driver_tasks.scan(self.controller, ports, report, unit)),
                 done, failed=failed)

    def cancel_scan(self):
        """Interrupt the search before its next message; the scan's own callback finishes it."""
        if self.search == "busy":
            self.search = "cancelled"
            self.say("Zoeken annuleren…", keep=True)
            self.worker.submit_urgent(lambda: None)

    def _connecting(self, message):
        self._poll_timer.stop()
        self.link = "connecting"
        self._forget_movement()
        self.say(message, keep=True)

    def _drop(self, message):
        """The session ended or did not start."""
        self._poll_timer.stop()
        self.link, self.silent = "off", False
        self.learned = self.learning_update = self.driver_learning = None
        self._watch_timer.stop()
        self._forget_movement()
        self.description = ""
        for key in [key for key in self.fields.used if not isinstance(key, str) or key == "deceleration"]:
            self.fields.load(key, "")
        self.say(message)

    def _forget_movement(self):
        self.telemetry = self.move_state = self.desired = None
        self.blocked = False
        self.history.clear()

    def _start(self, port, baudrate, parity, address, identity, session, unit):
        self.link, self.silent = "on", False
        self.learned, self.learning_update, self.driver_learning = session.learned, None, None
        self._watch_driver_learning()  # the driver can still be learning from an earlier session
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
        self.alarm_off = True
        self.say("; ".join(notes), keep=len(notes) > 1)
        if session.fields:
            self._show_fields(session.fields, unit)
        self.reload_settings()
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

    def set_live(self, value):
        self.live = value
        self.schedule_poll()

    def set_interval(self, milliseconds):
        self.interval = milliseconds
        self.schedule_poll()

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

    @property
    def lost(self):
        """True when the driver has not answered for a while, so the user should do something."""
        return self.link == "on" and self.silent and time.monotonic() - self.silent_since > LOST_AFTER

    def _measured(self, data):
        if self.lost:
            self.say("Verbinding hersteld")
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
            if not self.silent:
                self.silent, self.silent_since = True, time.monotonic()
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
        if self._still_learning("Bewegen"):
            return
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
        if self._still_learning("Nulpunt"):
            return
        self.run(self.controller.set_zero, lambda _result: self._zero_is_here(), "Nulpunt")

    def _zero_is_here(self):
        self.desired, self.blocked = 0.0, False
        self.history.clear()
        if self.move_state != "moving":
            self.move_state = None
        if self.telemetry:
            self.telemetry = self.telemetry._replace(position=0.0)
        self.say("Nulpunt ingesteld op de huidige positie")

    # -- settings --------------------------------------------------------------------------------
    def set_unit(self, unit):
        if unit == self.unit:
            return
        factor, self.unit = unit_factor(self.unit, unit), unit
        self.fields.scale(factor)
        self.history.scale(factor)
        if self.desired is not None:
            self.desired *= factor
        if self.telemetry:
            data = self.telemetry
            self.telemetry = data._replace(position=data.position * factor, speed=data.speed * factor)
        self.changed.emit()

    def _show_fields(self, values, unit, overwrite=lambda key: True):
        """Show the settings of the driver; overwrite(key) tells if an open edit may go."""
        texts = {address: f"{read_number(text, ''):.{2 if BY_ADDRESS[address].unit == 'A' else 1}f}".replace(".", ",")
                 for address, text in values.settings.items()}
        texts[0x0080] = values.limit_switches
        texts["deceleration"] = field_text(read_number(values.deceleration, "") * unit_factor(unit, self.unit))
        for key, text in texts.items():
            self.fields.load(key, text, overwrite(key))

    def reload_settings(self, overwrite=(), message=""):
        """Read all settings again; edits stay, except for the keys in overwrite."""
        unit = self.unit

        def done(result):
            values, pids = result
            self._show_fields(values, unit, overwrite.__contains__)
            for mode, gains in pids.items():
                for index, gain in enumerate(gains):
                    self.fields.load((mode, index), field_text(gain), (mode, index) in overwrite)
            if message:
                self.say(message)

        def failed(exc):
            if not isinstance(exc, Interrupted):
                self.say(f"Instellingen niet uitleesbaar: {exc}")
        self.run(lambda: driver_tasks.read_everything(self.controller, unit), done, failed=failed)

    def settings_replaced(self, alarm):
        """A back-up was written: show the new settings, also over open edits."""
        self.alarm_off = bool(alarm)
        self.changed.emit()
        self.reload_settings({key for key in self.fields.text if not isinstance(key, str) or key == "deceleration"})

    def register_written(self, register, value):
        """A register was written by hand, which can be any setting."""
        if register == 0x0099:
            self.alarm_off = bool(value)
            self.changed.emit()
        self.reload_settings()

    def read_settings(self, keys):
        """Drop the edits on a page and show what is in use now."""
        if self.link != "on":
            self.notice.emit("Lees uit driver", "Verbind eerst met de driver.")
            return
        for key in keys:
            self.fields.edit(key, self.fields.used.get(key, ""))
        self.reload_settings(set(keys), "Instellingen uit de driver gelezen")

    def apply_settings(self, keys):
        """Check the changed values of a page, ask what must be asked, and apply them."""
        title, fields = "Toepassen", self.fields
        changed = [key for key in keys if fields.is_changed(key)]
        if not changed and "speed" in keys:
            changed = ["speed", "acceleration"]  # Sends the limits again, so they can be stored.
        if not changed:
            self.say("Er is niets gewijzigd")
            return
        try:
            local, settings, deceleration, limits, pids = self._collect(changed)
        except ValueError as exc:
            self.notice.emit(title, str(exc))
            return
        question = high_current_question(settings)
        if not question and settings.get(0x0080) == LIMIT_SWITCHES_OFF:
            question = "De eindschakelaars stoppen de motor dan niet meer. Toch uitschakelen?"

        def apply():
            self._apply(title, changed, local, settings, deceleration, limits, pids)
        if question:
            self.question.emit(title, question, "Toch instellen", apply)
        else:
            apply()

    def _collect(self, changed):
        """Turn the changed texts into numbers; raises ValueError with the text to show."""
        fields = self.fields

        def positive(key, name):
            value = read_number(fields.text[key], name)
            if value <= 0:
                raise ValueError(f"{name} moet groter dan nul zijn.")
            return value
        local, limits, deceleration = {}, None, None
        if "speed" in changed or "acceleration" in changed:
            limits = tuple(min(positive(key, name), maximum) for (key, name), maximum in zip(
                (("speed", "Snelheid"), ("acceleration", "Versnelling")), motion_maximums(self.unit)))
            local.update(zip(("speed", "acceleration"), map(field_text, limits)))
        if "deceleration" in changed:
            deceleration = positive("deceleration", "Vertraging")
        if {"limit_mode", "limit", "limit_plus", "limit_minus"}.intersection(changed):
            local["limit_mode"] = mode = fields.text["limit_mode"]
            for key, name in {SYMMETRIC: (("limit", "Grens vanaf nul"),),
                              SEPARATE: (("limit_plus", "Grens +"), ("limit_minus", "Grens −"))}.get(mode, ()):
                local[key] = field_text(positive(key, name))
        if "pulses" in changed:
            local["pulses"] = field_text(positive("pulses", "Pulsen per omwenteling"))
        settings = {key: setting_raw(key, fields.text[key]) for key in changed
                    if isinstance(key, int) and key != 0x0080}
        if 0x0080 in changed:
            settings[0x0080] = LIMIT_SWITCH_MODES.index(fields.text[0x0080])
        pids = {}
        for mode in dict.fromkeys(key[0] for key in changed if isinstance(key, tuple)):
            gains = [read_number(fields.text.get((mode, index), ""), f"{name} van {mode.lower()}")
                     for index, name in enumerate("PID")]
            self.controller.check_pid(mode, *gains)
            pids[mode] = gains
        return local, settings, deceleration, limits, pids

    def _apply(self, title, changed, local, settings, deceleration, limits, pids):
        unit = self.unit
        # The app itself uses the limits and pulses, and the speed goes along with every move.
        if self.link != "on" and not (settings or deceleration or pids):
            self._use(local, unit)
            self.say("Toegepast")
            return

        def done(applied):
            self._show_fields(applied.fields, unit, lambda key: key in changed)
            if applied.failed:
                self.notice.emit(title, "De driver heeft dit niet overgenomen: "
                                 + ", ".join(setting.name for setting in applied.failed)
                                 + ". Andere wijzigingen op deze pagina zijn nog niet toegepast.")
                return
            self._use(local, unit)
            for mode, gains in pids.items():
                for index, gain in enumerate(gains):
                    self.fields.load((mode, index), field_text(gain))
            self.say("Toegepast, tot de driver uitgaat"
                     + (". De driver heeft de vertraging begrensd" if applied.limited else ""))

        def failed(exc):
            self.notice.emit(title, PARTLY_APPLIED if isinstance(exc, Interrupted) else str(exc))
            if self.link == "on":
                self.reload_settings()  # A part may have been applied; the edits stay.
        self.run(self.with_pulses(lambda: driver_tasks.apply_changes(
            self.controller, settings, deceleration, limits, pids, unit)), done, failed=failed)

    def _use(self, local, unit):
        """Start using the values that the app itself keeps."""
        factor = unit_factor(unit, self.unit)
        for key, text in local.items():
            if key not in ("limit_mode", "pulses") and factor != 1:
                text = field_text(read_number(text, "") * factor)
            self.fields.load(key, text)
        if "limit_mode" in local:
            self.limit_applied.emit()
        self.changed.emit()

    # The limit is kept in degrees, whatever unit is on the screen.
    def position_limit(self):
        """Return (place in POSITION_LIMIT_MODES, both sides, plus, minus) in degrees."""
        factor = unit_factor(self.unit, "graden")
        return (POSITION_LIMIT_MODES.index(self.fields.used["limit_mode"]),
                *(round(self.fields.number(key) * factor, 6) for key in LIMIT_KEYS))

    def restore_position_limit(self, limit):
        mode, *degrees = limit
        factor = unit_factor("graden", self.unit)
        self.fields.load("limit_mode", POSITION_LIMIT_MODES[mode])
        for key, value in zip(LIMIT_KEYS, degrees):
            self.fields.load(key, field_text(value * factor))
        self.changed.emit()

    def set_alarm(self, off):
        def done(_result):
            self.alarm_off = off
            self.say("Alarm bij driverfout " + ("onderdrukt" if off else "actief"))

        def failed(exc):
            self.changed.emit()  # puts the check mark back
            if not isinstance(exc, Interrupted):
                self.notice.emit("Alarm bij driverfout", str(exc))
        self.run(lambda: self.controller.write_register(0x0099, int(off)), done, failed=failed)

    def save_all(self):
        title, unit = "Alles opslaan in driver", self.unit

        def ask(values):
            alarm, (speed, acceleration) = values
            text = ("Alle instellingen die nu in de driver gelden blijvend opslaan? Ze gelden dan ook na een "
                    "herstart.\n\n"
                    f"Maximale snelheid: {field_text(speed)} {speed_symbol(unit)}\n"
                    f"Maximale versnelling: {field_text(acceleration)} {UNIT_SYMBOLS[unit]}/s²\n"
                    f"Alarm bij driverfout: {'onderdrukt' if alarm else 'actief'}\n\n"
                    "Andere maximums opslaan? Annuleer, en klik eerst bij Instellingen op Toepassen.")
            if any(self.fields.is_changed(key) for key in self.fields.text):
                text += "\n\nLet op: wijzigingen die je nog niet hebt toegepast, worden niet opgeslagen."
            self.question.emit(title, text, "Opslaan", save)

        def saved(refused):
            if refused:
                self.notice.emit(title, driver_tasks.not_stored_text(SAVED_GROUPS, refused))
            else:
                self.say("Alle instellingen zijn blijvend in de driver opgeslagen")

        def save():
            self.run(self.controller.save_all, saved, title,
                     interrupted="Het opslaan is onderbroken door een stopcommando. Sla de instellingen opnieuw op.")
        # Reading the alarm first gives the clearest message when no driver is connected.
        self.run(lambda: (self.controller.read_register(0x0099), self.controller.wanted_maximums(unit)), ask, title)

    # -- motor learning --------------------------------------------------------------------------
    def start_learning(self, shown_current):
        """Start motor learning, if the driver has the rated current that the user just checked."""
        title = "Motor inleren"
        if self.learning_busy or self.learning_blocks(title):
            return

        def task():
            current = f"{self.controller.check_learning_allowed():.2f}".replace(".", ",")
            return current, self.learning.start() if current == shown_current else None

        def done(result):
            current, update = result
            if update:
                self._show_learning(update)
                return
            self.learning_busy = False
            self.fields.load(0x006A, current)
            self.changed.emit()
            self.notice.emit(title, f"De nominale stroom in de driver is {current} A. Controleer of dat klopt "
                                    "en vink het opnieuw aan.")

        def failed(exc):
            self.learning_busy = False
            self.changed.emit()
            self.show_error(title, exc)
        self._learning_started = time.monotonic()
        self.learning_busy, self.learning_seconds, self.learning_update = True, 0, None
        self.driver_learning = None
        self._watch_timer.stop()
        self.move_state, self.blocked = None, False
        self.changed.emit()
        self.run(task, done, failed=failed)

    def _poll_learning(self):
        if self.controller.learning:
            self.run(self.learning.poll, self._show_learning, "Motor inleren")

    def _show_learning(self, update):
        if not update.finished:
            if self.controller.learning:  # else the final update is already on its way
                self.learning_seconds = int(time.monotonic() - self._learning_started)
                self._learning_timer.start()
                self.changed.emit()
            return
        self._learning_timer.stop()
        self.learning_busy, self.learning_update = False, update
        if update.state == "done":
            self.learned = True
        if not self.controller.zero_lost:
            self._zero_is_here()
        if self.controller.zero_lost:  # Not finished normally, so do not assume that the motor stopped.
            self.driver_learning = "unknown"
            self._watch_driver_learning()
        self.say(update.status)
        self.notice.emit("Motor inleren", update.message)

    def _watch_driver_learning(self):
        """Keep reading the driver's own learning status until it says that learning ended."""
        def show(state):
            if self.link != "on" or self.learning_busy:
                return
            if self.driver_learning is None and state != "busy":
                return  # Just connected, and nothing is going on.
            self.driver_learning = state
            if state == "busy":
                self.controller.zero_lost = True  # The shaft turns without the app asking for it.
            if state != "ended":
                self._watch_timer.start()
            self.changed.emit()
        if self.link == "on" and not self.learning_busy:
            self.run(self.controller.learning_state, lambda result: show("busy" if result[0] in (1, 2) else "ended"),
                     failed=lambda _exc: show("unknown"))

    def _still_learning(self, title):
        if self.driver_learning in ("busy", "unknown"):
            self.notice.emit(title, "Het is niet zeker dat het inleren is gestopt. Wacht tot de driver meldt dat hij "
                                    "klaar is, of schakel de voeding uit.")
            return True
        return False

    # -- stopping --------------------------------------------------------------------------------
    def stop(self):
        self._send_stop(False, "Stop verzonden", "Stop")

    def emergency_brake(self):
        self._send_stop(True, "Noodrem verzonden", "Noodrem")

    def _send_stop(self, emergency, message, title):
        """Stop ahead of everything else that is waiting or running."""
        def done(learning_update):
            if learning_update:
                self._show_learning(learning_update)
                return
            if self.move_state:
                self.move_state = "stopped"
            self.say(message)
        self.worker.submit_urgent(
            lambda: driver_tasks.stop(self.controller, self.learning, emergency), done,
            lambda exc: self.notice.emit(title, str(exc)))

    # -- closing ---------------------------------------------------------------------------------
    def close(self):
        """Stop the background work; return the update when this ended motor learning."""
        for timer in (self._poll_timer, self._learning_timer, self._watch_timer, self._message_timer, self._dispatch_timer):
            timer.stop()

        def last_task():
            if self.controller.learning:
                return self.learning.abort("Het inleren is gestopt omdat je de app sluit.")
        return self.worker.close(last_task)
