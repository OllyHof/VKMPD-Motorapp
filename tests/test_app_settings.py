"""PIN and start mode, in a separate key of the Windows registry."""
import sys
import unittest
import uuid

from app_settings import AppSettings


@unittest.skipUnless(sys.platform == "win32", "needs the Windows registry")
class AppSettingsTest(unittest.TestCase):
    def setUp(self):
        import winreg
        self.path = rf"Software\VKMPD-test-{uuid.uuid4().hex}"
        self.settings = AppSettings(self.path)

        def clean():
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self.path)
            except FileNotFoundError:
                pass
        self.addCleanup(clean)

    def test_defaults(self):
        self.assertTrue(self.settings.ask_pin and self.settings.start_in_operator)
        self.assertFalse(self.settings.has_pin or self.settings.check_pin("0000"))

    def test_values_are_kept(self):
        self.settings.ask_pin = False
        self.settings.start_in_operator = False
        again = AppSettings(self.path)
        self.assertFalse(again.ask_pin or again.start_in_operator)

    def test_position_limit_is_kept_and_checked(self):
        self.assertIsNone(self.settings.position_limit)
        self.settings.position_limit = (1, 360.0, 1800.0, 30.5)
        self.assertEqual(AppSettings(self.path).position_limit, (1, 360.0, 1800.0, 30.5))
        for wrong in ("", "x", "[]", "3", '["none", 1, 2]', '["other", 1, 2, 3]', '["symmetric", -1, 2, 3]',
                      '["symmetric", NaN, 2, 3]', '["symmetric", null, 2, 3]'):
            self.settings._write("PositionLimit", wrong)
            self.assertIsNone(self.settings.position_limit, wrong)

    def test_pin_is_not_readable(self):
        self.settings.set_pin("2741")
        stored = self.settings._read("AdminPin")
        self.settings.set_pin("2741")
        self.assertNotEqual(stored, self.settings._read("AdminPin"))
        self.assertNotIn("2741", stored.split("$")[0])
        self.assertTrue(self.settings.check_pin("2741"))
        self.assertFalse(self.settings.check_pin("2742"))

    def test_damaged_pin(self):
        self.settings._write("AdminPin", "kapot")
        self.assertFalse(self.settings.has_pin or self.settings.check_pin("kapot"))


if __name__ == "__main__":
    unittest.main()
