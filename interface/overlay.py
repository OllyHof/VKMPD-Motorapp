"""Messages and questions inside the window, so Stop and Noodrem always stay within reach."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QVBoxLayout, QWidget

from interface import style
from interface.widgets import button, column, label, row


class Dialog(QFrame):
    """A card in the middle of the overlay. Closing it with yes() also runs the callback."""
    closed = Signal()

    def __init__(self, title, accept=None, width=460):
        super().__init__()
        self.setObjectName("card")
        self.setFixedWidth(width)
        self.accept = accept
        self.first_focus = None
        self.body = column(label(title, 20, 600, style.WHITE, wrap=True), spacing=14, margins=(26, 22, 26, 22))
        self.setLayout(self.body)

    def fit(self):
        """Give wrapped text all the height it needs; a centred widget does not get that by itself."""
        self.ensurePolished()
        self.body.activate()
        self.setMinimumHeight(self.body.totalHeightForWidth(self.width()))

    def yes(self):
        self.closed.emit()
        if self.accept:
            self.accept()

    def no(self):
        self.closed.emit()

    def add_buttons(self, yes_text, no_text="Annuleren"):
        """Focus starts on the harmless button, so Enter never confirms by accident."""
        items = [None]
        if no_text:
            self.no_button = button(no_text, clicked=self.no)
            items.append(self.no_button)
        if yes_text:
            self.yes_button = button(yes_text, "main", self.yes)
            items.append(self.yes_button)
        self.first_focus = self.no_button if no_text else self.yes_button
        self.body.addLayout(row(*items))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.no()
        else:
            super().keyPressEvent(event)


class Notice(Dialog):
    def __init__(self, title, text):
        super().__init__(title)
        self.text = text
        self.body.addWidget(label(text, 15, color=style.WHITE, wrap=True))
        self.add_buttons("Oké", None)


class Question(Dialog):
    def __init__(self, title, text, yes_text, accept):
        super().__init__(title, accept)
        self.text = text
        self.body.addWidget(label(text, 15, color=style.WHITE, wrap=True))
        self.add_buttons(yes_text)


class Overlay(QWidget):
    """Shows dialogs one after another on top of the part of the window that must wait."""
    active = Signal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.waiting = []
        self.dialog = None
        self.color = QColor(6, 28, 31, 199)
        self.box = QVBoxLayout(self)
        self.box.setAlignment(Qt.AlignCenter)
        self.box.setContentsMargins(12, 12, 12, 12)
        self.hide()

    def show_dialog(self, dialog):
        """Show a dialog, or let it wait. A notice goes on top of a question, as it can be about Stop."""
        dialog.closed.connect(self._closed)
        if isinstance(dialog, Notice) and self.dialog and not isinstance(self.dialog, Notice):
            self.box.removeWidget(self.dialog)
            self.dialog.hide()
            self.waiting[:0] = [dialog, self.dialog]
            self._next()
            return
        self.waiting.append(dialog)
        if not self.dialog:
            self._next()

    def _next(self):
        self.dialog = self.waiting.pop(0)
        self.box.addWidget(self.dialog, 0, Qt.AlignCenter)
        self.active.emit(True)
        self.show()
        self.raise_()
        self.dialog.show()
        self.dialog.fit()
        (self.dialog.first_focus or self.dialog).setFocus()

    def _closed(self):
        self.box.removeWidget(self.dialog)
        self.dialog.hide()
        self.dialog.deleteLater()
        self.dialog = None
        if self.waiting:
            self._next()
        else:
            self.hide()
            self.active.emit(False)

    def paintEvent(self, _event):
        QPainter(self).fillRect(self.rect(), self.color)
