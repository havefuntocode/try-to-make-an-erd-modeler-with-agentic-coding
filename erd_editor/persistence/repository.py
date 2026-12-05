"""Zentraler Diagrammspeicher („Repository“) in PostgreSQL.

Einzige Stelle, an der das Programm in eine Datenbank schreibt (PROJEKT.md, Abschnitt 13):

- nur in die eigene Repository-Datenbank, die `create_repository()` **neu** anlegt –
  gibt es den Namen auf dem Server schon, wird abgebrochen; nie `DROP`
- geschrieben wird nur, wenn die Tabelle `erd_repository_info` mit der passenden Kennung
  da ist (`Repository.open` prüft das bei jeder Verbindung)
- ein Diagramm hat genau einen Owner (PostgreSQL-Rolle, die es angelegt hat); nur der Owner
  ändert oder löscht, alle anderen lesen. Die Datenbank setzt das selbst durch
  (Row-Level Security); das Programm prüft zusätzlich, weil Superuser RLS umgehen
- Speichern überschreibt; der Versionszähler (`expected_version`) verhindert nur, dass
  derselbe Owner von zwei Rechnern aus still einen neueren Stand überschreibt

Inhalt eines Diagramms ist das Dateiformat (`document_to_dict`) als `jsonb`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from erd_editor.persistence.document import DiagramDocument, document_from_dict, document_to_dict

REPOSITORY_MARKER = "erd-editor-repository"
SCHEMA_VERSION = 1
DEFAULT_DATABASE = "erd_repository"
DEFAULT_PORT = 5432
MAINTENANCE_DATABASE = "postgres"

# Schema der Repository-Datenbank; läuft in einer Transaktion in der frisch angelegten Datenbank.
# Bewusst ohne DROP und ohne IF NOT EXISTS.
SCHEMA_STATEMENTS: tuple[str, ...] = (
    """CREATE TABLE erd_repository_info (
    single boolean PRIMARY KEY DEFAULT true CHECK (single),
    marker text NOT NULL,
    schema_version integer NOT NULL
)""",
    f"INSERT INTO erd_repository_info (marker, schema_version) VALUES ('{REPOSITORY_MARKER}', {SCHEMA_VERSION})",
    """CREATE TABLE diagram (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL CHECK (btrim(name) <> ''),
    owner text NOT NULL DEFAULT current_user,
    version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    changed_at timestamptz NOT NULL DEFAULT now(),
    content jsonb NOT NULL,
    CONSTRAINT diagram_owner_name_key UNIQUE (owner, name)
)""",
    # Versionszähler und Zeitstempel führt die Datenbank, nicht der Client
    """CREATE FUNCTION diagram_before_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.id := OLD.id;
    NEW.created_at := OLD.created_at;
    NEW.version := OLD.version + 1;
    NEW.changed_at := now();
    RETURN NEW;
END
$$""",
    "CREATE TRIGGER diagram_before_update BEFORE UPDATE ON diagram "
    "FOR EACH ROW EXECUTE FUNCTION diagram_before_update()",
    # Owner-Regel in der Datenbank: alle lesen, nur der Owner schreibt.
    # FORCE: gilt auch für die Rolle, der die Tabelle gehört (nur Superuser umgehen RLS).
    "ALTER TABLE diagram ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE diagram FORCE ROW LEVEL SECURITY",
    "CREATE POLICY diagram_read ON diagram FOR SELECT USING (true)",
    "CREATE POLICY diagram_insert ON diagram FOR INSERT WITH CHECK (owner = current_user)",
    "CREATE POLICY diagram_update ON diagram FOR UPDATE USING (owner = current_user) WITH CHECK (owner = current_user)",
    "CREATE POLICY diagram_delete ON diagram FOR DELETE USING (owner = current_user)",
    # Rechte: wer sich verbinden darf, darf lesen und eigene Diagramme speichern.
    # Wer sich verbinden darf, regelt der Admin mit GRANT CONNECT (siehe create_repository).
    "REVOKE ALL ON erd_repository_info, diagram FROM PUBLIC",
    "GRANT SELECT ON erd_repository_info TO PUBLIC",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON diagram TO PUBLIC",
    "GRANT USAGE ON SEQUENCE diagram_id_seq TO PUBLIC",
    "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
)


# ---------------------------------------------------------------------- Fehler


class RepositoryError(Exception):
    """Fehler beim Zugriff auf das Repository.

    Der Text ist für Anwender gedacht; `detail` enthält – falls vorhanden – die technische
    Meldung des Treibers (im Editor unter „Details“).
    """

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(message)
        self.detail = detail


class ServerUnreachableError(RepositoryError):
    """Der Datenbankserver antwortet nicht (Dienst aus, falscher Server/Port, Netzwerk)."""


class NotARepositoryError(RepositoryError):
    """Die Datenbank ist kein Repository des ER-Diagramm-Editors – dort wird nie geschrieben."""


class RepositoryExistsError(RepositoryError):
    """Beim Anlegen: eine Datenbank mit dem Namen gibt es schon."""


class NotOwnerError(RepositoryError):
    """Nur der Owner darf ein Diagramm ändern oder löschen."""


class ConflictError(RepositoryError):
    """Das Diagramm wurde inzwischen anderswo gespeichert (Versionszähler weicht ab)."""


class DiagramNotFoundError(RepositoryError):
    """Das Diagramm gibt es nicht (mehr)."""


class NameTakenError(RepositoryError):
    """Der Owner hat schon ein Diagramm mit diesem Namen."""


# ---------------------------------------------------------------------- Daten


@dataclass(frozen=True)
class RepositoryProfile:
    """Verbindung zum Repository – getrennt von den Einlese-Profilen; Passwort im keyring."""

    host: str = "localhost"
    port: int | None = None
    user: str = ""
    database: str = DEFAULT_DATABASE

    @property
    def label(self) -> str:
        port = f":{self.port}" if self.port else ""
        return f"{self.user}@{self.host}{port}/{self.database}"


@dataclass(frozen=True)
class DiagramInfo:
    id: int
    name: str
    owner: str
    version: int
    changed_at: datetime

    def editable_by(self, user: str) -> bool:
        return self.owner == user


# ---------------------------------------------------------------------- Anlegen


def _connect(profile: RepositoryProfile, password: str | None, database: str):
    import psycopg
    from psycopg.rows import dict_row

    try:
        return psycopg.connect(
            host=profile.host,
            port=profile.port or DEFAULT_PORT,
            user=profile.user,
            password=password or "",
            dbname=database,
            connect_timeout=5,  # je Adresse (IPv6 und IPv4) – vorher prüft der Editor per server_reachable()
            row_factory=dict_row,
            autocommit=True,
        )
    except psycopg.Error as exc:
        raise explain_connect_error(exc, profile, database) from exc


def server_address(profile: RepositoryProfile) -> str:
    return f"{profile.host}:{profile.port or DEFAULT_PORT}"


def server_reachable(profile: RepositoryProfile, timeout: float = 1.5) -> bool:
    """Antwortet der Server unter Host:Port? Nur ein TCP-Verbindungsversuch – keine Anmeldung,
    kein Passwort; dauert höchstens `timeout` Sekunden."""
    import socket

    try:
        with socket.create_connection((profile.host, profile.port or DEFAULT_PORT), timeout=timeout):
            return True
    except OSError:
        return False


# SQLSTATE → verständlicher Text (Platzhalter: user, database, where)
_CONNECT_ERRORS = {
    "28P01": "Anmeldung als „{user}“ fehlgeschlagen – das Passwort stimmt nicht.",
    "28000": "Anmeldung als „{user}“ abgelehnt. Gibt es den Benutzer auf {where}, und darf er sich "
             "von diesem Rechner aus anmelden?",
    "3D000": "Die Datenbank „{database}“ gibt es auf {where} nicht.",
    "42501": "„{user}“ darf sich nicht mit „{database}“ verbinden. Ein Administrator kann das freigeben: "
             "GRANT CONNECT ON DATABASE {database} TO {user};",
}
# falls der Treiber keinen SQLSTATE liefert: typische Textstellen (englisch und deutsch)
_CONNECT_PATTERNS = [
    (("password authentication failed", "passwort-authentifizierung"), "28P01"),
    (("database", "datenbank"), "3D000"),  # nur zusammen mit „does not exist“/„existiert nicht“
    (("permission denied for database", "keine berechtigung"), "42501"),
]


def explain_connect_error(exc: Exception, profile: RepositoryProfile, database: str) -> RepositoryError:
    """Treiberfehler beim Verbinden in eine für Anwender lesbare Meldung übersetzen."""
    detail = str(exc).strip()
    text = detail.lower()
    code = getattr(exc, "sqlstate", None)
    if code not in _CONNECT_ERRORS:
        code = None
        missing = "does not exist" in text or "existiert nicht" in text
        for needles, candidate in _CONNECT_PATTERNS:
            if any(n in text for n in needles) and (candidate != "3D000" or missing):
                code = candidate
                break
    where = server_address(profile)
    if code is not None:
        message = _CONNECT_ERRORS[code].format(user=profile.user, database=database, where=where)
        return RepositoryError(message, detail)
    return ServerUnreachableError(
        f"Der Datenbankserver {where} ist nicht erreichbar. Läuft der PostgreSQL-Dienst, "
        "und stimmen Server und Port?", detail)


def create_repository(profile: RepositoryProfile, password: str | None) -> None:
    """Repository-Datenbank **neu** anlegen; gibt es den Namen schon, bricht es ab.

    Danach dürfen sich nur der anlegende Benutzer (Owner der Datenbank) und Superuser
    verbinden; weitere Benutzer gibt der Admin frei:
    `GRANT CONNECT ON DATABASE erd_repository TO kollegin;`
    """
    import psycopg
    from psycopg import sql

    name = profile.database.strip()
    if not name:
        raise RepositoryError("Kein Datenbankname angegeben")
    with _connect(profile, password, MAINTENANCE_DATABASE) as admin:
        if admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            raise RepositoryExistsError(
                f"Die Datenbank {name!r} gibt es auf {profile.host} schon. Das Repository wird nur "
                "in einer neuen Datenbank angelegt – bitte einen anderen Namen wählen."
            )
        try:
            # Schlägt ebenfalls fehl, falls die Datenbank inzwischen jemand angelegt hat
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        except psycopg.errors.DuplicateDatabase as exc:
            raise RepositoryExistsError(f"Die Datenbank {name!r} gibt es schon") from exc
        except psycopg.Error as exc:
            raise RepositoryError(f"Datenbank {name!r} konnte nicht angelegt werden: {exc}") from exc
    try:
        with _connect(profile, password, name) as conn, conn.transaction():
            for statement in SCHEMA_STATEMENTS:
                conn.execute(statement)
            conn.execute(sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
    except psycopg.Error as exc:
        # Kein DROP (Sicherheitsregel): die leere Datenbank bleibt stehen und ist kein Repository
        raise RepositoryError(
            f"Datenbank {name!r} wurde angelegt, die Tabellen aber nicht: {exc}. "
            "Die leere Datenbank bitte von Hand entfernen."
        ) from exc


# ---------------------------------------------------------------------- Zugriff


class Repository:
    """Geöffnete Verbindung zu einem geprüften Repository; als Kontextmanager verwendbar."""

    def __init__(self, conn) -> None:
        self._conn = conn
        self.user: str = conn.execute("SELECT current_user AS u").fetchone()["u"]

    @classmethod
    def open(cls, profile: RepositoryProfile, password: str | None) -> Repository:
        conn = _connect(profile, password, profile.database)
        try:
            _verify(conn, profile.database)
            return cls(conn)
        except BaseException:
            conn.close()
            raise

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Repository:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------ lesen

    def list_diagrams(self) -> list[DiagramInfo]:
        rows = self._conn.execute(
            "SELECT id, name, owner, version, changed_at FROM diagram ORDER BY lower(name), owner"
        ).fetchall()
        return [_info(r) for r in rows]

    def info(self, diagram_id: int) -> DiagramInfo:
        row = self._conn.execute(
            "SELECT id, name, owner, version, changed_at FROM diagram WHERE id = %s", (diagram_id,)
        ).fetchone()
        if row is None:
            raise DiagramNotFoundError(f"Diagramm {diagram_id} gibt es nicht (mehr)")
        return _info(row)

    def load(self, diagram_id: int) -> tuple[DiagramDocument, DiagramInfo]:
        row = self._conn.execute(
            "SELECT id, name, owner, version, changed_at, content FROM diagram WHERE id = %s", (diagram_id,)
        ).fetchone()
        if row is None:
            raise DiagramNotFoundError(f"Diagramm {diagram_id} gibt es nicht (mehr)")
        return document_from_dict(row["content"]), _info(row)

    # ------------------------------------------------------------ schreiben (nur eigene Diagramme)

    def save_new(self, name: str, document: DiagramDocument) -> DiagramInfo:
        """Neues Diagramm anlegen; Owner wird der angemeldete Benutzer."""
        import psycopg
        from psycopg.types.json import Jsonb

        name = name.strip()
        if not name:
            raise RepositoryError("Das Diagramm braucht einen Namen")
        try:
            row = self._conn.execute(
                "INSERT INTO diagram (name, content) VALUES (%s, %s) RETURNING id, name, owner, version, changed_at",
                (name, Jsonb(document_to_dict(document))),
            ).fetchone()
        except psycopg.errors.UniqueViolation as exc:
            raise NameTakenError(f"Du hast schon ein Diagramm namens {name!r} im Repository") from exc
        except psycopg.Error as exc:
            raise RepositoryError(f"Speichern fehlgeschlagen: {exc}") from exc
        return _info(row)

    def save(self, diagram_id: int, document: DiagramDocument, expected_version: int) -> DiagramInfo:
        """Vorhandenes Diagramm überschreiben – nur als Owner und nur vom erwarteten Stand aus."""
        import psycopg
        from psycopg.types.json import Jsonb

        with self._conn.transaction():
            current = self.info(diagram_id)
            self._require_owner(current)
            if current.version != expected_version:
                raise ConflictError(
                    f"Das Diagramm {current.name!r} wurde inzwischen gespeichert "
                    f"(Version {current.version}, geladen war {expected_version})"
                )
            try:
                row = self._conn.execute(
                    "UPDATE diagram SET content = %s WHERE id = %s AND version = %s AND owner = current_user "
                    "RETURNING id, name, owner, version, changed_at",
                    (Jsonb(document_to_dict(document)), diagram_id, expected_version),
                ).fetchone()
            except psycopg.Error as exc:
                raise RepositoryError(f"Speichern fehlgeschlagen: {exc}") from exc
            if row is None:
                raise ConflictError(f"Das Diagramm {current.name!r} wurde gerade anderswo gespeichert")
            return _info(row)

    def delete(self, diagram_id: int) -> None:
        with self._conn.transaction():
            self._require_owner(self.info(diagram_id))
            self._conn.execute("DELETE FROM diagram WHERE id = %s AND owner = current_user", (diagram_id,))

    def _require_owner(self, info: DiagramInfo) -> None:
        # Zusätzlich zur RLS: Superuser umgehen sie, sollen fremde Diagramme aber auch nicht ändern
        if not info.editable_by(self.user):
            raise NotOwnerError(
                f"Das Diagramm {info.name!r} gehört {info.owner}; du kannst es nur lesen "
                "oder als eigenes Diagramm speichern"
            )


def _verify(conn, database: str) -> None:
    import psycopg

    try:
        with conn.transaction():
            row = conn.execute("SELECT marker, schema_version FROM erd_repository_info").fetchone()
    except psycopg.errors.UndefinedTable as exc:
        raise NotARepositoryError(
            f"Die Datenbank {database!r} ist kein Repository des ER-Diagramm-Editors – dort wird nichts gespeichert"
        ) from exc
    except psycopg.Error as exc:
        raise RepositoryError(f"Repository {database!r} nicht lesbar: {exc}") from exc
    if row is None or row["marker"] != REPOSITORY_MARKER:
        raise NotARepositoryError(f"Die Datenbank {database!r} ist kein Repository des ER-Diagramm-Editors")
    if row["schema_version"] > SCHEMA_VERSION:
        raise RepositoryError(
            f"Das Repository hat Schemaversion {row['schema_version']}, dieses Programm kennt höchstens "
            f"{SCHEMA_VERSION} – bitte das Programm aktualisieren"
        )


def _info(row) -> DiagramInfo:
    return DiagramInfo(row["id"], row["name"], row["owner"], row["version"], row["changed_at"])
