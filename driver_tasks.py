"""Complete jobs for the driver, such as connecting or restoring, without interface code.

Every function takes the controller first, talks to the driver and returns plain results.
"""
from __future__ import annotations

from functools import partial
from typing import NamedTuple

from app_logic import LIMIT_SWITCH_MODES, setting_text
from driver_settings import BY_ADDRESS, backup_values, compare, make_backup
from motor_controller import ModbusError

FIELD_ADDRESSES = (0x006A, 0x006B, 0x006C, 0x008E, 0x0095, 0x0078)


class Fields(NamedTuple):
    settings: dict  # {address: text}
    limit_switches: str
    deceleration: str


class Session(NamedTuple):
    telemetry: object
    alarm_error: str      # empty when the alarm was switched off
    configuration: str    # warning about motor poles or gear ratio, or empty
    learned: object       # True, False, or None when unreadable
    fields: object        # Fields, or None when unreadable


class Applied(NamedTuple):
    changed: bool
    failed: list          # settings that the driver did not take over
    limited: bool         # the driver uses another deceleration than asked
    fields: Fields


class Restored(NamedTuple):
    failed: list
    refused: list         # groups that the driver did not store
    alarm: int
    fields: Fields


def not_stored_text(groups, refused):
    """Explain which setting groups the driver stored and which ones it refused."""
    stored = [group for group in groups if group not in refused]
    return (f"Blijvend opgeslagen: {', '.join(stored) or 'niets'}.\n"
            f"Niet opgeslagen: {', '.join(refused)}. De driver weigert het opslaan van deze groep. "
            "Wijzigingen daarin gelden tot de driver opnieuw start.")


def read_fields(controller, unit):
    settings = {address: setting_text(address, controller.read_setting(BY_ADDRESS[address]))
                for address in FIELD_ADDRESSES}
    mode = controller.read_setting(BY_ADDRESS[0x0080])
    return Fields(settings, LIMIT_SWITCH_MODES[mode] if mode < len(LIMIT_SWITCH_MODES) else "",
                  f"{controller.deceleration(unit):.6g}")


def start_session(controller, unit):
    """Prepare a driver that was just connected and read what the screen shows."""
    alarm_error, configuration, learned, fields = "", "", None, None
    try:
        controller.write_register(0x0099, 1)
    except RuntimeError as exc:
        alarm_error = str(exc)
    try:
        poles, ratio = controller.speed_configuration()
        if poles != 8 or abs(ratio - 1.0) > 0.001:
            configuration = (f"controleer snelheidsconfiguratie: {poles} polen, ratio {ratio:g}; "
                             "verwacht 8 en 1,0")
    except RuntimeError:
        configuration = "snelheidsconfiguratie niet uitleesbaar"
    try:
        learned = controller.is_learned()
        fields = read_fields(controller, unit)
    except RuntimeError:
        pass  # The screen shows these as unreadable.
    return Session(controller.telemetry(unit), alarm_error, configuration, learned, fields)


def connect(controller, port, address, baudrate, parity, unit):
    controller.baudrate, controller.parity, controller.stopbits = baudrate, parity, 1
    with controller.uninterrupted():
        identity = controller.connect(port, address)
        try:
            return identity, start_session(controller, unit)
        except Exception:
            controller.close()
            raise


def scan(controller, ports, report_progress, unit):
    """Search a driver on all ports; return (found, session) or None."""
    found = controller.scan_and_connect(ports, report_progress)
    if not found:
        return None
    with controller.uninterrupted():
        try:
            return found, start_session(controller, unit)
        except Exception:
            controller.close()
            raise


def disconnect(controller):
    """Close the connection, unless the motor turns: it could not be stopped any more."""
    try:
        moving = controller.is_moving()
    except ModbusError:
        moving = False  # A driver that is gone must not keep the port occupied.
    if moving:
        raise RuntimeError("De motor staat niet stil. Stop de motor eerst.")
    controller.close()


def stop(controller, learning, emergency=False):
    """Stop the motor; return a LearningUpdate when this ended motor learning, else None."""
    command = partial(_repeat, controller.emergency_brake if emergency else controller.stop)
    if controller.learning:
        return learning.abort("Het inleren is op jouw verzoek gestopt.", command)
    command()
    return None


def _repeat(command, attempts=3):
    """Send a stop again when no answer came, for example after a disturbed message."""
    for attempt in range(1, attempts + 1):
        try:
            return command()
        except ModbusError as exc:
            if exc.answered or attempt == attempts:
                raise


def apply_protection(controller, wanted, unit):
    changed, failed = controller.apply_settings(wanted)
    return Applied(bool(changed), failed, False, read_fields(controller, unit))


def apply_holding(controller, wanted, deceleration, unit):
    """Apply the holding current and limit switches, then the deceleration if it changed."""
    changed, failed = controller.apply_settings(wanted)
    limited = False
    if not failed and f"{controller.deceleration(unit):.6g}" != f"{deceleration:.6g}":
        actual = controller.apply_deceleration(deceleration, unit)
        changed, limited = True, abs(actual - deceleration) > 0.01 * deceleration
    return Applied(bool(changed), failed, limited, read_fields(controller, unit))


def apply_changes(controller, settings, deceleration, limits, pids, unit):
    """Apply what changed on a settings page; None or empty means unchanged.

    limits is (speed, acceleration) and pids is {mode: (p, i, d)}. When the driver refuses a
    setting, the rest is left alone.
    """
    _changed, failed = controller.apply_settings(settings) if settings else (set(), [])
    limited = False
    if not failed:
        if deceleration is not None:
            limited = abs(controller.apply_deceleration(deceleration, unit) - deceleration) > 0.01 * deceleration
        if limits:
            controller.apply_limits(*limits, unit)
        for mode, gains in pids.items():
            controller.write_pid(mode, *gains)
    return Applied(True, failed, limited, read_fields(controller, unit))


def read_everything(controller, unit):
    """Return (Fields, {PID mode: gains}) for the settings pages."""
    return read_fields(controller, unit), {mode: controller.read_pid(mode) for mode in controller.PID_REGISTERS}


def create_backup(controller, name):
    """Return (back-up, settings that could not be read)."""
    values, refused = controller.read_settings()
    # The driver itself can still hold the speed and acceleration of the last move.
    values.update({address: raw for address, raw in controller.wanted_limits.items() if address in values})
    return make_backup(name, controller.device_name(), values), refused


def prepare_restore(controller, backup):
    """Return (changes, skipped) between the driver and a back-up."""
    device = controller.device_name()
    if device != backup["device"]:
        raise ValueError(f"Deze back-up is van een {backup['device']}, maar er is een {device} verbonden.")
    current, _refused = controller.read_settings()
    return compare(current, backup_values(backup))


def restore(controller, changes, unit):
    """Write the changes; store them only when the driver took over every one."""
    if controller.is_moving():
        raise RuntimeError("De motor staat niet stil. Stop de motor eerst.")
    failed = controller.write_settings([(setting, new) for setting, _now, new in changes])
    refused = [] if failed else controller.store_groups(
        dict.fromkeys(setting.group for setting, _now, _new in changes))
    return Restored(failed, refused, controller.read_register(0x0099), read_fields(controller, unit))
