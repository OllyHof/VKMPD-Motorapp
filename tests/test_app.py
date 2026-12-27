"""Drive the Tkinter app against the simulated driver, without showing a window."""
import time
import tkinter as tk
import unittest
from unittest import mock

import tk_app
from motor_controller import MotorController
from simulated_driver import SimulatedDriver, connected_to


class MemoryStore:
    def __init__(self):
        self.items = {}

    def load(self):
        return dict(self.items)

    def add(self, backup):
        self.items[str(len(self.items))] = backup
        return str(len(self.items) - 1)

    def delete(self, backup_id):
        del self.items[backup_id]


class AppTest(unittest.TestCase):
    def setUp(self):
        self.driver = SimulatedDriver()
        self.boxes = []     # (kind, text) of every message box
        self.answer = True  # reply to yes/no questions

        def box(kind):
            def show(_title, message, **_options):
                self.boxes.append((kind, message))
                return self.answer
            return show

        for patch in (connected_to(self.driver),
                      mock.patch.object(MotorController, "available_ports", staticmethod(lambda: ["COM1"])),
                      mock.patch.object(tk_app, "BackupStore", MemoryStore),
                      *(mock.patch.object(tk_app.messagebox, kind, box(kind))
                        for kind in ("showinfo", "showwarning", "showerror", "askyesno"))):
            patch.start()
            self.addCleanup(patch.stop)
        self.root = tk.Tk()
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda *error: self.errors.append(error)
        self.app = tk_app.MotorApp(self.root)
        self.addCleanup(self.close)

    def close(self):
        self.app.close()
        self.assertEqual(self.errors, [])

    def spin(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.002)

    def wait_for(self, condition, seconds=5):
        end = time.monotonic() + seconds
        while not condition():
            self.assertLess(time.monotonic(), end, f"Timed out; status: {self.app.status.get()}")
            self.root.update()
            time.sleep(0.002)

    def do(self, action):
        """Do something in the interface and wait until the driver work it caused is done."""
        action()
        self.wait_for(lambda: self.app.worker.idle)

    def connect(self):
        self.do(self.app.connect)
        self.assertEqual(self.boxes, [])

    def last_box(self):
        self.assertTrue(self.boxes, "no message box was shown")
        text = self.boxes[-1][1]
        self.boxes.clear()
        return text

    # -- tests -------------------------------------------------------------------------------
    def test_status_follows_the_driver(self):
        app, registers = self.app, self.driver.registers
        self.connect()
        self.assertEqual(app.position.get(), "0.000 °")
        self.assertEqual(app.driver_temperature.get(), "31.5 °C")
        self.assertIn("Nog geen beweging", app.move_status.get())
        app.target.set("45")
        self.do(app.move_to)
        self.assertEqual(self.driver.moves, [3])
        registers[0x0023] = 0
        self.wait_for(lambda: app.move_status.get() == "Bezig")
        registers[0x0023] = 1
        self.wait_for(lambda: app.move_status.get() == "Klaar")
        registers[0x0032] = 2
        self.wait_for(lambda: "achteruit" in app.stall_status.get())
        registers[0x0032] = 0
        self.do(app.stop)
        self.wait_for(lambda: app.move_status.get() == "Gestopt")
        self.assertEqual(self.boxes, [])

    def test_stop_and_emergency_brake(self):
        self.connect()
        self.do(self.app.emergency_brake)
        self.assertEqual(self.driver.writes[-1], (0x0040, 1))
        self.do(self.app.stop)
        self.assertEqual(self.driver.writes[-1], (0x0040, 0))

    def test_window_stays_responsive_and_stop_goes_first(self):
        self.connect()
        self.driver.online = False
        self.driver.reply_delay = 0.01  # a silent driver now costs 0.5 s per message
        self.app.target.set("45")
        self.app.move_to()
        self.spin(0.1)
        longest = 0
        end = time.monotonic() + 1
        while time.monotonic() < end:
            before = time.monotonic()
            self.root.update()
            longest = max(longest, time.monotonic() - before)
        self.assertLess(longest, 0.2)
        self.app.move_to()
        self.app.stop()
        self.driver.online = True
        self.driver.writes.clear()
        self.wait_for(lambda: self.driver.writes)
        self.wait_for(lambda: self.app.worker.idle)
        self.assertEqual(self.driver.writes, [(0x0040, 0)])
        self.assertEqual(self.driver.moves, [])
        self.boxes.clear()

    def test_stop_during_restore_is_reported(self):
        self.connect()
        self.do(self.app.make_backup)
        for address in range(0x0062, 0x0068):
            self.driver.registers[address] = 7
        self.app._confirm_restore = lambda changes, skipped: True
        self.driver.reply_delay = 0.02
        self.driver.writes.clear()
        self.app.restore_backup()
        self.wait_for(lambda: self.driver.writes)
        self.do(self.app.stop)
        self.assertIn("deel toegepast", self.boxes[0][1])
        self.assertEqual((self.driver.writes[-1], self.driver.stored), ((0x0040, 0), []))

    def test_scan(self):
        self.do(self.app.scan_ports)
        self.assertIn("Verbonden", self.app.status.get())
        self.assertFalse(self.app.scanning)

    def test_live_updates_continue_after_errors(self):
        self.connect()
        self.driver.online = False
        self.wait_for(lambda: self.app.controller.zero_lost)
        self.driver.online = True
        self.wait_for(lambda: "hersteld" in self.app.status.get())
        self.do(self.app.move_to)
        self.assertIn("nulpunt", self.last_box())

    def test_small_and_rounded_moves(self):
        self.connect()
        self.app.target.set("5")
        self.do(self.app.move_to)
        self.assertIn("te klein", self.last_box())
        self.app.target.set("10")
        self.do(self.app.move_to)
        self.assertIn("afgerond op 15", self.app.status.get())
        self.assertEqual((self.driver.moves, self.boxes), ([1], []))

    def test_unit_change_converts_fields(self):
        self.connect()
        self.do(lambda: self.app.units.set("rotaties"))
        self.assertEqual((self.app.speed.get(), self.app.travel_limit.get()), ("50", "1"))
        self.assertAlmostEqual(float(self.app.deceleration.get()), 7500 / 360, places=3)

    def test_protection_fields(self):
        app = self.app
        self.connect()
        self.assertEqual(app.setting_values[0x006A].get(), "4,8")
        app.setting_values[0x006A].set("4,5")
        app.setting_values[0x008E].set("1.5")
        self.do(app.apply_protection)
        self.assertEqual((self.driver.registers[0x006A], self.driver.registers[0x008E]), (450, 15))
        app.setting_values[0x006A].set("6")
        self.answer = False
        self.do(app.apply_protection)
        self.assertIn("te heet", self.last_box())
        self.assertEqual(self.driver.registers[0x006A], 450)
        app.setting_values[0x006A].set("x")
        self.do(app.apply_protection)
        self.assertIn("geldig getal", self.last_box())

    def test_holding_card(self):
        app = self.app
        self.connect()
        app.setting_values[0x0078].set("2")
        app.deceleration.set("90000")
        app.limit_switch_mode.set("Uitgeschakeld")
        self.do(app.apply_holding)
        self.assertIn("eindschakelaars", self.last_box())
        self.assertEqual([self.driver.registers[a] for a in (0x0078, 0x0080, 0x0053)], [200, 4, 60000])

    def test_app_keeps_talking_while_the_driver_has_a_timeout(self):
        self.driver.registers[0x0095] = 10
        self.connect()
        self.app.auto_update.set(False)
        self.app.poll_interval.set("5000")
        self.do(self.app._toggle_polling)
        self.driver.request_times.clear()
        self.spin(1.5)
        times = self.driver.request_times
        self.assertGreaterEqual(len(times), 2)
        self.assertLess(max(b - a for a, b in zip(times, times[1:])), 1)

    def test_pid(self):
        app = self.app
        self.connect()
        app.pid_mode.set("Positie vasthouden")
        app._select_pid_mode()
        self.do(app.read_pid)
        values = app.pid_values["Positie vasthouden"]
        self.assertEqual([v.get() for v in values], ["5", "0.1", "0.01"])
        values[0].set("6")
        self.do(app.apply_pid)
        self.assertEqual(self.driver.writes[-6], (0x00BA, 0x40C0))

    def test_backup_and_restore(self):
        app, driver = self.app, self.driver
        self.connect()
        self.do(app.make_backup)
        self.assertEqual((len(app.backup_ids), self.boxes), (1, []))
        self.do(app.restore_backup)
        self.assertIn("al precies", self.last_box())
        driver.registers[0x006A] = 300
        driver.registers[0x0091] = 19200
        driver.set_float(0x00C6, 7.5)
        app._confirm_restore = lambda changes, skipped: False
        driver.writes.clear()
        self.do(app.restore_backup)
        self.assertEqual(driver.writes, [])
        app._confirm_restore = lambda changes, skipped: True
        self.do(app.restore_backup)
        self.assertEqual((driver.registers[0x006A], driver.registers[0x0091]), (480, 19200))
        self.assertEqual((driver.stored, self.boxes), ([0x0160, 0x01C0], []))
        driver.stored.clear()
        driver.registers[0x006A] = 300
        driver.unwritable.add(0x006A)
        self.do(app.restore_backup)
        self.assertIn("niets blijvend", self.last_box())
        self.assertEqual(driver.stored, [])
        driver.registers[3] = 0x4141
        self.do(app.restore_backup)
        self.assertIn("AQAA", self.last_box())

    def test_save_all_asks_first(self):
        self.connect()
        self.answer = False
        self.do(self.app.save_all)
        self.assertIn("6000", self.last_box())
        self.assertEqual(self.driver.stored, [])
        self.answer = True
        self.do(self.app.save_all)
        self.assertEqual(len(self.driver.stored), 4)
        self.driver.unwritable.add(0x01D0)
        self.do(self.app.save_all)
        self.assertIn("Niet opgeslagen: Beveiliging", self.last_box())

    def test_learning_succeeds(self):
        app = self.app
        self.connect()
        asked = []
        app._confirm_learning = lambda rated: asked.append(rated) or True
        self.do(app.start_learning)
        self.assertAlmostEqual(asked[0], 4.8)
        self.do(app.move_to)
        self.assertIn("ingeleerd", self.last_box())
        self.wait_for(lambda: self.boxes)
        self.assertIn("Inleren gelukt", self.last_box())
        self.assertEqual(app.controller.raw_zero, 5000)
        self.assertIn((0x00E1, 0), self.driver.writes)
        self.assertEqual(self.driver.moves, [])

    def test_learning_fails(self):
        self.connect()
        self.driver.learning_succeeds = False
        self.app._confirm_learning = lambda rated: True
        self.do(self.app.start_learning)
        self.wait_for(lambda: self.boxes)
        self.assertIn("mislukt", self.last_box())

    def test_stop_ends_learning(self):
        self.connect()
        self.driver.learning_seconds = 60
        self.app._confirm_learning = lambda rated: True
        self.do(self.app.start_learning)
        self.spin(0.3)
        self.do(self.app.stop)
        self.wait_for(lambda: self.boxes)
        self.assertIn("Schakel de voeding uit", self.last_box())
        self.assertEqual(self.driver.writes[-2:], [(0x0040, 0), (0x00E1, 0)])
        self.assertTrue(self.app.controller.zero_lost)

    def test_learning_preconditions(self):
        self.connect()
        self.driver.registers[0x0076] = 1
        self.do(self.app.start_learning)
        self.assertIn("0x0076", self.last_box())
        self.driver.registers[0x0076] = 0
        self.driver.registers[0x0020] = 5
        self.do(self.app.start_learning)
        self.assertIn("stil", self.last_box())
        self.assertNotIn((0x00E1, 1), self.driver.writes)

    def test_learning_dialog_needs_every_check(self):
        states = []

        def tick_all():
            dialog = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))
            start = next(b for row in dialog.winfo_children() for b in row.winfo_children()
                         if isinstance(b, tk_app.PillButton))
            states.append(start.enabled)
            for check in dialog.winfo_children():
                if check.winfo_class() == "TCheckbutton":
                    check.invoke()
                    states.append(start.enabled)
            start.command()

        self.root.after(50, tick_all)
        self.assertTrue(self.app._confirm_learning(4.8))
        self.assertEqual(states, [False, False, False, True])


if __name__ == "__main__":
    unittest.main()
