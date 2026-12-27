import unittest

import app_logic as logic
from motor_controller import Telemetry


def telemetry(**changes):
    return Telemetry(15.0, 0.0, 0.5, 0, 0.0, 12.0, 0.0, True, 0, 31.5, (0, 1))._replace(**changes)


class LogicTest(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(logic.parse_number(" 4,5 ", "x"), 4.5)
        for text in ("", "a", "nan", "inf"):
            with self.assertRaisesRegex(ValueError, "Snelheid"):
                logic.parse_number(text, "Snelheid")
        self.assertEqual(logic.parse_register("0x10", "x"), 16)
        self.assertEqual(logic.parse_register("10", "x"), 10)
        with self.assertRaises(ValueError):
            logic.parse_register("1.5", "x")

    def test_maximums(self):
        speed, acceleration = logic.motion_maximums("graden")
        self.assertAlmostEqual(speed, 18000)
        self.assertAlmostEqual(acceleration, 98302.5)
        self.assertFalse(logic.exceeds("98302.5", acceleration))
        self.assertTrue(logic.exceeds("98303", acceleration))
        self.assertFalse(logic.exceeds("abc", acceleration))
        self.assertAlmostEqual(logic.unit_factor("graden", "rotaties"), 1 / 360)

    def test_poll_interval(self):
        self.assertEqual([logic.poll_interval(t) for t in ("100", "99", "x", "5001")], [100, 500, 500, 500])

    def test_position_limits(self):
        self.assertEqual(logic.position_limits(logic.SYMMETRIC, "90", "x", "x"), (90, 90))
        self.assertEqual(logic.position_limits(logic.SEPARATE, "x", "90", "45,5"), (90, 45.5))
        self.assertEqual(logic.position_limits(logic.UNLIMITED, "x", "x", "x"), (None, None))
        with self.assertRaises(ValueError):
            logic.position_limits(logic.SYMMETRIC, "", "1", "1")

    def test_switching_limit_mode_never_widens_the_limit(self):
        self.assertEqual(logic.switch_limit_mode(logic.SYMMETRIC, logic.SEPARATE, "90", "1", "2"), ("90",) * 3)
        self.assertEqual(logic.switch_limit_mode(logic.SEPARATE, logic.SYMMETRIC, "360", "90", "45")[0], "45")

    def test_current_question(self):
        self.assertIsNone(logic.high_current_question({0x006A: 480, 0x006B: 480}))
        self.assertIn("6 A", logic.high_current_question({0x006A: 480, 0x006B: 600}))
        self.assertEqual(logic.setting_raw(0x006A, "4,8"), 480)
        self.assertEqual(logic.setting_text(0x006A, 480), "4,8")

    def test_status(self):
        texts = logic.describe(telemetry(), "graden", "moving")
        self.assertEqual(texts["position"], ("15.000 °", "normal"))
        self.assertEqual(texts["move"], ("Klaar", "good"))
        self.assertEqual(texts["limit_switches"][0], "SQ1 laag · SQ2 hoog")
        texts = logic.describe(telemetry(stall_state=1, fault_code=6), "graden", "moving")
        self.assertEqual([texts[name][1] for name in ("move", "stall", "fault")], ["bad"] * 3)
        self.assertEqual(logic.move_status("moving", False, False), ("Bezig", "busy"))

    def test_chart_history(self):
        chart = logic.ChartHistory(size=2)
        for now in (5, 6, 7):
            chart.add(now, telemetry(), 30)
        self.assertEqual([sample["time"] for sample in chart.samples], [1, 2])
        chart.scale(2)
        self.assertEqual((chart.samples[0]["position"], chart.samples[0]["current"]), (30, 0.5))


if __name__ == "__main__":
    unittest.main()
