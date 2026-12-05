"""Dialog „Repository-Verbindung“: zentralen Diagrammspeicher (PostgreSQL) einrichten.

Das Profil liegt in den Programmeinstellungen (QSettings, Schlüssel `repository/…`),
das Passwort im keyring unter einem eigenen Eintrag – beides getrennt von den
Verbindungen zum Einlesen. „Neues Repository anlegen“ legt eine **neue** Datenbank an
und bricht ab, wenn es den Namen schon gibt (PROJEKT.md, Abschnitt 13).
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from erd_editor.persistence import credentials
from erd_editor.persistence.repository import (
    DEFAULT_DATABASE,
    DEFAULT_PORT,
    DiagramInfo,
    NotARepositoryError,
    Repository,
    RepositoryError,
    RepositoryProfile,
    create_repository,
)
from erd_editor.ui.toolbar import app_settings

Opener = Callable[[RepositoryProfile, str | None], Repository]
Creator = Callable[[RepositoryProfile, str | None], None]

ERROR_STYLE = "color:#B42318"
OK_STYLE = "color:#067647"


# ---------------------------------------------------------------------- Einstellungen


def load_repository_profile() -> RepositoryProfile | None:
    """Gespeichertes Repository-Profil oder None, wenn noch keins eingerichtet ist."""
    settings = app_settings()
    user = settings.value("repository/user", "", str)
    if not user:
        return None
    port = settings.value("repository/port", 0, int)
    return RepositoryProfile(
        host=settings.value("repository/host", "localhost", str),
        port=port or None,
        user=user,
        database=settings.value("repository/database", DEFAULT_DATABASE, str),
    )


def save_repository_profile(profile: RepositoryProfile) -> None:
    settings = app_settings()
    settings.setValue("repository/host", profile.host)
    settings.setValue("repository/port", profile.port or 0)
    settings.setValue("repository/user", profile.user)
    settings.setValue("repository/database", profile.database)
    settings.sync()


def clear_repository_profile() -> None:
    settings = app_settings()
    settings.remove("repository")
    settings.sync()


# ---------------------------------------------------------------------- Dialog


class RepositoryDialog(QDialog):
    def __init__(
        self,
        profile: RepositoryProfile | None = None,
        opener: Opener = Repository.open,
        creator: Creator = create_repository,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Repository-Verbindung")
        self.setMinimumWidth(480)
        self._opener = opener
        self._creator = creator
        self._had_profile = profile is not None
        self._initial = profile
        profile = profile or RepositoryProfile(user="postgres")

        intro = QLabel(
            "Diagramme zentral in einer PostgreSQL-Datenbank speichern. Jedes Diagramm gehört "
            "dem Benutzer, der es angelegt hat; alle anderen mit Zugriff können es lesen."
        )
        intro.setWordWrap(True)

        self.host = QLineEdit(profile.host)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(profile.port or DEFAULT_PORT)
        self.user = QLineEdit(profile.user)
        self.password = QLineEdit((credentials.get_repository_password(profile) or "") if self._had_profile else "")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.save_password = QCheckBox(f"Passwort {credentials.store_location()} speichern")
        self.save_password.setChecked(True)
        self.database = QLineEdit(profile.database)

        form = QFormLayout()
        host_row = QHBoxLayout()
        host_row.addWidget(self.host, 1)
        host_row.addWidget(QLabel("Port:"))
        host_row.addWidget(self.port)
        form.addRow("Server:", host_row)
        form.addRow("Benutzer:", self.user)
        form.addRow("Passwort:", self.password)
        form.addRow("", self.save_password)
        form.addRow("Datenbank:", self.database)
        box = QGroupBox("Verbindung (PostgreSQL)")
        box.setLayout(form)

        self.test_button = QPushButton("Verbindung testen")
        self.test_button.clicked.connect(self.test_connection)
        self.create_button = QPushButton("Neues Repository anlegen …")
        self.create_button.setToolTip(
            "Legt die Datenbank neu an – nur wenn es den Namen auf dem Server noch nicht gibt.\n"
            "Der Benutzer braucht dafür das Recht CREATEDB."
        )
        self.create_button.clicked.connect(self.create_new)
        actions = QHBoxLayout()
        actions.addWidget(self.test_button)
        actions.addWidget(self.create_button)
        actions.addStretch(1)

        self.status = QLabel("")
        self.status.setWordWrap(True)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Übernehmen")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        self.remove_button = self.buttons.addButton("Verbindung entfernen", QDialogButtonBox.ButtonRole.DestructiveRole)
        self.remove_button.setToolTip("Repository-Verbindung und gespeichertes Passwort aus diesem Programm entfernen.\n"
                                      "Die Datenbank selbst bleibt unverändert.")
        self.remove_button.setVisible(self._had_profile)
        self.remove_button.clicked.connect(self.remove)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.removed = False

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(box)
        layout.addLayout(actions)
        layout.addWidget(self.status)
        layout.addWidget(self.buttons)

        for field in (self.host, self.user, self.database):
            field.textChanged.connect(self._update_ok)
        self._update_ok()

    # ------------------------------------------------------------------ Profil

    def profile(self) -> RepositoryProfile:
        port = self.port.value()
        return RepositoryProfile(
            host=self.host.text().strip(),
            port=None if port == DEFAULT_PORT else port,
            user=self.user.text().strip(),
            database=self.database.text().strip(),
        )

    def _update_ok(self, *_args) -> None:
        complete = all(f.text().strip() for f in (self.host, self.user, self.database))
        for button in (self.buttons.button(QDialogButtonBox.StandardButton.Ok), self.test_button, self.create_button):
            button.setEnabled(complete)

    def _show(self, text: str, ok: bool) -> None:
        self.status.setText(f"<span style='{OK_STYLE if ok else ERROR_STYLE}'>{text}</span>")

    # ------------------------------------------------------------------ Aktionen

    def test_connection(self) -> bool:
        """Verbinden und Kennung prüfen; True, wenn es ein Repository ist."""
        return self._check() == "ok"

    def _check(self) -> str:
        """Wie `test_connection`, mit Ergebnis "ok", "not_repository" oder "error" (z. B. Server aus)."""
        try:
            with self._opener(self.profile(), self.password.text()) as repo:
                count = len(repo.list_diagrams())
                user = repo.user
        except NotARepositoryError as exc:
            self._show(f"{exc}. Mit „Neues Repository anlegen …“ eine eigene Datenbank dafür anlegen.", False)
            return "not_repository"
        except RepositoryError as exc:
            self._show(f"Fehler: {exc}", False)
            return "error"
        self._show(f"Verbunden als {user} – {count} Diagramm(e) im Repository.", True)
        return "ok"

    def create_new(self) -> bool:
        profile = self.profile()
        answer = QMessageBox.question(
            self,
            "Neues Repository anlegen",
            f"Auf {profile.host} die neue Datenbank „{profile.database}“ als Repository anlegen?\n\n"
            "Gibt es eine Datenbank mit diesem Namen schon, wird abgebrochen – "
            "eine bestehende Datenbank wird nie verändert.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        try:
            self._creator(profile, self.password.text())
        except RepositoryError as exc:
            self._show(f"Fehler: {exc}", False)
            return False
        self._show(
            f"Repository „{profile.database}“ angelegt. Andere Benutzer gibt der Admin frei mit: "
            f"GRANT CONNECT ON DATABASE {profile.database} TO …;",
            True,
        )
        return True

    def accept(self) -> None:
        """Profil merken; Passwort speichern oder – ohne Häkchen – aus dem Tresor nehmen.

        Vorher wird geprüft: eine Datenbank ohne Repository-Kennung wird nicht übernommen;
        ist der Server nicht erreichbar, entscheidet der Benutzer.
        """
        profile = self.profile()
        result = self._check()
        if result == "not_repository":
            QMessageBox.warning(
                self, "Kein Repository",
                f"„{profile.database}“ ist keine Repository-Datenbank und wird nicht übernommen.\n\n"
                "Bitte eine vorhandene Repository-Datenbank angeben oder mit "
                "„Neues Repository anlegen …“ eine neue anlegen.")
            return
        if result == "error":
            answer = QMessageBox.question(
                self, "Repository nicht geprüft",
                "Die Verbindung konnte nicht geprüft werden (siehe Meldung im Dialog).\n\n"
                "Einstellungen trotzdem übernehmen?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        if self._initial is not None and self._initial != profile:
            credentials.delete_repository_password(self._initial)  # kein verwaister Eintrag im Tresor
        save_repository_profile(profile)
        if self.save_password.isChecked() and self.password.text():
            if not credentials.set_repository_password(profile, self.password.text()):
                QMessageBox.warning(
                    self, "Passwort nicht gespeichert",
                    f"Es steht kein {credentials.store_name()} zur Verfügung. "
                    "Das Passwort wird beim nächsten Zugriff abgefragt.",
                )
        else:
            credentials.delete_repository_password(profile)
        super().accept()

    def remove(self) -> None:
        old = load_repository_profile()
        if old is not None:
            credentials.delete_repository_password(old)
        clear_repository_profile()
        self.removed = True
        super().accept()


# ---------------------------------------------------------------------- Öffnen


class RepositoryOpenDialog(QDialog):
    """Diagramme im Repository auflisten; fremde sind als „nur lesen“ gekennzeichnet."""

    COLUMNS = ("Name", "Owner", "Geändert", "Version")

    def __init__(self, diagrams: list[DiagramInfo], user: str, location: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Aus Repository öffnen")
        self.resize(620, 400)
        self._user = user

        info = QLabel(f"Repository {location} – angemeldet als <b>{user}</b>. "
                      "Diagramme anderer Benutzer öffnen sich schreibgeschützt.")
        info.setWordWrap(True)
        self.only_mine = QCheckBox("Nur meine Diagramme")
        self.only_mine.toggled.connect(self._filter)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(self.COLUMNS)
        self.tree.setRootIsDecorated(False)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        for d in diagrams:
            changed = d.changed_at.astimezone().strftime("%d.%m.%Y %H:%M")
            owner = d.owner if d.editable_by(user) else f"{d.owner} (nur lesen)"
            item = QTreeWidgetItem([d.name, owner, changed, str(d.version)])
            item.setData(0, Qt.ItemDataRole.UserRole, d)
            if not d.editable_by(user):
                for column in range(len(self.COLUMNS)):
                    item.setForeground(column, QColor("#667085"))
            self.tree.addTopLevelItem(item)
        for column in range(len(self.COLUMNS)):
            self.tree.resizeColumnToContents(column)
        self.tree.itemSelectionChanged.connect(self._update_ok)
        self.tree.itemDoubleClicked.connect(lambda *_: self.accept() if self.selected() else None)

        self.empty = QLabel("Das Repository enthält noch keine Diagramme.")
        self.empty.setVisible(not diagrams)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Open).setText("Öffnen")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(info)
        layout.addWidget(self.only_mine)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.empty)
        layout.addWidget(self.buttons)
        if diagrams:
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self._update_ok()

    def _filter(self, only_mine: bool) -> None:
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            item.setHidden(only_mine and not item.data(0, Qt.ItemDataRole.UserRole).editable_by(self._user))
        self._update_ok()

    def selected(self) -> DiagramInfo | None:
        items = [i for i in self.tree.selectedItems() if not i.isHidden()]
        return items[0].data(0, Qt.ItemDataRole.UserRole) if items else None

    def _update_ok(self, *_args) -> None:
        self.buttons.button(QDialogButtonBox.StandardButton.Open).setEnabled(self.selected() is not None)


class NameTakenDialog(QDialog):
    """Name beim „Speichern unter“ schon vergeben: überschreiben oder Namen gleich hier ändern.

    Das Textfeld ist mit dem vergebenen Namen vorbelegt. Steht dort ein Name, unter dem der
    Benutzer schon ein Diagramm hat, heißt die Schaltfläche „Überschreiben“, sonst
    „Speichern“. `own` ordnet den eigenen Diagrammnamen ihr Änderungsdatum zu.
    """

    def __init__(self, name: str, own: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Name schon vergeben")
        self._own = own
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.name_edit = QLineEdit(name)
        self.name_edit.selectAll()
        self.name_edit.textChanged.connect(self._update)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.hint)
        form = QFormLayout()
        form.addRow("Name des Diagramms:", self.name_edit)
        layout.addLayout(form)
        layout.addWidget(self.buttons)
        self.resize(460, self.sizeHint().height())
        self._update()

    def name(self) -> str:
        return self.name_edit.text().strip()

    def overwrites(self) -> bool:
        return self.name() in self._own

    def _update(self, *_args) -> None:
        name = self.name()
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(bool(name))
        if self.overwrites():
            ok.setText("Überschreiben")
            self.hint.setText(f"Du hast schon ein Diagramm „{name}“ im Repository (geändert {self._own[name]}). "
                              "Überschreiben oder einen anderen Namen eingeben:")
        else:
            ok.setText("Speichern")
            self.hint.setText("Unter diesem Namen hast du noch kein Diagramm – es wird neu angelegt."
                              if name else "Bitte einen Namen eingeben.")
