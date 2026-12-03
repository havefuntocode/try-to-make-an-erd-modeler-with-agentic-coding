"""Zentraler Diagrammspeicher (Repository) – Teil ohne Server."""

from datetime import datetime, timezone

import pytest

from erd_editor.persistence import credentials
from erd_editor.persistence.repository import (
    REPOSITORY_MARKER,
    SCHEMA_STATEMENTS,
    DiagramInfo,
    RepositoryError,
    RepositoryProfile,
    create_repository,
)

SCHEMA = "\n".join(SCHEMA_STATEMENTS).upper()


def test_schema_never_drops_or_reuses():
    assert "DROP " not in SCHEMA
    assert "IF NOT EXISTS" not in SCHEMA


def test_schema_has_marker():
    assert any("erd_repository_info" in s and REPOSITORY_MARKER in s for s in SCHEMA_STATEMENTS)


def test_owner_rule_is_enforced_by_database():
    assert "ALTER TABLE DIAGRAM ENABLE ROW LEVEL SECURITY" in SCHEMA
    assert "ALTER TABLE DIAGRAM FORCE ROW LEVEL SECURITY" in SCHEMA  # auch für den Tabellen-Owner
    for command in ("INSERT", "UPDATE", "DELETE"):
        assert any(f"FOR {command}" in s and "OWNER = CURRENT_USER" in s for s in SCHEMA.split("\n"))


def test_profile_label_and_account():
    profile = RepositoryProfile("db.example", 5433, "anna", "erd_repository")
    assert profile.label == "anna@db.example:5433/erd_repository"
    assert credentials.repository_account(profile) == "repository:postgresql://anna@db.example:5433/erd_repository"


def test_repository_account_differs_from_connection_account():
    from erd_editor.model import ConnectionProfile, Dialect

    conn = ConnectionProfile("x", Dialect.POSTGRESQL, "localhost", 5432, "anna")
    repo = RepositoryProfile("localhost", 5432, "anna")
    assert credentials.account(conn) != credentials.repository_account(repo)


def test_editable_only_by_owner():
    info = DiagramInfo(1, "Shop", "anna", 1, datetime.now(timezone.utc))
    assert info.editable_by("anna")
    assert not info.editable_by("ben")


def test_create_needs_name():
    with pytest.raises(RepositoryError):
        create_repository(RepositoryProfile(user="x", database="  "), None)
