"""Passwörter für Verbindungsprofile – ausschließlich über `keyring`.

Unter Windows landen sie in der Windows-Anmeldeinformationsverwaltung, unter macOS im
Schlüsselbund, unter Linux im Schlüsselbund des Desktops (Secret Service: GNOME Keyring,
KWallet) – nie in JSON-Dateien oder im Klartext. Gibt es keinen Schlüsselbund, wird das
Passwort nicht gespeichert, sondern bei jeder Verbindung abgefragt.
"""

from __future__ import annotations

import sys

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from erd_editor.model import ConnectionProfile

SERVICE = "erd-editor"


def account(profile: ConnectionProfile) -> str:
    """Kontoname im Tresor, z. B. `mysql://root@localhost:3306`."""
    port = f":{profile.port}" if profile.port else ""
    return f"{profile.dialect.value}://{profile.user or ''}@{profile.host}{port}"


def get_password(profile: ConnectionProfile) -> str | None:
    try:
        return keyring.get_password(SERVICE, account(profile))
    except KeyringError:
        return None


def store_name(platform: str | None = None) -> str:
    """Name des Passwortspeichers für Texte in der Oberfläche, je nach Betriebssystem."""
    platform = platform or sys.platform
    if platform == "win32":
        return "Windows-Anmeldeinformationsverwaltung"
    if platform == "darwin":
        return "macOS-Schlüsselbund"
    return "Schlüsselbund des Systems"


def store_location(platform: str | None = None) -> str:
    """„in der …“ bzw. „im …“ – für Sätze wie „Passwort {store_location()} speichern“."""
    name = store_name(platform)
    return f"in der {name}" if name.endswith("verwaltung") else f"im {name}"


def set_password(profile: ConnectionProfile, password: str) -> bool:
    """Passwort speichern; False, wenn kein Schlüsselbund verfügbar ist (z. B. Linux ohne Desktop)."""
    try:
        keyring.set_password(SERVICE, account(profile), password)
    except KeyringError:
        return False
    return True


def delete_password(profile: ConnectionProfile) -> None:
    try:
        keyring.delete_password(SERVICE, account(profile))
    except PasswordDeleteError:
        pass


# ---------------------------------------------------------------------- Repository
# Eigener Eintrag, auch wenn Server und Benutzer mit einem Einlese-Profil übereinstimmen


def repository_account(profile) -> str:
    """Kontoname für das Repository, z. B. `repository:postgresql://anna@db:5432/erd_repository`."""
    port = f":{profile.port}" if profile.port else ""
    return f"repository:postgresql://{profile.user}@{profile.host}{port}/{profile.database}"


def get_repository_password(profile) -> str | None:
    try:
        return keyring.get_password(SERVICE, repository_account(profile))
    except KeyringError:
        return None


def set_repository_password(profile, password: str) -> bool:
    try:
        keyring.set_password(SERVICE, repository_account(profile), password)
    except KeyringError:
        return False
    return True


def delete_repository_password(profile) -> None:
    try:
        keyring.delete_password(SERVICE, repository_account(profile))
    except (PasswordDeleteError, KeyringError):
        pass
