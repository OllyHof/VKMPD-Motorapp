"""Admin page: store settings in the driver, and back-ups on this pc."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QFileDialog, QHeaderView, QTableWidget, QTableWidgetItem, QWidget

import driver_tasks
from driver_settings import parse_backup
from interface import style
from interface.overlay import Dialog, Question
from interface.session import PARTLY_APPLIED
from interface.widgets import Entry, button, card, column, label, labelled, line, row

MONTHS = ("januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
          "november", "december")
FILES = "Back-up (*.json)"


def dutch_date(created):
    try:
        moment = datetime.fromisoformat(created)
    except ValueError:
        return created[:40]  # an imported file may contain anything
    return f"{moment.day} {MONTHS[moment.month - 1]} {moment.year}, {moment:%H:%M}"


def backup_name(backup):
    return backup["name"] or backup["device"]


class RestoreDialog(Dialog):
    """Shows what a restore changes before anything is written."""
    def __init__(self, backup, changes, skipped, accept):
        super().__init__("Back-up terugzetten", accept, width=820)
        count = f"{len(changes)} instelling{'' if len(changes) == 1 else 'en'}"
        self.text = (f"{backup_name(backup)}: {count} {'wordt' if len(changes) == 1 else 'worden'} gewijzigd en "
                     "blijvend in de driver opgeslagen." if changes else "Er is niets om terug te zetten.")
        self.table = QTableWidget(len(changes) + len(skipped), 4)
        self.table.setHorizontalHeaderLabels(["Instelling", "Nu", "Back-up", "Opmerking"])
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        for index, width in enumerate((230, 95, 95)):
            self.table.setColumnWidth(index, width)
        rows = [(*change, "") for change in changes]
        rows += [(setting, now, new, f"Niet gewijzigd: {reason}") for setting, now, new, reason in skipped]
        for index, (setting, now, new, note) in enumerate(rows):
            texts = (setting.name, "onbekend" if now is None else setting.text(now), setting.text(new), note)
            for place, text in enumerate(texts):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if note:
                    item.setForeground(QColor(style.MUTED))
                self.table.setItem(index, place, item)
        self.table.setFixedHeight(min(270, 42 + 30 * len(rows)))
        self.body.addWidget(label(self.text, 15, color=style.WHITE, wrap=True))
        self.body.addWidget(self.table)
        if changes:
            self.add_buttons("Terugzetten")
        else:
            self.add_buttons(None, "Sluiten")


class BackupPage(QWidget):
    def __init__(self, session, store, show_dialog):
        super().__init__()
        self.session, self.store, self.show_dialog = session, store, show_dialog
        self.backups, self.rows = {}, {}
        self.save_button = button("Alles opslaan in driver", clicked=session.save_all)
        text = column(label("In de driver", 17, 600),
                      label("Wijzigingen gelden tot de driver uitgaat, tenzij je ze opslaat.", color=style.MUTED,
                            wrap=True), spacing=2)
        in_driver = row(text, self.save_button)
        in_driver.setStretch(0, 1)

        self.name = Entry()
        self.name.edit.returnPressed.connect(self.make)
        self.make_button = button("Back-up maken", "main", self.make)
        self.import_button = button("Importeren…", clicked=self.import_file)
        new = row(labelled("Naam (optioneel)", self.name), column(None, self.make_button),
                  column(None, self.import_button))
        new.setStretch(0, 1)
        self.list = column(spacing=0)
        self.setLayout(column(
            card(in_driver),
            card(label("Back-ups op deze pc", 17, 600),
                 label("Ze staan in het Windows-register van jouw account, zonder losse bestanden. "
                       "Exporteer er een voor een andere pc.", color=style.MUTED, wrap=True),
                 new, 4, self.list, line(),
                 label("Bij terugzetten zie je eerst welke waarden veranderen. Pas daarna schrijft de app iets.", 13,
                       color=style.MUTED, wrap=True)),
            None, spacing=14, margins=(20, 18, 20, 18)))
        self.refresh()

    # -- the list --------------------------------------------------------------------------------
    def refresh(self):
        note = "Er zijn nog geen back-ups."
        try:
            self.backups = self.store.load()
        except OSError as exc:
            self.backups, note = {}, f"Back-ups laden mislukt: {exc}"
        while self.list.count():
            widget = self.list.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.rows = {key: self._row(key, backup) for key, backup in self.backups.items()}
        for widget in self.rows.values():
            self.list.addWidget(widget)
        if not self.rows:
            empty = label(note, 15, wrap=True)
            empty.setMinimumHeight(60)
            self.list.addWidget(empty)

    def _row(self, key, backup):
        widget = QWidget()
        widget.buttons = [button(text, kind, lambda action=action: action(key, backup)) for text, kind, action in (
            ("Terugzetten…", "plain", self.restore), ("Exporteren…", "plain", self.export_file),
            ("Verwijderen", "quiet", self.delete))]
        text = column(None, label(backup_name(backup), 16, 600, wrap=True),
                      label(dutch_date(backup["created"]), color=style.MUTED), None, spacing=1)
        content = row(text, *widget.buttons, spacing=8)
        content.setStretch(0, 1)
        widget.setLayout(column(line(), content, spacing=0))
        widget.setMinimumHeight(76)
        return widget

    def _add(self, title, backup):
        try:
            self.store.add(backup)
        except OSError as exc:
            self.session.notice.emit(title, str(exc))
            return False
        self.refresh()
        return True

    # -- actions ---------------------------------------------------------------------------------
    def make(self):
        title, name = "Back-up maken", self.name.text().strip()
        if self.session.learning_blocks(title):
            return

        def done(result):
            backup, refused = result
            if self._add(title, backup):
                self.name.set_text("")
                note = f", {len(refused)} niet uitleesbaar" if refused else ""
                self.session.say(f"Back-up gemaakt met {len(backup['values'])} instellingen{note}")
        controller = self.session.controller
        self.session.run(lambda: driver_tasks.create_backup(controller, name), done, title,
                         interrupted="De back-up is niet gemaakt, omdat je de motor stopte. Probeer het opnieuw.")

    def restore(self, _key, backup):
        title, session, unit = "Back-up terugzetten", self.session, self.session.unit
        if session.learning_blocks(title):
            return

        def compared(result):
            changes, skipped = result
            if not changes and not skipped:
                session.notice.emit(title, "De driver heeft al precies deze instellingen.")
                return

            def write():
                session.run(lambda: driver_tasks.restore(session.controller, changes, unit),
                            lambda restored: self._restored(title, restored, changes), failed=failed)
            self.show_dialog(RestoreDialog(backup, changes, skipped, write))

        def failed(exc):
            session.show_error(title, exc, PARTLY_APPLIED)
            session.reload_settings()  # A part may have been written.
        session.run(lambda: driver_tasks.prepare_restore(session.controller, backup), compared, title)

    def _restored(self, title, restored, changes):
        self.session.settings_replaced(restored.alarm)
        if restored.failed:
            names = "\n".join(f"• {setting.name} (0x{setting.address:04X})" for setting in restored.failed)
            self.session.notice.emit(title, f"De driver heeft deze instellingen niet overgenomen:\n{names}\n\n"
                                     "Er is niets blijvend opgeslagen. De overige instellingen gelden tot de driver "
                                     "opnieuw start.")
        elif restored.refused:
            groups = dict.fromkeys(setting.group for setting, _now, _new in changes)
            self.session.notice.emit(title, "De back-up is teruggezet.\n\n"
                                     + driver_tasks.not_stored_text(groups, restored.refused))
        else:
            self.session.say(f"Back-up teruggezet en opgeslagen in de driver, {len(changes)} gewijzigd")

    def delete(self, key, backup):
        title = "Back-up verwijderen"

        def yes():
            try:
                self.store.delete(key)
            except OSError as exc:
                self.session.notice.emit(title, str(exc))
            self.refresh()
        self.show_dialog(Question(title, f"“{backup_name(backup)}” van {dutch_date(backup['created'])} definitief "
                                  "verwijderen?", "Verwijderen", yes))

    # -- files -----------------------------------------------------------------------------------
    def _may_open_window(self, title):
        """A Windows file window covers Stop, so it only opens while the motor stands still."""
        if self.session.learning_blocks(title):
            return False
        if self.session.moving:
            self.session.notice.emit(title, "Wacht tot de motor stilstaat, of druk eerst op Stop.")
            return False
        return True

    def export_file(self, _key, backup):
        title = "Back-up exporteren"
        if not self._may_open_window(title):
            return
        path, _filter = QFileDialog.getSaveFileName(self, title, f"driver-{backup['created'][:10]}.json", FILES)
        if path:
            try:
                Path(path).write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")
                self.session.say(f"Back-up geëxporteerd naar {path}")
            except OSError as exc:
                self.session.notice.emit(title, str(exc))

    def import_file(self):
        title = "Back-up importeren"
        if not self._may_open_window(title):
            return
        path, _filter = QFileDialog.getOpenFileName(self, title, "", FILES)
        if path:
            try:
                backup = parse_backup(Path(path).read_text(encoding="utf-8-sig"))
            except UnicodeDecodeError:
                self.session.notice.emit(title, "Dit is geen geldige back-up.")
            except (OSError, ValueError) as exc:
                self.session.notice.emit(title, str(exc))
            else:
                if self._add(title, backup):
                    self.session.say("Back-up geïmporteerd, klik op Terugzetten… om hem te gebruiken")
