"""The values in the input fields, next to the values that are in use now."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from app_logic import SYMMETRIC
from interface.text import field_text, read_number

DEFAULTS = {"speed": "18000", "acceleration": "98302,5", "limit_mode": SYMMETRIC, "limit": "360",
            "limit_plus": "360", "limit_minus": "360", "pulses": "24"}
SCALED = ("speed", "acceleration", "deceleration", "limit", "limit_plus", "limit_minus")


class Fields(QObject):
    """text is what the user typed; used is what the app or the driver works with.

    Keys are the names above, a register address, or (PID mode, 0-2). Unknown values are "".
    """
    changed = Signal(object)  # key

    def __init__(self):
        super().__init__()
        self.text = dict(DEFAULTS)
        self.used = dict(DEFAULTS)

    def edit(self, key, text):
        self.text[key] = text
        self.changed.emit(key)

    def load(self, key, text, overwrite=True):
        """Set the value in use. overwrite=False keeps an edit that is not applied yet."""
        if overwrite or not self.is_changed(key):
            self.text[key] = text
        self.used[key] = text
        self.changed.emit(key)

    def is_changed(self, key):
        text, used = self.text.get(key, "").strip(), self.used.get(key, "")
        if text == used:
            return False
        try:
            return read_number(text, "") != read_number(used, "")
        except ValueError:
            return True

    def number(self, key):
        return read_number(self.used[key], key)

    def scale(self, factor):
        """Convert everything to another unit."""
        for values in (self.text, self.used):
            for key in SCALED:
                try:
                    values[key] = field_text(read_number(values.get(key, ""), "") * factor)
                except ValueError:
                    pass  # An unknown or half-typed value stays as it is.
        for key in SCALED:
            self.changed.emit(key)
