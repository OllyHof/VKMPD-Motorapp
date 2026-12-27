"""Connection, status and stopping in the PySide6 interface."""
import time
import unittest

from PySide6.QtCore import QPoint

from interface_case import InterfaceTest


class ConnectionTest(InterfaceTest):
    def test_connect_and_disconnect(self):
        page = self.window.admin.pages["Verbinding"]
        self.assertTrue(page.disconnect_button.isHidden())
        self.connect()
        self.assertEqual(self.session.description, "COM1, slave-adres 1")
        self.assertTrue(page.connect_button.isHidden())
        self.driver.registers[0x0020] = 5
        self.do(page.disconnect_button.click)
        self.assertIn("niet stil", self.dialog())
        self.answer()
        self.driver.registers[0x0020] = 0
        self.do(page.disconnect_button.click)
        self.assertEqual((self.session.link, self.session.controller.client), ("off", None))

    def test_disconnect_from_a_silent_driver(self):
        self.connect()
        self.driver.online = False
        self.do(self.window.admin.pages["Verbinding"].disconnect_button.click)
        self.assertEqual(self.session.link, "off")

    def test_app_recovers_when_the_adapter_comes_back(self):
        self.connect()
        self.driver.plugged = False
        self.wait_for(lambda: self.session.silent)
        self.spin(0.3)
        self.driver.plugged = True
        self.wait_for(lambda: not self.session.silent)
        self.assertEqual(self.session.link, "on")
        self.assertTrue(self.session.controller.zero_lost)  # the driver may have lost its power too
        self.assertEqual(self.driver.moves, [])

    def test_reconnect_by_hand_after_the_adapter_was_away(self):
        page = self.window.admin.pages["Verbinding"]
        self.connect()
        self.driver.plugged = False
        self.wait_for(lambda: self.session.silent)
        self.do(page.disconnect_button.click)
        self.assertIsNone(self.window.overlay.dialog)
        self.assertEqual(self.session.link, "off")
        self.do(page.connect_button.click)
        self.assertIn("COM1", self.dialog())
        self.answer()
        self.driver.plugged = True
        self.do(page.connect_button.click)
        self.assertEqual(self.session.link, "on")
        self.assertFalse(self.session.controller.zero_lost)

    def test_operator_can_reconnect_after_a_lost_connection(self):
        self.window.show_mode("operator")
        view = self.window.operator
        self.connect()
        self.driver.plugged = False
        self.wait_for(lambda: self.session.lost)
        self.wait_for(lambda: view.panels["lost"].isVisible())
        self.assertIn("weggevallen", view.headline.text())
        self.do(view.search_button.click)
        self.assertIn("Geen driver", self.dialog())
        self.answer()
        self.assertEqual(self.session.link, "off")
        self.driver.plugged = True
        self.do(view.connect_button.click)
        self.assertEqual(self.session.link, "on")

    def test_operator_button_searches_the_driver(self):
        self.do(self.window.operator.connect_button.click)
        self.assertEqual(self.session.link, "on")
        self.assertFalse(self.window.operator.connect_button.isVisible())

    def test_search_can_be_cancelled(self):
        page, operator = self.window.admin.pages["Verbinding"], self.window.operator
        self.driver.reply_delay = 0.001
        for mode, start, cancel in (("operator", operator.connect_button, operator.cancel_button),
                                    ("admin", page.scan_button, page.cancel_button)):
            self.window.show_mode(mode)
            self.driver.online = False
            self.assertTrue(cancel.isHidden())
            start.click()
            self.spin(0.3)
            self.assertFalse(cancel.isHidden())
            clicked = time.monotonic()
            cancel.click()
            self.assertFalse(cancel.isEnabled())
            self.wait_for(lambda: self.session.link == "off", seconds=1)
            self.assertLess(time.monotonic() - clicked, 1)
            self.assertEqual((self.session.message, self.session.search), ("Zoeken geannuleerd", ""))
            self.assertIsNone(self.session.controller.client)
            self.assertIsNone(self.window.overlay.dialog)
        self.driver.online = True
        self.do(page.scan_button.click)
        self.assertEqual(self.session.link, "on")
        self.assertTrue(page.scan_button.isHidden())  # searching again would end this connection

    def test_cancelled_just_after_the_driver_was_found(self):
        self.session.scan()
        self.wait_for_worker()
        self.session.cancel_scan()
        self.wait_for(lambda: self.session.link == "off")
        self.assertIsNone(self.session.controller.client)

    def wait_for_worker(self):
        """Wait without showing the result to the interface yet."""
        end = time.monotonic() + 5
        while self.session.worker._running or self.session.worker._normal:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)

    def test_failed_connection(self):
        self.driver.online = False
        self.do(self.window.admin.pages["Verbinding"].connect_button.click)
        self.assertIn("0x0000", self.dialog())
        self.assertEqual(self.session.link, "off")

    def test_status_follows_the_driver(self):
        side = self.window.operator
        self.connect()
        self.wait_for(lambda: side.fault.title.text() == "Geen fout")
        self.driver.registers[0x0033] = 6
        self.driver.registers[0x0032] = 2
        self.wait_for(lambda: side.fault.title.text() == "Overstroom")
        self.assertEqual(side.stall.detail.text(), "Bij achteruit draaien")
        self.driver.online = False
        self.wait_for(lambda: self.session.silent)
        self.driver.online = True
        self.wait_for(lambda: not self.session.silent)

    def test_registers(self):
        page = self.window.admin.pages["Verbinding"]
        self.connect()
        page.register.set_text("0x006A")
        self.do(page.read_register)
        self.assertIn("480", page.result.text())
        page.value.set_text("450")
        self.do(page.write_register)
        self.assertEqual(self.driver.registers[0x006A], 450)
        page.value.set_text("x")
        page.write_register()
        self.assertIn("geheel getal", self.dialog())


class StopTest(InterfaceTest):
    def test_stop_and_emergency_brake_in_both_modes(self):
        self.connect()
        for mode in ("operator", "admin"):
            self.window.show_mode(mode)
            view = getattr(self.window, mode)
            self.do(view.brake_button.click)
            self.assertEqual(self.driver.writes[-1], (0x0040, 1))
            self.do(view.stop_button.click)
            self.assertEqual(self.driver.writes[-1], (0x0040, 0))

    def test_a_dialog_leaves_the_stop_buttons_free(self):
        self.connect()
        for size in ((1280, 800), (960, 600)):
            self.window.resize(*size)
            for mode in ("operator", "admin"):
                self.window.show_mode(mode)
                self.session.notice.emit("Titel", "Tekst")
                self.app.processEvents()
                view = getattr(self.window, mode)
                self.assertFalse(view.content.isEnabled())
                for stop in (view.stop_button, view.brake_button):
                    center = stop.mapTo(self.window, QPoint(stop.width() // 2, stop.height() // 2))
                    self.assertIs(self.window.childAt(center), stop)
                    self.assertTrue(stop.isEnabled())
                self.answer()
                self.assertTrue(view.content.isEnabled())

    def test_window_stays_responsive_while_the_driver_is_silent(self):
        self.connect()
        self.driver.online = False
        self.driver.reply_delay = 0.01  # a silent driver now costs 0.5 s per message
        longest, end = 0, time.monotonic() + 1.5
        while time.monotonic() < end:
            before = time.monotonic()
            self.app.processEvents()
            longest = max(longest, time.monotonic() - before)
        self.assertLess(longest, 0.2)


if __name__ == "__main__":
    unittest.main()
