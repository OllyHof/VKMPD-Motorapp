"""Calculations, input checks and Dutch status texts, without any interface code."""
from __future__ import annotations

import math

from driver_settings import BY_ADDRESS
from motor_controller import MAX_RPM, MotorController

MOTOR_RATED_CURRENT = 480  # 57BSA79-36-01: 4.8 A, in steps of 0.01 A
PROTECTION_FIELDS = (
    (0x006A, "Nominale motorstroom"),
    (0x006B, "Maximale belastingsstroom"),
    (0x006C, "Maximale remstroom"),
    (0x008E, "Stoptijd bij blokkering (0 = uit)"),
    (0x0095, "Stoptijd bij verbindingsverlies (0 = uit)"),
)
LIMIT_SWITCH_MODES = (
    "Actief bij laag niveau", "Actief bij hoog niveau", "Actief bij dalende flank",
    "Actief bij stijgende flank", "Uitgeschakeld",
)
LIMIT_SWITCHES_OFF = 4
SYMMETRIC, SEPARATE, UNLIMITED = POSITION_LIMIT_MODES = (
    "Symmetrisch (+/−)", "Apart (+ en −)", "Geen limiet")
UNIT_SYMBOLS = {"graden": "°", "radialen": "rad", "rotaties": "rot"}
FAULTS = {
    0: "Geen fout", 1: "Niet ingeleerd", 2: "Gestopt", 3: "Hall-sensorfout",
    4: "Doelsnelheid niet gehaald", 5: "Spoelfout", 6: "Overstroom", 7: "Overtemperatuur",
    8: "Overspanning", 9: "Onderspanning",
}
STALLS = {0: "Niet geblokkeerd", 1: "Geblokkeerd bij vooruit draaien",
          2: "Geblokkeerd bij achteruit draaien"}


# -- numbers and units ---------------------------------------------------------------------------
def parse_number(text, name):
    """Read a number typed with a comma or a point."""
    try:
        number = float(str(text).strip().replace(",", "."))
    except ValueError:
        number = math.nan
    if not math.isfinite(number):
        raise ValueError(f"Vul een geldig getal in bij {name}.")
    return number


def parse_register(text, name):
    """Read a decimal or 0x number for a register address or value."""
    text = text.strip()
    try:
        return int(text, 16 if text.lower().startswith("0x") else 10)
    except ValueError as exc:
        raise ValueError(f"Vul een geheel getal in bij {name}, decimaal of met 0x.") from exc


def speed_symbol(unit):
    return "rps" if unit == "rotaties" else f"{UNIT_SYMBOLS[unit]}/s"


def unit_factor(old, new):
    """Multiply a value in the old unit by this to get the new unit."""
    return MotorController.radians_per_unit(old) / MotorController.radians_per_unit(new)


def motion_maximums(unit):
    """Return the highest speed and acceleration that the app accepts."""
    per_unit = MotorController.radians_per_unit(unit)
    return MAX_RPM * 2 * math.pi / 60 / per_unit, 6553.5 * math.pi / 12 / per_unit


def exceeds(text, maximum):
    """True when the text is a number above the maximum; invalid input is judged later."""
    try:
        # The tolerance keeps the exact maximum from being reported because of float rounding.
        return parse_number(text, "") > maximum * (1 + 1e-9)
    except ValueError:
        return False


def poll_interval(text):
    """Return a valid refresh interval in milliseconds."""
    try:
        interval = int(text)
    except ValueError:
        return 500
    return interval if 100 <= interval <= 5000 else 500


# -- software position limits --------------------------------------------------------------------
def position_limits(mode, symmetric, positive, negative):
    """Return (positive, negative) limits from the typed values, or None twice."""
    if mode == UNLIMITED:
        return None, None
    if mode == SYMMETRIC:
        limit = parse_number(symmetric, "de positielimiet")
        return limit, limit
    return parse_number(positive, "de positieve limiet"), parse_number(negative, "de negatieve limiet")


def switch_limit_mode(old, new, symmetric, positive, negative):
    """Carry the limits over to another mode; return the three texts."""
    if (old, new) == (SYMMETRIC, SEPARATE):
        return symmetric, symmetric, symmetric
    if (old, new) == (SEPARATE, SYMMETRIC):
        try:
            smallest = min(abs(parse_number(value, "")) for value in (positive, negative))
            return f"{smallest:.6g}", positive, negative
        except ValueError:
            pass
    return symmetric, positive, negative


# -- driver settings -----------------------------------------------------------------------------
def setting_text(address, raw):
    setting = BY_ADDRESS[address]
    return f"{setting.decode(raw) * setting.scale:.6g}".replace(".", ",")


def setting_raw(address, text):
    setting = BY_ADDRESS[address]
    return round(parse_number(text, setting.name) / setting.scale)


def high_current_question(wanted):
    """Return the question to ask before setting more current than the motor is made for."""
    highest = max(wanted.get(0x006A, 0), wanted.get(0x006B, 0))
    if highest <= MOTOR_RATED_CURRENT:
        return None
    amps = BY_ADDRESS[0x006A].text
    return (f"De motor is gemaakt voor {amps(MOTOR_RATED_CURRENT)}. Met {amps(highest)} "
            "kan hij te heet worden. Toch instellen?")


# -- status texts --------------------------------------------------------------------------------
def move_status(move_state, stalled, finished):
    if move_state is None:
        return "Nog geen beweging gestart", "muted"
    if move_state == "stopped":
        return "Gestopt", "warning"
    if stalled:
        return "Onderbroken door blokkering", "bad"
    return ("Klaar", "good") if finished else ("Bezig", "busy")


def describe(data, unit, move_state):
    """Turn telemetry into {name: (text, tone)}; tone is good, bad, warning, busy, muted or normal."""
    stalled = data.stall_state != 0
    fault = FAULTS.get(data.fault_code, f"Onbekende status {data.fault_code}")
    return {
        "position": (f"{data.position:.3f} {UNIT_SYMBOLS[unit]}", "normal"),
        "speed": (f"{data.speed:.2f} {speed_symbol(unit)}", "normal"),
        "current": (f"{data.current_amps:.2f} A", "normal"),
        "pwm": (f"{data.pwm_percent:.1f} %", "normal"),
        "voltage": (f"{data.bus_voltage:.1f} V", "normal"),
        "commutation": (f"{data.commutation_hz:.1f} Hz", "normal"),
        "fault": (f"{fault} ({data.fault_code})", "bad" if data.fault_code else "good"),
        "move": move_status(move_state, stalled, data.move_finished),
        "stall": (STALLS.get(data.stall_state, f"Onbekende status {data.stall_state}"),
                  "bad" if stalled else "good"),
        "temperature": (f"{data.temperature:.1f} °C", "normal"),
        "limit_switches": (" · ".join(
            f"{name} {'hoog' if level else 'laag'}"
            for name, level in zip(("SQ1", "SQ2"), data.limit_levels)), "normal"),
    }


class ChartHistory:
    """The last measurements for the live chart."""
    def __init__(self, size=300):
        self.size = size
        self.clear()

    def clear(self):
        self.samples = []
        self.started = None

    def add(self, now, data, desired):
        if self.started is None:
            self.started = now
        self.samples.append({"time": now - self.started, "position": data.position, "desired": desired,
                             "speed": data.speed, "current": data.current_amps})
        del self.samples[:-self.size]

    def scale(self, factor):
        """Convert the history to another unit."""
        for sample in self.samples:
            for key in ("position", "desired", "speed"):
                if sample[key] is not None:
                    sample[key] *= factor
