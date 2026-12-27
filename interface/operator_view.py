"""Operator mode: only what is needed to run the motor."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QWidget

from app_logic import FAULTS, STALLS
from interface import style
from interface.text import number
from interface.widgets import ConnectionStatus, ModeSwitch, button, column, frame, label, row

SIDE_WIDTH = 236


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
        self.connect_button = button("Verbinden", "amber", session.scan, height=72)
        self.controls = column(None, self.headline, self.subline, 14, self.connect_button, None, spacing=14)
        self.main = QHBoxLayout(self.content)
        self.main.setContentsMargins(40, 24, 40, 24)
        self.main.setSpacing(40)
        self.main.addLayout(self.controls, 1)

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

    def refresh(self):
        session, data = self.session, self.session.telemetry
        self.connect_button.setVisible(session.link != "on")
        self.connect_button.setEnabled(session.link == "off")
        if session.link == "off":
            self._headline("Niet verbonden", "Sluit de driver aan en druk op Verbinden.")
        elif session.link == "connecting":
            self._headline("Verbinden…", session.message)
        elif data:
            self._headline("Verbonden", "")
        self._side(data)

    def _headline(self, title, detail):
        self.headline.setText(title)
        self.subline.setText(detail)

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
