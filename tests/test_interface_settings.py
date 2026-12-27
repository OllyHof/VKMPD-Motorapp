"""The settings and protection pages of the PySide6 interface."""
import struct
import unittest

from app_logic import SEPARATE
from interface import window
from interface_case import InterfaceTest


class SettingsTest(InterfaceTest):
    def setUp(self):
        super().setUp()
        self.page = self.window.admin.pages["Instellingen"]
        self.protection = self.window.admin.pages["Motorbeveiliging"]
        self.fields = self.session.fields
        self.window.show_mode("admin")

    def type(self, entry, text):
        entry.edit.setText(text)
        entry.edit.textEdited.emit(text)

    def register(self, address):
        return self.driver.registers[address]

    def test_changes_are_counted_and_applied(self):
        self.connect()
        self.assertEqual(self.page.footer.count.text(), "Geen wijzigingen")
        self.type(self.page.holding, "2")
        self.type(self.page.entries["deceleration"], "90000")
        self.assertEqual(self.page.footer.count.text(), "2 wijzigingen nog niet toegepast")
        self.assertEqual(self.page.holding.note.label.text(), "Gewijzigd, was 1,00")
        self.do(self.page.footer.apply_button.click)
        self.assertEqual([self.register(a) for a in (0x0078, 0x0053)], [200, 60000])
        self.assertEqual(self.page.footer.count.text(), "Geen wijzigingen")
        self.assertEqual(self.page.holding.text(), "2,00")
        self.assertEqual(self.driver.stored, [])

    def test_reading_drops_edits(self):
        self.connect()
        self.type(self.page.holding, "2")
        self.type(self.page.pulses, "48")
        self.do(self.page.footer.read_button.click)
        self.assertEqual((self.page.holding.text(), self.page.pulses.text()), ("1,00", "24"))

    def test_pid(self):
        self.connect()
        self.assertEqual([entry.text() for entry in self.page.pid_entries], ["5", "0,1", "0,01"])
        self.page.show_pid("Positie vasthouden")
        self.type(self.page.pid_entries[0], "200")
        self.page.footer.apply_button.click()
        self.assertIn("tussen 0.1 en 100", self.dialog())
        self.answer()
        self.type(self.page.pid_entries[0], "6")
        self.do(self.page.footer.apply_button.click)
        self.assertEqual(self.register(0x00BA), struct.unpack(">H", struct.pack(">f", 6)[:2])[0])
        self.assertEqual(self.register(0x00C6), struct.unpack(">H", struct.pack(">f", 5)[:2])[0])

    def test_limits_work_only_after_applying(self):
        self.connect()
        self.page._change_limit_mode(SEPARATE)
        self.assertFalse(self.page.limit_boxes["limit_plus"].isHidden())
        self.type(self.page.limits["limit_minus"], "0")
        self.page.footer.apply_button.click()
        self.assertIn("groter dan nul", self.dialog())
        self.answer()
        self.type(self.page.limits["limit_minus"], "30")
        self.do(lambda: self.session.move_to(-45, "graden"))
        self.assertEqual(self.driver.moves, [-3])
        self.do(self.page.footer.apply_button.click)
        self.do(lambda: self.session.move_to(-60, "graden"))
        self.assertIn("limiet", self.dialog())

    def test_position_limit_is_remembered_in_every_unit(self):
        self.session.set_unit("rotaties")
        self.type(self.page.limits["limit"], "5")
        self.assertIsNone(self.settings.position_limit)  # not applied yet
        self.page.footer.apply_button.click()
        self.assertEqual(self.settings.position_limit[:2], (0, 1800))
        again = window.MainWindow(backup_store=self.backups, settings=self.settings)
        self.addCleanup(again.close)
        fields = again.session.fields
        self.assertEqual((fields.used["limit"], fields.text["limit"]), ("1800", "1800"))
        self.assertEqual((fields.used["speed"], again.operator.goto_label.text()),
                         ("18000", "Ga naar positie, grens ±1800°"))

    def test_remembered_limit_stops_a_move(self):
        self.settings.position_limit = (1, 360, 90, 30)
        self.session.restore_position_limit(self.settings.position_limit)
        self.connect()
        self.assertIn("grens −30° tot 90°", self.window.operator.goto_label.text())
        self.do(lambda: self.session.move_to(-45, "graden"))
        self.assertIn("limiet", self.dialog())
        self.assertEqual(self.driver.moves, [])

    def test_too_high_speed_is_lowered(self):
        self.connect()
        entry = self.page.entries["speed"]
        self.type(entry, "20000")
        entry.committed.emit()
        self.assertEqual(entry.text(), "18000")
        self.type(entry, "360")
        self.do(self.page.footer.apply_button.click)
        self.assertEqual(self.register(0x0066), 240)

    def test_unit(self):
        self.connect()
        self.do(lambda: self.session.move_to(90, "graden"))
        self.type(self.page.entries["speed"], "9000")
        self.do(lambda: self.session.set_unit("rotaties"))
        self.assertEqual((self.page.entries["speed"].text(), self.fields.used["speed"]), ("25", "50"))
        self.assertEqual(self.page.limits["limit"].text(), "1")
        self.assertAlmostEqual(self.session.desired, 0.25)
        self.do(lambda: self.session.move_to(0.5, "rotaties"))
        self.do(lambda: self.window.operator.session.step(90, "graden"))
        self.assertEqual(self.driver.moves, [6, 6, 6])
        self.wait_for(lambda: self.window.operator.headline.text() == "Staat op 270°")

    def test_values_without_driver(self):
        self.type(self.page.pulses, "48")
        self.page.footer.apply_button.click()
        self.assertEqual(self.fields.number("pulses"), 48)
        self.page.footer.save_button.click()
        self.wait_for(lambda: self.window.overlay.dialog)
        self.assertIn("Verbind eerst", self.dialog())

    def test_switches_off_asks_first(self):
        self.connect()
        self.fields.edit(0x0080, "Uitgeschakeld")
        self.page.footer.apply_button.click()
        self.assertIn("eindschakelaars", self.dialog())
        self.answer(False)
        self.assertEqual(self.register(0x0080), 0)
        self.page.footer.apply_button.click()
        self.answer()
        self.assertEqual(self.register(0x0080), 4)

    def test_protection(self):
        self.connect()
        entry = self.protection.entries[0x006A]
        self.assertEqual(entry.text(), "4,80")
        self.type(entry, "6")
        self.type(self.page.holding, "1,5")
        self.protection.footer.apply_button.click()
        self.assertIn("te heet", self.dialog())
        self.answer()
        self.assertEqual((self.register(0x006A), self.register(0x0078)), (600, 100))
        self.assertEqual(self.page.holding.text(), "1,5")  # an edit on another page stays
        self.driver.unwritable.add(0x006C)
        self.type(self.protection.entries[0x006C], "1")
        self.do(self.protection.footer.apply_button.click)
        self.assertIn("Maximale remstroom", self.dialog())

    def test_stop_while_applying(self):
        self.connect()
        self.driver.reply_delay = 0.03
        for address, text in ((0x006A, "4"), (0x006B, "4"), (0x006C, "1")):
            self.type(self.protection.entries[address], text)
        self.driver.writes.clear()
        self.protection.footer.apply_button.click()
        self.wait_for(lambda: self.driver.writes)
        self.do(self.window.admin.stop_button.click)
        self.assertIn("maar een deel", self.dialog())
        self.assertNotIn(0x006C, [address for address, _value in self.driver.writes])

    def test_alarm_and_live(self):
        self.connect()
        self.do(self.page.alarm.click)
        self.assertEqual(self.register(0x0099), 0)
        self.driver.unwritable.add(0x0099)
        self.do(self.page.alarm.click)
        self.assertIn("0x0099", self.dialog())
        self.answer()
        self.assertFalse(self.page.alarm.isChecked())
        self.page.live.click()
        self.spin(0.2)
        reads = self.driver.reads
        self.spin(0.3)
        self.assertEqual(self.driver.reads, reads)
        self.window.show_mode("operator")  # needs live values to follow a movement
        self.spin(0.4)
        self.assertGreater(self.driver.reads, reads)

    def test_save_all_asks_first(self):
        self.connect()
        self.type(self.page.holding, "2")
        self.do(self.page.footer.save_button.click)
        self.assertIn("6000", self.dialog())
        self.assertIn("nog niet hebt toegepast", self.dialog())
        self.answer(False)
        self.assertEqual(self.driver.stored, [])
        self.do(self.page.footer.save_button.click)
        self.answer()
        self.assertEqual(len(self.driver.stored), 4)

    def test_save_all_tells_what_was_not_stored(self):
        self.driver.unwritable.add(0x01D0)  # as the real driver does
        self.connect()
        self.do(self.page.footer.save_button.click)
        self.answer()
        self.assertEqual(self.driver.stored, [0x0160, 0x0180, 0x01C0])
        self.assertIn("opgeslagen: Motor, Systeem, PID.", self.dialog())
        self.assertIn("Niet opgeslagen: Beveiliging", self.dialog())


if __name__ == "__main__":
    unittest.main()
