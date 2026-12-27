"""The keypad for the Admin PIN: enter it, or choose a new one."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QWidget

from app_settings import PIN_LENGTH
from interface import style
from interface.overlay import Dialog
from interface.widgets import button, label, row


class Dots(QWidget):
    """One circle per digit, filled when that digit is entered."""
    def __init__(self, color):
        super().__init__()
        self.color, self.filled = QColor(color), 0
        self.setFixedSize(PIN_LENGTH * 36 - 10, 26)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(self.color, 3))
        for index in range(PIN_LENGTH):
            painter.setBrush(self.color if index < self.filled else Qt.NoBrush)
            painter.drawEllipse(QRectF(2 + index * 36, 3, 20, 20))


class PinDialog(Dialog):
    """check(pin) is used for an existing PIN; without it the user chooses one and repeats it.

    accept(pin) runs after the right PIN, or with the new PIN.
    """
    def __init__(self, accept, check=None, operator=True):
        super().__init__("", accept, width=380)
        self.check, self.operator = check, operator
        self.digits, self.chosen = "", None
        if operator:
            self.setObjectName("pinCard")
        text = style.TEAL_DARK if operator else style.WHITE
        self.heading = self.body.itemAt(0).widget()
        self.heading.setStyleSheet(f"font-size: 26px; font-weight: 700; color: {text};")
        self.body.setContentsMargins(28, 24, 28, 20)
        self.explanation = label(size=16, color=text, wrap=True)
        self.explanation.setMinimumHeight(44)
        self.explanation.setAlignment(Qt.AlignTop)
        self.dots = Dots(text)
        key_kind, open_kind = ("dark", "amber") if operator else ("plain", "main")
        keys = QGridLayout()
        keys.setSpacing(8)
        self.keys = {}
        for index, key in enumerate(("1", "2", "3", "4", "5", "6", "7", "8", "9", "Wissen", "0", "Open")):
            kind = open_kind if key == "Open" else "quiet" if key == "Wissen" else key_kind
            item = button(key, kind, lambda key=key: self.press(key), height=58)
            item.setFocusPolicy(Qt.NoFocus)  # digits, Backspace and Enter work on the keyboard
            size = "font-size: 24px;" if key.isdigit() else "font-size: 18px; font-weight: 700; padding: 0 4px;"
            item.setStyleSheet(size + (f" color: {text};" if key == "Wissen" else ""))
            keys.addWidget(item, index // 3, index % 3)
            keys.setColumnStretch(index % 3, 1)
            self.keys[key] = item
        self.keys["Open"].setText("Open" if check else "Verder")
        self.no_button = button("Blijf in Operator" if operator else "Annuleren", "link", self.no, height=28)
        if operator:
            self.no_button.setStyleSheet(f"color: {style.TEAL}; font-size: 16px;")
        for item in (self.explanation, row(None, self.dots, None), keys, row(None, self.no_button, None)):
            (self.body.addWidget if isinstance(item, QWidget) else self.body.addLayout)(item)
        self.setFocusPolicy(Qt.StrongFocus)
        self._ask("Stop en Noodrem blijven werken." if check else
                  f"Kies {PIN_LENGTH} cijfers. Je hebt ze straks nodig om Admin te openen.")

    @property
    def text(self):
        return self.explanation.text()

    def _ask(self, explanation):
        """Start with empty dots."""
        self.heading.setText("Pincode voor Admin" if self.check else
                             "Herhaal de pincode" if self.chosen else "Kies een pincode")
        self.explanation.setText(explanation)
        self._show("")

    def _show(self, digits):
        self.digits = digits
        self.dots.filled = len(digits)
        self.dots.setAccessibleName(f"{len(digits)} van {PIN_LENGTH} cijfers ingevuld")
        self.dots.update()
        self.keys["Open"].setEnabled(len(digits) == PIN_LENGTH)

    def press(self, key):
        if key == "Wissen":
            self._show("")
        elif key == "Open":
            self.enter()
        elif len(self.digits) < PIN_LENGTH:
            self._show(self.digits + key)

    def enter(self):
        pin = self.digits
        if len(pin) < PIN_LENGTH:
            return
        if self.check:
            if self.check(pin):
                self._finish(pin)
            else:
                self._ask("Deze pincode klopt niet. Probeer het opnieuw.")
        elif self.chosen is None:
            self.chosen = pin
            self._ask("Geef dezelfde cijfers nog een keer in.")
        elif pin == self.chosen:
            self._finish(pin)
        else:
            self.chosen = None
            self._ask("De pincodes waren niet gelijk. Kies opnieuw.")

    def _finish(self, pin):
        accept, self.accept = self.accept, lambda: accept(pin)
        self.yes()

    def keyPressEvent(self, event):
        text = event.text()
        if text and text in "0123456789":
            self.press(text)
        elif event.key() == Qt.Key_Backspace:
            self._show(self.digits[:-1])
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.enter()
        else:
            super().keyPressEvent(event)
