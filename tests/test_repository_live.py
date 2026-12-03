"""Zentraler Diagrammspeicher gegen einen echten PostgreSQL-Server.

Legt zwei Wegwerf-Rollen (`erd_test_repo_anna` als Owner, `erd_test_repo_ben` als Leser)
und die Wegwerf-Datenbank `erd_test_repository` an und räumt alles wieder ab.
Das Aufräumen (DROP) machen nur die Tests – das Programm selbst löscht nie.
"""

import secrets

import pytest

from erd_editor.model import Column, Database, Diagram, Dialect, Index, IndexKind, Schema, Table
from erd_editor.persistence.document import DiagramDocument, document_to_dict
from erd_editor.persistence.repository import (
    ConflictError,
    NameTakenError,
    NotARepositoryError,
    NotOwnerError,
    Repository,
    RepositoryError,
    RepositoryExistsError,
    RepositoryProfile,
    create_repository,
)

psycopg = pytest.importorskip("psycopg")

REPO = "erd_test_repository"
ANNA = "erd_test_repo_anna"
BEN = "erd_test_repo_ben"


def _keyring(account):
    try:
        import keyring

        return keyring.get_password("erd-editor-test", account)
    except Exception:
        return None


def _cleanup(admin):
    admin.execute(f"DROP DATABASE IF EXISTS {REPO} WITH (FORCE)")
    for role in (ANNA, BEN):
        admin.execute(f"DROP ROLE IF EXISTS {role}")


@pytest.fixture(scope="module")
def server():
    pw = _keyring("postgres")
    if pw is None:
        pytest.skip("kein PostgreSQL-Passwort")
    try:
        admin = psycopg.connect(host="localhost", user="postgres", password=pw, dbname="postgres", autocommit=True)
    except psycopg.Error as exc:
        pytest.skip(f"PostgreSQL nicht erreichbar: {exc}")
    passwords = {ANNA: secrets.token_hex(16), BEN: secrets.token_hex(16)}
    try:
        _cleanup(admin)
        admin.execute(f"CREATE ROLE {ANNA} LOGIN CREATEDB PASSWORD '{passwords[ANNA]}'")
        admin.execute(f"CREATE ROLE {BEN} LOGIN PASSWORD '{passwords[BEN]}'")
        anna = RepositoryProfile("localhost", None, ANNA, REPO)
        create_repository(anna, passwords[ANNA])
        yield {
            "admin": admin,
            "anna": (anna, passwords[ANNA]),
            "ben": (RepositoryProfile("localhost", None, BEN, REPO), passwords[BEN]),
            "postgres": (RepositoryProfile("localhost", None, "postgres", REPO), pw),
        }
    finally:
        _cleanup(admin)
        admin.close()


def _open(server, who):
    return Repository.open(*server[who])


def _document(table="kunde") -> DiagramDocument:
    t = Table(table, [Column("id", "integer", False)], [Index("kunde_pkey", IndexKind.PRIMARY, ("id",))])
    return DiagramDocument(Diagram([Database("shop", Dialect.POSTGRESQL, [Schema("public", [t])], modeled=True)]))


def test_marker_and_owner_of_database(server):
    with _open(server, "anna") as repo:
        assert repo.user == ANNA


def test_save_and_load_roundtrip(server):
    with _open(server, "anna") as repo:
        info = repo.save_new("Roundtrip", _document())
        assert info.owner == ANNA and info.version == 1
        doc, loaded = repo.load(info.id)
        assert document_to_dict(doc) == document_to_dict(_document())
        assert loaded == info
        assert info in repo.list_diagrams()


def test_overwrite_increments_version_and_detects_conflict(server):
    with _open(server, "anna") as repo:
        info = repo.save_new("Konflikt", _document())
        second = repo.save(info.id, _document("kunde2"), info.version)  # „Rechner 1“
        assert second.version == info.version + 1
        with pytest.raises(ConflictError):  # „Rechner 2“ hatte noch Version 1 geladen
            repo.save(info.id, _document("kunde3"), info.version)
        doc, _ = repo.load(info.id)
        assert doc.diagram.databases[0].schemas[0].tables[0].name == "kunde2"


def test_same_name_twice_for_one_owner_is_refused(server):
    with _open(server, "anna") as repo:
        repo.save_new("Doppelt", _document())
        with pytest.raises(NameTakenError):
            repo.save_new("Doppelt", _document())


def test_reader_needs_grant_connect(server):
    with pytest.raises(RepositoryError):
        _open(server, "ben")


def test_reader_can_read_but_not_write(server):
    with _open(server, "anna") as repo:
        info = repo.save_new("Nur lesen", _document())
    server["admin"].execute(f"GRANT CONNECT ON DATABASE {REPO} TO {BEN}")
    try:
        with _open(server, "ben") as repo:
            doc, loaded = repo.load(info.id)
            assert loaded.owner == ANNA and not loaded.editable_by(repo.user)
            with pytest.raises(NotOwnerError):
                repo.save(info.id, _document("fremd"), loaded.version)
            with pytest.raises(NotOwnerError):
                repo.delete(info.id)
            # eigene Kopie unter demselben Namen ist erlaubt (Name je Owner eindeutig)
            copy = repo.save_new("Nur lesen", doc)
            assert copy.owner == BEN
        # Auch am Programm vorbei verhindert die Datenbank das Schreiben (RLS)
        profile, pw = server["ben"]
        with psycopg.connect(host="localhost", user=BEN, password=pw, dbname=REPO, autocommit=True) as conn:
            assert conn.execute("UPDATE diagram SET name = 'x' WHERE id = %s", (info.id,)).rowcount == 0
            assert conn.execute("DELETE FROM diagram WHERE id = %s", (info.id,)).rowcount == 0
            with pytest.raises(psycopg.Error):  # Diagramm im Namen von anna anlegen
                conn.execute("INSERT INTO diagram (name, owner, content) VALUES ('fake', %s, '{}')", (ANNA,))
            with pytest.raises(psycopg.Error):  # eigenes Diagramm an anna weitergeben
                conn.execute("UPDATE diagram SET owner = %s WHERE id = %s", (ANNA, copy.id))
            with pytest.raises(psycopg.Error):  # Kennung ändern
                conn.execute("UPDATE erd_repository_info SET marker = 'x'")
        with _open(server, "anna") as repo:
            assert repo.info(info.id).version == 1
    finally:
        server["admin"].execute(f"REVOKE CONNECT ON DATABASE {REPO} FROM {BEN}")


def test_superuser_is_stopped_by_program(server):
    with _open(server, "anna") as repo:
        info = repo.save_new("Superuser", _document())
    with _open(server, "postgres") as repo:
        with pytest.raises(NotOwnerError):
            repo.save(info.id, _document("fremd"), info.version)


def test_existing_database_is_never_used_for_creation(server):
    with _open(server, "anna") as repo:
        before = repo.list_diagrams()
    with pytest.raises(RepositoryExistsError):
        create_repository(*server["anna"])
    with _open(server, "anna") as repo:
        assert repo.list_diagrams() == before


def test_foreign_database_is_not_a_repository(server):
    profile, pw = server["postgres"]
    with pytest.raises(NotARepositoryError):
        Repository.open(RepositoryProfile(profile.host, profile.port, profile.user, "postgres"), pw)
