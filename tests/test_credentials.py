"""Passwortspeicher: Texte je Betriebssystem, Verhalten ohne Schlüsselbund (Linux ohne Desktop)."""

import keyring
import pytest
from keyring.errors import NoKeyringError

from erd_editor.model import ConnectionProfile, Dialect
from erd_editor.persistence import credentials

PROFILE = ConnectionProfile("test", Dialect.MYSQL, "localhost", 3306, "root")


@pytest.mark.parametrize(
    ("platform", "location"),
    [
        ("win32", "in der Windows-Anmeldeinformationsverwaltung"),
        ("darwin", "im macOS-Schlüsselbund"),
        ("linux", "im Schlüsselbund des Systems"),
    ],
)
def test_store_location_per_platform(platform, location):
    assert credentials.store_location(platform) == location
    assert location.endswith(credentials.store_name(platform))


def _no_keyring(*args):
    raise NoKeyringError("kein Backend")


def test_without_keyring_nothing_raises(monkeypatch):
    monkeypatch.setattr(keyring, "set_password", _no_keyring)
    monkeypatch.setattr(keyring, "get_password", _no_keyring)
    assert credentials.set_password(PROFILE, "geheim") is False
    assert credentials.get_password(PROFILE) is None


def test_set_password_reports_success(monkeypatch):
    stored = {}
    monkeypatch.setattr(keyring, "set_password", lambda s, a, pw: stored.update({(s, a): pw}))
    assert credentials.set_password(PROFILE, "geheim") is True
    assert stored == {(credentials.SERVICE, "mysql://root@localhost:3306"): "geheim"}
