"""Modbus communication and motor-specific calculations for VKMPD."""
from __future__ import annotations

import math
import struct
import time
from contextlib import contextmanager
from typing import NamedTuple

import serial
from serial.tools import list_ports

from driver_settings import BY_ADDRESS, GROUPS, setting_blocks

DEFAULT_BAUD = 9600
MOTOR_POLES = 8
SAVED_GROUPS = ("Motor", "Systeem", "PID", "Beveiliging")
MAX_RPM = 3000


class ModbusError(RuntimeError):
    """A failed request; answered is True when the driver itself refused it."""
    def __init__(self, message, answered=False):
        super().__init__(message)
        self.answered = answered


class Interrupted(BaseException):
    """A stop command goes first, so the current task ends before its next message.

    This is not an Exception, so code that tolerates driver errors cannot swallow it.
    """


class MoveTooSmall(ValueError):
    """The requested move is smaller than one position pulse."""


class RtuResponse:
    def __init__(self, registers=None, error=None, answered=False):
        self.registers = registers or []
        self.error = error
        self.answered = answered

    def isError(self):
        return self.error is not None

    def __str__(self):
        return self.error or f"{self.registers}"


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


class RtuSerialClient:
    """Small synchronous Modbus RTU client for the function codes used here."""
    def __init__(self, *, port, baudrate, bytesize, parity, stopbits, timeout):
        self.port = port
        self.settings = dict(baudrate=baudrate, bytesize=bytesize, parity=parity,
                             stopbits=stopbits, timeout=timeout, write_timeout=timeout)
        self.connection = None
        self.reopen = False  # True once a driver was found: open the port again after a lost adapter

    def connect(self):
        if self.connection and self.connection.is_open:
            return True
        self.connection = serial.Serial(self.port, **self.settings)
        return self.connection.is_open

    def close(self):
        connection, self.connection = self.connection, None
        if connection and connection.is_open:
            connection.close()

    def _exchange(self, frame, expected_length):
        """Return (answer, None) or (None, error); a USB adapter that is gone is also an error."""
        try:
            if not self.connection and not (self.reopen and self.connect()):
                return None, "COM-poort is niet geopend"
            return self._send(frame, expected_length)
        except serial.SerialTimeoutException:
            return None, "Versturen duurde te lang (timeout)"
        except OSError:  # includes SerialException
            # Windows never revives this handle, and while it is open nobody can open the port again.
            try:
                self.close()
            except OSError:
                pass
            return None, f"De USB-adapter op {self.port} is weggevallen. Controleer de USB-kabel."

    def _send(self, frame, expected_length):
        self.connection.reset_input_buffer()
        self.connection.write(frame + crc16(frame).to_bytes(2, "little"))
        self.connection.flush()
        # An exception reply is only 5 bytes, so do not wait for the full length then.
        response = self.connection.read(5)
        if len(response) == 5 and not response[1] & 0x80:
            response += self.connection.read(expected_length - 5)
        if len(response) < 5:
            return None, "Geen volledig Modbus-antwoord (timeout)"
        if crc16(response[:-2]) != int.from_bytes(response[-2:], "little"):
            return None, "Ongeldige Modbus CRC"
        return response, None

    def read_holding_registers(self, address, count, *, device_id=1):
        request = bytes((device_id, 0x03)) + address.to_bytes(2, "big") + count.to_bytes(2, "big")
        response, error = self._exchange(request, 5 + count * 2)
        if error:
            return RtuResponse(error=error)
        if response[0] != device_id:
            return RtuResponse(error="Antwoord van onverwacht slave-adres")
        if response[1] & 0x80:
            return RtuResponse(error=f"Modbus exception 0x{response[2]:02X}", answered=True)
        if response[1] != 0x03 or response[2] != count * 2:
            return RtuResponse(error="Ongeldig leesantwoord")
        registers = [int.from_bytes(response[i:i + 2], "big") for i in range(3, 3 + count * 2, 2)]
        return RtuResponse(registers=registers)

    def write_register(self, address, value, *, device_id=1):
        request = bytes((device_id, 0x06)) + address.to_bytes(2, "big") + value.to_bytes(2, "big")
        response, error = self._exchange(request, 8)
        if error:
            return RtuResponse(error=error)
        if response[0] == device_id and response[1] == 0x86:
            return RtuResponse(error=f"Modbus exception 0x{response[2]:02X}", answered=True)
        if response[:6] != request:
            return RtuResponse(error="Onverwacht antwoord op schrijfcommando")
        return RtuResponse(registers=[value])


class Telemetry(NamedTuple):
    position: float
    speed: float
    current_amps: float
    fault_code: int
    pwm_percent: float
    bus_voltage: float
    commutation_hz: float
    move_finished: bool
    stall_state: int  # 0 none, 1 stopped forward, 2 stopped backward
    temperature: float
    limit_levels: tuple  # input levels of SQ1 and SQ2


class MotorController:
    """Hardware access, position conversion, and guarded motion commands."""
    UNIT_RADIANS = {"graden": math.pi / 180, "radialen": 1.0, "rotaties": 2 * math.pi}
    PID_REGISTERS = {
        "Snelheidsregeling": (0x00C0, ((0.001, 1.0), (0.001, 1.0), (0.001, 1.0))),
        "Positieregeling": (0x00C6, ((0.1, 100.0), (0.001, 1.0), (0.001, 1.0))),
        "Positie vasthouden": (0x00BA, ((0.1, 100.0), (0.001, 1.0), (0.001, 1.0))),
    }

    def __init__(self, pulses_per_revolution=24):
        self.pulses_per_revolution = pulses_per_revolution
        self.client = None
        self.unit_id = 1
        self.port = ""
        self.baudrate = DEFAULT_BAUD
        self.parity = "E"
        self.stopbits = 1
        self.raw_zero = 0
        self.zero_lost = False
        self.failed_requests = 0
        self.last_request = 0.0      # time.monotonic() of the last message
        self.interrupt_check = None  # raises Interrupted when a stop command is waiting
        self._protected = 0
        self.learning = False
        # Wanted maximum and default acceleration and speed. A move overwrites these registers with
        # its own values, so storing the driver's current contents would save the last move instead.
        self.wanted_limits = {}
        self.move_limits = {}    # what the last move wrote in the same registers
        self.limits_owner = None  # port and address that both belong to
        self.comm_timeout = 0.0  # seconds without messages before the driver stops; 0 = off
        self.comm_timeout_stale = False

    @contextmanager
    def uninterrupted(self):
        """Keep messages together that must not be split by a stop command."""
        self._protected += 1
        try:
            yield
        finally:
            self._protected -= 1

    def checkpoint(self):
        if self.interrupt_check and not self._protected:
            self.interrupt_check()

    @classmethod
    def radians_per_unit(cls, unit):
        return cls.UNIT_RADIANS[unit]

    @classmethod
    def value_from_counts(cls, counts, pulses_per_revolution, unit):
        if not math.isfinite(pulses_per_revolution) or pulses_per_revolution <= 0:
            raise ValueError("Pulsen per omwenteling moet groter dan nul zijn.")
        turns = counts / pulses_per_revolution
        return turns * (2 * math.pi / cls.radians_per_unit(unit))

    @classmethod
    def counts_from_value(cls, value, pulses_per_revolution, unit):
        if not math.isfinite(pulses_per_revolution) or pulses_per_revolution <= 0:
            raise ValueError("Pulsen per omwenteling moet groter dan nul zijn.")
        turns = value * cls.radians_per_unit(unit) / (2 * math.pi)
        return round(turns * pulses_per_revolution)

    @classmethod
    def to_commutation_hz(cls, angular_value, unit):
        radians_per_second = angular_value * cls.radians_per_unit(unit)
        return radians_per_second * MOTOR_POLES / (20 * 2 * math.pi) * 60

    @staticmethod
    def available_ports():
        return [port.device for port in list_ports.comports()]

    def scan_and_connect(self, ports, report_progress=None):
        """Scan COM port, serial settings, then slave ID; keep the match connected."""
        self.close()
        for port in ports:
            if report_progress:
                report_progress(f"Stap 1/3 · COM-poort {port}")
            for baud, parity, stopbits in ((9600, "E", 1), (9600, "N", 1),
                                            (19200, "E", 1), (115200, "E", 1)):
                if report_progress:
                    report_progress(f"Stap 2/3 · {port} · {baud} baud · {parity}81")
                client = RtuSerialClient(port=port, baudrate=baud, bytesize=8,
                                         parity=parity, stopbits=stopbits, timeout=0.06)
                try:
                    if not client.connect():
                        continue
                    for address in range(1, 129):
                        if report_progress and address in (1, 33, 65, 97):
                            report_progress(f"Stap 3/3 · {port} · {baud} baud · slave-ID {address}–{min(address + 31, 128)}")
                        try:
                            self.checkpoint()
                            result = client.read_holding_registers(0x0002, 8, device_id=address)
                            if result.isError():
                                continue
                            raw = b"".join(value.to_bytes(2, "big") for value in result.registers)
                            name = raw.decode("ascii", errors="ignore").upper()
                            if "AQMD" in name or "BLS" in name:
                                self.client = client
                                self.unit_id = address
                                self.port = port
                                self.baudrate = baud
                                self.parity = parity
                                self.stopbits = stopbits
                                self.client.settings["timeout"] = 0.5
                                self.client.settings["write_timeout"] = 0.5
                                self.client.connection.timeout = 0.5
                                self.client.connection.write_timeout = 0.5
                                identity = self._start_connection()
                                return port, baud, address, parity, stopbits, identity
                        except Exception:
                            if self.client is client:
                                self.client = None
                                client.close()
                            continue
                except Exception:
                    pass
                finally:
                    if self.client is not client:
                        client.close()
        return None

    def connect(self, port, address):
        if not 1 <= address <= 128:
            raise ValueError("Slave-ID moet tussen 1 en 128 liggen.")
        self.close()
        client = RtuSerialClient(port=port, baudrate=self.baudrate, bytesize=8,
                                 parity=self.parity, stopbits=self.stopbits, timeout=0.5)
        try:
            opened = client.connect()
        except OSError as exc:  # pyserial only gives the reason in its text
            if "PermissionError" in str(exc):
                raise RuntimeError(f"{port} is bezet door een ander programma, of de USB-adapter reageert niet. "
                                   "Sluit het andere programma, of haal de USB-kabel los en steek hem weer in.") from exc
            if "FileNotFoundError" in str(exc):
                raise RuntimeError(f"{port} is er niet. Controleer de USB-kabel van de adapter.") from exc
            raise
        if not opened:
            raise RuntimeError("COM-poort openen is mislukt.")
        self.client, self.unit_id, self.port = client, address, port
        try:
            return self._start_connection()
        except Exception:
            self.close()
            raise

    def _start_connection(self):
        """Read what every session needs; a half-prepared connection must never be used."""
        with self.uninterrupted():
            identity = self._read(0x0000, 1)[0]
            # The driver keeps its own pulse counter. Without this, the first move would
            # also travel the full distance to that counter's origin.
            self.set_zero()
            self.refresh_comm_timeout()
            self.read_wanted_limits()
        self.client.reopen = True
        return identity

    def _check(self, response, action, register):
        """Raise on failure and notice when the driver stopped answering."""
        if not response.isError():
            if self.failed_requests >= 2:
                self.comm_timeout_stale = True  # A restarted driver uses its stored value again.
            self.failed_requests = 0
            return
        if response.answered:
            self.failed_requests = 0
        else:
            self.failed_requests += 1
            if self.failed_requests >= 2:
                # The driver may have restarted, which resets its pulse counter.
                self.zero_lost = True
        raise ModbusError(f"Modbus {action} bij register 0x{register:04X}: {response}",
                          response.answered)

    def _read(self, register, count):
        if not self.client:
            raise RuntimeError("Verbind eerst met de driver.")
        self.checkpoint()
        self.last_request = time.monotonic()
        response = self.client.read_holding_registers(register, count, device_id=self.unit_id)
        self._check(response, "leesfout", register)
        return response.registers

    def _write(self, register, value):
        if not self.client:
            raise RuntimeError("Verbind eerst met de driver.")
        if self.learning and register not in (0x0040, 0x00E1):
            raise RuntimeError("De motor wordt ingeleerd. Wacht tot dat klaar is of stop de motor.")
        self.checkpoint()
        self.last_request = time.monotonic()
        response = self.client.write_register(register, value & 0xFFFF, device_id=self.unit_id)
        self._check(response, "schrijffout", register)
        if register == 0x0095:
            self.comm_timeout = value * 0.1

    def read_wanted_limits(self):
        """Read the limits; after a reconnect, values of our own last move are not what is wanted."""
        owner = self.port, self.unit_id
        known = self.wanted_limits if owner == self.limits_owner else {}
        current = {address: self._read(address, 1)[0] for address in (0x0062, 0x0063, 0x0066, 0x0067)}
        self.wanted_limits = {address: known[address] if address in known and raw == self.move_limits.get(address)
                              else raw for address, raw in current.items()}
        self.limits_owner = owner

    def _own_limits(self):
        """Return the wanted limits, with defaults that are not above their maximum."""
        wanted = dict(self.wanted_limits)
        for maximum, default in ((0x0062, 0x0063), (0x0066, 0x0067)):
            wanted[default] = min(wanted[default], wanted[maximum])
        return wanted

    def refresh_comm_timeout(self):
        try:
            self.comm_timeout = self._read(0x0095, 1)[0] * 0.1
        except ModbusError as exc:
            if not exc.answered:
                raise
            self.comm_timeout = 0.0
        self.comm_timeout_stale = False

    def keep_alive(self):
        """Send a harmless read, so the driver does not stop on lost communication."""
        self._read(0x0023, 1)
        if self.comm_timeout_stale:
            self.refresh_comm_timeout()

    def write_register(self, register, value):
        """Write one user-selected holding register after validating its 16-bit range."""
        if isinstance(register, bool) or not isinstance(register, int) or not 0 <= register <= 0xFFFF:
            raise ValueError("Registeradres moet tussen 0 en 65535 liggen.")
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 0xFFFF:
            raise ValueError("Registerwaarde moet tussen 0 en 65535 liggen.")
        self._write(register, value)
        if register in self.wanted_limits:
            self.wanted_limits[register] = value

    def read_register(self, register):
        """Read one user-selected holding register after validating its 16-bit address."""
        if isinstance(register, bool) or not isinstance(register, int) or not 0 <= register <= 0xFFFF:
            raise ValueError("Registeradres moet tussen 0 en 65535 liggen.")
        return self._read(register, 1)[0]

    def read_pid(self, mode):
        """Read P, I and D float32 gains (high register word first)."""
        try:
            start, _ranges = self.PID_REGISTERS[mode]
        except KeyError as exc:
            raise ValueError("Kies een regelkring.") from exc
        words = self._read(start, 6)
        values = []
        for offset in (0, 2, 4):
            raw = words[offset].to_bytes(2, "big") + words[offset + 1].to_bytes(2, "big")
            value = struct.unpack(">f", raw)[0]
            if not math.isfinite(value):
                raise RuntimeError("De driver gaf een ongeldige PID-waarde terug.")
            values.append(value)
        return tuple(values)

    @classmethod
    def check_pid(cls, mode, p, i, d):
        """Return the start register and the gains, or raise when one is outside the manual's range."""
        try:
            start, ranges = cls.PID_REGISTERS[mode]
        except KeyError as exc:
            raise ValueError("Kies een regelkring.") from exc
        values = tuple(float(value) for value in (p, i, d))
        for name, value, (minimum, maximum) in zip(("P", "I", "D"), values, ranges):
            if not math.isfinite(value) or not minimum <= value <= maximum:
                raise ValueError(f"{name} moet tussen {minimum:g} en {maximum:g} liggen.")
        return start, values

    def write_pid(self, mode, p, i, d):
        """Write P, I and D float32 gains after checking the manual's ranges."""
        start, values = self.check_pid(mode, p, i, d)
        for offset, value in enumerate(values):
            high, low = struct.unpack(">HH", struct.pack(">f", value))
            self.checkpoint()
            with self.uninterrupted():
                self._write(start + offset * 2, high)
                self._write(start + offset * 2 + 1, low)

    def position_counts(self):
        words = self._read(0x0024, 2)
        value = (words[0] << 16) | words[1]
        return value - (1 << 32) if value & 0x80000000 else value

    def position(self, unit):
        counts = self.position_counts() - self.raw_zero
        return self.value_from_counts(counts, float(self.pulses_per_revolution), unit)

    def telemetry(self, unit):
        """Read all live values (0x0020-0x0038) in one request."""
        registers = self._read(0x0020, 25)
        if self.comm_timeout_stale:
            self.refresh_comm_timeout()
        commutation_raw = registers[2]
        if commutation_raw & 0x8000:
            commutation_raw -= 1 << 16
        commutation_hz = commutation_raw * (1 if registers[21] == 1 else 0.1)
        # The Hall frequency gives the speed at once. The driver's own speed register 0x0034 lags far
        # behind (5 rpm while turning at 70), and stays 65535 when no motor poles are set.
        speed = commutation_hz / MOTOR_POLES * 20 * 2 * math.pi / 60 / self.radians_per_unit(unit)
        pwm_percent = (registers[0] - (1 << 16) if registers[0] & 0x8000 else registers[0]) * 0.1
        current_amps = registers[1] * 0.01
        fault_code = registers[19]
        bus_voltage = registers[24] * 0.1
        position_raw = (registers[4] << 16) | registers[5]
        if position_raw & 0x80000000:
            position_raw -= 1 << 32
        position = self.value_from_counts(
            position_raw - self.raw_zero, float(self.pulses_per_revolution), unit)
        temperature = registers[23] - (1 << 16) if registers[23] & 0x8000 else registers[23]
        return Telemetry(
            position, speed, current_amps, fault_code, pwm_percent, bus_voltage, commutation_hz,
            move_finished=registers[3] == 1, stall_state=registers[18],
            temperature=temperature * 0.1, limit_levels=(registers[12], registers[13]))

    def speed_configuration(self):
        """Return the driver speed calculation settings: motor poles and gear ratio."""
        poles, ratio_tenths = self._read(0x0073, 2)
        return poles, ratio_tenths / 10

    def set_zero(self):
        self.raw_zero = self.position_counts()
        self.zero_lost = False

    def apply_limits(self, speed, acceleration, unit, keep=True):
        """Set the maximums; keep=False means only for one move, not to be stored later."""
        speed, acceleration = float(speed), float(acceleration)
        if speed <= 0 or acceleration <= 0 or not math.isfinite(speed + acceleration):
            raise ValueError("Snelheid en versnelling moeten positief zijn.")
        rpm = speed * self.radians_per_unit(unit) * 60 / (2 * math.pi)
        if rpm > MAX_RPM:
            raise ValueError("De ingestelde snelheid overschrijdt 3000 rpm, de nominale motorsnelheid.")
        speed_raw = round(self.to_commutation_hz(speed, unit) * 10)
        accel_raw = round(self.to_commutation_hz(acceleration, unit) * 10)
        if not 1 <= speed_raw <= 32767:
            raise ValueError("Snelheid moet binnen het driverbereik liggen (0,1 Hz t/m 3276,7 Hz).")
        if not 1 <= accel_raw <= 65535:
            raise ValueError("Versnelling ligt buiten het registerbereik van de driver.")
        # The real driver also lowers the defaults 0x0063 and 0x0067 when the new maximum is below them.
        self.move_limits = {0x0062: accel_raw, 0x0063: accel_raw, 0x0066: speed_raw, 0x0067: speed_raw}
        self._write(0x0066, speed_raw)
        self._write(0x0062, accel_raw)
        # 0x0052 is the live acceleration override; 0x0062 is its configured ceiling.
        self._write(0x0052, accel_raw)
        live_acceleration = self._read(0x0052, 1)[0]
        if live_acceleration != accel_raw:
            raise RuntimeError(
                "De driver heeft de tijdelijke versnelling niet bevestigd "
                f"(gevraagd {accel_raw}, teruggelezen {live_acceleration}).")
        if keep:
            self.wanted_limits |= {0x0062: accel_raw, 0x0066: speed_raw}

    def move_to(self, target, positive_limit, negative_limit, speed, acceleration, unit):
        if self.zero_lost:
            raise RuntimeError(
                "De driver heeft een tijd niet geantwoord en kan opnieuw zijn gestart. "
                "Het nulpunt klopt dan niet meer. Klik eerst op ‘Maak huidige positie nul’.")
        target = float(target)
        speed, acceleration = float(speed), float(acceleration)
        if not math.isfinite(target):
            raise ValueError("Geef een geldige doelpositie op.")
        if positive_limit is not None or negative_limit is not None:
            positive_limit, negative_limit = float(positive_limit), float(negative_limit)
            if (not math.isfinite(positive_limit) or not math.isfinite(negative_limit)
                    or positive_limit <= 0 or negative_limit <= 0):
                raise ValueError("Beide positielimieten moeten groter zijn dan nul.")
            if target > positive_limit or target < -negative_limit:
                raise ValueError(f"Doelpositie valt buiten de limiet: +{positive_limit:g} en −{negative_limit:g} {unit}.")
        rpm = speed * self.radians_per_unit(unit) * 60 / (2 * math.pi)
        if not math.isfinite(rpm) or rpm <= 0 or rpm > MAX_RPM:
            raise ValueError("Snelheid moet positief zijn en maximaal 3000 rpm.")
        speed_raw = round(self.to_commutation_hz(speed, unit) * 10)
        if not 1 <= speed_raw <= 32767:
            raise ValueError("Snelheid ligt buiten het bereik van het driverregister.")
        pulses = float(self.pulses_per_revolution)
        current = self.position_counts()
        target_counts = self.raw_zero + self.counts_from_value(target, pulses, unit)
        rounded_target = self.value_from_counts(target_counts - self.raw_zero, pulses, unit)
        if target_counts == current and not math.isclose(target, rounded_target, abs_tol=1e-6):
            step = self.value_from_counts(1, pulses, unit)
            raise MoveTooSmall(
                f"Deze beweging is te klein. De motor kan alleen in stappen van {step:.4g} {unit} "
                f"bewegen en staat al op de dichtstbijzijnde stap ({rounded_target:.4g} {unit}).")
        if not -(1 << 31) <= target_counts < (1 << 31):
            raise ValueError("Doelpositie past niet in het 32-bit positie-register van de driver.")
        self.apply_limits(speed, acceleration, unit, keep=False)
        target_counts &= 0xFFFFFFFF
        self._write(0x0044, speed_raw)
        self._write(0x0045, 0)
        self._write(0x0046, target_counts >> 16)
        self._write(0x0047, target_counts & 0xFFFF)
        return current, rounded_target

    def stop(self):
        self._write(0x0040, 0)

    def emergency_brake(self):
        self._write(0x0040, 1)

    def device_name(self):
        raw = b"".join(value.to_bytes(2, "big") for value in self._read(0x0002, 8))
        return raw.split(b"\0", 1)[0].decode("ascii", errors="ignore").strip()

    def read_setting(self, setting):
        """Return the raw unsigned value of one driver setting."""
        words = self._read(setting.address, setting.words)
        return words[0] if setting.words == 1 else words[0] << 16 | words[1]

    def read_settings(self):
        """Read every known setting; return ({address: raw}, [settings the driver refused])."""
        values, refused = {}, []
        for block in setting_blocks():
            start = block[0].address
            try:
                words = self._read(start, block[-1].address + block[-1].words - start)
            except ModbusError as exc:
                if not exc.answered:
                    raise
                # One unsupported register fails the whole block, so read it piece by piece.
                for setting in block:
                    try:
                        values[setting.address] = self.read_setting(setting)
                    except ModbusError as single:
                        if not single.answered:
                            raise
                        refused.append(setting)
                continue
            for setting in block:
                offset = setting.address - start
                values[setting.address] = (
                    words[offset] if setting.words == 1 else words[offset] << 16 | words[offset + 1])
        return values, refused

    def write_settings(self, changes):
        """Write [(setting, raw)] without storing; return the settings that did not take."""
        failed = []
        for setting, raw in changes:
            try:
                if setting.words == 2:
                    self.checkpoint()
                    with self.uninterrupted():
                        self._write(setting.address, raw >> 16)
                        self._write(setting.address + 1, raw)
                else:
                    self._write(setting.address, raw)
            except ModbusError as exc:
                if not exc.answered:
                    raise
                failed.append(setting)
        for setting, raw in changes:
            if setting in failed:
                continue
            if self.read_setting(setting) != raw:
                failed.append(setting)
            elif setting.address in self.wanted_limits:
                self.wanted_limits[setting.address] = raw
        return failed

    def apply_settings(self, wanted):
        """Write the differences in {address: raw}; return (changed, not taken over)."""
        for address, raw in wanted.items():
            setting = BY_ADDRESS[address]
            if not setting.in_range(raw):
                raise ValueError(f"{setting.name} moet tussen {setting.text(setting.encode(setting.low))} "
                                 f"en {setting.text(setting.encode(setting.high))} liggen.")
        if 0 < wanted.get(0x0095, 0) < 10:
            raise ValueError("Stoptijd bij verbindingsverlies moet 0 (uit) of minimaal 1 s zijn, "
                             "anders kan een korte vertraging de motor al stoppen.")
        changes = [(BY_ADDRESS[address], raw) for address, raw in wanted.items()
                   if self.read_setting(BY_ADDRESS[address]) != raw]
        changed = {setting.address for setting, _raw in changes}
        if changed & {0x006A, 0x0078}:
            rated = wanted.get(0x006A, self._read(0x006A, 1)[0])
            holding = wanted.get(0x0078, self._read(0x0078, 1)[0])
            if holding and holding * 2 >= rated:
                raise ValueError(
                    f"De houdstroom ({BY_ADDRESS[0x0078].text(holding)}) moet lager zijn dan de helft van de "
                    f"nominale motorstroom ({BY_ADDRESS[0x006A].text(rated)}), anders kan de motor verbranden.")
        if 0x0080 in changed and self.is_moving():
            raise RuntimeError("Stop de motor voordat je de eindschakelaars aanpast.")
        return changed, self.write_settings(changes)

    def deceleration(self, unit):
        return self._read(0x0053, 1)[0] / 10 / self.to_commutation_hz(1, unit)

    def apply_deceleration(self, value, unit):
        """Set the deceleration now and as default; return the value the driver uses."""
        value = float(value)
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Vertraging moet positief zijn.")
        raw = round(self.to_commutation_hz(value, unit) * 10)
        if not 1 <= raw <= 65535:
            maximum = 6553.5 / self.to_commutation_hz(1, unit)
            raise ValueError(f"Vertraging moet hoger dan 0 en maximaal {maximum:.6g} {unit}/s² zijn.")
        if raw > self._read(0x0064, 1)[0]:
            self._write(0x0064, raw)
        self._write(0x0065, raw)
        self._write(0x0053, raw)
        return self.deceleration(unit)

    def store_groups(self, groups):
        """Store these setting groups in the driver's memory; return the groups that it refused."""
        stored, refused = [], []
        connection = self.client.connection if self.client else None
        previous = connection.timeout if connection else None
        try:
            if connection:
                connection.timeout = 2  # Writing to permanent memory can take longer.
            for group in groups:
                try:
                    self._write(GROUPS[group], 1)
                    stored.append(group)
                except ModbusError as exc:
                    if not exc.answered:
                        raise ModbusError(f"{exc}\n\nWel opgeslagen: {', '.join(stored) or 'niets'}. "
                                          f"Niet bevestigd: {group}. Sla de instellingen opnieuw op.") from exc
                    refused.append(group)  # For example protection, 0x01D0, on the real driver.
        finally:
            if connection and connection.is_open:
                connection.timeout = previous
        return refused

    def wanted_maximums(self, unit):
        """Return the maximum speed and acceleration that save_all stores."""
        per_unit = self.to_commutation_hz(1, unit) * 10
        return self.wanted_limits[0x0066] / per_unit, self.wanted_limits[0x0062] / per_unit

    def save_all(self):
        """Store all settings this app can change; return the groups that the driver refused."""
        if self.is_moving():
            raise RuntimeError("De motor staat niet stil. Stop de motor eerst.")
        failed = self.write_settings(
            [(BY_ADDRESS[address], raw) for address, raw in self._own_limits().items()])
        if failed:
            raise RuntimeError("De driver heeft de maximale snelheid of versnelling niet overgenomen. "
                               "Er is niets opgeslagen.")
        return self.store_groups(SAVED_GROUPS)

    def is_moving(self):
        """True while the driver outputs power or the Hall sensors see rotation.

        After a movement or a stop the real driver keeps reporting 100 % PWM without current at a
        standstill, seen on 2026-12-27. That only counts as still when the position does not change.
        """
        pwm, current, commutation, _done, *position = self._read(0x0020, 6)
        if commutation:
            return True
        if pwm not in (1000, 0x10000 - 1000) or current:
            return pwm != 0
        time.sleep(0.1)
        pwm, current, commutation, _done, *later = self._read(0x0020, 6)
        return bool(commutation or current or later != position)

    def is_learned(self):
        return self._read(0x0075, 1)[0] == 1

    def check_learning_allowed(self):
        """Return the rated current in ampere, or raise when learning cannot start."""
        if self._read(0x0076, 1)[0]:
            raise RuntimeError("Inleren is in de driver uitgeschakeld (register 0x0076 is niet 0).")
        if self._read(0x00E2, 1)[0] in (1, 2):
            raise RuntimeError("De driver is al bezig met inleren.")
        if self.is_moving():
            raise RuntimeError("De motor staat niet stil. Stop de motor eerst.")
        rated = self._read(0x006A, 1)[0] * 0.01
        if rated <= 0:
            raise RuntimeError("De nominale motorstroom (register 0x006A) staat op 0 A. Stel die eerst in.")
        return rated

    def start_learning(self):
        self.check_learning_allowed()
        self.checkpoint()
        # Set first: a lost reply does not mean that the driver ignored the command.
        self.learning = True
        with self.uninterrupted():
            self._write(0x00E1, 1)

    def learning_state(self):
        """Return (status, step); status 1 = learning, 2 = stopping, 3 = done, 4 = failed."""
        status, step = self._read(0x00E2, 2)
        return status, step

    def end_learning(self):
        """Close the learning command, as the manufacturer's own program does afterwards."""
        self.learning = False
        self._write(0x00E1, 0)

    def close(self):
        self.learning = False
        self.comm_timeout = 0.0
        if self.client:
            self.client.close()
            self.client = None
