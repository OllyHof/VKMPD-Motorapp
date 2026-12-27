"""The large dial of Operator mode."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from interface import style
from interface.text import degrees

SIZE = 540  # the design's own coordinates; painting scales them


class Dial(QWidget):
    def __init__(self):
        super().__init__()
        self.position = self.target = None
        self.setMinimumSize(280, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setMaximumHeight(min(self.width(), 640))  # keeps the caption right below the dial

    def show_position(self, position, target):
        if (position, target) != (self.position, self.target):
            self.position, self.target = position, target
            self.setAccessibleName("Wijzerplaat" if position is None else f"Wijzerplaat, as op {degrees(position)}")
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        scale = min(self.width(), self.height(), 640) / SIZE
        painter.translate(self.width() / 2, self.height() / 2)
        painter.scale(scale, scale)
        dark = QColor(style.TEAL_DARK)
        painter.setPen(Qt.NoPen)
        painter.setBrush(dark)
        painter.drawEllipse(QPointF(0, 0), 268, 268)
        painter.setBrush(QColor(style.CREAM))
        painter.drawEllipse(QPointF(0, 0), 252, 252)

        for angle in range(0, 360, 15):
            large = angle % 45 == 0
            painter.setPen(QPen(dark, 4 if large else 2, Qt.SolidLine, Qt.FlatCap))
            painter.drawLine(self._point(angle, 244), self._point(angle, 220 if large else 232))
            if large:
                self._text(painter, self._point(angle, 196), str(angle), 19, QFont.DemiBold)

        painter.setPen(Qt.NoPen)
        if self.position is not None:
            painter.save()
            painter.rotate(self.position % 360)
            painter.setBrush(QColor(style.NEEDLE))
            painter.drawPolygon(QPolygonF([QPointF(0, -174), QPointF(13, 0), QPointF(-13, 0)]))
            painter.restore()
        painter.setBrush(dark)
        painter.drawEllipse(QPointF(0, 0), 24, 24)
        if self.target is not None:
            painter.save()
            painter.rotate(self.target % 360)
            painter.setBrush(QColor(style.AMBER))
            painter.drawPolygon(QPolygonF([QPointF(0, -234), QPointF(-15, -264), QPointF(15, -264)]))
            painter.restore()
        # The number moves up when the needle would cover it.
        below = self.position is None or not 130 < self.position % 360 < 230
        self._text(painter, QPointF(0, 76 if below else -76), "—" if self.position is None else degrees(self.position), 46, QFont.Bold)

    @staticmethod
    def _point(angle, radius):
        radians = math.radians(angle)
        return QPointF(radius * math.sin(radians), -radius * math.cos(radians))

    @staticmethod
    def _text(painter, center, text, size, weight):
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setWeight(weight)
        painter.setFont(font)
        painter.setPen(QColor(style.TEAL_DARK))
        painter.drawText(QRectF(center.x() - 150, center.y() - 40, 300, 80), Qt.AlignCenter, text)
        painter.setPen(Qt.NoPen)
