"""Admin page: connection and raw Modbus registers."""
from __future__ import annotations

from PySide6.QtWidgets import QWidget

from app_logic import parse_register
from interface import style
from interface.widgets import Combo, Entry, button, card, column, label, labelled, row
from motor_controller import MotorController


class ConnectionPage(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.setLayout(column(self._connection(), self._registers(), None, spacing=14, margins=(20, 18, 20, 18)))
        session.connected.connect(self._connected)
        session.changed.connect(self.refresh)
        self.refresh_ports()
        self.refresh()

    # -- connection ------------------------------------------------------------------------------
    def _connection(self):
        self.port = Combo(editable=True)
        self.port.opening.connect(self.refresh_ports)
        self.baudrate = Combo(("9600", "19200", "115200"))
        self.parity = Combo(("E", "N"))
        self.address = Entry("1")
        fields = row(*(labelled(text, widget) for text, widget in (
            ("COM-poort", self.port), ("Baudrate", self.baudrate),
            ("Parity", self.parity), ("Slave-adres", self.address))), spacing=14)
        for index in range(4):
            fields.setStretch(index, 1)
        self.connect_button = button("Verbinden", "main", self.connect_driver)
        self.scan_button = button("Driver zoeken", clicked=self.session.scan)
        self.disconnect_button = button("Verbreken", clicked=self.session.disconnect_driver)
        return card(label("Verbinding", 17, 600), fields,
                    row(self.connect_button, self.scan_button, self.disconnect_button, None), spacing=14)

    def refresh_ports(self):
        """List the COM ports without probing them; a typed port name stays."""
        try:
            ports = MotorController.available_ports()
        except Exception as exc:
            self.session.say(f"COM-poorten ophalen mislukt: {exc}")
            return
        current = self.port.currentText()
        self.port.clear()
        self.port.addItems(ports)
        self.port.setEditText(current or (ports[0] if ports else ""))

    def connect_driver(self):
        port = self.port.currentText().strip()
        if not port:
            self.session.notice.emit("Verbinding", "Kies of typ eerst een COM-poort.")
            return
        self.session.connect_driver(port, int(self.baudrate.currentText()), self.parity.currentText(),
                                    self.address.text())

    def _connected(self, port, baudrate, parity, address):
        self.port.setEditText(port)
        self.baudrate.setCurrentText(str(baudrate))
        self.parity.setCurrentText(parity)
        self.address.set_text(str(address))

    def refresh(self):
        link = self.session.link
        self.connect_button.setVisible(link != "on")
        self.disconnect_button.setVisible(link == "on")
        for widget in (self.connect_button, self.scan_button):
            widget.setEnabled(link != "connecting")

    # -- registers -------------------------------------------------------------------------------
    def _registers(self):
        self.register, self.value = Entry(), Entry()
        fields = row(labelled("Registeradres", self.register), labelled("Waarde (0–65535)", self.value),
                     column(None, button("Lees", clicked=self.read_register)),
                     column(None, button("Verstuur", clicked=self.write_register)), spacing=14)
        fields.setStretch(0, 1)
        fields.setStretch(1, 1)
        self.result = label("Adres en waarde mogen decimaal zijn, of hex met 0x ervoor.", 15, wrap=True)
        return card(label("Modbus-registers", 17, 600),
                    label("Een register schrijven kan de motor laten bewegen of driverinstellingen veranderen.",
                          color=style.MUTED, wrap=True), fields, self.result, spacing=8)

    def read_register(self):
        title = "Register uitlezen"
        try:
            register = parse_register(self.register.text(), "Registeradres")
        except ValueError as exc:
            self.session.notice.emit(title, str(exc))
            return
        controller = self.session.controller
        self.session.run(lambda: controller.read_register(register), lambda value: self.result.setText(
            f"Register 0x{register:04X}: {value} decimaal, 0x{value:04X} hex"), title)

    def write_register(self):
        title = "Register schrijven"
        try:
            register = parse_register(self.register.text(), "Registeradres")
            value = parse_register(self.value.text(), "Waarde")
        except ValueError as exc:
            self.session.notice.emit(title, str(exc))
            return
        controller = self.session.controller

        def done(_result):
            self.result.setText(f"Register 0x{register:04X} geschreven: {value} decimaal, 0x{value:04X} hex")
            self.session.register_written(register, value)
        self.session.run(lambda: controller.write_register(register, value), done, title)
