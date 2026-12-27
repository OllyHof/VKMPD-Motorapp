"""A simulated AQMD3605BLS-B2, so the app can be tested without a motor.

It answers real Modbus RTU frames through a stand-in for serial.Serial. Where the manual is
silent, it only shows what the app expects, not what the real driver does.
"""
from __future__ import annotations

import struct
import threading
import time
from unittest import mock

import serial

from motor_controller import crc16

STORE_REGISTERS = (0x0160, 0x0180, 0x01A0, 0x01B0, 0x01C0, 0x01D0)
DEFAULTS = {
    0x0000: 0x3605, 0x0023: 1, 0x0037: 315, 0x0038: 120, 0x0052: 5000, 0x0053: 5000,
    0x0062: 50000, 0x0063: 5000, 0x0064: 50000, 0x0065: 5000, 0x0066: 4000, 0x0067: 1000,
    0x006A: 480, 0x006B: 480, 0x006C: 200, 0x0073: 8, 0x0074: 10, 0x0078: 100,
    0x0087: 3300, 0x0089: 3300, 0x0091: 9600, 0x0092: 2,
    0x0100: 80, 0x0101: 70, 0x0102: 400, 0x0103: 80, 0x0104: 1500, 0x0105: 10,
}
DEFAULT_FLOATS = {
    0x008C: 1.0, 0x0096: 1.0, 0x00BA: 5, 0x00BC: 0.1, 0x00BE: 0.01, 0x00C0: 0.1, 0x00C2: 0.1,
    0x00C4: 0.01, 0x00C6: 5, 0x00C8: 0.1, 0x00CA: 0.01,
}


class SimulatedDriver:
    def __init__(self, start_position=1000):
        self.registers = dict.fromkeys(range(0x0200), 0)
        for index, pair in enumerate(struct.unpack(">8H", b"AQMD3605BLS".ljust(16, b"\0"))):
            self.registers[2 + index] = pair
        self.registers.update(DEFAULTS)
        for address, value in DEFAULT_FLOATS.items():
            self.set_float(address, value)
        self.set_position(start_position)
        self.online = True
        self.reply_delay = 0.0          # seconds before each answer
        self.counts_per_second = None   # None: a move finishes at once
        self.unreadable = set()         # reads of these registers are refused
        self.unwritable = set()         # writes to these registers are refused
        self.learning_seconds = 0.4
        self.learning_succeeds = True
        self.stop_ends_learning = True  # The manual does not say what the real driver does.
        self.reads = 0
        self.writes = []
        self.moves = []                 # travelled distance of each move, in pulses
        self.stored = []
        self.plugged = True       # the USB adapter
        self.open_port = None
        self.communication_stops = 0
        self.request_times = []
        self._target = None
        self._learning_since = None
        self._last_tick = time.monotonic()

    # -- state -------------------------------------------------------------------------------
    def set_float(self, address, value):
        self.registers[address], self.registers[address + 1] = struct.unpack(
            ">HH", struct.pack(">f", value))

    def set_position(self, counts):
        self.registers[0x0024] = (counts >> 16) & 0xFFFF
        self.registers[0x0025] = counts & 0xFFFF

    def position(self):
        value = self.registers[0x0024] << 16 | self.registers[0x0025]
        return value - (1 << 32) if value >> 31 else value

    def restart(self):
        """Power cycle: the pulse counter starts at 0 again."""
        self._target = self._learning_since = None
        self.set_position(0)

    @property
    def moving(self):
        return self._target is not None

    def _halt(self):
        self._target = None
        for register in (0x0021, 0x0022, 0x0034):
            self.registers[register] = 0
        self.registers[0x0020] = 1000  # as the real driver does after a movement or stop

    def _tick(self):
        now = time.monotonic()
        elapsed, self._last_tick = now - self._last_tick, now
        timeout = self.registers[0x0095] * 0.1
        if self._target is not None and timeout and elapsed > timeout:
            self.communication_stops += 1
            self._halt()
        if self._target is not None:
            left = self._target - self.position()
            step = max(1, round(self.counts_per_second * elapsed))
            if abs(left) <= step:
                self.set_position(self._target)
                self._halt()
                self.registers[0x0023] = 1
            else:
                self.set_position(self.position() + (step if left > 0 else -step))
        if self._learning_since is not None:
            busy = now - self._learning_since
            self.registers[0x00E2], self.registers[0x00E3] = 1, int(busy * 10)
            if busy >= self.learning_seconds:
                self._learning_since = None
                self.registers[0x00E2] = 3 if self.learning_succeeds else 4
                self.registers[0x0075] = int(self.learning_succeeds)
                self.set_position(5000)

    # -- Modbus ------------------------------------------------------------------------------
    def answer(self, frame):
        """Handle one request without CRC; return the reply, or b"" for no answer."""
        if not self.online or frame[0] != 1:
            return b""
        self.request_times.append(time.monotonic())
        self._tick()
        function = frame[1]
        address, value = struct.unpack(">HH", frame[2:6])
        if function == 0x03:
            self.reads += 1
            wanted = range(address, address + value)
            if self.unreadable.intersection(wanted):
                return bytes((1, 0x83, 0x02))
            return bytes((1, 3, value * 2)) + b"".join(
                self.registers[register].to_bytes(2, "big") for register in wanted)
        if address in self.unwritable:
            return bytes((1, 0x86, 0x40))
        self.writes.append((address, value))
        self._write(address, value)
        return frame

    def _write(self, address, value):
        if address in STORE_REGISTERS:
            self.stored.append(address)
            return
        if address == 0x0053:
            value = min(value, self.registers[0x0064])
        self.registers[address] = value
        if address in (0x0062, 0x0066):  # as seen on the real driver: a default is never above its maximum
            self.registers[address + 1] = min(self.registers[address + 1], value)
        if address == 0x0040:
            self._halt()
        elif address == 0x0047:
            target = self.registers[0x0046] << 16 | value
            target -= (1 << 32) if target >> 31 else 0
            self.moves.append(target - self.position())
            if self.counts_per_second is None:
                self.set_position(target)
            else:
                self._target = target
                rpm = self.counts_per_second / 24 * 60
                direction = 1 if target >= self.position() else -1
                self.registers[0x0020], self.registers[0x0021] = 300, 124
                self.registers[0x0022] = round(direction * rpm * 4) & 0xFFFF  # 0.1 Hz with 8 poles
                self.registers[0x0034] = round(rpm)
                self.registers[0x0023] = 0
        elif address == 0x00E1 and (value or self.stop_ends_learning):
            self._learning_since = time.monotonic() if value else None
            self.registers[0x00E2] = value


class SimulatedSerial:
    """The part of serial.Serial that the app uses."""
    def __init__(self, driver, port=None, timeout=None, **_settings):
        if not driver.plugged:
            raise serial.SerialException(f"could not open port {port!r}: FileNotFoundError(2)")
        if driver.open_port:
            raise serial.SerialException(f"could not open port {port!r}: PermissionError(13)")
        driver.open_port = self
        self.dead = False
        self.driver = driver
        self.timeout = timeout
        self.write_timeout = None
        self.is_open = True
        self._reply = b""
        self._busy = threading.Lock()

    def close(self):
        self.is_open = False
        if self.driver.open_port is self:
            self.driver.open_port = None

    def reset_input_buffer(self):
        if self.dead or not self.driver.plugged:
            self.dead = True  # as in Windows, this handle never works again
            raise serial.SerialException("ClearCommError failed (PermissionError(13))")
        self._reply = b""

    def flush(self):
        pass

    def write(self, data):
        if not self._busy.acquire(blocking=False):
            raise AssertionError("Two threads use the serial port at the same time")
        try:
            assert crc16(data[:-2]) == int.from_bytes(data[-2:], "little")
            time.sleep(self.driver.reply_delay)
            reply = self.driver.answer(data[:-2])
            self._reply = reply + crc16(reply).to_bytes(2, "little") if reply else b""
        finally:
            self._busy.release()

    def read(self, count):
        if len(self._reply) < count and self.driver.registers and self.driver.reply_delay:
            time.sleep(self.timeout or 0)  # wait in vain, like a real port
        part, self._reply = self._reply[:count], self._reply[count:]
        return part


def connected_to(driver):
    """Patch pyserial, so every port leads to this driver."""
    return mock.patch.object(serial, "Serial", lambda *args, **kwargs: SimulatedSerial(driver, *args, **kwargs))
