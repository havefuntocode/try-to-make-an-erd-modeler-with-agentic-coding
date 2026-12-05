"""Repository nicht erreichbar: Prüfung im Hintergrund, ausgegraute Aktion, verständliche Meldungen."""

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from erd_editor.persistence.repository import (
    RepositoryError,
    RepositoryProfile,
    ServerUnreachableError,
    explain_connect_error,
)
from erd_editor.ui.repository import RepositoryMixin
from tests.test_repository_ui import PROFILE, FakeRepo, Store, choose_in_open_dialog, env  # noqa: F401


class FakeDriverError(Exception):
    def __init__(self, text, sqlstate=None):
        super().__init__(text)
        self.sqlstate = sqlstate


P = RepositoryProfile("server", 5433, "anna", "erd_repository")


@pytest.mark.parametrize("text, sqlstate, expected", [
    ("FATAL: password authentication failed for user", "28P01", "Passwort stimmt nicht"),
    ('FATAL:  Passwort-Authentifizierung für Benutzer »anna« fehlgeschlagen', None, "Passwort stimmt nicht"),
    ('FATAL: database "erd_repository" does not exist', None, "gibt es auf server:5433 nicht"),
    ("FATAL: permission denied for database", "42501", "GRANT CONNECT ON DATABASE erd_repository TO anna"),
])
def test_connect_errors_in_plain_words(text, sqlstate, expected):
    err = explain_connect_error(FakeDriverError(text, sqlstate), P, "erd_repository")
    assert expected in str(err) and not isinstance(err, ServerUnreachableError)
    assert err.detail == text  # technische Meldung bleibt unter „Details“ erhalten


def test_unknown_connect_error_means_unreachable():
    err = explain_connect_error(FakeDriverError("connection timeout expired"), P, "erd_repository")
    assert isinstance(err, ServerUnreachableError)
    assert "server:5433 ist nicht erreichbar" in str(err) and "PostgreSQL-Dienst" in str(err)


def server_down(monkeypatch):
    monkeypatch.setattr(RepositoryMixin, "repository_probe", staticmethod(lambda profile, timeout=None: False))


def capture_information(monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[1]))
    return shown


def test_unreachable_server_gives_hint_without_connecting(env, monkeypatch):
    window, _, _ = env
    server_down(monkeypatch)
    window.repository_opener = lambda *a: pytest.fail("darf nicht verbinden")
    shown = capture_information(monkeypatch)
    assert not window.open_from_repository()
    assert shown == ["Repository nicht erreichbar"]
    assert window.repository_reachable is False
    assert not window.named_actions["open_repository"].isEnabled()


def test_greyed_start_page_entry_still_explains(env, monkeypatch):
    window, store, _ = env
    window._set_repository_reachable(False)
    button = window.start_page.buttons["open_repository"]
    assert not window.named_actions["open_repository"].isEnabled()
    assert "#98A2B3" in button.styleSheet() and "nicht erreichbar" in button.toolTip()

    # Server weiter aus: Klick zeigt den Hinweis
    server_down(monkeypatch)
    shown = capture_information(monkeypatch)
    button.click()
    assert shown == ["Repository nicht erreichbar"]

    # Server wieder da: derselbe Klick öffnet die Auswahl, die Aktion ist wieder verfügbar
    monkeypatch.setattr(RepositoryMixin, "repository_probe", staticmethod(lambda profile, timeout=None: True))
    opened = []
    monkeypatch.setattr(type(window), "open_from_repository", lambda self: opened.append(True))
    button.click()
    assert opened == [True]
    assert window.named_actions["open_repository"].isEnabled() and "#1849A9" in button.styleSheet()


def test_start_page_says_unreachable(qapp, monkeypatch):
    from erd_editor.main import MainWindow
    from erd_editor.ui.repository_dialog import save_repository_profile

    save_repository_profile(PROFILE)
    window = MainWindow()
    window._set_repository_reachable(False)
    assert "derzeit nicht erreichbar" in window.start_page.repository_label.text()
    window._set_repository_reachable(True)
    assert "nicht erreichbar" not in window.start_page.repository_label.text()
    window.close()


def test_background_check_at_start(qapp, monkeypatch):
    from erd_editor.main import MainWindow
    from erd_editor.ui.repository_dialog import save_repository_profile

    save_repository_profile(PROFILE)
    server_down(monkeypatch)
    window = MainWindow()
    assert window.repository_reachable is None  # Start wartet nicht
    window.start_repository_watch()
    for _ in range(100):
        if window.repository_reachable is not None:
            break
        QTest.qWait(20)
    assert window.repository_reachable is False
    assert not window.named_actions["open_repository"].isEnabled()
    window._watch_timer.stop()
    window.close()


def test_no_check_without_profile(qapp):
    from erd_editor.main import MainWindow

    window = MainWindow()
    window.start_repository_watch()
    assert window.repository_reachable is None and window.named_actions["open_repository"].isEnabled()
    window._watch_timer.stop()
    window.close()


def test_login_error_shows_plain_text_and_details(env, monkeypatch):
    window, _, _ = env

    def opener(profile, pw):
        raise RepositoryError("Anmeldung als „anna“ fehlgeschlagen – das Passwort stimmt nicht.",
                              "FATAL: password authentication failed")

    window.repository_opener = opener
    boxes = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: boxes.append((self.text(), self.detailedText())) or 0)
    assert not window.open_from_repository()
    assert boxes == [("Anmeldung als „anna“ fehlgeschlagen – das Passwort stimmt nicht.",
                      "FATAL: password authentication failed")]
    assert window.repository_reachable is not False  # Server antwortet ja


def test_server_drops_during_connect(env, monkeypatch):
    window, _, _ = env

    def opener(profile, pw):
        raise ServerUnreachableError("weg", "connection timeout expired")

    window.repository_opener = opener
    shown = capture_information(monkeypatch)
    assert not window.open_from_repository()
    assert shown == ["Repository nicht erreichbar"] and window.repository_reachable is False
