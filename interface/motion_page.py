"""Admin page: move the motor and watch all live values."""
from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QSizePolicy, QWidget

from app_logic import describe
from interface import style
from interface.scope import ScopePanel
from interface.text import degrees, dutch, read_number
from interface.widgets import Entry, button, card, column, label, labelled, row

STATUS = (("move", "Beweging"), ("stall", "Blokkering"), ("fault", "Driverstatus"),
          ("limit_switches", "Eindschakelaars"), ("temperature", "Drivertemperatuur"),
          ("voltage", "Busspanning"), ("pwm", "PWM-duty"), ("commutation", "Hall-commutatie"))
STEP = 15  # degrees


class MotionPage(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.shown_target = None
        bottom = row(self._move_card(), self._status_card(), spacing=14)
        bottom.setStretch(0, 1)
        bottom.setStretch(1, 1)
        self.scope = ScopePanel(session)
        self.setLayout(column(self.scope, bottom, spacing=14, margins=(20, 18, 20, 18)))
        self.layout().setStretch(0, 1)
        session.changed.connect(self.refresh)
        session.fields.changed.connect(lambda _key: self._show_step())
        self._show_step()
        self.refresh()

    # -- moving ----------------------------------------------------------------------------------
    def _move_card(self):
        session = self.session
        self.target = Entry("0", session.unit)
        self.target.edit.returnPressed.connect(self.move)
        self.move_button = button("Beweeg", "main", self.move, width=110)
        goto = row(labelled("Doelpositie vanaf nulpunt", self.target), column(None, self.move_button))
        goto.setStretch(0, 1)
        self.step_note = label(size=13, color=style.MUTED, wrap=True)
        self.step_buttons = [button(f"{sign} {STEP}°", clicked=lambda size=size: self.step(size))
                             for sign, size in (("−", -STEP), ("+", STEP))]
        self.home_button = button("Naar nul", clicked=lambda: session.move_to(0, session.unit))
        self.zero_button = button("Maak dit nul", clicked=session.set_zero)
        actions = row(*self.step_buttons, self.home_button, self.zero_button, spacing=8)
        for index, item in enumerate((*self.step_buttons, self.home_button, self.zero_button)):
            item.setStyleSheet("padding: 0 4px;")
            item.setMinimumWidth(0)
            item.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            actions.setStretch(index, 14 if item is self.zero_button else 10)
        return card(label("Beweeg naar doel", 17, 600), goto, self.step_note, actions, None,
                    spacing=8, margins=(18, 12, 18, 14))

    def _show_step(self):
        pulses = self.session.fields.number("pulses")
        self.step_note.setText(f"{self.session.fields.used['pulses']} pulsen per omwenteling, "
                               f"dus stappen van {degrees(360 / pulses)}.")

    def move(self):
        try:
            target = read_number(self.target.text(), "Doelpositie")
        except ValueError as exc:
            self.session.notice.emit("Bewegen", str(exc))
            return
        self.session.move_to(target, self.session.unit)

    def step(self, size):
        self.session.step(size, "graden")

    # -- status ----------------------------------------------------------------------------------
    def _status_card(self):
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(8)
        self.status = {}
        for index, (key, text) in enumerate(STATUS):
            self.status[key] = label("—", 15, 600, wrap=True)
            grid.addLayout(column(label(text, 13, color=style.MUTED), self.status[key], spacing=0),
                           index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        return card(grid, None, margins=(20, 14, 20, 12))

    def refresh(self):
        session, data = self.session, self.session.telemetry
        if session.desired != self.shown_target:
            self.shown_target = session.desired
            self.target.set_text(f"{session.desired or 0:.6g}".replace(".", ","))
        self.target.unit.setText(session.unit)
        texts = describe(data, session.unit, session.move_state) if data else {}
        for key, widget in self.status.items():
            text, tone = texts.get(key, ("—", "normal"))
            if key == "fault":
                text = text.removesuffix(" (0)")
            color = style.ORANGE if tone in ("bad", "warning") else style.WHITE
            widget.setText(dutch(text) if key != "fault" else text)
            widget.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {color};")
