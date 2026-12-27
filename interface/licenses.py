"""The licences of the libraries in this app, readable inside the app."""
from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from PySide6.QtCore import qVersion
from PySide6.QtWidgets import QPlainTextEdit

import PySide6
from interface.overlay import Dialog
from interface.widgets import Combo, labelled

FOLDER = Path(__file__).resolve().parents[1] / "licenses"
FILES = {"Qt en Qt for Python": "Qt.txt", "LGPLv3": "LGPL-3.0.txt", "GPLv3": "GPL-3.0.txt",
         "Python": "Python.txt", "pySerial": "pyserial.txt"}


def versions():
    try:
        serial = version("pyserial")
    except PackageNotFoundError:
        serial = ""
    return f"Qt {qVersion()}, Qt for Python {PySide6.__version__}" + (f", pySerial {serial}" if serial else "")


class LicensesDialog(Dialog):
    def __init__(self):
        super().__init__("Licenties", width=760)
        self.choice = Combo(tuple(FILES))
        self.choice.currentTextChanged.connect(self.show_license)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFixedHeight(290)
        self.body.addLayout(labelled("Onderdeel", self.choice))
        self.body.addWidget(self.view)
        self.add_buttons(None, "Sluiten")
        self.show_license(self.choice.currentText())

    @property
    def text(self):
        return self.view.toPlainText()

    def show_license(self, name):
        text = (FOLDER / FILES[name]).read_text(encoding="utf-8")
        self.view.setPlainText(f"{versions()}\n\n{text}" if name == next(iter(FILES)) else text)
