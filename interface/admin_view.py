"""Admin mode: the side menu with all pages."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QFrame, QScrollArea, QStackedWidget, QWidget

from interface import style
from interface.backup_page import BackupPage
from interface.connection_page import ConnectionPage
from interface.learning_page import LearningPage
from interface.motion_page import MotionPage
from interface.settings_page import ProtectionPage, SettingsPage
from interface.widgets import ConnectionStatus, ModeSwitch, button, column, frame, label, row

HEADER_HEIGHT = 72


class PageArea(QScrollArea):
    """Lets a page scroll, and tells it how wide it can be."""
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self.widget(), "fit"):
            self.widget().fit(self.viewport().width())


def scrolling(page):
    """Let a page scroll when the window is small."""
    area = PageArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.viewport().setAutoFillBackground(False)
    page.setObjectName("page")
    area.setWidget(page)
    if not hasattr(page, "footer"):
        return area
    whole = QWidget()  # the footer stays in view
    whole.setLayout(column(area, page.footer, spacing=0))
    return whole


class AdminView(QFrame):
    def __init__(self, session, backup_store, settings, show_dialog, change_pin):
        super().__init__()
        self.setObjectName("admin")
        self.session = session
        self.modes = ModeSwitch("admin")
        title = label("Motorbediening", 20, 600)
        title.setFixedWidth(186)
        self.stop_button = button("Stop", clicked=session.stop, height=52, width=100)
        self.stop_button.setStyleSheet("font-size: 16px;")
        self.brake_button = button("Noodrem", "brake", session.emergency_brake, height=52, width=150)
        header = frame("adminHeader", row(title, ConnectionStatus(session, 10, style.MUTED), self.modes, 10,
                                          self.stop_button, self.brake_button,
                                          spacing=14, margins=(20, 0, 20, 0)))
        header.setFixedHeight(HEADER_HEIGHT)
        header.layout().setStretch(1, 1)

        self.pages = {"Bedienen": MotionPage(session), "Instellingen": SettingsPage(session),
                      "Motorbeveiliging": ProtectionPage(session),
                      "Motor inleren": LearningPage(session, lambda: self.open("Motorbeveiliging")),
                      "Back-ups": BackupPage(session, backup_store, show_dialog),
                      "Verbinding": ConnectionPage(session, settings, change_pin, show_dialog)}
        self.stack = QStackedWidget()
        self.menu = QButtonGroup(self)
        items = []
        for name, page in self.pages.items():
            self.stack.addWidget(scrolling(page))
            item = button(name, "menu", lambda name=name: self.open(name), height=46)
            item.setCheckable(True)
            self.menu.addButton(item)
            items.append(item)
        items[0].setChecked(True)
        menu = frame("adminMenu", column(*items, None, spacing=4, margins=(12, 16, 12, 16)))
        menu.setFixedWidth(200)

        self.content = QWidget()  # everything that a dialog may cover
        self.content.setLayout(row(menu, self.stack, spacing=0))
        self.setLayout(column(header, self.content, spacing=0))

    def open(self, name):
        self.stack.setCurrentIndex(list(self.pages).index(name))
        self.menu.buttons()[list(self.pages).index(name)].setChecked(True)
