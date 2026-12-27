"""The licence notice that the LGPL of Qt requires."""
import unittest

from interface.licenses import FILES, LicensesDialog
from interface_case import InterfaceTest


class LicensesTest(InterfaceTest):
    def test_all_texts_can_be_read(self):
        self.window.admin.pages["Verbinding"].licenses_button.click()
        dialog = self.window.overlay.dialog
        self.assertIsInstance(dialog, LicensesDialog)
        self.assertIn("Qt for Python 6", dialog.text)
        for name in FILES:
            dialog.choice.setCurrentText(name)
            self.assertGreater(len(dialog.text), 500)
        dialog.no_button.click()
        self.assertIsNone(self.window.overlay.dialog)


if __name__ == "__main__":
    unittest.main()
