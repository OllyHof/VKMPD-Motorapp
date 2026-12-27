"""The steps of motor learning, without interface code."""
from __future__ import annotations

import time
from typing import NamedTuple

LOST_ANSWER_SECONDS = 20
MAXIMUM_SECONDS = 180


class LearningUpdate(NamedTuple):
    state: str         # busy, done, failed or aborted
    status: str        # short text for the screen
    message: str = ""  # longer text for a message box

    @property
    def finished(self):
        return self.state != "busy"


class MotorLearning:
    """Call start() once and then poll() every 250 ms until the update is finished."""
    def __init__(self, controller, clock=time.monotonic):
        self.controller = controller
        self.clock = clock

    def start(self):
        self.started = self.last_answer = self.clock()
        self.seen_busy = False
        try:
            self.controller.start_learning()
        except Exception as exc:
            if self.controller.learning:  # The command may have arrived after all.
                return self.abort(str(exc))
            raise
        return LearningUpdate("busy", "Inleren gestart…")

    def poll(self):
        now = self.clock()
        elapsed = now - self.started
        text = f"Bezig met inleren · {elapsed:.0f} s"
        try:
            status, step = self.controller.learning_state()
            self.last_answer = now
        except Exception as exc:
            if now - self.last_answer > LOST_ANSWER_SECONDS:
                return self.abort(f"De driver antwoordt niet meer: {exc}")
            status, step = None, 0
        if status in (1, 2):
            self.seen_busy = True
            text = f"Bezig met inleren · stap {step} · {elapsed:.0f} s"
        # A result seen in the first seconds can still belong to an earlier run.
        if status in (3, 4) and (self.seen_busy or elapsed > 3):
            return self._finish(status == 3)
        if status == 0 and elapsed > 5:
            return self.abort("De driver is niet met inleren begonnen of is ermee gestopt.")
        if elapsed > MAXIMUM_SECONDS:
            return self.abort("Het inleren duurde langer dan 3 minuten.")
        return LearningUpdate("busy", text)

    def _finish(self, success):
        self.controller.zero_lost = True  # until the new zero point is really set
        try:
            with self.controller.uninterrupted():
                self.controller.end_learning()
                learned = self.controller.is_learned()
                self.controller.set_zero()
        except Exception as exc:
            return LearningUpdate("failed", "Resultaat niet gecontroleerd",
                                  f"Het resultaat van het inleren is niet gecontroleerd: {exc}")
        if success and learned:
            return LearningUpdate(
                "done", "Inleren gelukt",
                "Inleren gelukt. De huidige positie is het nieuwe nulpunt.\n\n"
                "Zet de driver een keer uit en aan en verbind opnieuw. Staat er dan niet meer "
                "‘Ingeleerd’, dan bewaart de driver het resultaat niet vanzelf.")
        return LearningUpdate(
            "failed", "Inleren mislukt",
            "Inleren mislukt. Controleer de motor- en Hall-draden, de voeding en de nominale stroom, "
            "en probeer het opnieuw.")

    def abort(self, reason, stop=None):
        """End learning without a result. The motor may still turn, so say so."""
        for command in (stop or self.controller.stop, self.controller.end_learning):
            try:
                command()
            except Exception:
                pass  # The message below already tells the user to check the motor.
        self.controller.zero_lost = True
        return LearningUpdate(
            "aborted", "Inleren afgebroken",
            f"{reason}\n\nEr is een stopcommando verstuurd, maar het is niet bekend of dat inleren altijd "
            "afbreekt. Schakel de voeding uit als de motor nog draait.")
