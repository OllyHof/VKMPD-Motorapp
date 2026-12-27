"""The oscilloscope graph of the PySide6 interface."""
import unittest

from interface.scope import scale_for
from interface_case import InterfaceTest


class ScaleTest(unittest.TestCase):
    def test_round_scales(self):
        self.assertEqual(scale_for(360, 4, 1, angles=True), 90)
        self.assertEqual(scale_for(3600, 4, 1, angles=True), 1 * 360 * 5)
        self.assertEqual(scale_for(0, 4, 1, angles=True), 1)
        self.assertAlmostEqual(scale_for(1.24, 1.8, 0.5), 1)
        self.assertAlmostEqual(scale_for(18000, 1.9, 0.1), 10000)


class ScopeTest(InterfaceTest):
    def setUp(self):
        super().setUp()
        self.connect()
        self.window.show_mode("admin")
        self.panel = self.window.admin.pages["Bedienen"].scope

    def test_values_scales_and_freeze(self):
        panel, scope = self.panel, self.panel.scope
        self.driver.registers[0x0021] = 124
        self.do(lambda: self.session.move_to(360, "graden"))
        self.wait_for(lambda: panel.tiles["position"].value.text() == "360°")
        self.assertEqual(panel.tiles["position"].scale.text(), "90° per vak")
        self.assertEqual(panel.tiles["current"].value.text(), "1,24 A")
        panel.freeze_button.click()
        count = len(scope.visible_samples())
        self.spin(0.4)
        self.assertEqual(len(scope.visible_samples()), count)
        self.assertGreater(len(self.session.history.samples), count)
        panel.freeze_button.click()
        self.assertGreater(len(scope.visible_samples()), count)

    def test_time_and_hidden_lines(self):
        panel = self.panel
        self.assertEqual(panel.time_label.text(), "1 s per vak, laatste 10 seconden")
        while panel.shorter.isEnabled():
            panel.shorter.click()
        self.assertEqual(panel.time_label.text(), "0,2 s per vak, laatste 2 seconden")
        while panel.longer.isEnabled():
            panel.longer.click()
        self.assertEqual(panel.scope.seconds, 30)
        panel.tiles["speed"].click()
        self.assertFalse(panel.scope.shown["speed"])
        panel.grab()


if __name__ == "__main__":
    unittest.main()
