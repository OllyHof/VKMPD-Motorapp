"""Motor learning in the PySide6 interface."""
import unittest
from unittest import mock

from interface import window
from interface_case import InterfaceTest


class LearningTest(InterfaceTest):
    def setUp(self):
        super().setUp()
        self.page = self.window.admin.pages["Motor inleren"]
        self.window.show_mode("admin")

    def start(self):
        for check in self.page.checks:
            check.click()
        self.page.start_button.click()
        self.wait_for(lambda: self.driver.registers[0x00E2] == 1)

    def finish(self):
        self.wait_for(lambda: self.window.overlay.dialog)
        return self.dialog()

    def test_needs_connection_and_all_checks(self):
        self.assertFalse(self.page.checks[0].isEnabled())
        self.connect()
        self.assertEqual(self.page.heading.text(), "Niet ingeleerd")
        self.assertIn("4,80 A", self.page.checks[2].text())
        for check in self.page.checks:
            self.assertFalse(self.page.start_button.isEnabled())
            check.click()
        self.assertTrue(self.page.start_button.isEnabled())
        self.assertNotIn(0x00E1, [address for address, _value in self.driver.writes])

    def test_success(self):
        self.connect()
        self.start()
        self.wait_for(lambda: self.page.heading.text().startswith("Bezig"))
        self.assertFalse(self.page.abort_button.isHidden())
        self.assertEqual(self.window.operator.headline.text(), "Motor wordt ingeleerd")
        self.assertIn("Inleren gelukt", self.finish())
        self.assertEqual(self.page.heading.text(), "Inleren gelukt")
        self.assertFalse(any(check.isChecked() for check in self.page.checks))
        self.assertTrue(self.session.learned)
        self.wait_for(lambda: self.window.operator.headline.text() == "Staat op 0°")

    def test_failure(self):
        self.driver.learning_succeeds = False
        self.connect()
        self.start()
        self.assertIn("Inleren mislukt", self.finish())

    def test_stop_aborts(self):
        self.driver.learning_seconds = 60
        self.connect()
        self.start()
        self.window.admin.brake_button.click()
        self.assertIn("Schakel de voeding uit", self.finish())
        self.wait_for(lambda: self.page.heading.text() == "Inleren gestopt")
        self.assertFalse(self.session.learning_busy)
        self.assertEqual(self.window.operator.headline.text(), "Nulpunt onbekend")

    def test_driver_that_keeps_learning_after_stop(self):
        self.driver.learning_seconds = 1.5
        self.driver.stop_ends_learning = False
        self.connect()
        self.start()
        self.window.admin.stop_button.click()
        self.finish()
        self.window.overlay.dialog.yes_button.click()
        self.wait_for(lambda: self.page.heading.text() == "Driver leert nog in")
        self.assertEqual(self.window.operator.headline.text(), "Let op de motor")
        for action in (self.session.set_zero, lambda: self.session.move_to(90, "graden")):
            action()
            self.assertIn("niet zeker", self.dialog())
            self.window.overlay.dialog.yes_button.click()
        self.driver.online = False
        self.wait_for(lambda: self.page.heading.text() == "Status onbekend")
        self.driver.online = True
        self.wait_for(lambda: self.page.heading.text() == "Inleren gestopt")
        self.assertEqual(self.driver.moves, [])

    def test_driver_is_still_learning_when_connecting(self):
        self.driver.learning_seconds = 1
        self.driver._write(0x00E1, 1)
        self.connect()
        self.wait_for(lambda: self.page.heading.text() == "Driver leert nog in")
        self.wait_for(lambda: self.page.heading.text() == "Inleren gestopt")

    def test_stop_right_after_start(self):
        self.driver.learning_seconds = 60
        self.driver.reply_delay = 0.02
        self.connect()
        for check in self.page.checks:
            check.click()
        self.page.start_button.click()
        self.do(self.window.admin.stop_button.click)
        self.assertFalse(self.session.learning_busy)
        self.assertFalse(self.session.controller.learning)

    def test_changed_current_must_be_checked_again(self):
        self.connect()
        self.driver.registers[0x006A] = 1500
        for check in self.page.checks:
            check.click()
        self.do(self.page.start_button.click)
        self.assertIn("15,00 A", self.dialog())
        self.assertIn("15,00 A", self.page.checks[2].text())
        self.assertFalse(self.page.checks[2].isChecked())
        self.assertNotIn(0x00E1, [address for address, _value in self.driver.writes])

    def test_refused_by_the_driver(self):
        self.driver.registers[0x0076] = 1
        self.connect()
        for check in self.page.checks:
            check.click()
        self.do(self.page.start_button.click)
        self.assertIn("0x0076", self.dialog())
        self.assertFalse(self.session.learning_busy)

    def test_closing_asks_first(self):
        self.driver.learning_seconds = 60
        self.connect()
        self.start()
        self.window.close()
        self.window.close()
        self.assertTrue(self.window.isVisible())
        self.window.overlay.dialog.no_button.click()
        self.assertIsNone(self.window.overlay.dialog)
        self.window.close()
        with mock.patch.object(window.QMessageBox, "warning") as warning:
            self.window.overlay.dialog.yes_button.click()
        self.assertIn("omdat je de app sluit", warning.call_args.args[2])
        self.assertFalse(self.window.isVisible())
        self.assertEqual(self.driver.registers[0x00E1], 0)


if __name__ == "__main__":
    unittest.main()
