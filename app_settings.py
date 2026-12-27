"""Settings of the app itself, in the Windows registry of the current user: PIN, start mode and position limit."""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os

SETTINGS_PATH = r"Software\VKMPD\Motorbediening"
PIN_LENGTH = 4
ROUNDS = 300_000
LIMIT_MODES = ("symmetric", "separate", "none")


def _hash(pin, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, rounds)


class AppSettings:
    """The PIN is only stored as a salted hash. It keeps pupils out of Admin; it is no strong security."""
    def __init__(self, path=SETTINGS_PATH):
        self.path = path

    # -- storage ---------------------------------------------------------------------------------
    def _read(self, name):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.path) as key:
                return winreg.QueryValueEx(key, name)[0]
        except OSError:
            return None

    def _write(self, name, value):
        import winreg
        kind = winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.path) as key:
            winreg.SetValueEx(key, name, 0, kind, value)

    # -- settings; setting one can raise OSError -------------------------------------------------
    @property
    def ask_pin(self):
        return self._read("AskPin") != 0

    @ask_pin.setter
    def ask_pin(self, value):
        self._write("AskPin", int(value))

    @property
    def start_in_operator(self):
        return self._read("StartInOperator") != 0

    @start_in_operator.setter
    def start_in_operator(self, value):
        self._write("StartInOperator", int(value))

    @property
    def position_limit(self):
        """Return (place in LIMIT_MODES, both sides, plus, minus) in degrees, or None when not usable."""
        try:
            mode, *degrees = json.loads(self._read("PositionLimit"))
            both, plus, minus = map(float, degrees)
            if all(math.isfinite(value) and value > 0 for value in (both, plus, minus)):
                return LIMIT_MODES.index(mode), both, plus, minus
        except (TypeError, ValueError):
            pass
        return None

    @position_limit.setter
    def position_limit(self, value):
        mode, *degrees = value
        self._write("PositionLimit", json.dumps([LIMIT_MODES[mode], *degrees]))

    def _stored_pin(self):
        """Return (rounds, salt, hash), or None when there is no usable PIN."""
        try:
            rounds, salt, digest = self._read("AdminPin").split("$")
            return int(rounds), bytes.fromhex(salt), bytes.fromhex(digest)
        except (AttributeError, ValueError):
            return None

    @property
    def has_pin(self):
        return self._stored_pin() is not None

    def set_pin(self, pin):
        salt = os.urandom(16)
        self._write("AdminPin", f"{ROUNDS}${salt.hex()}${_hash(pin, salt, ROUNDS).hex()}")

    def check_pin(self, pin):
        stored = self._stored_pin()
        return bool(stored) and hmac.compare_digest(_hash(pin, stored[1], stored[0]), stored[2])
