"""Dialog „Repository-Verbindung“ und Menü Einstellungen – ohne Server, mit Ersatz-Tresor."""

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

from erd_editor.persistence import credentials
from erd_editor.persistence.repository import NotARepositoryError, RepositoryError, RepositoryProfile
from erd_editor.ui.repository_dialog import RepositoryDialog, load_repository_profile, save_repository_profile


@pytest.fixture
def vault(monkeypatch):
    """Ersatz für den keyring: Konto → Passwort."""
    store: dict[str, str] = {}
    monkeypatch.setattr(credentials, "get_repository_password", lambda p: store.get(credentials.repository_account(p)))

    def set_pw(p, pw):
        store[credentials.repository_account(p)] = pw
        return True

    monkeypatch.setattr(credentials, "set_repository_password", set_pw)
    monkeypatch.setattr(credentials, "delete_repository_password",
                        lambda p: store.pop(credentials.repository_account(p), None))
    return store


class FakeRepo:
    def __init__(self, user="anna", count=2):
        self.user, self._count = user, count

    def list_diagrams(self):
        return [object()] * self._count

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


def dialog(profile=None, opener=None, creator=None):
    return RepositoryDialog(profile, opener=opener or (lambda p, pw: FakeRepo()), creator=creator or (lambda p, pw: None))


def test_without_profile_defaults(qapp, vault):
    d = dialog()
    assert d.profile() == RepositoryProfile("localhost", None, "postgres", "erd_repository")
    assert not d.remove_button.isVisibleTo(d)


def test_fields_required(qapp, vault):
    d = dialog()
    d.database.setText(" ")
    assert not d.test_button.isEnabled() and not d.create_button.isEnabled()


def test_accept_saves_profile_and_password(qapp, vault):
    d = dialog()
    d.user.setText("anna")
    d.port.setValue(5433)
    d.password.setText("geheim")
    d.accept()
    profile = load_repository_profile()
    assert profile == RepositoryProfile("localhost", 5433, "anna", "erd_repository")
    assert vault == {credentials.repository_account(profile): "geheim"}
    # beim nächsten Öffnen vorbelegt
    again = dialog(profile)
    assert again.password.text() == "geheim" and again.remove_button.isVisibleTo(again)


def test_without_checkbox_password_leaves_vault(qapp, vault):
    profile = RepositoryProfile("localhost", None, "anna")
    vault[credentials.repository_account(profile)] = "alt"
    d = dialog(profile)
    d.save_password.setChecked(False)
    d.accept()
    assert vault == {}


def test_changed_profile_removes_old_password(qapp, vault):
    old = RepositoryProfile("localhost", None, "anna")
    vault[credentials.repository_account(old)] = "alt"
    d = dialog(old)
    d.user.setText("ben")
    d.password.setText("neu")
    d.accept()
    assert vault == {credentials.repository_account(RepositoryProfile("localhost", None, "ben")): "neu"}


def test_remove_clears_profile_and_password(qapp, vault):
    profile = RepositoryProfile("localhost", None, "anna")
    save_repository_profile(profile)
    vault[credentials.repository_account(profile)] = "pw"
    d = dialog(profile)
    d.remove()
    assert d.removed and load_repository_profile() is None and vault == {}


def test_test_connection_reports_user_and_count(qapp, vault):
    d = dialog(opener=lambda p, pw: FakeRepo("anna", 3))
    assert d.test_connection()
    assert "anna" in d.status.text() and "3 Diagramm" in d.status.text()


def test_test_connection_hints_at_create_for_foreign_database(qapp, vault):
    def opener(p, pw):
        raise NotARepositoryError("Die Datenbank 'shop' ist kein Repository")

    d = dialog(opener=opener)
    assert not d.test_connection()
    assert "kein Repository" in d.status.text() and "Neues Repository anlegen" in d.status.text()


def test_accept_refuses_foreign_database(qapp, vault, monkeypatch):
    def opener(p, pw):
        raise NotARepositoryError("Die Datenbank 'dq_demo' ist kein Repository")

    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[1]))
    d = dialog(opener=opener)
    d.database.setText("dq_demo")
    d.password.setText("pw")
    d.accept()
    assert warned == ["Kein Repository"]
    assert load_repository_profile() is None and vault == {}  # nichts übernommen
    assert d.result() != QDialog.DialogCode.Accepted


@pytest.mark.parametrize("answer, saved", [(QMessageBox.StandardButton.No, False),
                                           (QMessageBox.StandardButton.Yes, True)])
def test_accept_unreachable_server_asks(qapp, vault, monkeypatch, answer, saved):
    def opener(p, pw):
        raise RepositoryError("Server nicht erreichbar")

    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[1]) or answer)
    d = dialog(opener=opener)
    d.accept()
    assert asked == ["Repository nicht geprüft"]
    assert (load_repository_profile() is not None) == saved


def test_create_asks_first(qapp, vault, monkeypatch):
    created = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    d = dialog(creator=lambda p, pw: created.append(p))
    assert not d.create_new() and created == []

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    d.database.setText("team_repo")
    d.password.setText("pw")
    assert d.create_new()
    assert created == [d.profile()] and "GRANT CONNECT ON DATABASE team_repo" in d.status.text()


def test_create_shows_error(qapp, vault, monkeypatch):
    def creator(p, pw):
        raise RepositoryError("gibt es schon")

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    d = dialog(creator=creator)
    assert not d.create_new() and "gibt es schon" in d.status.text()


def test_settings_menu_opens_dialog(qapp, vault, monkeypatch):
    from erd_editor.main import MainWindow

    seen = []

    def fake_exec(self):
        seen.append(self.profile())
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(RepositoryDialog, "exec", fake_exec)
    window = MainWindow()
    window.named_actions["repository_settings"].trigger()
    assert seen == [RepositoryProfile("localhost", None, "postgres", "erd_repository")]
    window.close()
