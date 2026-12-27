"""The back-up page of the PySide6 interface."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from interface.backup_page import QFileDialog, dutch_date
from interface_case import InterfaceTest


class BackupTest(InterfaceTest):
    def setUp(self):
        super().setUp()
        self.page = self.window.admin.pages["Back-ups"]
        self.window.show_mode("admin")
        self.window.admin.open("Back-ups")
        self.connect()

    def make(self, name="Lesopstelling"):
        self.page.name.set_text(name)
        self.do(self.page.make_button.click)

    def press(self, index):
        self.do(next(iter(self.page.rows.values())).buttons[index].click)

    def test_make_and_restore(self):
        self.make()
        self.assertEqual([item["name"] for item in self.backups.items.values()], ["Lesopstelling"])
        self.assertEqual(self.page.name.text(), "")
        self.press(0)
        self.assertIn("al precies", self.dialog())
        self.answer_ok()
        self.driver.registers[0x006C] = 100
        self.driver.registers[0x0092] = 0
        self.session.fields.edit(0x0078, "2")
        self.press(0)
        table = self.window.overlay.dialog.table
        self.assertEqual([table.item(0, place).text() for place in range(4)],
                         ["Maximale remstroom", "1 A", "2 A", ""])
        self.assertIn("Niet gewijzigd", table.item(1, 3).text())
        self.assertEqual(self.driver.registers[0x006C], 100)
        self.answer()
        self.assertEqual(self.driver.registers[0x006C], 200)
        self.assertEqual(self.driver.stored, [0x0160])
        self.assertEqual(self.session.fields.text[0x006C], "2,00")
        self.assertFalse(self.session.fields.is_changed(0x0078))

    def answer_ok(self):
        self.window.overlay.dialog.yes_button.click()

    def test_cancelled_and_refused_restore(self):
        self.make()
        self.driver.registers[0x006C] = 100
        self.press(0)
        self.answer(False)
        self.assertEqual((self.driver.registers[0x006C], self.driver.stored), (100, []))
        self.driver.unwritable.add(0x006C)
        self.press(0)
        self.answer()
        self.assertIn("Maximale remstroom", self.dialog())
        self.assertIn("niets blijvend", self.dialog())
        self.assertEqual(self.driver.stored, [])

    def test_restore_tells_what_was_not_stored(self):
        self.make()
        self.driver.unwritable.add(0x0160)
        self.driver.registers[0x006C] = 100
        self.press(0)
        self.answer()
        self.assertEqual((self.driver.registers[0x006C], self.driver.stored), (200, []))
        self.assertIn("teruggezet", self.dialog())
        self.assertIn("Niet opgeslagen: Motor", self.dialog())

    def test_delete_asks_first(self):
        self.make()
        self.press(2)
        self.answer(False)
        self.assertEqual(len(self.backups.items), 1)
        self.press(2)
        self.answer()
        self.assertEqual((self.backups.items, self.page.rows), ({}, {}))

    def test_export_and_import(self):
        self.make("Één")
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "back-up.json")
            with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(path, "")):
                self.press(1)
            self.assertEqual(json.loads(Path(path).read_text(encoding="utf-8"))["name"], "Één")
            with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(path, "")):
                self.page.import_button.click()
                self.assertEqual(len(self.page.rows), 2)
                Path(path).write_bytes(b"\xff\xfe\x00")
                self.page.import_button.click()
        self.assertIn("geen geldige back-up", self.dialog())
        self.assertEqual(len(self.page.rows), 2)

    def test_file_window_waits_for_the_motor(self):
        self.do(lambda: self.session.move_to(300, "graden"))
        self.driver.counts_per_second = 0
        with mock.patch.object(QFileDialog, "getOpenFileName") as opened:
            self.page.import_button.click()
        opened.assert_not_called()
        self.assertIn("stilstaat", self.dialog())

    def test_dates(self):
        self.assertEqual(dutch_date("2026-12-26T21:40:05"), "26 december 2026, 21:40")
        self.assertEqual(dutch_date("gisteren"), "gisteren")

    def test_register_written_by_hand_shows_in_settings(self):
        page = self.window.admin.pages["Verbinding"]
        for register, value in (("0x0078", "150"), ("0x0099", "0")):
            page.register.set_text(register)
            page.value.set_text(value)
            self.do(page.write_register)
        self.assertEqual(self.session.fields.text[0x0078], "1,50")
        self.assertFalse(self.window.admin.pages["Instellingen"].alarm.isChecked())


if __name__ == "__main__":
    unittest.main()
