"""Start the app with a simulated driver: py tests/run_simulated_app.py"""
import sys
import tkinter as tk
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

import motor_app  # noqa: E402
import motor_controller  # noqa: E402
from motor_controller import MotorController  # noqa: E402
from simulated_driver import SimulatedDriver, connected_to  # noqa: E402

# The app imports these only after its start-up check for missing packages.
for name in ("MAX_RPM", "MotorController", "MoveTooSmall"):
    setattr(motor_app, name, getattr(motor_controller, name))

driver = SimulatedDriver()
driver.registers[0x0075] = 1
driver.reply_delay = 0.03
driver.counts_per_second = 24
driver.learning_seconds = 8
MotorController.available_ports = staticmethod(lambda: ["SIMULATIE"])
with connected_to(driver):
    root = tk.Tk()
    motor_app.MotorApp(root)
    root.title("VKMPD | Motorbediening (SIMULATIE)")
    root.mainloop()
