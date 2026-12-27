"""Admin page: motor learning, with the safety conditions first."""
from __future__ import annotations

from PySide6.QtWidgets import QBoxLayout, QWidget

from interface import style
from interface.widgets import Check, button, card, column, label, line, row

RATED = 0x006A
NEEDED = "Nodig bij een nieuwe motor, of als motor- of Hall-draden zijn omgewisseld."


class LearningPage(QWidget):
    def __init__(self, session, open_protection):
        super().__init__()
        self.session = session
        self.was_busy = False
        self.checks = [Check(text, size=22, font_size=16) for text in (
            "De motor is losgekoppeld van de belasting", "De as kan vrij draaien en niemand raakt hem aan", "")]
        rows = []
        for check in self.checks:
            check.setMinimumHeight(60)
            check.toggled.connect(self.refresh)
            rows += [line(), check]
        self.start_button = button("Start inleren", "main", self.start, height=52, width=180)
        self.abort_button = button("Stop versturen", clicked=session.stop, height=52, width=180)
        self.current_button = button("Stroom aanpassen", "link", open_protection)
        left = card(label("Motor inleren", 17, 600), label(NEEDED, color=style.MUTED, wrap=True), 8,
                    label("De motor gaat draaien. Controleer eerst:", 16, 600, wrap=True), 4, *rows, line(), 12,
                    label("Houd de voedingsschakelaar binnen handbereik. Het is niet zeker dat Stop of Noodrem het "
                          "inleren afbreekt.", 15, 600, style.YELLOW, wrap=True), 12,
                    row(self.start_button, self.abort_button, self.current_button, None, spacing=20), None, spacing=2)
        self.heading, self.detail = label(size=40, weight=600, wrap=True), label(size=16, color=style.MUTED, wrap=True)
        right = card(label("Status", 17, 600), 10, self.heading, self.detail, None)
        self.cards = row(left, right, spacing=14)
        self.cards.setStretch(0, 1)
        self.cards.setStretch(1, 1)
        self.setLayout(column(self.cards, None, margins=(20, 18, 20, 18)))
        session.changed.connect(self.refresh)
        session.fields.changed.connect(lambda key: self._current_changed() if key == RATED else None)
        self._current_changed()

    def fit(self, width):
        """Two cards next to each other, or below each other in a small window."""
        self.cards.setDirection(QBoxLayout.LeftToRight if width >= 900 else QBoxLayout.TopToBottom)

    def _current_changed(self):
        """The user must check the rated current again when it changed."""
        used = self.session.fields.used.get(RATED, "")
        text = f"De nominale stroom van de motor is {used} A" if used else "De nominale stroom van de motor klopt"
        if text != self.checks[2].text():
            self.checks[2].setText(text)
            self.checks[2].setChecked(False)
            self.checks[2].updateGeometry()
        self.refresh()

    def start(self):
        self.session.start_learning(self.session.fields.used.get(RATED, ""))

    def refresh(self, _value=None):
        session = self.session
        busy = session.learning_busy
        if busy and not self.was_busy:
            self.was_busy = True
            for check in self.checks:
                check.setChecked(False)  # to be checked again before a next time
        self.was_busy = busy
        self.start_button.setVisible(not busy)
        self.abort_button.setVisible(busy)
        self.current_button.setVisible(not busy)
        known = session.link == "on" and bool(session.fields.used.get(RATED))
        self.start_button.setEnabled(known and all(check.isChecked() for check in self.checks))
        for check in self.checks:
            check.setEnabled(known and not busy)
        heading, detail, color = self._status()
        self.heading.setText(heading)
        self.heading.setStyleSheet(f"font-size: 40px; font-weight: 600; color: {color};")
        self.detail.setText(detail)

    def _status(self):
        session, update = self.session, self.session.learning_update
        if session.link != "on":
            return "Niet verbonden", "Verbind eerst met de driver.", style.WHITE
        if session.learning_busy:
            return (f"Bezig, {session.learning_seconds} s",
                    "De motor draait nu. Stop en Noodrem sturen een stopcommando, maar het is niet zeker dat de "
                    "driver het inleren dan afbreekt.", style.YELLOW)
        if session.driver_learning:
            advice = "Schakel de voeding uit als de motor nog draait."
            return {
                "busy": ("Driver leert nog in", f"De driver meldt dat hij nog bezig is. {advice}", style.RED),
                "unknown": ("Status onbekend", f"De driver geeft niet door of het inleren is gestopt. {advice}",
                            style.ORANGE),
                "ended": ("Inleren gestopt", "De driver meldt dat hij niet meer inleert. De motor is mogelijk niet "
                          "goed ingeleerd. Stel het nulpunt opnieuw in.", style.ORANGE),
            }[session.driver_learning]
        if update:
            return update.status, update.message, style.GREEN if update.state == "done" else style.ORANGE
        return {
            True: ("Ingeleerd", "De driver kent deze motor. Je hoeft niets te doen.", style.GREEN),
            False: ("Niet ingeleerd", "Leer de motor in voordat je hem laat bewegen.", style.ORANGE),
        }.get(session.learned, ("Onbekend", "De driver gaf niet door of de motor is ingeleerd.", style.ORANGE))
