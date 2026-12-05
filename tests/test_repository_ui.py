"""Datei → Aus Repository öffnen / Im Repository speichern – mit Ersatz-Repository im Speicher."""

from datetime import datetime, timezone

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QMessageBox

from erd_editor.persistence import credentials
from erd_editor.persistence.document import document_from_dict, document_to_dict
from erd_editor.persistence.repository import (
    ConflictError,
    DiagramInfo,
    DiagramNotFoundError,
    NameTakenError,
    NotOwnerError,
    RepositoryProfile,
)
from erd_editor.ui.repository_dialog import NameTakenDialog, RepositoryOpenDialog, save_repository_profile

PROFILE = RepositoryProfile("localhost", None, "anna", "erd_repository")


class Store:
    """Inhalt des Ersatz-Repositorys: id → Zeile."""

    def __init__(self):
        self.rows: dict[int, dict] = {}

    def info(self, diagram_id):
        r = self.rows[diagram_id]
        return DiagramInfo(diagram_id, r["name"], r["owner"], r["version"], datetime(2026, 12, 3, tzinfo=timezone.utc))


class FakeRepo:
    """Verhält sich wie `Repository` (Owner, Versionszähler, Name je Owner eindeutig)."""

    def __init__(self, store, user):
        self.store, self.user = store, user

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def list_diagrams(self):
        return [self.store.info(i) for i in self.store.rows]

    def load(self, diagram_id):
        if diagram_id not in self.store.rows:
            raise DiagramNotFoundError(diagram_id)
        return document_from_dict(self.store.rows[diagram_id]["content"]), self.store.info(diagram_id)

    def save_new(self, name, document):
        if any(r["owner"] == self.user and r["name"] == name for r in self.store.rows.values()):
            raise NameTakenError(name)
        new_id = max(self.store.rows, default=0) + 1
        self.store.rows[new_id] = {"name": name, "owner": self.user, "version": 1, "content": document_to_dict(document)}
        return self.store.info(new_id)

    def save(self, diagram_id, document, expected_version):
        row = self.store.rows[diagram_id]
        if row["owner"] != self.user:
            raise NotOwnerError(row["name"])
        if row["version"] != expected_version:
            raise ConflictError(f"Das Diagramm {row['name']!r} wurde inzwischen gespeichert")
        row["version"] += 1
        row["content"] = document_to_dict(document)
        return self.store.info(diagram_id)


@pytest.fixture
def env(qapp, monkeypatch, test_schema):
    from erd_editor.main import MainWindow

    store = Store()
    who = {"user": "anna"}
    save_repository_profile(PROFILE)
    monkeypatch.setattr(credentials, "get_repository_password", lambda p: "pw")
    window = MainWindow()
    window.repository_opener = lambda profile, pw: FakeRepo(store, who["user"])
    window.load_diagram(test_schema)
    yield window, store, who
    window.setWindowModified(False)
    window.close()


def answer_name(monkeypatch, name, ok=True):
    asked = []

    def get_text(parent, title, label, mode=None, text=""):
        asked.append(text)
        return name, ok

    monkeypatch.setattr(QInputDialog, "getText", get_text)
    return asked


def choose_in_open_dialog(monkeypatch, name, owner=None):
    def fake_exec(self):
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            info = item.data(0, Qt.ItemDataRole.UserRole)
            if info.name == name and (owner is None or info.owner == owner):
                self.tree.setCurrentItem(item)
                return QDialog.DialogCode.Accepted
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(RepositoryOpenDialog, "exec", fake_exec)


def test_save_as_creates_own_diagram(env, monkeypatch):
    window, store, _ = env
    answer_name(monkeypatch, " Shop ")
    assert window.save_to_repository_as()
    assert [(r["name"], r["owner"], r["version"]) for r in store.rows.values()] == [("Shop", "anna", 1)]
    assert store.rows[1]["content"] == document_to_dict(window.document)
    assert window.repo_source.editable and window.path is None
    assert window.windowTitle().startswith("Shop (Repository)") and not window.isWindowModified()


def test_ctrl_s_overwrites_in_repository(env, monkeypatch):
    window, store, _ = env
    answer_name(monkeypatch, "Shop")
    window.save_to_repository_as()
    window.setWindowModified(True)
    assert window.save()
    assert store.rows[1]["version"] == 2 and window.repo_source.info.version == 2
    assert len(store.rows) == 1


def test_open_foreign_diagram_is_read_only(env, monkeypatch):
    window, store, who = env
    answer_name(monkeypatch, "Shop")
    window.save_to_repository_as()  # anna legt an
    who["user"] = "ben"
    window.setWindowModified(False)
    choose_in_open_dialog(monkeypatch, "Shop")
    assert window.open_from_repository()
    assert not window.repo_source.editable
    assert "schreibgeschützt" in window.windowTitle()
    assert not window.named_actions["save_repository"].isEnabled()

    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[1]))
    assert not window.save_to_repository()
    assert shown == ["Schreibgeschützt"] and store.rows[1]["version"] == 1

    # Strg+S speichert eine eigene Kopie („(Kopie)“ vorgeschlagen, danach Hinweis)
    shown.clear()
    asked = answer_name(monkeypatch, "Shop (Kopie)")
    assert window.save()
    assert asked == ["Shop (Kopie)"]
    assert shown == ["Eigene Kopie angelegt"]
    assert [(r["name"], r["owner"]) for r in store.rows.values()] == [("Shop", "anna"), ("Shop (Kopie)", "ben")]
    assert window.repo_source.editable and window.named_actions["save_repository"].isEnabled()

    # die eigene Kopie erneut speichern: kein Kopie-Hinweis mehr, Name bleibt
    shown.clear()
    window.setWindowModified(True)
    assert window.save()
    assert shown == [] and store.rows[2]["version"] == 2


def test_conflict_is_reported_not_overwritten(env, monkeypatch):
    window, store, _ = env
    answer_name(monkeypatch, "Shop")
    window.save_to_repository_as()
    store.rows[1]["version"] = 5  # anderer Rechner hat gespeichert
    store.rows[1]["content"] = {"anders": True}
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[1]))
    assert not window.save_to_repository()
    assert warned == ["Inzwischen geändert"] and store.rows[1]["content"] == {"anders": True}


def answer_name_taken(monkeypatch, *replies):
    """Dialog „Name schon vergeben“ ersetzen: je Aufruf ein Name (None = Abbrechen)."""
    replies, shown = list(replies), []

    def fake_exec(self):
        shown.append(self.name())
        reply = replies.pop(0)
        if reply is None:
            return QDialog.DialogCode.Rejected
        self.name_edit.setText(reply)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(NameTakenDialog, "exec", fake_exec)
    return shown


@pytest.fixture
def saved_shop(env, monkeypatch):
    """„Shop“ liegt schon im Repository; das Fenster zeigt ein ungebundenes Diagramm."""
    window, store, _ = env
    answer_name(monkeypatch, "Shop")
    window.save_to_repository_as()
    window.load_diagram(window.document.diagram)  # wie ein neues, ungebundenes Diagramm
    assert window.repo_source is None
    return window, store


def test_same_name_keep_name_overwrites(saved_shop, monkeypatch):
    window, store = saved_shop
    shown = answer_name_taken(monkeypatch, "Shop")
    assert window.save_to_repository_as()
    assert shown == ["Shop"]  # Textfeld mit dem vergebenen Namen vorbelegt
    assert len(store.rows) == 1 and store.rows[1]["version"] == 2


def test_same_name_cancel_changes_nothing(saved_shop, monkeypatch):
    window, store = saved_shop
    answer_name_taken(monkeypatch, None)
    assert not window.save_to_repository_as()
    assert len(store.rows) == 1 and store.rows[1]["version"] == 1 and window.repo_source is None


def test_same_name_changed_in_dialog_saves_new(saved_shop, monkeypatch):
    window, store = saved_shop
    answer_name_taken(monkeypatch, " Shop 2 ")
    assert window.save_to_repository_as()
    assert [(r["name"], r["version"]) for r in store.rows.values()] == [("Shop", 1), ("Shop 2", 1)]
    assert window.repo_source.info.name == "Shop 2"


def test_name_taken_dialog_button_follows_name(qapp):
    dialog = NameTakenDialog("Shop", {"Shop": "03.12.2026 10:00", "Lager": "01.12.2026 09:00"})
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert ok.text() == "Überschreiben" and "03.12.2026" in dialog.hint.text()
    dialog.name_edit.setText("Shop neu")
    assert ok.text() == "Speichern" and not dialog.overwrites()
    dialog.name_edit.setText("Lager")
    assert ok.text() == "Überschreiben" and dialog.overwrites()
    dialog.name_edit.setText("  ")
    assert not ok.isEnabled()


def test_without_profile_offers_setup(env, monkeypatch):
    from erd_editor.ui.repository_dialog import clear_repository_profile

    window, store, _ = env
    clear_repository_profile()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    assert not window.open_from_repository()
    assert not window.save_to_repository_as() and store.rows == {}


def test_cancelled_password_prompt_does_nothing(env, monkeypatch):
    window, store, _ = env
    monkeypatch.setattr(credentials, "get_repository_password", lambda p: None)
    answer_name(monkeypatch, "Shop")  # erst der Name …
    calls = []

    def get_text(parent, title, label, mode=None, text=""):
        calls.append(title)
        return ("Shop", True) if title.startswith("Im Repository") else ("", False)  # … dann Passwort abbrechen

    monkeypatch.setattr(QInputDialog, "getText", get_text)
    assert not window.save_to_repository_as()
    assert calls == ["Im Repository speichern unter", "Repository-Passwort"] and store.rows == {}


def test_saving_to_file_unbinds_repository(env, monkeypatch, tmp_path):
    window, _, _ = env
    answer_name(monkeypatch, "Shop")
    window.save_to_repository_as()
    assert window.footer_text().startswith("Shop")
    assert window._write(tmp_path / "shop.erd.json")
    assert window.repo_source is None and window.windowTitle().startswith("shop.erd.json")


REPO_ACTIONS = ("open_repository", "save_repository", "save_repository_as", "repository_settings")


def test_feature_switch_hides_menus_and_is_remembered(env):
    from erd_editor.main import MainWindow

    window, _, _ = env
    toggle = window.named_actions["repository_feature"]
    assert toggle.isChecked()  # Standard: an
    assert all(window.named_actions[n].isVisible() for n in REPO_ACTIONS)

    toggle.setChecked(False)
    assert not any(window.named_actions[n].isVisible() for n in REPO_ACTIONS)
    assert not window.repository_separator.isVisible()

    other = MainWindow()  # beim nächsten Start gemerkt
    try:
        assert not other.named_actions["repository_feature"].isChecked()
        assert not other.named_actions["open_repository"].isVisible()
    finally:
        other.close()

    toggle.setChecked(True)
    assert all(window.named_actions[n].isVisible() for n in REPO_ACTIONS)


def test_feature_switch_survives_removing_connection(env):
    from erd_editor.ui.repository import repository_feature_enabled
    from erd_editor.ui.repository_dialog import clear_repository_profile

    window, _, _ = env
    window.named_actions["repository_feature"].setChecked(False)
    clear_repository_profile()  # „Verbindung entfernen“ löscht repository/…
    assert not repository_feature_enabled()


def test_open_dialog_lists_and_filters(qapp):
    now = datetime(2026, 12, 3, tzinfo=timezone.utc)
    diagrams = [DiagramInfo(1, "Shop", "anna", 2, now), DiagramInfo(2, "Personal", "ben", 1, now)]
    d = RepositoryOpenDialog(diagrams, "anna", PROFILE.label)
    texts = sorted(d.tree.topLevelItem(i).text(1) for i in range(2))
    assert texts == ["anna", "ben (nur lesen)"]
    for i in range(2):
        if d.tree.topLevelItem(i).text(0) == "Personal":
            d.tree.setCurrentItem(d.tree.topLevelItem(i))
    assert d.selected().name == "Personal"
    d.only_mine.setChecked(True)
    assert d.selected() is None  # ausgeblendete Auswahl zählt nicht
    assert not d.buttons.button(d.buttons.StandardButton.Open).isEnabled()


def test_empty_repository_shows_hint(qapp):
    d = RepositoryOpenDialog([], "anna", PROFILE.label)
    assert d.empty.isVisibleTo(d) and d.selected() is None
