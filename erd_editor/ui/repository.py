"""Datei → „Aus Repository öffnen …“, „Im Repository speichern“, „… speichern unter …“.

Als Mixin für `MainWindow`. Erwartet `document`, `path`, `undo_stack`, `named_actions`,
`show_document()`, `store_view_state()`, `_confirm_discard()`, `_update_title()`,
`repository_settings_dialog()`.

Ein aus dem Repository geöffnetes Diagramm merkt sich seine Herkunft (`repo_source`);
„Speichern“ (Strg+S) schreibt dann ins Repository zurück. Diagramme anderer Benutzer
sind schreibgeschützt: Überschreiben geht nicht, „Speichern unter“ legt eine eigene Kopie
an. Jede Aktion öffnet eine eigene Verbindung und schließt sie wieder.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import QDialog, QInputDialog, QLineEdit, QMessageBox

from erd_editor.persistence import credentials
from erd_editor.persistence.document import FILE_SUFFIX, DocumentError
from erd_editor.persistence.repository import (
    ConflictError,
    DiagramInfo,
    DiagramNotFoundError,
    NameTakenError,
    Repository,
    RepositoryError,
    RepositoryProfile,
)
from erd_editor.ui import recent
from erd_editor.ui.repository_dialog import RepositoryOpenDialog, load_repository_profile
from erd_editor.ui.toolbar import app_settings


@dataclass(frozen=True)
class RepositorySource:
    """Herkunft des angezeigten Diagramms im Repository."""

    profile: RepositoryProfile
    info: DiagramInfo
    user: str

    @property
    def editable(self) -> bool:
        return self.info.editable_by(self.user)

    @property
    def title(self) -> str:
        return f"{self.info.name} (Repository{'' if self.editable else ', schreibgeschützt'})"


FEATURE_KEY = "features/repository"  # bewusst nicht unter repository/ (das löscht „Verbindung entfernen“)
REPOSITORY_ACTIONS = ("open_repository", "save_repository", "save_repository_as", "repository_settings")


def repository_feature_enabled() -> bool:
    """Schalter Einstellungen → „Repository-Funktionen anzeigen“ (Standard: an)."""
    return app_settings().value(FEATURE_KEY, True, bool)


class RepositoryMixin:
    repo_source: RepositorySource | None = None
    repository_opener = staticmethod(Repository.open)  # in Tests austauschbar

    # ------------------------------------------------------------------ Schalter

    def set_repository_feature(self, enabled: bool) -> None:
        settings = app_settings()
        settings.setValue(FEATURE_KEY, enabled)
        settings.sync()
        self._apply_repository_feature()
        self.statusBar().showMessage(f"Repository-Funktionen {'angezeigt' if enabled else 'ausgeblendet'}", 5000)

    def _apply_repository_feature(self) -> None:
        """Menüpunkte ein-/ausblenden. Ein schon geöffnetes Repository-Diagramm bleibt daran gebunden."""
        enabled = repository_feature_enabled()
        actions = getattr(self, "named_actions", {})
        toggle = actions.get("repository_feature")
        if toggle is not None and toggle.isChecked() != enabled:
            toggle.blockSignals(True)
            toggle.setChecked(enabled)
            toggle.blockSignals(False)
        for name in REPOSITORY_ACTIONS:
            if name in actions:
                actions[name].setVisible(enabled)
        separator = getattr(self, "repository_separator", None)
        if separator is not None:
            separator.setVisible(enabled)
        if hasattr(self, "_update_start_page"):
            self._update_start_page()

    # ------------------------------------------------------------------ Zugang

    def _repository_password(self, profile: RepositoryProfile) -> tuple[bool, str | None]:
        """(ok, Passwort) aus dem keyring oder per Abfrage; ok=False bei Abbruch."""
        stored = credentials.get_repository_password(profile)
        if stored is not None:
            return True, stored
        password, ok = QInputDialog.getText(self, "Repository-Passwort", f"Passwort für {profile.label}:",
                                            QLineEdit.EchoMode.Password)
        return ok, password

    def _repository_profile(self) -> RepositoryProfile | None:
        """Eingerichtetes Profil; fehlt es, wird angeboten, es jetzt einzurichten."""
        profile = load_repository_profile()
        if profile is not None:
            return profile
        answer = QMessageBox.question(self, "Kein Repository eingerichtet",
                                      "Es ist noch keine Repository-Verbindung eingerichtet. Jetzt einrichten?")
        if answer != QMessageBox.StandardButton.Yes:
            return None
        self.repository_settings_dialog()
        return load_repository_profile()

    def _connect_repository(self, profile: RepositoryProfile) -> Repository | None:
        ok, password = self._repository_password(profile)
        if not ok:
            return None
        try:
            return self.repository_opener(profile, password)
        except RepositoryError as exc:
            QMessageBox.critical(self, "Repository nicht erreichbar", f"{profile.label}\n\n{exc}")
            return None

    # ------------------------------------------------------------------ Öffnen

    def open_from_repository(self) -> bool:
        if not self._confirm_discard():
            return False
        profile = self._repository_profile()
        if profile is None:
            return False
        repo = self._connect_repository(profile)
        if repo is None:
            return False
        with repo:
            try:
                diagrams = repo.list_diagrams()
            except RepositoryError as exc:
                QMessageBox.critical(self, "Repository nicht lesbar", str(exc))
                return False
            dialog = RepositoryOpenDialog(diagrams, repo.user, profile.label, self)
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.selected() is None:
                return False
            return self._load_from_repository(repo, profile, dialog.selected().id)

    def open_recent_repository_diagram(self, entry: recent.RecentDiagram) -> bool:
        """Klick auf der Startseite: genau dieses Diagramm laden (erst jetzt wird verbunden)."""
        if not self._confirm_discard():
            return False
        profile = load_repository_profile()
        if profile is None or profile.label != entry.repository:
            QMessageBox.information(self, "Anderes Repository",
                                    f"„{entry.name}“ liegt in {entry.repository}, eingerichtet ist "
                                    f"{profile.label if profile else 'kein Repository'}.")
            return False
        repo = self._connect_repository(profile)
        if repo is None:
            return False
        with repo:
            return self._load_from_repository(repo, profile, entry.id)

    def _load_from_repository(self, repo: Repository, profile: RepositoryProfile, diagram_id: int) -> bool:
        try:
            document, info = repo.load(diagram_id)
        except DiagramNotFoundError:
            recent.remove_recent_repository_diagram(profile.label, diagram_id)
            self._update_start_page()
            QMessageBox.warning(self, "Diagramm nicht gefunden",
                                "Das Diagramm gibt es im Repository nicht mehr; es wurde aus der Liste entfernt.")
            return False
        except (RepositoryError, DocumentError) as exc:
            QMessageBox.critical(self, "Öffnen fehlgeschlagen", str(exc))
            return False
        self.path = None
        self.show_document(document, use_layout=True)
        self._bind_repository(RepositorySource(profile, info, repo.user))
        hint = "" if self.repo_source.editable else f" – gehört {info.owner}, nur lesen"
        self.statusBar().showMessage(f"Aus dem Repository geöffnet: {info.name} (Version {info.version}){hint}")
        return True

    # ------------------------------------------------------------------ Speichern

    def save_to_repository(self) -> bool:
        """Zurück ins Repository (nur eigene Diagramme); ohne Herkunft wie „Speichern unter“."""
        source = self.repo_source
        if source is None:
            return self.save_to_repository_as()
        if not source.editable:
            QMessageBox.information(
                self, "Schreibgeschützt",
                f"„{source.info.name}“ gehört {source.info.owner} und kann nur gelesen werden.\n\n"
                "Mit „Im Repository speichern unter …“ speicherst du es als eigenes Diagramm.")
            return False
        repo = self._connect_repository(source.profile)
        if repo is None:
            return False
        self.store_view_state()
        with repo:
            try:
                info = repo.save(source.info.id, self.document, source.info.version)
            except ConflictError as exc:
                QMessageBox.warning(
                    self, "Inzwischen geändert",
                    f"{exc}.\n\nDein Stand wurde nicht gespeichert. Mit „Im Repository speichern unter …“ "
                    "kannst du ihn als weiteres Diagramm sichern.")
                return False
            except RepositoryError as exc:
                QMessageBox.critical(self, "Speichern fehlgeschlagen", str(exc))
                return False
            user = repo.user
        self._after_repository_save(RepositorySource(source.profile, info, user))
        return True

    def save_to_repository_as(self) -> bool:
        """Unter einem Namen als eigenes Diagramm speichern (auch als Kopie eines fremden)."""
        source = self.repo_source
        profile = source.profile if source is not None else self._repository_profile()
        if profile is None:
            return False
        copy_of = source.info if source is not None and not source.editable else None
        if copy_of is not None:
            suggestion = f"{copy_of.name} (Kopie)"  # fremdes Diagramm: Kopie klar vom Original unterscheiden
        elif source is not None:
            suggestion = source.info.name
        else:
            suggestion = self.path.name.removesuffix(FILE_SUFFIX) if self.path else ""
        name, ok = QInputDialog.getText(self, "Im Repository speichern unter", "Name des Diagramms:",
                                        QLineEdit.EchoMode.Normal, suggestion)
        name = name.strip()
        if not ok or not name:
            return False
        repo = self._connect_repository(profile)
        if repo is None:
            return False
        self.store_view_state()
        with repo:
            try:
                info = repo.save_new(name, self.document)
            except NameTakenError:
                info = self._overwrite_own(repo, name)
                if info is None:
                    return False
            except RepositoryError as exc:
                QMessageBox.critical(self, "Speichern fehlgeschlagen", str(exc))
                return False
            user = repo.user
        self._after_repository_save(RepositorySource(profile, info, user))
        if copy_of is not None:
            QMessageBox.information(
                self, "Eigene Kopie angelegt",
                f"„{info.name}“ ist als dein eigenes Diagramm im Repository gespeichert.\n\n"
                f"Das Original „{copy_of.name}“ von {copy_of.owner} bleibt unverändert. "
                "Ab jetzt bearbeitest du die Kopie.")
        return True

    def _overwrite_own(self, repo: Repository, name: str) -> DiagramInfo | None:
        """Eigenes Diagramm gleichen Namens nach Rückfrage überschreiben."""
        try:
            existing = next(d for d in repo.list_diagrams() if d.name == name and d.editable_by(repo.user))
        except (StopIteration, RepositoryError):
            QMessageBox.critical(self, "Speichern fehlgeschlagen", f"Name „{name}“ ist schon vergeben")
            return None
        changed = existing.changed_at.astimezone().strftime("%d.%m.%Y %H:%M")
        answer = QMessageBox.question(
            self, "Name schon vergeben",
            f"Du hast schon ein Diagramm „{name}“ im Repository (geändert {changed}). Überschreiben?")
        if answer != QMessageBox.StandardButton.Yes:
            return None
        try:
            return repo.save(existing.id, self.document, existing.version)
        except RepositoryError as exc:
            QMessageBox.critical(self, "Speichern fehlgeschlagen", str(exc))
            return None

    def _after_repository_save(self, source: RepositorySource) -> None:
        self.path = None
        self._bind_repository(source)
        self.statusBar().showMessage(
            f"Im Repository gespeichert: {source.info.name} (Version {source.info.version})")

    def _bind_repository(self, source: RepositorySource) -> None:
        recent.add_recent_repository_diagram(recent.RecentDiagram(
            source.profile.label, source.info.id, source.info.name, source.info.owner))
        self.repo_source = source
        self._update_title()
        self.undo_stack.setClean()
        self.setWindowModified(False)
        self._sync_repository_actions()

    def _sync_repository_actions(self) -> None:
        action = getattr(self, "named_actions", {}).get("save_repository")
        if action is not None:
            action.setEnabled(self.repo_source is None or self.repo_source.editable)
