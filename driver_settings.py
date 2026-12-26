"""Driver settings of the AQMD3605BLS-B2: register table, back-up format and storage."""
from __future__ import annotations

import json
import math
import struct
from datetime import datetime
from typing import NamedTuple

BACKUP_FORMAT = "vkmpd-driver-settings"
BACKUP_VERSION = 1
REGISTRY_PATH = r"Software\VKMPD\Motorbediening\Backups"

# Writing 1 to a group's register stores that whole group in the driver's memory.
GROUPS = {
    "Motor": 0x0160, "Systeem": 0x0180, "Referentie": 0x01A0,
    "Vaste snelheid": 0x01B0, "PID": 0x01C0, "Beveiliging": 0x01D0,
}


class Setting(NamedTuple):
    address: int
    name: str
    group: str
    kind: str  # u16, s16, u32, s32 or f32; 32-bit values have the high word first
    low: float
    high: float
    scale: float = 1
    unit: str = ""
    skip: str = ""  # reason why a restore never writes this setting

    @property
    def words(self):
        return 2 if self.kind.endswith("32") else 1

    def decode(self, raw):
        """Turn the raw unsigned register contents into a number."""
        if self.kind == "f32":
            return struct.unpack(">f", struct.pack(">I", raw))[0]
        bits = 16 * self.words
        if self.kind.startswith("s") and raw >> (bits - 1):
            raw -= 1 << bits
        return raw

    def encode(self, number):
        if self.kind == "f32":
            return struct.unpack(">I", struct.pack(">f", number))[0]
        return int(number) & ((1 << (16 * self.words)) - 1)

    def text(self, raw):
        number = self.decode(raw)
        if self.kind == "f32" or self.scale != 1:
            number = f"{number * self.scale:.6g}".replace(".", ",")
        return f"{number} {self.unit}".strip()

    def in_range(self, raw):
        number = self.decode(raw)
        return math.isfinite(number) and self.low <= number <= self.high


_CONNECTION = "kan de verbinding verbreken"
_U16 = 0xFFFF


def _pid(start, name):
    # The manual only suggests PID ranges, so any non-negative gain is accepted here.
    return tuple(Setting(start + 2 * i, f"{name} {gain}", "PID", "f32", 0, 1000)
                 for i, gain in enumerate("PID"))


# Left out on purpose: the learned phase order (0x006D-0x006F) and learned flag (0x0075),
# which only motor learning may set, 0x00AA because it starts a movement, and
# 0x010A-0x010D because those calibrate one specific driver board.
SETTINGS = (
    Setting(0x0060, "PWM-aanlooptijd", "Motor", "u16", 0, 255, 0.1, "s"),
    Setting(0x0061, "PWM-uitlooptijd", "Motor", "u16", 0, 255, 0.1, "s"),
    Setting(0x0062, "Maximale versnelling", "Motor", "u16", 0, _U16, 0.1, "Hz/s"),
    Setting(0x0063, "Standaardversnelling", "Motor", "u16", 0, _U16, 0.1, "Hz/s"),
    Setting(0x0064, "Maximale vertraging", "Motor", "u16", 0, _U16, 0.1, "Hz/s"),
    Setting(0x0065, "Standaardvertraging", "Motor", "u16", 0, _U16, 0.1, "Hz/s"),
    Setting(0x0066, "Maximale snelheid", "Motor", "u16", 0, 32767, 0.1, "Hz"),
    Setting(0x0067, "Standaardsnelheid", "Motor", "u16", 0, 32767, 0.1, "Hz"),
    Setting(0x0069, "Positioneermethode", "Motor", "u16", 0, 2),
    Setting(0x006A, "Nominale motorstroom", "Motor", "u16", 0, 700, 0.01, "A"),
    Setting(0x006B, "Maximale belastingsstroom", "Motor", "u16", 0, 700, 0.01, "A"),
    Setting(0x006C, "Maximale remstroom", "Motor", "u16", 0, 300, 0.01, "A"),
    Setting(0x0070, "Methode snelheidsregeling", "Motor", "u16", 0, 2),
    Setting(0x0071, "Toegestane positiefout", "Motor", "u16", 0, _U16),
    Setting(0x0072, "Correctie na doorschieten", "Motor", "u16", 0, 1),
    Setting(0x0073, "Aantal motorpolen", "Motor", "u16", 0, _U16),
    Setting(0x0074, "Overbrengingsverhouding", "Motor", "u16", 0, _U16, 0.1),
    Setting(0x0076, "Motor inleren uitgeschakeld", "Motor", "u16", 0, 1),
    Setting(0x0078, "Houdstroom", "Motor", "u16", 0, 1200, 0.01, "A"),
    Setting(0x0079, "Kortstondige stroomfactor", "Motor", "u16", 0, 200, 0.01, "×"),
    Setting(0x007A, "Duur kortstondige stroom", "Motor", "u16", 0, 999, 0.1, "s"),

    Setting(0x0080, "Werking eindschakelaars", "Systeem", "u16", 0, 4),
    Setting(0x0081, "Werking digitale ingangen", "Systeem", "u16", 0, 3),
    Setting(0x0082, "Gebruik potentiometer", "Systeem", "u16", 0, 2),
    Setting(0x0083, "Type pulssignaal", "Systeem", "u16", 0, 2),
    Setting(0x0084, "Type analoog signaal", "Systeem", "u16", 0, 3),
    Setting(0x0085, "Type logisch niveau", "Systeem", "u16", 0, 3),
    Setting(0x0086, "Potentiometer minimum", "Systeem", "u16", 0, 3300, 1, "mV"),
    Setting(0x0087, "Potentiometer maximum", "Systeem", "u16", 0, 3300, 1, "mV"),
    Setting(0x0088, "Analoog minimum", "Systeem", "u16", 0, 3300, 1, "mV"),
    Setting(0x0089, "Analoog maximum", "Systeem", "u16", 0, 3300, 1, "mV"),
    Setting(0x008A, "Drempel logisch niveau", "Systeem", "u16", 0, 3300, 1, "mV"),
    Setting(0x008B, "Dode zone", "Systeem", "u16", 0, 3300, 1, "mV"),
    Setting(0x008C, "Factor pulssignaal", "Systeem", "f32", -1e9, 1e9),
    Setting(0x008E, "Stoptijd bij blokkering", "Systeem", "u16", 0, 255, 0.1, "s"),
    Setting(0x0090, "Baudrate", "Systeem", "u32", 1200, 115200, 1, "baud", _CONNECTION),
    Setting(0x0092, "Pariteit", "Systeem", "u16", 0, 2, skip=_CONNECTION),
    Setting(0x0093, "Standaardregeling via RS485", "Systeem", "u16", 0, 2),
    Setting(0x0094, "Instellen via RS485 geblokkeerd", "Systeem", "u16", 0, 1,
            skip="kan verdere wijzigingen blokkeren"),
    Setting(0x0095, "Stoptijd bij verbindingsverlies", "Systeem", "u16", 0, 255, 0.1, "s"),
    Setting(0x0096, "Factor analoog signaal", "Systeem", "f32", 0, 1e9),
    Setting(0x0098, "Correctie analoog signaal", "Systeem", "u16", 0, _U16, 1, "mV"),
    Setting(0x0099, "Alarm onderdrukt", "Systeem", "u16", 0, 1),

    Setting(0x00A0, "Referentiemethode", "Referentie", "u16", 0, 4),
    Setting(0x00A1, "Fijnafstelling bij referentie", "Referentie", "u16", 0, 1),
    Setting(0x00A2, "Totale slag", "Referentie", "s32", -(1 << 31), (1 << 31) - 1, 1, "pulsen"),
    Setting(0x00A4, "Referentiesnelheid grof", "Referentie", "u16", 0, _U16, 0.1, "Hz"),
    Setting(0x00A5, "Referentiesnelheid fijn", "Referentie", "u16", 0, _U16, 0.1, "Hz"),
    Setting(0x00A6, "Eindsnelheid", "Referentie", "u16", 0, _U16, 0.1, "Hz"),
    Setting(0x00A7, "Te negeren signaalverschil", "Referentie", "u16", 0, 1000, 0.1, "%"),
    Setting(0x00A8, "Referentie na eindschakelaar", "Referentie", "u16", 0, 1),

    Setting(0x00B0, "Werkmodus", "Vaste snelheid", "u16", 0, 3),
    Setting(0x00B1, "Bedieningsmethode", "Vaste snelheid", "u16", 0, 1),
    Setting(0x00B2, "Waarde vooruit", "Vaste snelheid", "u16", 0, _U16),
    Setting(0x00B3, "Waarde achteruit", "Vaste snelheid", "u16", 0, _U16),

    *_pid(0x00BA, "Vasthouden"),
    *_pid(0x00C0, "Snelheid"),
    *_pid(0x00C6, "Positie"),

    Setting(0x0100, "Uitschakelen bij temperatuur", "Beveiliging", "s16", -40, 125, 1, "°C"),
    Setting(0x0101, "Stroomfactor uit bij temperatuur", "Beveiliging", "s16", -40, 125, 1, "°C"),
    Setting(0x0102, "Uitschakelen bij overspanning", "Beveiliging", "u16", 80, 400, 0.1, "V"),
    Setting(0x0103, "Uitschakelen bij onderspanning", "Beveiliging", "u16", 80, 399, 0.1, "V"),
    Setting(0x0104, "Uitschakelen bij overstroom", "Beveiliging", "u16", 0, 2500, 0.01, "A"),
    Setting(0x0105, "Wachttijd Hall-fout", "Beveiliging", "u16", 0, 100, 1, "ms"),
    Setting(0x0106, "Stroomregeling automatisch aanpassen", "Beveiliging", "u16", 0, 1),
    Setting(0x0108, "Temperatuuralarm automatisch wissen", "Beveiliging", "u16", 0, 1),
)
BY_ADDRESS = {setting.address: setting for setting in SETTINGS}


def setting_blocks():
    """Group settings with adjacent registers, so each block is one read request."""
    blocks = []
    for setting in SETTINGS:
        if blocks and blocks[-1][-1].address + blocks[-1][-1].words == setting.address:
            blocks[-1].append(setting)
        else:
            blocks.append([setting])
    return blocks


def make_backup(name, device, values):
    return {
        "format": BACKUP_FORMAT, "version": BACKUP_VERSION, "name": name, "device": device,
        "created": datetime.now().isoformat(timespec="seconds"),
        "values": {f"0x{address:04X}": raw for address, raw in sorted(values.items())},
    }


def parse_backup(text):
    """Check a back-up from the registry or a file and return it."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Dit is geen geldige back-up.") from exc
    if not isinstance(data, dict) or data.get("format") != BACKUP_FORMAT:
        raise ValueError("Dit is geen back-up van deze app.")
    if data.get("version") != BACKUP_VERSION:
        raise ValueError("Deze back-up is gemaakt met een andere versie van de app.")
    if not all(isinstance(data.get(key), str) for key in ("name", "device", "created")):
        raise ValueError("De back-up is onvolledig.")
    if not isinstance(data.get("values"), dict) or not data["values"]:
        raise ValueError("De back-up bevat geen instellingen.")
    backup_values(data)
    return data


def backup_values(backup):
    """Return {address: raw value}, refusing registers that are not known settings."""
    values = {}
    for key, raw in backup["values"].items():
        try:
            setting = BY_ADDRESS[int(key, 16)]
        except (KeyError, ValueError) as exc:
            raise ValueError(f"De back-up bevat een onbekend register: {key[:20]}") from exc
        if type(raw) is not int or not 0 <= raw < 1 << (16 * setting.words):
            raise ValueError(f"De back-up bevat een ongeldige waarde bij {key}.")
        values[setting.address] = raw
    return values


def compare(current, wanted):
    """Split the differences into (setting, now, new) and (setting, now, new, reason)."""
    changes, skipped = [], []
    for setting in SETTINGS:
        new = wanted.get(setting.address)
        now = current.get(setting.address)
        if new is None or new == now:
            continue
        if setting.skip:
            skipped.append((setting, now, new, setting.skip))
        elif now is None:
            skipped.append((setting, now, new, "niet uitleesbaar in deze driver"))
        elif not setting.in_range(new):
            skipped.append((setting, now, new, "buiten het bereik uit de handleiding"))
        else:
            changes.append((setting, now, new))
    return changes, skipped


class BackupStore:
    """Back-ups in the Windows registry of the current user, so no files are needed."""
    def __init__(self, path=REGISTRY_PATH):
        self.path = path

    def load(self):
        """Return {id: back-up}, newest first. Damaged entries are left alone and hidden."""
        import winreg
        found = {}
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.path)
        except FileNotFoundError:
            return found
        with key:
            for index in range(winreg.QueryInfoKey(key)[1]):
                name, text, _kind = winreg.EnumValue(key, index)
                try:
                    found[name] = parse_backup(text)
                except (ValueError, TypeError):
                    continue
        return dict(sorted(found.items(), key=lambda item: item[1]["created"], reverse=True))

    def add(self, backup):
        import winreg
        backup_id = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.path) as key:
            winreg.SetValueEx(key, backup_id, 0, winreg.REG_SZ,
                              json.dumps(backup, ensure_ascii=False))
        return backup_id

    def delete(self, backup_id):
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, backup_id)
