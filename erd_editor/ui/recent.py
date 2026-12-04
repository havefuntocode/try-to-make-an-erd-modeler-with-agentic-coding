"""Gemerkte Orte für die Datei-Dialoge: letzter Ordner je Zweck und zuletzt geöffnete Diagramme.

Alles liegt in den Programmeinstellungen (`toolbar.app_settings()`, Gruppe `files`):

- `files/dir_<zweck>`: letzter Ordner, getrennt nach Zweck (`diagram`, `export`, `sql`),
  damit z. B. PDF-Exporte nicht den Ordner der Diagrammdateien verstellen
- `files/recent`: zuletzt geöffnete oder gespeicherte Diagrammdateien, neueste zuerst
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from erd_editor.ui import toolbar

DIAGRAM = "diagram"
EXPORT = "export"
SQL = "sql"
MAX_RECENT = 8


def _key(purpose: str) -> str:
    return f"files/dir_{purpose}"


def last_dir(purpose: str) -> Path | None:
    """Zuletzt benutzter Ordner für diesen Zweck – nur, wenn es ihn noch gibt."""
    value = toolbar.app_settings().value(_key(purpose))
    if not value:
        return None
    folder = Path(str(value))
    return folder if folder.is_dir() else None


def remember_dir(purpose: str, file_path: str | Path) -> None:
    """Ordner der gewählten Datei für den nächsten Dialog dieses Zwecks merken."""
    folder = Path(file_path).resolve().parent
    toolbar.app_settings().setValue(_key(purpose), str(folder))


def _normalized(path: str | Path) -> str:
    return str(Path(path).resolve())


def recent_files() -> list[Path]:
    """Zuletzt benutzte Diagrammdateien, neueste zuerst (auch solche, die es nicht mehr gibt)."""
    value = toolbar.app_settings().value("files/recent")
    if not value:
        return []
    # QSettings liefert bei einem einzelnen Eintrag (INI-Format) einen String statt einer Liste
    items = [value] if isinstance(value, str) else list(value)
    return [Path(str(item)) for item in items if item][:MAX_RECENT]


def _store_recent(paths: list[Path]) -> None:
    toolbar.app_settings().setValue("files/recent", [str(p) for p in paths[:MAX_RECENT]])


def add_recent_file(path: str | Path) -> None:
    """Datei an die Spitze der Liste setzen (Doppelte entfallen, Groß-/Kleinschreibung egal)."""
    new = Path(_normalized(path))
    rest = [p for p in recent_files() if str(p).casefold() != str(new).casefold()]
    _store_recent([new, *rest])


def remove_recent_file(path: str | Path) -> None:
    gone = _normalized(path).casefold()
    _store_recent([p for p in recent_files() if str(p).casefold() != gone])


def clear_recent_files() -> None:
    toolbar.app_settings().remove("files/recent")


# ---------------------------------------------------------------------- Repository-Diagramme
# Unter `repository/recent` (JSON) – „Verbindung entfernen“ löscht die Gruppe `repository`
# und damit auch diese Liste. Jeder Eintrag merkt sich sein Repository (`profile.label`),
# angezeigt werden nur die des eingerichteten Repositorys.

REPOSITORY_RECENT = "repository/recent"


@dataclass(frozen=True)
class RecentDiagram:
    repository: str  # RepositoryProfile.label, z. B. postgres@localhost/erd_repository
    id: int
    name: str
    owner: str


def _all_recent_diagrams() -> list[RecentDiagram]:
    raw = toolbar.app_settings().value(REPOSITORY_RECENT, "", str)
    try:
        return [RecentDiagram(str(e["repository"]), int(e["id"]), str(e["name"]), str(e["owner"]))
                for e in json.loads(raw or "[]")]
    except (ValueError, TypeError, KeyError):
        return []  # beschädigter Eintrag: lieber leere Liste als Absturz beim Start


def _store_recent_diagrams(entries: list[RecentDiagram]) -> None:
    settings = toolbar.app_settings()
    settings.setValue(REPOSITORY_RECENT, json.dumps([asdict(e) for e in entries], ensure_ascii=False))
    settings.sync()


def recent_repository_diagrams(repository: str) -> list[RecentDiagram]:
    """Zuletzt geöffnete/gespeicherte Diagramme dieses Repositorys, neueste zuerst."""
    return [e for e in _all_recent_diagrams() if e.repository == repository][:MAX_RECENT]


def add_recent_repository_diagram(entry: RecentDiagram) -> None:
    rest = [e for e in _all_recent_diagrams() if (e.repository, e.id) != (entry.repository, entry.id)]
    _store_recent_diagrams([entry, *rest][: MAX_RECENT * 4])  # Platz für mehrere Repositorys


def remove_recent_repository_diagram(repository: str, diagram_id: int) -> None:
    _store_recent_diagrams([e for e in _all_recent_diagrams() if (e.repository, e.id) != (repository, diagram_id)])
