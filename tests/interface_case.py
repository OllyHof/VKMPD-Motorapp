"""Shared set-up for tests that drive the PySide6 interface against the simulated driver."""
import json
import os
import sys
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app_settings import AppSettings  # noqa: E402
from driver_settings import parse_backup  # noqa: E402
from interface import window  # noqa: E402
from motor_controller import MotorController  # noqa: E402
from simulated_driver import SimulatedDriver, connected_to  # noqa: E402


class MemoryBackups:
    """BackupStore without the Windows registry, so tests never touch the user's back-ups."""
    def __init__(self):
        self.items = {}
        self.count = 0

    def load(self):
        return dict(reversed(self.items.items()))

    def add(self, backup):
        self.count += 1
        self.items[str(self.count)] = parse_backup(json.dumps(backup))
        return str(self.count)

    def delete(self, backup_id):
        del self.items[backup_id]


class MemorySettings(AppSettings):
    """AppSettings without the Windows registry."""
    def __init__(self):
        super().__init__()
        self.values = {}

    def _read(self, name):
        return self.values.get(name)

    def _write(self, name, value):
        self.values[name] = value


class InterfaceTest(unittest.TestCase):
    def setUp(self):
        self.app = window.create_application()
        self.driver = SimulatedDriver()
        for patch in (connected_to(self.driver),
                      mock.patch.object(MotorController, "available_ports", staticmethod(lambda: ["COM1"]))):
            patch.start()
            self.addCleanup(patch.stop)
        self.errors = []
        hook = mock.patch.object(sys, "excepthook", lambda *error: self.errors.append(error))
        hook.start()
        self.addCleanup(hook.stop)
        self.backups, self.settings = MemoryBackups(), MemorySettings()
        self.window = window.MainWindow(backup_store=self.backups, settings=self.settings)
        self.session = self.window.session
        self.window.show()
        self.addCleanup(self.close)

    def close(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.assertEqual(self.errors, [])

    def spin(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.002)

    def wait_for(self, condition, seconds=5):
        end = time.monotonic() + seconds
        while not condition():
            self.assertLess(time.monotonic(), end, f"Timed out; message: {self.session.message}")
            self.app.processEvents()
            time.sleep(0.002)

    def do(self, action):
        """Do something in the interface and wait until the driver work it caused is done."""
        action()
        self.wait_for(lambda: self.session.worker.idle)

    def connect(self):
        page = self.window.admin.pages["Verbinding"]
        self.do(page.connect_button.click)
        self.assertIsNone(self.window.overlay.dialog)
        self.assertEqual(self.session.link, "on")

    def dialog(self):
        """Return the text of the open dialog."""
        self.assertIsNotNone(self.window.overlay.dialog, "no dialog is open")
        return self.window.overlay.dialog.text

    def answer(self, yes=True):
        dialog = self.window.overlay.dialog
        self.do((dialog.yes_button if yes else dialog.no_button).click)
