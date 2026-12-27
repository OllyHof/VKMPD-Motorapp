"""The main window: both modes, and the dialogs on top of them."""
from __future__ import annotations

import sys

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QMessageBox, QStackedWidget, QWidget

from driver_settings import BackupStore
from interface import style
from interface.admin_view import HEADER_HEIGHT, AdminView
from interface.operator_view import SIDE_WIDTH, OperatorView
from interface.overlay import Notice, Overlay, Question
from interface.session import Session
from interface.widgets import column

TITLE = "VKMPD | Motorbediening"


class MainWindow(QWidget):
    def __init__(self, backup_store=None):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.session = Session()
        self.close_question, self.close_confirmed = None, False
        self.operator = OperatorView(self.session)
        self.overlay = Overlay(self)
        self.admin = AdminView(self.session, backup_store or BackupStore(), self.overlay.show_dialog)
        self.views = QStackedWidget()
        self.views.addWidget(self.operator)
        self.views.addWidget(self.admin)
        self.setLayout(column(self.views, spacing=0))
        self.overlay.active.connect(self._block)
        self.session.notice.connect(lambda title, text: self.overlay.show_dialog(Notice(title, text)))
        self.session.question.connect(lambda *question: self.overlay.show_dialog(Question(*question)))
        for view in (self.operator, self.admin):
            view.modes.chosen.connect(self.choose_mode)
        self.setMinimumSize(960, 600)
        available = self.screen().availableGeometry()
        self.resize(min(1280, available.width() - 40), min(800, available.height() - 60))
        self.show_mode("operator")

    # -- modes -----------------------------------------------------------------------------------
    @property
    def mode(self):
        return "admin" if self.views.currentWidget() is self.admin else "operator"

    def choose_mode(self, mode):
        self.show_mode(mode)

    def show_mode(self, mode):
        self.views.setCurrentWidget(self.admin if mode == "admin" else self.operator)
        self.session.set_always_live(mode == "operator")
        self._place_overlay()

    # -- dialogs ---------------------------------------------------------------------------------
    def _block(self, blocked):
        """While a dialog is open only Stop and Noodrem keep working."""
        for view in (self.operator, self.admin):
            view.content.setEnabled(not blocked)
            view.modes.setEnabled(not blocked)

    def _place_overlay(self):
        if self.mode == "operator":
            self.overlay.color = QColor(6, 28, 31, 199)
            self.overlay.setGeometry(0, 0, self.width() - SIDE_WIDTH, self.height())
        else:
            self.overlay.color = QColor(0, 0, 0, 199)
            self.overlay.setGeometry(0, HEADER_HEIGHT, self.width(), self.height() - HEADER_HEIGHT)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_overlay()

    # -- closing ---------------------------------------------------------------------------------
    def closeEvent(self, event):
        if self.session.learning_busy and not self.close_confirmed:
            event.ignore()
            if not self.close_question:
                self._ask_close()
            return
        update = self.session.close()
        if update:
            QMessageBox.warning(self, "Motor inleren", update.message)
        event.accept()

    def _ask_close(self):
        def yes():
            self.close_confirmed = True
            self.close()

        def closed():
            self.close_question = None
        self.close_question = Question("Motor inleren", "De motor wordt nog ingeleerd. Stoppen en de app sluiten?",
                                       "Stoppen en sluiten", yes)
        self.close_question.closed.connect(closed)
        self.overlay.show_dialog(self.close_question)


def create_application():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setStyleSheet(style.STYLE)
    return app


def main(**stores):
    app = create_application()
    window = MainWindow(**stores)
    window.show()
    return app.exec()
