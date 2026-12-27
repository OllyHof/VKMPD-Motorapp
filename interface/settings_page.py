"""Admin pages for driver settings: Instellingen and Motorbeveiliging."""
from __future__ import annotations

from PySide6.QtWidgets import QBoxLayout, QButtonGroup, QGridLayout, QWidget

from app_logic import (LIMIT_SWITCH_MODES, POSITION_LIMIT_MODES, PROTECTION_FIELDS, SEPARATE, SYMMETRIC,
                       UNIT_SYMBOLS, UNLIMITED, exceeds, motion_maximums, poll_interval, speed_symbol,
                       switch_limit_mode)
from driver_settings import BY_ADDRESS
from interface import style
from interface.text import field_text, read_number
from interface.widgets import (Check, Combo, Entry, button, card, column, frame, label, labelled, line, row,
                               set_look)
from motor_controller import MotorController

PID_MODES = tuple(MotorController.PID_REGISTERS)
HOLDING, SWITCHES = 0x0078, 0x0080


class ChangeNote(QWidget):
    """'Gewijzigd, was ...' below a field that is not applied yet."""
    def __init__(self):
        super().__init__()
        self.label = label(size=12, color=style.CYAN)
        self.setLayout(column(self.label, spacing=0))
        self.hide()

    def show_change(self, changed, used):
        self.label.setText(f"Gewijzigd, was {used}" if used else "Gewijzigd")
        self.setVisible(changed)


class FieldEntry(Entry):
    """An input field that follows one value of session.fields."""
    def __init__(self, fields, key, unit=""):
        super().__init__(unit=unit)
        self.fields = fields
        self.note = ChangeNote()
        self.edited.connect(lambda text: fields.edit(self.key, text))
        fields.changed.connect(lambda key: self.show_value() if key == self.key else None)
        self.follow(key)

    def follow(self, key):
        self.key = key
        self.show_value()

    def show_value(self):
        self.set_text(self.fields.text.get(self.key, ""))
        changed = self.fields.is_changed(self.key)
        self.set_changed(changed)
        self.note.show_change(changed, self.fields.used.get(self.key, ""))


class FieldChoice(Combo):
    """A list that follows one value of session.fields."""
    def __init__(self, fields, key, items):
        super().__init__(items)
        self.fields, self.key = fields, key
        self.note = ChangeNote()
        self.textActivated.connect(lambda text: fields.edit(key, text))
        fields.changed.connect(lambda changed: self.show_value() if changed == key else None)
        self.show_value()

    def show_value(self):
        self.setCurrentIndex(self.findText(self.fields.text.get(self.key, "")))
        changed = self.fields.is_changed(self.key)
        set_look(self, "changed" if changed else "normal")
        self.note.show_change(changed, self.fields.used.get(self.key, ""))


def field(text, widget):
    return labelled(text, widget, widget.note)


class ApplyStrip(QWidget):
    """Counts the changes of a page and applies, reads back or stores them."""
    def __init__(self, session, keys):
        super().__init__()
        self.session, self.keys = session, keys
        self.count = label(size=15, weight=600)
        note = label("Na toepassen gelden ze tot de driver uitgaat, tenzij je ze opslaat.", 13,
                     color=style.MUTED, wrap=True)
        self.read_button = button("Lees uit driver", clicked=lambda: session.read_settings(keys()))
        self.apply_button = button("Toepassen", clicked=self.apply)
        self.save_button = button("Alles opslaan in driver", "main", session.save_all)
        strip = row(column(self.count, note, spacing=0), self.read_button, self.apply_button, self.save_button,
                    margins=(18, 12, 18, 12))
        strip.setStretch(0, 1)
        self.setLayout(column(frame("strip", strip), margins=(20, 0, 20, 18)))
        session.fields.changed.connect(lambda _key: self.refresh())
        self.refresh()

    def refresh(self):
        count = sum(self.session.fields.is_changed(key) for key in self.keys())
        self.count.setText("Geen wijzigingen" if not count else
                           f"{count} {'wijziging' if count == 1 else 'wijzigingen'} nog niet toegepast")

    def apply(self):
        self.apply_button.setFocus()  # finishes the field that is being typed in
        self.session.apply_settings(self.keys())


class SettingsPage(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.fields = session.fields
        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        self.cards = (self._motion(), self._pid(), self._position(), self._holding())
        self.columns = 0
        self.setLayout(column(self.grid, self._live(), None, spacing=14, margins=(20, 18, 20, 14)))
        self.footer = ApplyStrip(session, self.keys)
        self.fields.changed.connect(self._field_changed)
        session.changed.connect(self.refresh)
        self.fit(1080)
        self._show_limits()
        self._show_holding_note()
        self.refresh()

    def fit(self, width):
        """Two cards next to each other, or one in a small window."""
        columns = 2 if width >= 900 else 1
        if columns == self.columns:
            return
        self.columns = columns
        for index, item in enumerate(self.cards):
            self.grid.addWidget(item, index // columns, index % columns)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, columns - 1)
        self.live_row.setDirection(QBoxLayout.LeftToRight if columns == 2 else QBoxLayout.TopToBottom)

    def keys(self):
        """Every value on this page that counts as a change; hidden fields do not."""
        limits = {SYMMETRIC: ("limit",), SEPARATE: ("limit_plus", "limit_minus")}.get(
            self.fields.text["limit_mode"], ())
        return ("speed", "acceleration", "deceleration", "limit_mode", *limits, "pulses", HOLDING, SWITCHES,
                *((mode, index) for mode in PID_MODES for index in range(3)))

    # -- cards -----------------------------------------------------------------------------------
    def _motion(self):
        self.entries = {key: FieldEntry(self.fields, key) for key in ("speed", "acceleration", "deceleration")}
        for index, key in enumerate(("speed", "acceleration")):
            self.entries[key].committed.connect(lambda key=key, index=index: self._clamp(key, index))
        items = [column(field(text, self.entries[key]), None) for text, key in (
            ("Snelheid", "speed"), ("Versnelling", "acceleration"), ("Vertraging", "deceleration"))]
        self.maximum_note = label(size=13, color=style.MUTED, wrap=True)
        return card(label("Snelheid en versnelling", 17, 600), _even(items), self.maximum_note, None)

    def _clamp(self, key, index):
        maximum = motion_maximums(self.session.unit)[index]
        if exceeds(self.fields.text[key], maximum):
            self.fields.edit(key, field_text(maximum))
            self.session.say(f"Verlaagd naar het maximum: {field_text(maximum)}")

    def _pid(self):
        self.pid_mode = "Positieregeling"
        self.pid_buttons = QButtonGroup(self)
        items = []
        for mode in PID_MODES:
            item = button(mode, clicked=lambda mode=mode: self.show_pid(mode), height=40)
            item.setStyleSheet("font-size: 13px; padding: 0 4px;")
            item.setCheckable(True)
            item.setChecked(mode == self.pid_mode)
            self.pid_buttons.addButton(item)
            items.append(item)
        self.pid_entries = [FieldEntry(self.fields, (self.pid_mode, index)) for index in range(3)]
        self.pid_note = label(size=13, color=style.MUTED, wrap=True)
        self.show_pid(self.pid_mode)
        return card(label("PID-regeling", 17, 600), _even(items, 6),
                    _even([column(field(name, entry), None) for name, entry in zip("PID", self.pid_entries)]),
                    self.pid_note, None)

    def show_pid(self, mode):
        self.pid_mode = mode
        for index, entry in enumerate(self.pid_entries):
            entry.follow((mode, index))
        low, high = MotorController.PID_REGISTERS[mode][1][0]
        self.pid_note.setText(f"P van {field_text(low)} tot {field_text(high)}. I en D van 0,001 tot 1. "
                              "Wijzig voorzichtig, in kleine stappen.")

    def _position(self):
        self.limit_mode = FieldChoice(self.fields, "limit_mode", POSITION_LIMIT_MODES)
        self.limit_mode.textActivated.disconnect()
        self.limit_mode.textActivated.connect(self._change_limit_mode)
        self.limits = {key: FieldEntry(self.fields, key) for key in ("limit", "limit_plus", "limit_minus")}
        self.limit_boxes = {}
        for key, text in (("limit", "Grens vanaf nul (±)"), ("limit_plus", "Grens +"), ("limit_minus", "Grens −")):
            box = QWidget()
            box.setLayout(column(field(text, self.limits[key]), None, spacing=0))
            self.limit_boxes[key] = box
        self.pulses = FieldEntry(self.fields, "pulses")
        self.zero_button = button("Maak huidige positie nul", clicked=self.session.set_zero)
        self.zero_button.setStyleSheet("padding: 0 4px;")
        limits = _even(list(self.limit_boxes.values()))
        return card(label("Nulpunt en positielimiet", 17, 600),
                    _even([column(field("Positielimiet", self.limit_mode), None), limits]),
                    _even([column(field("Pulsen per omwenteling", self.pulses), None),
                           column(18, self.zero_button, None, spacing=4)]),
                    label("Kalibreer de pulsen vóór gebruik. Bij het verbinden wordt de huidige positie nul.", 13,
                          color=style.MUTED, wrap=True), None)

    def _change_limit_mode(self, mode):
        text = self.fields.text
        texts = switch_limit_mode(text["limit_mode"], mode, text["limit"], text["limit_plus"], text["limit_minus"])
        for key, value in zip(("limit", "limit_plus", "limit_minus"), texts):
            self.fields.edit(key, value)
        self.fields.edit("limit_mode", mode)

    def _show_limits(self):
        mode = self.fields.text["limit_mode"]
        for key, box in self.limit_boxes.items():
            box.setVisible(mode != UNLIMITED and (key == "limit") == (mode == SYMMETRIC))

    def _holding(self):
        self.holding = FieldEntry(self.fields, HOLDING, "A")
        self.switches = FieldChoice(self.fields, SWITCHES, LIMIT_SWITCH_MODES)
        self.holding_note = label(size=13, color=style.MUTED, wrap=True)
        return card(label("Vasthouden en eindschakelaars", 17, 600), field("Houdstroom", self.holding),
                    field("Eindschakelaars", self.switches), self.holding_note, None)

    def _show_holding_note(self):
        try:
            half = f", hier {read_number(self.fields.used.get(0x006A, ''), '') / 2:.2f} A".replace(".", ",")
        except ValueError:
            half = ""
        self.holding_note.setText(f"Houd de houdstroom onder de helft van de nominale stroom{half}.")

    def _live(self):
        session = self.session
        self.live = Check("Live positie en grafiek verversen")
        self.live.setChecked(session.live)
        self.live.toggled.connect(session.set_live)
        self.interval = Entry(str(session.interval), "ms", height=38)
        self.interval.setFixedWidth(120)
        self.interval.committed.connect(self._set_interval)
        self.alarm = Check("Alarm bij driverfout onderdrukken")
        self.alarm.clicked.connect(session.set_alarm)
        self.unit = Combo(tuple(UNIT_SYMBOLS))
        self.unit.setFixedWidth(130)
        self.unit.textActivated.connect(session.set_unit)
        self.live_row = row(self.live, labelled("Interval", self.interval), self.alarm, None,
                            labelled("Weergave-eenheid", self.unit), spacing=24, margins=(20, 10, 20, 12))
        return frame("card", self.live_row)

    def _set_interval(self):
        self.session.set_interval(poll_interval(self.interval.text()))
        self.interval.set_text(str(self.session.interval))

    # -- following the session -------------------------------------------------------------------
    def _field_changed(self, key):
        if key == "limit_mode":
            self._show_limits()
        elif key == 0x006A:
            self._show_holding_note()

    def refresh(self):
        unit = self.session.unit
        symbol = UNIT_SYMBOLS[unit]
        self.alarm.setChecked(self.session.alarm_off)
        self.unit.setCurrentText(unit)
        self.entries["speed"].unit.setText(speed_symbol(unit))
        for key in ("acceleration", "deceleration"):
            self.entries[key].unit.setText(f"{symbol}/s²")
        for entry in self.limits.values():
            entry.unit.setText(symbol)
        speed, acceleration = motion_maximums(unit)
        self.maximum_note.setText(f"De app verlaagt te hoge waarden naar het maximum: {field_text(speed)} "
                                  f"{speed_symbol(unit)} en {field_text(acceleration)} {symbol}/s².")


class ProtectionPage(QWidget):
    NOTES = {
        0x006A: "Staat op het typeplaatje. Voor de 57BSA79-36-01 is dat 4,80 A.",
        0x006B: "Meer stroom krijgt de motor niet, ook niet bij zware belasting.",
        0x006C: "Bepaalt hoe hard de motor kan remmen.",
        0x008E: "De motor stopt als de as zo lang vastzit. 0 is uit.",
        0x0095: "De motor stopt als de driver zo lang niets van de app hoort. 0 is uit.",
    }

    def __init__(self, session):
        super().__init__()
        self.entries = {}
        rows = []
        for address, name in PROTECTION_FIELDS:
            entry = FieldEntry(session.fields, address, BY_ADDRESS[address].unit)
            entry.setFixedWidth(190)
            entry.edit.setAccessibleName(name)
            self.entries[address] = entry
            text = column(None, label(name.split(" (")[0], 16, 600, wrap=True),
                          label(self.NOTES[address], color=style.MUTED, wrap=True), None, spacing=1)
            item = row(text, labelled("Waarde", entry, entry.note), spacing=24, margins=(0, 10, 0, 10))
            item.setStretch(0, 1)
            rows += [line(), item]
        body = card(label("Motorbeveiliging", 17, 600),
                    label("Deze waarden beschermen de motor en de driver tegen schade.", color=style.MUTED, wrap=True),
                    8, *rows, spacing=0)
        self.setLayout(column(body, None, margins=(20, 18, 20, 14)))
        self.footer = ApplyStrip(session, lambda: tuple(self.entries))


def _even(items, spacing=14):
    """A row in which every item gets the same width."""
    layout = row(*items, spacing=spacing)
    for index in range(len(items)):
        layout.setStretch(index, 1)
    return layout
