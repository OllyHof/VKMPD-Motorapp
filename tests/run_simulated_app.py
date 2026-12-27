"""Start the app with a simulated driver: py tests/run_simulated_app.py

Add --nieuw for the new interface.
"""
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

from app_settings import SETTINGS_PATH, AppSettings  # noqa: E402
from driver_settings import BackupStore  # noqa: E402
from motor_controller import MotorController  # noqa: E402
from simulated_driver import SimulatedDriver, connected_to  # noqa: E402

SIMULATED_PATH = SETTINGS_PATH + " (simulatie)"
driver = SimulatedDriver()
driver.registers[0x0075] = 1
driver.reply_delay = 0.03
driver.counts_per_second = 24
driver.learning_seconds = 8
MotorController.available_ports = staticmethod(lambda: ["SIMULATIE"])
with connected_to(driver):
    if "--nieuw" in sys.argv:
        from interface import window

        window.TITLE += " (SIMULATIE)"
        # Kept apart, so simulated back-ups and the PIN never mix with the real ones.
        window.main(backup_store=BackupStore(SIMULATED_PATH + r"\Backups"),
                    settings=AppSettings(SIMULATED_PATH))
    else:
        import tkinter as tk

        import tk_app

        root = tk.Tk()
        tk_app.MotorApp(root)
        root.title("VKMPD | Motorbediening (SIMULATIE)")
        root.mainloop()
