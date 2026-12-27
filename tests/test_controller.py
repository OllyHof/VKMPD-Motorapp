import unittest
from unittest import mock

import driver_tasks
from driver_settings import BY_ADDRESS
from motor_controller import ModbusError, MotorController, MoveTooSmall
from simulated_driver import SimulatedDriver, connected_to


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.driver = SimulatedDriver()
        patch = connected_to(self.driver)
        patch.start()
        self.addCleanup(patch.stop)
        self.controller = MotorController()
        self.controller.connect("COM1", 1)

    def move(self, target, limit=360, speed=600, acceleration=1500):
        return self.controller.move_to(target, limit, limit, speed, acceleration, "graden")

    def test_first_move_starts_at_current_position(self):
        self.assertEqual(self.controller.position("graden"), 0)
        self.move(30)
        self.assertEqual(self.driver.moves, [2])

    def test_scan_also_sets_zero(self):
        self.controller.close()
        controller = MotorController()
        self.assertEqual(controller.scan_and_connect(["COM1"])[:3], ("COM1", 9600, 1))
        self.assertEqual(controller.raw_zero, 1000)

    def test_move_is_blocked_after_the_driver_was_away(self):
        self.driver.online = False
        for _ in range(2):
            with self.assertRaises(ModbusError):
                self.controller.position_counts()
        self.driver.online = True
        self.driver.restart()
        with self.assertRaisesRegex(RuntimeError, "nulpunt"):
            self.move(30)
        self.assertEqual(self.driver.moves, [])
        self.controller.set_zero()
        self.move(30)
        self.assertEqual(self.driver.moves, [2])

    def test_refused_write_is_reported_as_answered(self):
        self.driver.unwritable.add(0x0099)
        with self.assertRaises(ModbusError) as caught:
            self.controller.write_register(0x0099, 1)
        self.assertTrue(caught.exception.answered)

    def test_small_move_sends_nothing(self):
        self.driver.writes.clear()
        with self.assertRaises(MoveTooSmall):
            self.move(5)
        self.assertEqual(self.driver.writes, [])
        self.assertEqual(self.move(10)[1], 15)

    def test_target_outside_limit_is_refused(self):
        with self.assertRaisesRegex(ValueError, "limiet"):
            self.move(361)
        self.assertEqual(self.driver.moves, [])

    def test_save_all_stores_wanted_maximums_not_the_last_move(self):
        self.move(90)
        self.assertEqual(self.driver.registers[0x0066], 400)
        self.controller.save_all()
        self.assertEqual((self.driver.registers[0x0066], self.driver.registers[0x0062]), (4000, 50000))
        self.assertEqual(self.driver.stored, [0x0160, 0x0180, 0x01C0, 0x01D0])
        self.controller.apply_limits(600, 1500, "graden")
        self.move(0, speed=60)
        self.controller.save_all()
        self.assertEqual((self.driver.registers[0x0066], self.driver.registers[0x0062]), (400, 1000))

    def test_lost_adapter_is_a_normal_error_and_the_port_opens_again(self):
        self.driver.plugged = False
        for _ in range(2):
            with self.assertRaisesRegex(ModbusError, "weggevallen"):
                self.controller.stop()
        self.assertIsNone(self.driver.open_port)
        self.driver.plugged = True
        self.controller.stop()
        with self.assertRaisesRegex(RuntimeError, "nulpunt"):
            self.move(90)
        self.assertEqual(self.driver.moves, [])

    def test_a_move_never_becomes_the_stored_default(self):
        def limits():
            return [self.driver.registers[address] for address in (0x0062, 0x0063, 0x0066, 0x0067)]
        self.driver.registers[0x0067] = 1000
        self.move(90)
        self.assertNotEqual(limits(), [50000, 5000, 4000, 1000])
        self.controller.close()
        self.controller.connect("COM1", 1)  # the driver still has the values of the move
        backup, _refused = driver_tasks.create_backup(self.controller, "")
        self.assertEqual((backup["values"]["0x0063"], backup["values"]["0x0067"]), (5000, 1000))
        self.controller.save_all()
        self.assertEqual(limits(), [50000, 5000, 4000, 1000])

    def test_save_all_goes_on_after_a_refused_group(self):
        self.assertEqual(self.controller.save_all(), [])
        self.driver.stored.clear()
        self.driver.unwritable.add(0x0180)
        self.assertEqual(self.controller.save_all(), ["Systeem"])
        self.assertEqual(self.driver.stored, [0x0160, 0x01C0, 0x01D0])

    def test_lost_answer_while_storing_names_what_was_stored(self):
        write = self.controller._write

        def lost(address, value):
            if address == 0x01C0:
                raise ModbusError("Geen antwoord")
            write(address, value)
        with mock.patch.object(self.controller, "_write", lost):
            with self.assertRaisesRegex(ModbusError, "Wel opgeslagen: Motor, Systeem. Niet bevestigd: PID"):
                self.controller.save_all()

    def test_save_all_needs_a_still_motor_and_accepted_values(self):
        self.driver.registers[0x0022] = 65000
        with self.assertRaisesRegex(RuntimeError, "stil"):
            self.controller.save_all()
        self.driver.registers[0x0022] = 0
        self.move(90)
        self.driver.unwritable.add(0x0066)
        with self.assertRaises(RuntimeError):
            self.controller.save_all()
        self.assertEqual(self.driver.stored, [])

    def test_holding_current_stays_below_half_the_rated_current(self):
        with self.assertRaisesRegex(ValueError, "houdstroom"):
            self.controller.apply_settings({0x0078: 240})
        self.controller.apply_settings({0x0078: 200})
        with self.assertRaisesRegex(ValueError, "houdstroom"):
            self.controller.apply_settings({0x006A: 400})
        self.assertEqual(self.driver.registers[0x006A], 480)

    def test_settings_ranges_and_unchanged_values(self):
        with self.assertRaises(ValueError):
            self.controller.apply_settings({0x006A: 800})
        with self.assertRaisesRegex(ValueError, "minimaal 1 s"):
            self.controller.apply_settings({0x0095: 5})
        self.driver.writes.clear()
        self.assertEqual(self.controller.apply_settings({0x006A: 480}), (set(), []))
        self.assertEqual(self.driver.writes, [])

    def test_communication_timeout_is_followed(self):
        self.controller.apply_settings({0x0095: 10})
        self.assertAlmostEqual(self.controller.comm_timeout, 1)
        self.driver.online = False
        for _ in range(2):
            with self.assertRaises(ModbusError):
                self.controller.keep_alive()
        self.driver.online = True
        self.driver.registers[0x0095] = 20  # a restarted driver uses its stored value
        self.controller.keep_alive()
        self.assertAlmostEqual(self.controller.comm_timeout, 2)

    def test_deceleration_raises_the_maximum_when_needed(self):
        self.assertAlmostEqual(self.controller.apply_deceleration(90000, "graden"), 90000)
        self.assertEqual([self.driver.registers[a] for a in (0x0053, 0x0064, 0x0065)], [60000] * 3)
        with self.assertRaises(ValueError):
            self.controller.apply_deceleration(1e6, "graden")

    def test_failed_block_is_read_piece_by_piece(self):
        self.driver.unreadable.add(0x0083)
        values, refused = self.controller.read_settings()
        self.assertEqual(refused, [BY_ADDRESS[0x0083]])
        self.assertEqual(values[0x0091 - 1], 9600)


class TelemetryTest(unittest.TestCase):
    def test_reverse_as_measured_on_the_real_driver(self):
        controller = MotorController()
        registers = [65482, 11, 65276, 0, 0, 5] + [0] * 19
        registers[20] = 2  # the driver's own slow speed value
        with mock.patch.object(controller, "_read", return_value=registers):
            data = controller.telemetry("graden")
        self.assertAlmostEqual(data.pwm_percent, -5.4)
        self.assertAlmostEqual(data.speed, -390)  # -26 Hz with 8 poles is -65 rpm
        self.assertAlmostEqual(data.current_amps, 0.11)


class StandstillTest(unittest.TestCase):
    """0x0020-0x0025: PWM, current, commutation, done, position high and low."""
    def moving(self, *readings):
        controller = MotorController()
        with mock.patch.object(controller, "_read", side_effect=[list(item) for item in readings]):
            return controller.is_moving()

    def test_braked_motor_stands_still(self):
        self.assertFalse(self.moving((0, 0, 0, 0, 0, 3)))
        self.assertFalse(self.moving((1000, 0, 0, 1, 0, 3), (1000, 0, 0, 1, 0, 3)))

    def test_power_or_rotation_is_moving(self):
        self.assertTrue(self.moving((60, 0, 0, 0, 0, 3)))
        self.assertTrue(self.moving((1000, 0, 235, 0, 0, 3)))
        self.assertTrue(self.moving((1000, 50, 0, 0, 0, 3)))
        self.assertTrue(self.moving((1000, 0, 0, 0, 0, 3), (1000, 0, 0, 0, 0, 4)))


if __name__ == "__main__":
    unittest.main()
