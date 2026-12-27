import unittest
from contextlib import nullcontext

from motor_controller import ModbusError
from motor_learning import MotorLearning


class FakeController:
    def __init__(self):
        self.learning = self.zero_lost = False
        self.learned = True
        self.state = (1, 0)
        self.calls = []

    uninterrupted = staticmethod(nullcontext)

    def start_learning(self):
        self.learning = True

    def learning_state(self):
        if isinstance(self.state, Exception):
            raise self.state
        return self.state

    def end_learning(self):
        self.learning = False
        self.calls.append("end")

    def is_learned(self):
        return self.learned

    def set_zero(self):
        self.zero_lost = False
        self.calls.append("zero")

    def stop(self):
        self.calls.append("stop")


class LearningTest(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.controller = FakeController()
        self.learning = MotorLearning(self.controller, lambda: self.now)

    def at(self, seconds, state):
        self.now, self.controller.state = seconds, state
        return self.learning.poll()

    def test_success(self):
        self.assertFalse(self.learning.start().finished)
        self.assertIn("stap 2", self.at(1, (1, 2)).status)
        self.assertEqual(self.at(2, (3, 0)).state, "done")
        self.assertEqual(self.controller.calls, ["end", "zero"])

    def test_done_without_learned_flag_is_a_failure(self):
        self.controller.learned = False
        self.learning.start()
        self.at(1, (1, 0))
        self.assertEqual(self.at(2, (3, 0)).state, "failed")

    def test_old_result_is_ignored_at_first(self):
        self.learning.start()
        self.assertEqual(self.at(0.2, (4, 0)).state, "busy")
        self.assertEqual(self.at(3.5, (4, 0)).state, "failed")

    def test_gives_up(self):
        for seconds, state in ((6, (0, 0)), (181, (1, 0)), (21, ModbusError("weg")), (21, OSError("kabel"))):
            with self.subTest(state=state):
                self.setUp()
                self.learning.start()
                update = self.at(seconds, state)
                self.assertEqual((update.state, self.controller.calls), ("aborted", ["stop", "end"]))
                self.assertTrue(self.controller.zero_lost)

    def test_short_silence_is_tolerated(self):
        self.learning.start()
        self.assertEqual(self.at(5, ModbusError("weg")).state, "busy")
        self.assertEqual(self.at(24, (1, 1)).state, "busy")
        self.assertEqual(self.at(43, ModbusError("weg")).state, "busy")

    def test_lost_reply_to_the_start_command_stops_the_motor(self):
        def start():
            self.controller.learning = True
            raise ModbusError("geen antwoord")
        self.controller.start_learning = start
        self.assertEqual(self.learning.start().state, "aborted")
        self.assertEqual(self.controller.calls, ["stop", "end"])


if __name__ == "__main__":
    unittest.main()
