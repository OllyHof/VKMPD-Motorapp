import copy
import json
import unittest
import winreg

import driver_settings as ds


def example(values=None):
    return ds.make_backup("Tëst", "AQMD3605BLS", {0x006A: 480, 0x0090: 9600, **(values or {})})


class SettingsTest(unittest.TestCase):
    def test_registers_are_unique_and_leave_out_dangerous_ones(self):
        used = [s.address + i for s in ds.SETTINGS for i in range(s.words)]
        self.assertEqual(used, sorted(set(used)))
        self.assertFalse({0x0068, 0x006D, 0x006E, 0x006F, 0x0075, 0x00AA} & set(used))

    def test_text_and_ranges(self):
        temperature = ds.BY_ADDRESS[0x0100]
        self.assertEqual(temperature.text(65500), "-36 °C")
        self.assertEqual(temperature.encode(-36), 65500)
        self.assertEqual(ds.BY_ADDRESS[0x006A].text(480), "4,8 A")
        self.assertFalse(ds.BY_ADDRESS[0x006A].in_range(701))

    def test_compare_never_changes_the_connection(self):
        changes, skipped = ds.compare(
            {0x006A: 300, 0x0090: 19200, 0x006B: 1},
            {0x006A: 480, 0x0090: 9600, 0x006B: 701, 0x006C: 5})
        self.assertEqual([item[0].address for item in changes], [0x006A])
        self.assertEqual([item[0].address for item in skipped], [0x006B, 0x006C, 0x0090])

    def test_bad_backups_are_refused(self):
        good = example()
        self.assertEqual(ds.parse_backup(json.dumps(good)), good)
        for change in (lambda b: b["values"].update({"0x00AA": 2}),
                       lambda b: b["values"].update({"0x006A": 99999}),
                       lambda b: b["values"].update({"0x006A": True}),
                       lambda b: b["values"].clear(),
                       lambda b: b.update(version=2),
                       lambda b: b.update(format="x"),
                       lambda b: b.pop("name")):
            bad = copy.deepcopy(good)
            change(bad)
            with self.assertRaises(ValueError):
                ds.parse_backup(json.dumps(bad))
        for text in ("nope", "[]", "[" * 100000):
            with self.assertRaises(ValueError):
                ds.parse_backup(text)

    def test_registry_store(self):
        path = r"Software\VKMPD-test"
        self.addCleanup(lambda: winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path))
        store = ds.BackupStore(path)
        first, second = store.add(example()), store.add(example({0x006C: 3}))
        self.assertEqual(set(store.load()), {first, second})
        store.delete(first)
        self.assertEqual(list(store.load()), [second])
        store.delete(second)
        self.assertEqual(store.load(), {})


if __name__ == "__main__":
    unittest.main()
