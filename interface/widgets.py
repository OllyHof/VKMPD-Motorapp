"""Small building blocks shared by both modes."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from interface import style


def label(text="", size=14, weight=400, color=None, wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setStyleSheet(f"font-size: {size}px; font-weight: {weight};" + (f" color: {color};" if color else ""))
    widget.setWordWrap(wrap)
    return widget


def button(text, kind="plain", clicked=None, height=44, width=None):
    widget = QPushButton(text)
    widget.setProperty("kind", kind)
    widget.setCursor(Qt.PointingHandCursor)
    widget.setFixedHeight(height)
    if width:
        widget.setFixedWidth(width)
    if clicked:
        widget.clicked.connect(lambda _checked=False: clicked())
    return widget


def row(*items, spacing=10, margins=(0, 0, 0, 0)):
    return _fill(QHBoxLayout(), items, spacing, margins)


def column(*items, spacing=10, margins=(0, 0, 0, 0)):
    return _fill(QVBoxLayout(), items, spacing, margins)


def _fill(layout, items, spacing, margins):
    """Add widgets, layouts, fixed spaces (int) and stretches (None)."""
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    for item in items:
        if item is None:
            layout.addStretch(1)
        elif isinstance(item, int):
            layout.addSpacing(item)
        elif isinstance(item, QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)
    return layout


def frame(name, layout):
    widget = QFrame()
    widget.setObjectName(name)
    widget.setLayout(layout)
    return widget


def card(*items, spacing=10, margins=(20, 16, 20, 16)):
    return frame("card", column(*items, spacing=spacing, margins=margins))


def line():
    widget = QFrame()
    widget.setObjectName("line")
    widget.setFixedHeight(1)
    return widget


def set_look(widget, look):
    """Switch a style sheet variant."""
    if widget.property("look") != look:
        widget.setProperty("look", look)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


class Dot(QWidget):
    """The coloured dot in front of the connection status."""
    def __init__(self, size):
        super().__init__()
        self.setFixedSize(size, size)
        self.color = style.EDGE

    def set_color(self, color):
        self.color = color
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self.color))
        painter.drawEllipse(self.rect())


class Triangle(QWidget):
    """The amber target mark."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(18, 16)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(style.AMBER))
        painter.drawPolygon(QPolygonF([QPointF(0, 0), QPointF(18, 0), QPointF(9, 16)]))


class Check(QCheckBox):
    """A check box with a yellow mark."""
    def __init__(self, text, size=18, font_size=14):
        super().__init__(text)
        self.box = size
        self.setStyleSheet(f"QCheckBox {{ font-size: {font_size}px; spacing: 10px; }}"
                           f"QCheckBox::indicator {{ width: {size}px; height: {size}px; }}")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(32)

    def sizeHint(self):
        self.ensurePolished()
        return QSize(self.box + 16 + self.fontMetrics().horizontalAdvance(self.text()), max(32, self.box + 8))

    minimumSizeHint = sizeHint

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(1, (self.height() - self.box) / 2, self.box, self.box)
        color = style.YELLOW if self.isEnabled() else style.EDGE
        painter.setPen(QPen(QColor(style.WHITE if self.hasFocus() else color if self.isChecked() else style.EDGE), 1.5))
        painter.setBrush(QColor(color if self.isChecked() else style.INK))
        painter.drawRoundedRect(box, 3, 3)
        if self.isChecked():
            painter.setPen(QPen(QColor(style.ON_YELLOW), self.box / 8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline(QPolygonF([
                box.topLeft() + QPointF(self.box * x, self.box * y)
                for x, y in ((0.22, 0.52), (0.42, 0.72), (0.78, 0.3))]))
        painter.setPen(QColor(style.WHITE if self.isEnabled() else style.MUTED))
        painter.setFont(self.font())
        painter.drawText(self.rect().adjusted(self.box + 12, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, self.text())


class Combo(QComboBox):
    """A combo box with a drawn arrow, that ignores the mouse wheel while scrolling a page."""
    opening = Signal()

    def __init__(self, items=(), editable=False):
        super().__init__()
        self.setFixedHeight(44)
        self.setEditable(editable)
        self.addItems(items)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumContentsLength(4)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)

    def showPopup(self):
        self.opening.emit()
        super().showPopup()

    def wheelEvent(self, event):
        event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(style.WHITE), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 18, self.height() / 2
        painter.drawPolyline(QPolygonF([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)]))


class Entry(QFrame):
    """An input field with its unit inside the border."""
    edited = Signal(str)     # while typing
    committed = Signal()     # Enter, or leaving the field

    def __init__(self, text="", unit="", height=44):
        super().__init__()
        self.setObjectName("field")
        self.setFixedHeight(height)
        self.setMinimumWidth(70)
        self.edit = QLineEdit(text)
        self.unit = label(unit, 13, color=style.MUTED)
        self.setLayout(row(self.edit, self.unit, spacing=8, margins=(12, 0, 12, 0)))
        self.setFocusProxy(self.edit)
        self.changed = False
        self.edit.textEdited.connect(self.edited)
        self.edit.editingFinished.connect(self.committed)
        self.edit.installEventFilter(self)

    def text(self):
        return self.edit.text()

    def set_text(self, text):
        if text != self.edit.text():
            self.edit.setText(text)

    def set_changed(self, changed):
        self.changed = changed
        self._refresh()

    def _refresh(self):
        set_look(self, "focus" if self.edit.hasFocus() else "changed" if self.changed else "normal")

    def eventFilter(self, _watched, event):
        if event.type() in (QEvent.FocusIn, QEvent.FocusOut):
            focused = event.type() == QEvent.FocusIn
            set_look(self, "focus" if focused else "changed" if self.changed else "normal")
        return False


def labelled(text, widget, note=None):
    """A small caption above a control, with an optional note below it."""
    caption = label(text, 13, color=style.MUTED)
    caption.setBuddy(widget)
    (widget.edit if isinstance(widget, Entry) else widget).setAccessibleName(text)
    return column(caption, widget, *([note] if note else []), spacing=5)


class ModeSwitch(QFrame):
    """The Operator / Admin switch in the header. It only asks; the window decides."""
    chosen = Signal(str)

    def __init__(self, current):
        super().__init__()
        self.setObjectName("modes")
        self.setFixedSize(216, 52)
        self.buttons = {}
        for mode, text in (("operator", "Operator"), ("admin", "Admin")):
            item = button(text, "mode", width=104)
            item.setCheckable(True)
            item.setChecked(mode == current)
            item.clicked.connect(lambda _checked=False, mode=mode: self._clicked(mode))
            self.buttons[mode] = item
        self.current = current
        self.setLayout(row(*self.buttons.values(), spacing=0, margins=(4, 4, 4, 4)))

    def _clicked(self, mode):
        for name, item in self.buttons.items():
            item.setChecked(name == self.current)  # each view always shows its own mode
        if mode != self.current:
            self.chosen.emit(mode)


class ConnectionStatus(QWidget):
    """Dot, connection state and the last message."""
    def __init__(self, session, dot, muted):
        super().__init__()
        self.session = session
        self.dot = Dot(dot)
        self.state = label(weight=600)
        self.detail = label(size=13, color=muted, wrap=True)
        self.detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout = row(self.dot, self.state, self.detail)
        layout.setStretch(2, 1)
        self.setLayout(layout)
        session.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        session = self.session
        text, color = {
            "off": ("Niet verbonden", style.EDGE),
            "connecting": ("Verbinden…", style.YELLOW),
            "on": ("Geen antwoord", style.ORANGE) if session.silent else ("Verbonden", style.GREEN),
        }[session.link]
        self.dot.set_color(color)
        self.state.setText(text)
        self.detail.setText(session.message or session.description)
