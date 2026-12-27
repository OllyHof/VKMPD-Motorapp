"""Switching between Operator and Admin."""
import unittest

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from interface import window
from interface_case import InterfaceTest


class PinTest(InterfaceTest):
    def ask_admin(self):
        self.window.operator.modes.buttons["admin"].click()

    def type(self, digits, enter=True):
        dialog = self.window.overlay.dialog
        for digit in digits:
            dialog.keys[digit].click()
        if enter:
            dialog.keys["Open"].click()

    def test_first_time_chooses_a_pin(self):
        self.ask_admin()
        self.type("12")
        self.assertFalse(self.window.overlay.dialog.keys["Open"].isEnabled())
        self.type("34")
        self.type("1235")
        self.assertIn("niet gelijk", self.dialog())
        self.type("1234")
        self.assertEqual(self.window.mode, "operator")
        self.type("1234")
        self.assertEqual(self.window.mode, "admin")
        self.assertTrue(self.settings.check_pin("1234"))

    def test_pin_is_asked(self):
        self.settings.set_pin("1234")
        self.ask_admin()
        self.type("9999")
        self.assertIn("klopt niet", self.dialog())
        self.assertEqual(self.window.mode, "operator")
        QTest.keyClicks(self.window.overlay.dialog, "12345")
        QTest.keyClick(self.window.overlay.dialog, Qt.Key_Return)
        self.assertEqual(self.window.mode, "admin")
        self.window.admin.modes.buttons["operator"].click()
        self.assertEqual(self.window.mode, "operator")
        self.ask_admin()
        self.window.overlay.dialog.no_button.click()
        self.assertEqual(self.window.mode, "operator")

    def test_stop_works_and_its_error_is_on_top(self):
        self.connect()
        self.settings.set_pin("1234")
        self.ask_admin()
        self.type("12", enter=False)
        self.do(self.window.operator.stop_button.click)
        self.assertIn((0x0040, 0), self.driver.writes)
        self.driver.online = False
        self.window.operator.brake_button.click()
        self.wait_for(lambda: hasattr(self.window.overlay.dialog, "yes_button"), 10)
        self.window.overlay.dialog.yes_button.click()
        self.assertEqual(self.window.overlay.dialog.digits, "12")
        self.type("34")
        self.assertEqual(self.window.mode, "admin")

    def test_pin_can_be_turned_off_and_changed(self):
        page = self.window.admin.pages["Verbinding"]
        self.window.show_mode("admin")
        page.pin_check.click()
        self.assertFalse(self.settings.ask_pin)
        self.window.show_mode("operator")
        self.ask_admin()
        self.assertEqual(self.window.mode, "admin")
        page.pin_check.click()
        self.window.overlay.dialog.no_button.click()
        self.assertFalse(self.settings.ask_pin or page.pin_check.isChecked())
        page.pin_check.click()
        self.type("4321")
        self.type("4321")
        self.assertTrue(self.settings.ask_pin and page.pin_check.isChecked())
        page.pin_button.click()
        self.type("1111")
        self.type("1111")
        self.assertTrue(self.settings.check_pin("1111"))

    def test_starting_in_admin_still_asks_the_pin(self):
        self.window.admin.pages["Verbinding"].start_check.click()
        self.assertFalse(self.settings.start_in_operator)
        self.settings.set_pin("1234")
        for ask, mode in ((True, "operator"), (False, "admin")):
            self.settings.ask_pin = ask
            other = window.MainWindow(self.backups, self.settings)
            self.assertEqual((other.mode, bool(other.overlay.dialog)), (mode, ask))
            other.close()

    def test_write_error_is_shown(self):
        def refuse(_name, _value):
            raise OSError("geen toegang")
        self.settings._write = refuse
        self.ask_admin()
        self.type("1234")
        self.type("1234")
        self.assertIn("geen toegang", self.dialog())
        self.assertEqual(self.window.mode, "operator")


if __name__ == "__main__":
    unittest.main()
