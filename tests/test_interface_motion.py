"""Moving the motor from both modes of the PySide6 interface."""
import unittest

from interface_case import InterfaceTest


class MotionTest(InterfaceTest):
    def setUp(self):
        super().setUp()
        self.connect()
        self.operator = self.window.operator
        self.page = self.window.admin.pages["Bedienen"]

    def go(self, degrees):
        self.operator.target.setText(degrees)
        self.do(self.operator.move_button.click)

    def test_operator_moves(self):
        self.go("360°")
        self.assertEqual(self.driver.moves, [24])
        self.wait_for(lambda: self.operator.headline.text() == "Staat op 360°")
        self.assertEqual(self.operator.target_label.text(), "Doel is 360°, een hele slag vanaf nul")
        self.do(self.operator.zero_button.click)
        self.do(lambda: self.session.step(-90, "graden"))
        self.go("−45")
        self.assertEqual(self.driver.moves, [24, -24, -6, 3])

    def test_steps_add_up_while_moving(self):
        self.driver.counts_per_second = 5
        self.do(lambda: self.session.step(90, "graden"))
        self.assertIn("Beweegt naar 90°", self.operator.headline.text())
        self.do(lambda: self.session.step(90, "graden"))
        self.assertEqual(self.session.desired, 180)
        self.do(self.operator.stop_button.click)
        self.wait_for(lambda: self.operator.headline.text().startswith("Gestopt op"))
        position = self.driver.position() - 1000
        self.do(lambda: self.session.step(15, "graden"))
        self.assertAlmostEqual(self.session.desired, (position + 1) * 15)

    def test_blocked_until_the_next_move(self):
        self.driver.counts_per_second = 1
        self.go("360")
        self.driver.registers[0x0032] = 1
        self.wait_for(lambda: self.session.blocked)
        self.assertEqual(self.operator.headline.text(), "Motor is geblokkeerd")
        self.assertEqual(self.operator.stall.detail.text(), "Bij vooruit draaien")
        self.do(self.operator.stop_button.click)
        self.driver.registers[0x0032] = 0
        self.spin(0.3)
        self.assertEqual(self.operator.retry_button.text(), "Opnieuw naar 360°")
        self.assertTrue(self.operator.retry_button.isVisibleTo(self.operator))
        self.do(self.operator.retry_button.click)
        self.assertEqual(self.session.desired, 360)
        self.assertEqual(self.operator.headline.text(), "Beweegt naar 360°")

    def test_limits_small_and_rounded_moves(self):
        self.go("375")
        self.assertIn("limiet", self.dialog())
        self.answer()
        self.go("5")
        self.assertIn("te klein", self.dialog())
        self.answer()
        self.assertEqual(self.driver.moves, [])
        self.go("10")
        self.assertIn("afgerond op 15 graden", self.session.message)
        self.assertEqual((self.session.desired, self.driver.moves), (15, [1]))
        self.go("abc")
        self.assertIn("geldig getal", self.dialog())

    def test_lost_zero_point(self):
        self.driver.online = False
        self.wait_for(lambda: self.session.controller.zero_lost)
        self.driver.online = True
        self.wait_for(lambda: self.operator.headline.text() == "Nulpunt onbekend")
        self.assertFalse(self.operator.move_button.isVisibleTo(self.operator))
        self.do(self.page.move_button.click)
        self.assertIn("nulpunt", self.dialog().lower())
        self.answer()
        self.do(self.page.zero_button.click)
        self.wait_for(lambda: self.operator.headline.text() == "Staat op 0°")

    def test_admin_page(self):
        self.window.show_mode("admin")
        self.page.target.set_text("45,0")
        self.do(self.page.move_button.click)
        self.do(self.page.step_buttons[0].click)
        self.do(self.page.home_button.click)
        self.assertEqual(self.driver.moves, [3, -1, -2])
        self.wait_for(lambda: self.page.status["move"].text() == "Klaar")
        self.assertEqual(self.page.status["temperature"].text(), "31,5 °C")
        self.assertEqual(self.page.status["fault"].text(), "Geen fout")
        self.assertEqual(self.page.status["limit_switches"].text(), "SQ1 laag, SQ2 laag")


if __name__ == "__main__":
    unittest.main()
