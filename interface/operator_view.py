"""Operator mode: only what is needed to run the motor."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLineEdit, QPushButton, QWidget

from app_logic import FAULTS, STALLS, unit_factor
from interface import style
from interface.dial import Dial
from interface.text import degrees, number, read_number
from interface.widgets import ConnectionStatus, ModeSwitch, Triangle, button, column, frame, label, row

SIDE_WIDTH = 236
UNIT = "graden"  # Operator mode always works in degrees


def target_text(target):
    """Describe the target, with the full turns that the dial cannot show."""
    turns, rest = divmod(round(abs(target), 1), 360)
    text = f"Doel is {degrees(target)}"
    if not turns:
        return text
    whole = "een hele slag" if turns == 1 else f"{turns:.0f} hele slagen"
    return f"{text}, {whole}{f' en {degrees(rest)}' if rest else ''} vanaf nul"


def limit_text(limit):
    """Describe the position limit, so everyone sees which one is in use."""
    mode, both, plus, minus = limit
    return (f"grens ±{degrees(both)}", f"grens {degrees(-minus)} tot {degrees(plus)}", "geen grens")[mode]


class SideStatus(QFrame):
    """Two lines of status that turn amber when something is wrong."""
    def __init__(self):
        super().__init__()
        self.title = label(size=18, weight=700, wrap=True)
        self.detail = label(size=15, wrap=True)
        self.setLayout(column(self.title, self.detail, spacing=1))

    def show_status(self, title, detail, warning=False):
        self.title.setText(title)
        self.detail.setText(detail)
        self.layout().setContentsMargins(*((14, 12, 14, 12) if warning else (0, 0, 0, 0)))
        self.setStyleSheet(f"SideStatus {{ background: {style.AMBER}; border-radius: 8px; }}" if warning else "")
        color = style.TEAL_DARK if warning else style.CREAM
        self.title.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {color};")
        self.detail.setStyleSheet(f"font-size: 15px; color: {color if warning else style.TEAL_MUTED};")


class OperatorView(QFrame):
    def __init__(self, session):
        super().__init__()
        self.setObjectName("operator")
        self.session = session
        self.shown_target = None
        self.modes = ModeSwitch("operator")
        title = label("Motorbediening", 20, 600)
        title.setFixedWidth(186)
        header = frame("operatorBar", row(title, ConnectionStatus(session, 12, style.TEAL_MUTED), self.modes,
                                          spacing=14, margins=(24, 0, 24, 0)))
        header.setFixedHeight(72)
        header.layout().setStretch(1, 1)

        self.content = QWidget()  # everything that a dialog may cover
        self.headline = label(size=38, weight=700, wrap=True)
        self.subline = label(size=18, color=style.TEAL_MUTED, wrap=True)
        self.dial = Dial()
        self.target_mark, self.target_label = Triangle(), label(size=17)
        dial = column(None, self.dial, row(None, self.target_mark, self.target_label, None), None, spacing=12)
        dial.setStretch(1, 1000)
        self.panels = {"connect": self._connect_panel(), "move": self._move_panel(), "blocked": self._blocked_panel(),
                       "lost": self._lost_panel()}
        controls = column(None, self.headline, self.subline, 14, *self.panels.values(), None, spacing=14)
        self.content.setLayout(row(dial, controls, spacing=40, margins=(40, 24, 40, 24)))
        self.content.layout().setStretch(0, 540)
        self.content.layout().setStretch(1, 384)

        self.fault, self.stall = SideStatus(), SideStatus()
        self.stop_button = button("Stop", "cream", session.stop, height=72, width=188)
        self.brake_button = button("Noodrem", "round", session.emergency_brake, height=188, width=188)
        side = frame("operatorBar", column(self.fault, self.stall, None, self.stop_button, self.brake_button,
                                           spacing=20, margins=(24, 28, 24, 28)))
        side.setFixedWidth(SIDE_WIDTH)
        body = row(self.content, side, spacing=0)
        body.setStretch(0, 1)
        self.setLayout(column(header, body, spacing=0))
        self.layout().setStretch(1, 1)
        session.changed.connect(self.refresh)
        self.refresh()

    def resizeEvent(self, event):
        """Make the controls lower when the window is, so nothing gets cut off."""
        super().resizeEvent(event)
        height = max(46, min(72, (self.height() - 340) // 6))
        for widget in (*self.findChildren(QPushButton), self.target):
            if widget is self.target or widget.property("kind") in ("dark", "amber"):
                widget.setFixedHeight(height)
        wide = self.width() > 1200
        self.headline.setStyleSheet(f"font-size: {38 if wide else 28}px; font-weight: 700;")
        for widget in self.step_labels:
            widget.setStyleSheet(f"font-size: {20 if wide else 16}px;")

    # -- panels ----------------------------------------------------------------------------------
    @staticmethod
    def _panel(*items):
        panel = QWidget()
        panel.setLayout(column(*items, spacing=14))
        return panel

    def _connect_panel(self):
        self.connect_button = button("Verbinden", "amber", self.session.scan, height=72)
        self.cancel_button = button("Annuleren", "dark", self.session.cancel_scan, height=72)
        return self._panel(self.connect_button, self.cancel_button)

    def _move_panel(self):
        steps = []
        for sizes in ((-15, 15), (-90, 90)):
            steps.append(row(*(button(f"{'−' if size < 0 else '+'} {abs(size)}°", "dark",
                                      lambda size=size: self.session.step(size, UNIT), height=72)
                               for size in sizes), spacing=14))
        self.goto_label = label("Ga naar positie", 18, 600)
        self.target = QLineEdit("0°")
        self.target.setObjectName("target")
        self.target.setAccessibleName("Ga naar positie")
        self.target.setFixedHeight(72)
        self.target.setMinimumWidth(80)
        self.target.returnPressed.connect(self.move)
        self.move_button = button("Beweeg", "amber", self.move, height=72)
        goto = row(self.target, self.move_button, spacing=14)
        goto.setStretch(0, 1)
        goto.setStretch(1, 1)
        self.zero_button = button("Terug naar nul", "dark", self.back_to_zero, height=72)
        return self._panel(label("Stap vanaf hier", 18, 600), *steps, 10,
                           self.goto_label, goto, self.zero_button)

    def _lost_panel(self):
        self.search_button = button("Opnieuw verbinden", "amber", self.session.scan, height=72)
        return self._panel(self.search_button, label("Daarna is de stand van de as het nieuwe nulpunt.", 17,
                                                     color=style.TEAL_MUTED, wrap=True))

    def _blocked_panel(self):
        self.retry_button = button("", "amber", self.retry, height=72)
        steps, self.step_labels = [], []
        for number_, text in enumerate(("Druk op Stop.", "Kijk wat de as tegenhoudt en haal het weg.",
                                        "Probeer het daarna opnieuw."), 1):
            self.step_labels += [label(f"{number_}.", 20), label(text, 20, wrap=True)]
            step = row(*self.step_labels[-2:], spacing=8)
            step.setAlignment(step.itemAt(0).widget(), Qt.AlignTop)
            step.setStretch(1, 1)
            steps.append(step)
        return self._panel(column(*steps, spacing=2), self.retry_button,
                           button("Terug naar nul", "dark", self.back_to_zero, height=72),
                           label("Gebeurt het weer? Vraag de beheerder.", 17, color=style.TEAL_MUTED, wrap=True))

    def move(self):
        try:
            target = read_number(self.target.text(), "Ga naar positie")
        except ValueError as exc:
            self.session.notice.emit("Bewegen", str(exc))
            return
        self.session.move_to(target, UNIT)

    def back_to_zero(self):
        self.session.move_to(0, UNIT)

    def retry(self):
        self.session.move_to(self._in_degrees(self.session.desired), UNIT)

    # -- showing the session ---------------------------------------------------------------------
    def _in_degrees(self, value):
        return None if value is None else value * unit_factor(self.session.unit, UNIT)

    def refresh(self):
        session, data = self.session, self.session.telemetry
        position, target = self._in_degrees(data and data.position), self._in_degrees(session.desired)
        if session.learning_busy or session.controller.zero_lost:
            position = target = None  # the angle of the shaft is not known now
        self.dial.show_position(position, target)
        self.goto_label.setText(f"Ga naar positie, {limit_text(session.position_limit())}")
        self.target_mark.setVisible(target is not None)
        self.target_label.setText("" if target is None else target_text(target))
        if target != self.shown_target:
            self.shown_target = target
            self.target.setText(degrees(target or 0))
        panel, title, detail = self._state(session, data, position, target)
        for name, widget in self.panels.items():
            widget.setVisible(name == panel)
        self.connect_button.setEnabled(session.link == "off")
        self.cancel_button.setVisible(bool(session.search))
        self.cancel_button.setEnabled(session.search == "busy")
        self.headline.setText(title)
        self.subline.setText(detail)
        self._side(data)

    def _state(self, session, data, position, target):
        """Return the panel to show, the headline and the line below it."""
        if session.link == "off":
            return "connect", "Niet verbonden", "Sluit de driver aan en druk op Verbinden."
        if session.link == "connecting":
            return "connect", "Verbinden…", session.message
        if session.learning_busy:
            return "", "Motor wordt ingeleerd", ("De motor draait. Stop en Noodrem sturen een stop, maar het is niet "
                                                 "zeker dat de driver dan stopt. Houd de voedingsschakelaar bij de "
                                                 "hand.")
        if session.driver_learning in ("busy", "unknown"):
            text = ("De driver meldt dat hij nog inleert." if session.driver_learning == "busy" else
                    "De driver geeft niet door of het inleren is gestopt.")
            return "", "Let op de motor", f"{text} Schakel de voeding uit als de motor nog draait."
        if session.lost:
            return "lost", "Verbinding weggevallen", ("Controleer de USB-kabel en de voeding van de driver. De app "
                                                      "probeert het ook zelf.")
        if session.silent or not data:
            return "move", "Geen antwoord", "De driver reageert nu niet."
        if session.controller.zero_lost:
            return "", "Nulpunt onbekend", ("De app weet niet meer waar de as staat. Vraag de beheerder "
                                            "om het nulpunt opnieuw in te stellen.")
        if session.blocked:
            self.retry_button.setText(f"Opnieuw naar {degrees(target)}")
            return "blocked", "Motor is geblokkeerd", f"De beweging naar {degrees(target)} is onderbroken."
        if session.moving:
            return "move", f"Beweegt naar {degrees(target)}", (
                f"Nog {degrees(abs(target - position))} met {number(abs(self._in_degrees(data.speed)))} °/s")
        if session.move_state == "stopped":
            return "move", f"Gestopt op {degrees(position)}", "Kies een stap of een positie om verder te gaan."
        return "move", f"Staat op {degrees(position)}", "Kies een stap of een positie."

    def _side(self, data):
        if not data:
            self.fault.show_status("Geen metingen", "")
            self.stall.show_status("", "")
            return
        fault = FAULTS.get(data.fault_code, f"Onbekende fout {data.fault_code}")
        self.fault.show_status(fault, f"Driver {number(data.temperature, 0)} °C", bool(data.fault_code))
        if data.stall_state:
            where = STALLS.get(data.stall_state, "").replace("Geblokkeerd b", "B")
            self.stall.show_status("Geblokkeerd", where, True)
        else:
            self.stall.show_status("Niet geblokkeerd", f"Stroom {data.current_amps:.2f} A".replace(".", ","))
