"""Gemeinsame Fixtures: das Testschema aus PROJEKT.md, Abschnitt 11, als neutrales Modell."""

import os

# Qt-Tests ohne sichtbares Fenster; muss vor dem ersten Qt-Import gesetzt sein
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# offscreen findet die Systemschriften sonst nicht (realistische Textbreiten)
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))

import pytest  # noqa: E402

from erd_editor.model import (  # noqa: E402
    Column,
    Database,
    Diagram,
    Dialect,
    ForeignKey,
    Index,
    IndexKind,
    Schema,
    Table,
    TableRef,
)


def shop(table: str) -> TableRef:
    return TableRef("shop", None, table)


def pk(*columns: str) -> Index:
    return Index("PRIMARY", IndexKind.PRIMARY, columns)


def col(name: str, data_type: str = "int", nullable: bool = False) -> Column:
    return Column(name, data_type, nullable=nullable)


def build_test_schema(shop_db: str = "shop", master_db: str = "stammdaten") -> Diagram:
    """Testschema mit allen Sonderfällen (MySQL, zwei Datenbanken).

    Die Datenbanknamen sind wählbar, damit der Live-Test gegen
    `erd_test_shop`/`erd_test_stammdaten` (tests/schema/mysql.sql) vergleichen kann.
    """

    def ref(table: str) -> TableRef:
        return TableRef(shop_db, None, table)

    land = Table("land", [col("code", "char(2)"), col("name", "varchar(80)")], [pk("code")])

    kunde = Table(
        "kunde",
        [col("id"), col("name", "varchar(100)"), col("land_code", "char(2)", nullable=True)],
        [pk("id"), Index("ft_name", IndexKind.FULLTEXT, ("name",))],
        # NULL-fähiger, datenbankübergreifender FK
        [ForeignKey("fk_kunde_land", ("land_code",), TableRef(master_db, None, "land"), ("code",))],
        comment="Kundenstamm",
    )
    # 1:1 über UNIQUE-FK
    kundenprofil = Table(
        "kundenprofil",
        [col("id"), col("kunde_id"), col("bio", "text", nullable=True)],
        [pk("id"), Index("uq_kunde", IndexKind.UNIQUE, ("kunde_id",))],
        [ForeignKey("fk_profil_kunde", ("kunde_id",), ref("kunde"), ("id",))],
    )
    # Ziel eines mehrspaltigen FK
    adresse = Table(
        "adresse",
        [col("kunde_id"), col("nr", "smallint"), col("ort", "varchar(80)")],
        [pk("kunde_id", "nr")],
        [ForeignKey("fk_adresse_kunde", ("kunde_id",), ref("kunde"), ("id",))],
    )
    # NOT-NULL-FK, mehrspaltiger FK, zwei FKs auf dieselbe Tabelle
    bestellung = Table(
        "bestellung",
        [
            col("id"),
            col("kunde_id"),
            col("liefer_kunde_id", nullable=True),
            col("liefer_nr", "smallint", nullable=True),
            col("rechnung_kunde_id", nullable=True),
            col("rechnung_nr", "smallint", nullable=True),
        ],
        [pk("id"), Index("ix_kunde", IndexKind.INDEX, ("kunde_id",))],
        [
            ForeignKey("fk_bestellung_kunde", ("kunde_id",), ref("kunde"), ("id",)),
            ForeignKey(
                "fk_lieferadresse", ("liefer_kunde_id", "liefer_nr"), ref("adresse"), ("kunde_id", "nr")
            ),
            ForeignKey(
                "fk_rechnungsadresse",
                ("rechnung_kunde_id", "rechnung_nr"),
                ref("adresse"),
                ("kunde_id", "nr"),
            ),
        ],
    )
    artikel = Table("artikel", [col("id"), col("bezeichnung", "varchar(200)")], [pk("id")])
    # schwache Entität mit zusammengesetztem PK
    bestellposition = Table(
        "bestellposition",
        [col("bestellung_id"), col("pos", "smallint"), col("artikel_id"), col("menge")],
        [pk("bestellung_id", "pos")],
        [
            ForeignKey("fk_pos_bestellung", ("bestellung_id",), ref("bestellung"), ("id",)),
            ForeignKey("fk_pos_artikel", ("artikel_id",), ref("artikel"), ("id",)),
        ],
    )
    kategorie = Table("kategorie", [col("id"), col("name", "varchar(80)")], [pk("id")])
    # n:m-Zwischentabelle
    artikel_kategorie = Table(
        "artikel_kategorie",
        [col("artikel_id"), col("kategorie_id")],
        [pk("artikel_id", "kategorie_id"), Index("ix_kategorie", IndexKind.INDEX, ("kategorie_id",))],
        [
            ForeignKey("fk_ak_artikel", ("artikel_id",), ref("artikel"), ("id",)),
            ForeignKey("fk_ak_kategorie", ("kategorie_id",), ref("kategorie"), ("id",)),
        ],
    )
    # Selbstreferenz
    mitarbeiter = Table(
        "mitarbeiter",
        [col("id"), col("vorgesetzter_id", nullable=True)],
        [pk("id")],
        [ForeignKey("fk_vorgesetzter", ("vorgesetzter_id",), ref("mitarbeiter"), ("id",))],
    )

    return Diagram(
        [
            Database(
                shop_db,
                Dialect.MYSQL,
                [
                    Schema(
                        None,
                        [
                            kunde,
                            kundenprofil,
                            adresse,
                            bestellung,
                            artikel,
                            bestellposition,
                            kategorie,
                            artikel_kategorie,
                            mitarbeiter,
                        ],
                    )
                ],
                charset="utf8mb4",
            ),
            Database(master_db, Dialect.MYSQL, [Schema(None, [land])]),
        ]
    )


@pytest.fixture
def test_schema() -> Diagram:
    return build_test_schema()


@pytest.fixture(scope="session")
def schema_builder():
    """Liefert build_test_schema, damit Tests eigene Datenbanknamen wählen können."""
    return build_test_schema


@pytest.fixture(scope="session")
def qapp():
    """Eine QApplication für alle Qt-Tests."""
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def build_schema_test_diagram(database: str = "erd") -> Diagram:
    """Testschema mit Schemaebene (wie PostgreSQL): eine Datenbank, Schemas `shop` und `stammdaten`."""
    mysql = build_test_schema("shop", "stammdaten")
    schemas = []
    for db in mysql.databases:
        tables = db.schemas[0].tables
        for table in tables:
            for fk in table.foreign_keys:
                fk.referenced_table = TableRef(database, fk.referenced_table.database, fk.referenced_table.table)
        schemas.append(Schema(db.name, tables))
    return Diagram([Database(database, Dialect.POSTGRESQL, schemas)])


@pytest.fixture
def schema_diagram() -> Diagram:
    return build_schema_test_diagram()


@pytest.fixture(autouse=True)
def _settings_in_tmp(monkeypatch, tmp_path):
    """Programmeinstellungen (QSettings) in eine temporäre INI-Datei statt in die Windows-Registry."""
    from PySide6.QtCore import QSettings

    from erd_editor.ui import toolbar

    ini = str(tmp_path / "settings.ini")
    monkeypatch.setattr(toolbar, "QSettings", lambda *a: QSettings(ini, QSettings.Format.IniFormat))


@pytest.fixture(autouse=True)
def _repository_server_answers(monkeypatch):
    """Erreichbarkeitsprüfung des Repositorys ohne echtes Netzwerk: Server antwortet.
    Tests für „nicht erreichbar“ ersetzen `RepositoryMixin.repository_probe` selbst."""
    from erd_editor.ui.repository import RepositoryMixin

    monkeypatch.setattr(RepositoryMixin, "repository_probe", staticmethod(lambda profile, timeout=None: True))


@pytest.fixture(autouse=True)
def _no_modal_dialogs(monkeypatch):
    """Modale Dialoge, die ein Test nicht selbst ersetzt, lassen ihn scheitern statt hängen.

    Tests ersetzen `exec` der jeweiligen Dialogklasse bzw. `QMessageBox.question` & Co.
    selbst – das hat Vorrang vor dieser Sicherung.
    """
    from PySide6.QtWidgets import QDialog, QMessageBox

    def blocked(name):
        def fail(*_args, **_kwargs):
            raise AssertionError(f"Modaler Dialog im Test nicht ersetzt: {name}")
        return fail

    monkeypatch.setattr(QDialog, "exec", blocked("QDialog.exec"))
    for name in ("question", "information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, blocked(f"QMessageBox.{name}"))
