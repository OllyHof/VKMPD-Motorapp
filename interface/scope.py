"""The oscilloscope graph of Admin mode: every signal has its own scale."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from app_logic import UNIT_SYMBOLS, speed_symbol
from interface import style
from interface.text import number
from interface.widgets import button, column, frame, label, row

COLUMNS, ROWS = 10, 8
SECONDS = (0.2, 0.5, 1, 2, 5, 10, 30)  # per division
# name, text, colour, line width, row of the zero line, rows available for the signal
SIGNALS = (
    ("position", "Positie", style.YELLOW, 3, 4.25, 3.6),
    ("desired", "Gewenste positie", style.PINK, 2, 4.25, 4),
    ("speed", "Snelheid", style.CYAN, 3, 6, 1.9),
    ("current", "Fasestroom", style.GREEN, 2, 7.7, 1.8),
)
ANGLES = (1, 2, 5, 15, 45, 90, 180, 360)  # degrees per division
SMALLEST = {"speed": 0.1, "current": 0.5}


def scale_for(peak, rows, smallest, angles=False):
    """Return the smallest round value per division that keeps the peak inside the rows."""
    wanted = max(peak / rows, smallest) * (1 - 1e-9)
    if angles and wanted <= ANGLES[-1]:
        return next(step for step in ANGLES if step >= wanted)
    unit = 360 if angles else 1
    power = 10 ** math.floor(math.log10(wanted / unit))
    return next(step * power * unit for step in (1, 2, 5, 10) if step * power * unit >= wanted)


class Scope(QWidget):
    scales_changed = Signal()

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.seconds = 1
        self.frozen = None  # the samples of a frozen picture
        self.shown = {name: True for name, *_rest in SIGNALS}
        self.scales = {"position": 90, "desired": 90, "speed": 10, "current": 1}
        self.setMinimumHeight(200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName("Grafiek van positie, gewenste positie, snelheid en fasestroom")

    def freeze(self, frozen):
        self.frozen = list(self.session.history.samples) if frozen else None
        self.refresh()

    def visible_samples(self):
        samples = self.session.history.samples if self.frozen is None else self.frozen
        if not samples:
            return []
        start = samples[-1]["time"] - self.seconds * COLUMNS
        first = len(samples)
        while first and samples[first - 1]["time"] >= start:
            first -= 1
        return samples[max(0, first - 1):]  # one extra, so the line runs to the edge

    def refresh(self):
        """Choose the scales for what is on screen and paint again."""
        samples = self.visible_samples()
        peaks = {name: max((abs(sample[name]) for sample in samples if sample[name] is not None), default=0)
                 for name in self.scales}
        peaks["position"] = peaks["desired"] = max(peaks["position"], peaks["desired"])
        degrees = self.session.unit == "graden"
        scales = {}
        for name, _text, _color, _width, _zero, rows in SIGNALS:
            angle = degrees and name in ("position", "desired")
            smallest = 1 if angle else SMALLEST.get(name, 0.01)
            scales[name] = scale_for(peaks[name], 4 if name == "position" else rows, smallest, angle)
        if scales != self.scales:
            self.scales = scales
            self.scales_changed.emit()
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0A0C0A"))
        width, height = self.width(), self.height()
        painter.setPen(QColor("#343934"))
        for index in range(1, COLUMNS):
            painter.drawLine(round(width * index / COLUMNS), 0, round(width * index / COLUMNS), height)
        for index in range(1, ROWS):
            painter.drawLine(0, round(height * index / ROWS), width, round(height * index / ROWS))
        painter.setRenderHint(QPainter.Antialiasing)
        font = QFont("Segoe UI")
        font.setPixelSize(14)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        samples = self.visible_samples()
        if not samples:
            painter.setPen(QColor(style.MUTED))
            painter.drawText(self.rect(), Qt.AlignCenter, "Verbind met de driver om meetwaarden te zien")
            return
        last, span = samples[-1]["time"], self.seconds * COLUMNS
        labels = []
        for name, text, color, line_width, zero, _rows in reversed(SIGNALS):
            if not self.shown[name]:
                continue
            points = [QPointF(width - (last - sample["time"]) / span * width,
                              (zero - sample[name] / self.scales[name]) * height / ROWS)
                      for sample in samples if sample[name] is not None]
            if not points:
                continue
            pen = QPen(QColor(color), line_width, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin)
            if name == "desired":
                pen.setDashPattern([4, 3])
            painter.setPen(pen)
            painter.drawPolyline(QPolygonF(points))
            labels.append((points[0].y(), text, color))
        self._draw_labels(painter, labels)

    def _draw_labels(self, painter, labels):
        """Name each line at the left, moved apart where lines run close together."""
        metrics = QFontMetrics(painter.font())
        lowest = self.height() - 4.0
        for y, text, color in sorted(labels, reverse=True):
            y = min(max(y - 8, 16), lowest)
            lowest = y - 18
            background = QColor("#0A0C0A")
            background.setAlpha(190)
            painter.fillRect(8, round(y) - 14, metrics.horizontalAdvance(text) + 8, 18, background)
            painter.setPen(QColor(color))
            painter.drawText(QPointF(12, y), text)


class SignalTile(QPushButton):
    """Shows one live value and its scale; a click hides or shows the line."""
    def __init__(self, text, color):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(82)
        self.setMinimumWidth(120)
        self.setAccessibleName(f"{text} in de grafiek")
        self.setToolTip("Klik om deze lijn te tonen of te verbergen")
        self.color = color
        self.name = label(text, 14, 600, color)
        self.value = label("—", 26, 600)
        self.scale = label("", 13, color=style.MUTED)
        self.setLayout(column(self.name, row(self.value, self.scale, None), spacing=0, margins=(16, 6, 8, 8)))
        for widget in (self.name, self.value, self.scale):
            widget.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.toggled.connect(self._restyle)
        self._restyle(True)

    def _restyle(self, checked):
        color = self.color if checked else style.EDGE
        self.name.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {color};")
        self.setStyleSheet(
            f"SignalTile {{ background: {style.PANEL}; border: 1px solid {style.PANEL}; border-top: 4px solid {color};"
            "border-radius: 0; border-bottom-left-radius: 8px; border-bottom-right-radius: 8px; }"
            f"SignalTile:hover {{ background: {style.RAISED}; }}"
            f"SignalTile:focus {{ border-color: {style.EDGE}; border-top-color: {color}; }}")


class ScopePanel(QWidget):
    """The four value tiles, the graph and its buttons."""
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.unit = session.unit
        self.scope = Scope(session)
        self.tiles = {}
        for name, text, color, *_rest in SIGNALS:
            tile = SignalTile(text, color)
            tile.toggled.connect(lambda checked, name=name: self._toggle(name, checked))
            self.tiles[name] = tile
        tiles = row(*self.tiles.values(), spacing=4)
        for index in range(len(self.tiles)):
            tiles.setStretch(index, 1)
        self.time_label = label(color=style.MUTED)
        self.shorter = button("Korter", clicked=lambda: self._zoom(-1), height=40)
        self.longer = button("Langer", clicked=lambda: self._zoom(1), height=40)
        self.freeze_button = button("Beeld vastzetten", clicked=self._freeze, height=40, width=150)
        self.freeze_button.setCheckable(True)
        controls = row(self.time_label, None, self.shorter, self.longer, self.freeze_button,
                       spacing=12, margins=(14, 8, 14, 8))
        graph = frame("card", column(self.scope, controls, spacing=0, margins=(1, 1, 1, 1)))
        self.setLayout(column(tiles, graph, spacing=14))
        self.layout().setStretch(1, 1)
        self.scope.scales_changed.connect(self._show_scales)
        session.changed.connect(self.refresh)
        self._show_scales()
        self._zoom(0)
        self.refresh()

    def _toggle(self, name, checked):
        self.scope.shown[name] = checked
        self.scope.update()

    def _zoom(self, direction):
        index = SECONDS.index(self.scope.seconds) + direction
        self.scope.seconds = SECONDS[index]
        self.shorter.setEnabled(index > 0)
        self.longer.setEnabled(index < len(SECONDS) - 1)
        self.time_label.setText(f"{number(self.scope.seconds)} s per vak, "
                                f"laatste {number(self.scope.seconds * COLUMNS)} seconden")
        self.scope.refresh()

    def _freeze(self):
        frozen = self.freeze_button.isChecked()
        self.freeze_button.setText("Beeld loslaten" if frozen else "Beeld vastzetten")
        self.scope.freeze(frozen)

    def _symbols(self):
        symbol = UNIT_SYMBOLS[self.session.unit]
        space = "" if symbol == "°" else " "
        return {"position": space + symbol, "desired": space + symbol,
                "speed": f" {speed_symbol(self.session.unit)}", "current": " A"}

    def _show_scales(self):
        for name, symbol in self._symbols().items():
            self.tiles[name].scale.setText(f"{self.scope.scales[name]:.4g}{symbol} per vak".replace(".", ","))

    def refresh(self):
        if self.session.unit != self.unit:
            self.unit = self.session.unit
            if self.freeze_button.isChecked():
                self.freeze_button.click()
            self._show_scales()
        data = self.session.telemetry
        values = {name: None for name in self.tiles}
        if data:
            values.update(position=data.position, desired=self.session.desired, speed=data.speed,
                          current=data.current_amps)
        for name, symbol in self._symbols().items():
            value = values[name]
            if value is None:
                text = "—"
            elif name == "current":
                text = f"{value:.2f}".replace(".", ",") + symbol
            else:
                text = number(value, 1 if self.session.unit == "graden" else 2) + symbol
            self.tiles[name].value.setText(text)
        if self.scope.frozen is None and self.isVisible():
            self.scope.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.scope.refresh()
