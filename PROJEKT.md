# ER-Diagramm-Editor – Projektbeschreibung

> Arbeitstitel. Ersatz für den EER-Diagramm-Editor, der in der MySQL Workbench nicht mehr enthalten ist.

## 1. Ziel

Eine Windows-Desktop-Anwendung, die Datenbankschemas als ER-Diagramm darstellt:
Entitäten mit Attributen, Primär- und Fremdschlüsseln sowie Indexen, die Beziehungen
zwischen den Entitäten und die Datenbanken als umschließende Behälter. Das Diagramm
muss sich drucken und als PDF exportieren lassen.

Schwerpunkt der ersten Version ist das **Darstellen** bestehender Schemas.
Bearbeiten und Forward Engineering folgen in späteren Ausbaustufen.

Unterstützte Dialekte: **MySQL**, **MariaDB**, **PostgreSQL**, **Microsoft SQL Server**.

## 2. Technik

| Bereich | Wahl |
|---|---|
| Sprache | Python 3.12+ |
| Oberfläche | PySide6 (Qt 6.7+), `QGraphicsScene` / `QGraphicsView` |
| Stil | Qt-Stil `windows11` oder Fusion mit eigener Hell/Dunkel-Palette |
| MySQL, MariaDB | PyMySQL |
| PostgreSQL | psycopg |
| SQL Server | pyodbc |
| Passwörter | `keyring` (Windows-Anmeldeinformationsverwaltung; macOS-Schlüsselbund; Linux: Secret Service – GNOME Keyring/KWallet) |
| Auto-Layout | networkx (Raster oder kraftbasiert) |
| Icons | Eigene SVGs über `QSvgRenderer` (Diagramm: `resources/icons`, Symbolleiste: `resources/toolbar`, erzeugt mit `tools/make_toolbar_icons.py`) |
| Drucken/PDF | `QPrinter`, `QPdfWriter`, Druckvorschau |
| Auslieferung | PyInstaller (oder Nuitka) als Windows-`.exe` |
| Entwicklung | VS Code mit Coding-Agent |

Keine Docker-Abhängigkeit. Das Programm ist eine normale, per Doppelklick startbare Anwendung.

## 3. Architektur

Strikte Trennung in drei Schichten:

1. **Dialekt-Adapter** lesen das Schema aus der jeweiligen Datenbank.
2. **Neutrales Modell** beschreibt das Schema unabhängig vom Dialekt.
3. **Darstellung** kennt nur das neutrale Modell, nie den Dialekt.

Das Zeichnen der Linienenden (Notation) ist ein austauschbares Modul.

Vorschlag für die Ordnerstruktur:

```
erd_editor/
  main.py
  model/          # neutrales Datenmodell (dataclasses)
  adapters/       # base.py, mysql.py, postgres.py, mssql.py
  analysis/       # Kardinalitäten, identifizierende Beziehungen
  diagram/        # Scene, EntityItem, ContainerItem, RelationItem
  notation/       # base.py, crowsfoot.py (später uml.py, minmax.py, idef1x.py)
  layout/         # Auto-Layout
  persistence/    # Laden/Speichern des Diagramms (JSON)
  export/         # Drucken, PDF (später PNG, SVG)
  resources/      # SVG-Icons
tests/
  schema/         # gemeinsames Testschema für alle drei Dialekte
```

## 4. Neutrales Datenmodell

- **Diagramm** – enthält eine oder mehrere Datenbanken
- **Datenbank** – Name, Dialekt, Verbindungsprofil, Server/Version, Zeichensatz/Kollation, Farbe
- **Schema** – nur bei PostgreSQL und SQL Server (`public`, `dbo`, …); bei MySQL ist Datenbank = Schema
- **Tabelle** – Name, Kommentar, Spalten, Indexe, Checks
- **Spalte** – Name, nativer Datentyp, NULL-fähig, Default, Kommentar, ist PK, ist FK, ist indiziert
- **Index** – Name, Typ (PRIMARY, UNIQUE, INDEX, FULLTEXT, …), Spalten in Reihenfolge
- **Check** – Name, nativer Ausdruck (ohne `CHECK (…)`), benutzte Spalten (aus dem Ausdruck);
  nur auf Tabellenebene, weil die Datenbanken Spalten- und Tabellen-Checks gleich speichern
- **Beziehung** – FK-Name, Quelltabelle und -spalten, Zieltabelle und -spalten,
  identifizierend ja/nein, Kardinalität, optionale manuelle Überschreibungen

Datentypen werden zur Anzeige **nativ** übernommen, so wie die Datenbank sie liefert.
Ein Typ-Mapping zwischen Dialekten wird erst für Forward Engineering benötigt.

## 5. Schema einlesen (Reverse Engineering, lesend)

| Information | MySQL | PostgreSQL | SQL Server |
|---|---|---|---|
| Tabellen, Spalten | `information_schema` | `information_schema` | `information_schema` / `sys` |
| PK, FK | `TABLE_CONSTRAINTS`, `KEY_COLUMN_USAGE`, `REFERENTIAL_CONSTRAINTS` | `information_schema` bzw. `pg_constraint` | `sys.foreign_keys`, `sys.foreign_key_columns` |
| Indexe | `information_schema.STATISTICS` | `pg_catalog` (`pg_index`, `pg_class`) | `sys.indexes`, `sys.index_columns` |
| Kommentare | `COLUMN_COMMENT`, `TABLE_COMMENT` | `pg_description` | `sys.extended_properties` |
| Checks | `TABLE_CONSTRAINTS` + `CHECK_CONSTRAINTS` (ab 8.0.16; MariaDB nur `CHECK_CONSTRAINTS`) | `pg_constraint` (`contype = 'c'`) | `sys.check_constraints` |

Reihenfolge der Umsetzung: **MySQL → PostgreSQL → SQL Server.**
Der zweite Adapter prüft, ob das neutrale Modell trägt.

## 6. Darstellung

### Entität (Box)
- Kopfzeile mit Tabellenname
- Attributliste: Icon, Spaltenname, Datentyp
- Abgesetzter Indexbereich unten: Indexname, Typ, Spalten
- Abgerundete Ecken, flache Farben, gut lesbare Schrift

### Icons
- **PK:** goldener Schlüssel
- **FK:** Schlüssel in zweiter Farbe (blau oder grau)
- **PK + FK:** kombiniertes Symbol (z. B. goldener Schlüssel mit blauem Punkt)
- Optional übrige Spalten: Raute gefüllt = NOT NULL, Raute leer = NULL-fähig
- Indizierte Spalten mit kleinem Zusatzsymbol markieren
- UNIQUE (Zusatzsymbol, lila „U“-Plakette; gefüllt/leer wie bei den Rauten):
  - **gefüllt:** Spalte ist allein eindeutig (einspaltiger UNIQUE-Index)
  - **leer:** Spalte ist Teil einer eindeutigen Kombination (mehrspaltiger UNIQUE-Index) –
    nur die Kombination ist eindeutig, nicht die einzelne Spalte
  - Vorrang: allein eindeutig > Teil einer Kombination > indiziert; PK-Spalten ohne
    Zusatzsymbol, außer sie haben zusätzlich einen eigenen einspaltigen UNIQUE-Index
  - Tooltip der Spalte listet ihre Indexe, z. B. „UNIQUE uq_code (code)“ oder
    „Teil von UNIQUE uq_termin (kunde_id, datum)“
- CHECK (grünes Häkchen in eigener Spalte direkt hinter dem Datentyp; gefüllt/leer):
  - **gefüllt:** es gibt einen Check nur für diese Spalte
  - **leer:** Spalte ist Teil eines Checks über mehrere Spalten
  - Option „Checks im Indexbereich“ (Ansicht, Standard aus, im Layout gespeichert):
    `CHECK name: ausdruck` unter den Indexen, lange Ausdrücke gekürzt, Tooltip zeigt alles

### Datenbank als Behälter
- Rechteck hinter den Entitäten, Kopfzeile mit Datenbankname, Server/Version, Zeichensatz
- **Mehrere Datenbanken in einem Diagramm**, jede in eigener Farbe
- Druckfreundlich: helle Pastellfüllung, kräftigerer Rand, Beschriftung; auch in Schwarz-Weiß unterscheidbar
- Rahmen verschieben → Entitäten wandern mit; Entität an den Rand ziehen → Rahmen wächst
- Jede Entität gehört genau zu einer Datenbank
- Schemas (PostgreSQL, SQL Server) als hellere innere Rechtecke
- Jeder Behälter hat sein eigenes Verbindungsprofil; Datenbanken verschiedener Server
  und Dialekte können nebeneinander stehen

### Beziehungen
- Linie von der FK-Spalte zur referenzierten Tabelle
- **Identifizierend** (FK-Spalten vollständig im PK der Kindtabelle, schwache Entität): durchgezogene Linie
- **Nicht-identifizierend:** gestrichelte Linie
- Datenbankübergreifende FKs (nur MySQL, gleicher Server) laufen über Rahmengrenzen

### Notation
- Version 1: **Krähenfuß (IE)**
- Später: (min,max), IDEF1X – nur Linienenden und Beschriftung tauschen (UML bewusst nicht)
- Chen-Notation als eigene konzeptionelle Ansicht (Rauten, Ovale) – spätere Ausbaustufe

### Kardinalitäten (automatisch abgeleitet)
- FK-Spalte NULL-fähig → optional (0..1), sonst verpflichtend (1..1)
- UNIQUE-Index auf den FK-Spalten oder FK = PK → 1:1, sonst 1:n
- „Elternteil hat mindestens ein Kind“ ist nicht aus dem Schema ableitbar → später manueller Schalter

### Sonderfälle, die sauber gezeichnet werden müssen
- Selbstreferenz (z. B. `mitarbeiter.vorgesetzter_id`)
- Mehrspaltige Fremdschlüssel
- Mehrere FKs zwischen denselben zwei Tabellen
- Zwischentabellen für n:m (zwei identifizierende Beziehungen)

## 7. Interaktion

- Verbindung anlegen, Dialekt wählen, Datenbank/Schema auswählen
- Schema einlesen, Diagramm automatisch anordnen
- Boxen und Rahmen verschieben, zoomen, scrollen
- „Ganzes Diagramm“ (Strg+0) folgt der Fenstergröße (z. B. Vollbild), bis man selbst
  zoomt; kleine Diagramme höchstens 100 %
- **Neu einlesen ohne Layoutverlust:** neue Tabellen kommen hinzu, bestehende Positionen bleiben

## 8. Speicherung

- Diagrammdatei als JSON, **Schema und Layout getrennt** (Positionen, Farben, Überschreibungen)
- Verbindungsprofile ohne Passwort im JSON; Passwörter über `keyring`

## 9. Drucken und Export

- Druck mit Vorschau, Seitenformat (A4, A3, Hoch-/Querformat)
- PDF-Export
- Später: PNG und SVG (für Artikel und Bücher)

### SQL-Skript (`CREATE …`) – nur neue Datenbanken

Das Programm führt SQL nie selbst aus; es erzeugt ein Skript (Vorschau, Zwischenablage,
Datei). Auch das Skript ist so gebaut, dass es **keine bestehende Datenbank verändern**
kann (Sicherheitsregel, Abschnitt 13):

- Kein `DROP` – die frühere Option „Vorhandene Tabellen vorher löschen“ ist entfernt.
- Kein „falls nicht vorhanden, weiter“ (`IF NOT EXISTS`) – die frühere Option
  „Datenbank/Schema anlegen“ ist ebenfalls entfernt, das Skript legt **immer** neu an.
  Einzige Option: Kommentare übernehmen.
- Kopf jedes Abschnitts erklärt, wie das Skript abbricht.

| Dialekt | Ablauf | Gibt es die Datenbank schon … |
|---|---|---|
| MySQL, MariaDB | `CREATE DATABASE x` (ohne `IF NOT EXISTS`), `USE x`, Tabellen, FKs, Views | Fehler beim `CREATE DATABASE`; der Client stoppt (mysql-Client, Workbench im Standard) |
| SQL Server | Prüfung `IF DB_ID(N'x') IS NOT NULL` → `RAISERROR` + `SET NOEXEC ON`; dann `CREATE DATABASE`, `USE`, … ; am Ende `SET NOEXEC OFF` | Fehlermeldung; alle folgenden Abschnitte werden nur noch übersetzt, nicht ausgeführt – auch über `GO` hinweg und wenn der Client weitermacht (SSMS) |
| PostgreSQL | Datenbank vorher von Hand anlegen und verbinden (Hinweis im Kopf); Skript in `BEGIN … COMMIT`, zuerst eine `DO`-Prüfung | Abbruch, wenn die verbundene Datenbank anders heißt oder schon Tabellen, Views oder Sequenzen enthält; die Transaktion verwirft dann alles, auch wenn psql ohne `ON_ERROR_STOP` weitermacht |

Bekannte Grenze: MySQL/MariaDB kennen in einem einfachen Skript keinen bedingten
Abbruch. Führt man es mit „Fehler ignorieren“ aus (`mysql --force`), läuft es nach dem
gescheiterten `CREATE DATABASE` weiter und legt seine Tabellen in der vorhandenen
Datenbank **zusätzlich** an. Gelöscht oder geändert wird auch dann nichts (kein `DROP`,
kein `ALTER` an vorhandenen Tabellen; gleichnamige Tabellen scheitern am `CREATE TABLE`).
Der Kopf des Skripts warnt davor.

Mehrere PostgreSQL-Datenbanken in einem Skript: jeder Abschnitt braucht seine eigene
Verbindung; ein Abschnitt in der falschen Datenbank bricht durch die Prüfung ab.

## 10. Umfang

### Version 1
- [x] Neutrales Datenmodell
- [x] MySQL-Adapter (Tabellen, Spalten, PK, FK, Indexe, Kommentare)
- [x] Entitätsboxen mit Icons und Indexbereich
- [x] Datenbank-Behälter, mehrere Datenbanken mit eigenen Farben
- [x] Beziehungen: Krähenfuß, identifizierend/nicht-identifizierend, abgeleitete Kardinalitäten
- [x] Sonderfälle (Selbstreferenz, mehrspaltige FKs, Mehrfach-FKs)
- [x] Auto-Layout
- [x] Verschieben, Zoom
- [x] Darstellungsgröße 100–200 % (Schrift, Boxen, Symbole; gespeichert)
- [x] Datenbank-Rahmen von Hand aufziehen
- [x] Speichern/Laden (JSON), Neu einlesen ohne Layoutverlust
- [x] Passwörter über `keyring` (Verbindungsdialog, Profile ohne Passwort in der Datei)
- [x] Drucken, PDF- und PNG-Export

### Version 2
- [x] PostgreSQL-Adapter
- [x] Schemas als innere Rechtecke (PostgreSQL, SQL Server)
- [x] SQL-Server-Adapter (Windows-Anmeldung oder SQL-Login)
- [x] Darstellungsoptionen: Datentypen ein/aus, nur Schlüsselspalten, Kommentare (dazu: keine Spalten, Indexbereich)
- [x] Mehrere Teildiagramme (z. B. „Bestellwesen“, „Personal“) als Reiter mit eigenem Layout
- [x] Export SVG (PNG ist in Version 1 vorgezogen)
- [x] Undo/Redo (`QUndoStack`) – Layout-Aktionen, Neu einlesen, Datenbanken hinzufügen; Fundament für Version 3
- [x] Manuelle Überschreibungen (schwache Entität, Mindestkardinalität) per Rechtsklick auf die Linie
- [x] Weitere Notationen ((min,max), IDEF1X) – UML bewusst nicht

### Version 3 – Modellieren
Entitäten und Beziehungen selbst anlegen, ohne Datenbankverbindung.

- [x] Datei → Neu; „Neue Datenbank (ohne Verbindung)“ mit Dialektwahl
- [x] Modellierte und eingelesene Datenbanken unterscheiden: eingelesene bleiben
      schreibgeschützt; „Als Modell übernehmen“ macht die Datenbank selbst bearbeitbar
      (Verbindung wird gelöst, „Neu einlesen“ lässt sie danach unverändert);
      Bearbeitungsversuch an eingelesenen Datenbanken → Hinweisfenster „Schreibgeschützt“
- [x] Entität anlegen/bearbeiten (Doppelklick): Name, Kommentar, Spalten
      (Name, Typ, NULL, Default, PK, Auto-Increment)
- [x] Indexe im Tabelleneditor bearbeiten (UNIQUE, INDEX, FULLTEXT …): Reiter „Indexe“,
      Spalten anhaken und ordnen; Umbenennen/Verschieben/Löschen von Spalten wird nachgezogen
- [x] Datentyp-Auswahl je Dialekt (nativ, ohne Mapping)
- [x] Beziehungs-Werkzeug (Strg+B): vom Kind zum Elternteil ziehen, 1:n/1:1 und
      identifizierend/nicht-identifizierend wählen; FK-Spalten werden automatisch
      angelegt (Typ vom PK, bei identifizierend in den PK, bei 1:1 UNIQUE)
- [x] Löschen und Umbenennen mit allen Folgen (abhängige FKs, Positionen, Teildiagramme)
- [x] Beziehung löschen (Rechtsklick auf die Linie), mit oder ohne FK-Spalten
- [x] Alle Bearbeitungen über Undo/Redo
- [x] Szene gezielt aktualisieren statt komplett neu aufbauen
      (Bearbeiten, Rückgängig, Neu einlesen: nur geänderte Boxen und Linien;
      Auswahl und Bildausschnitt bleiben)
- [x] SQL-Export (`CREATE TABLE …`) für MySQL, PostgreSQL und SQL Server
      (Roundtrip-Test gegen alle drei Server: Skript ausführen, wieder einlesen, gleiches Schema)

### Später
- [x] Views als eigene Objektart: einlesen (alle Dialekte, MariaDB über den SQL-Text),
      abgesetzte Box (gestrichelt, kursiv, „VIEW“), gepunktete Abhängigkeitslinien,
      modellieren (Modell bearbeiten → Neue View …, Abhängigkeiten aus dem SQL erkannt),
      SQL-Export in Abhängigkeitsreihenfolge; materialisierte Views noch nicht
- [ ] UNIQUE-Constraints (Stand 2026-11-22: Einlesen in allen Dialekten, Indexbereich,
      1:1-Kardinalität, Tabelleneditor-Reiter „Indexe“, SQL-Export und Roundtrip waren
      schon vorhanden):
  - [x] Eigenes Spaltensymbol: gefüllt = allein eindeutig, leer = Teil einer eindeutigen
        Kombination; Tooltip mit allen Indexen der Spalte (Abschnitt 6, Icons)
  - [ ] Tabelleneditor: Häkchen „UNIQUE“ direkt an der Spalte (heute nur über „Indexe“)
  - [ ] Gefilterte eindeutige Indexe (PostgreSQL `… WHERE …`, SQL Server Filtered Index):
        Bedingung wird nicht gelesen – Index gilt im Modell und im Export als normales
        UNIQUE (strenger als das Original); mindestens kennzeichnen. Ausdrucksindexe
        (`UNIQUE (lower(email))`) noch nicht geprüft
- [x] MariaDB als eigener Dialekt:
  - [x] `Dialect.MARIADB` mit `label` und `mysql_family` (MySQL und MariaDB: keine
        Schemaebene, Backticks, `PRIMARY`); alle Abfragen auf `Dialect.MYSQL` geprüft
  - [x] Einlesen über den MySQL-Adapter (nimmt Profile beider Dialekte an); der Dialekt
        der Datenbank folgt der Serverversion, nicht dem Profil
  - [x] Verbindungsdialog und „Neue Datenbank“ bieten MariaDB an; Rahmen-Kopfzeile und
        SQL-Export zeigen „MariaDB“
  - [x] Typauswahl: MySQL-Typen plus `uuid`, `inet6`, `inet4`; SQL-Export wie MySQL
  - [x] Ältere Diagrammdateien: MySQL-Datenbanken mit MariaDB-Serverversion werden beim
        Laden zu MariaDB; Verbindungsprofile bleiben (Passwort im Tresor hängt am Dialekt)
  - [x] Tests: `tests/test_mariadb.py`, Live-Tests und Roundtrip mit MariaDB-Profil
  - [ ] Später, bei Bedarf: Unterschiede im SQL-Export (z. B. `json` ↔ `longtext`).
        Die `JSON_VALID`-Prüfung bleibt seit den CHECK-Constraints als Check erhalten
- [x] Notizen (Infoboxen): frei oder mit einer Tabelle verbunden, verschieben, Größe ändern,
      Doppelklick bearbeitet, Kontextmenüs (Tabelle, Notiz, freie Fläche), Entf löscht;
      gehören zum Layout der jeweiligen Ansicht (je Teildiagramm eigene Notizen)
- [x] Symbolleiste: Datei, Rückgängig, Modellieren (Datenbank, Tabelle, View, Beziehung,
      Notiz), Zoom/Anordnen, PDF/SQL; eigene SVG-Icons, Tooltips mit Tastenkürzel,
      ausgegraut, wenn nicht möglich; Rechtsklick: nur Symbole / mit Text (gespeichert)
- [ ] ~~Modell mit Datenbank abgleichen (Unterschiede als `ALTER TABLE`)~~ – entfällt:
      bestehende Datenbanken werden nie verändert (siehe Abschnitt 13). Stattdessen
      ein neu modelliertes Modell als **neue** Datenbank anlegen:
  - [x] Variante 1 (2026-11-22): SQL-Skript, das nur neu anlegt und sonst abbricht
        (Abschnitt 9, „SQL-Skript – nur neue Datenbanken“): DROP-Option und
        `IF NOT EXISTS` entfernt, Prüfungen je Dialekt, Hinweise im Skript und im Dialog,
        Tests `tests/test_ddl_safety.py` (auch live gegen alle vier Server)
  - [ ] Variante 2 (offen, noch nicht entschieden): Programm legt die neue Datenbank
        selbst an – nur für modellierte Datenbanken, nur wenn der Name auf dem Server
        frei ist, nie `DROP`. Wäre der erste Schreibzugriff des Programms
- [x] Default-Werte (2026-11-24): Modell, Einlesen, Tooltip und SQL-Export gab es schon;
      Tabelleneditor jetzt mit Regeln: Default-Zelle bei Auto-Increment gesperrt (Wert wird
      geparkt und beim Abwählen von „Auto“ zurückgeholt, z. B. `nextval(...)`), bei PK
      erlaubt (UUID-Schlüssel mit `gen_random_uuid()`/`NEWID()`/`UUID()`), Default `NULL`
      bei NOT-NULL-Spalte wird abgelehnt; Tooltip mit Beispielen an der Spaltenüberschrift
- [x] CHECK-Constraints (2026-11-24):
  - [x] Modell `CheckConstraint` (Name, Ausdruck, Spalten) an der Tabelle, Speichern/Laden;
        `model/checks.py` findet/benennt Spalten im Ausdruck (Zeichenketten, Funktionen,
        Casts ausgenommen); Umbenennen zieht Ausdrücke nach, gelöschte Spalten entfernen Checks
  - [x] Tabelleneditor: Spalte „Check“ (Checks einer Spalte, Name wird vorgeschlagen:
        `<tabelle>_<spalte>_check`) und Reiter „Checks“ (mehrere oder keine Spalte)
  - [x] Tooltip der Spalte listet alle Checks, die sie benutzen
  - [x] SQL-Export: `CONSTRAINT … CHECK (…)` im `CREATE TABLE`, Namen je Schema eindeutig,
        bei MySQL Hinweis „wirkt erst ab 8.0.16“
  - [x] Einlesen aller vier Dialekte; Ausdruck aufgeräumt (`CHECK`, äußere Klammern,
        `NOT VALID`, MySQL-Zeichensatz-Präfixe und escapte Hochkommas). PostgreSQL schreibt
        `IN (…)` als `= ANY (ARRAY[…])` und nach erneutem Einlesen gleichbedeutend um
  - [x] Tests: `tests/test_checks.py`, live `tests/test_checks_live.py` (eigene Datenbanken
        `erd_test_checks`/`_copy`, werden wieder gelöscht)
  - [x] In der Box sichtbar: Häkchen-Symbol je Spalte, Option „Checks im Indexbereich“
- [x] Neues Diagramm beginnt immer mit einer Modell-Datenbank (2026-11-24): Datei → Neu fragt
      Name, Dialekt und Schema ab („Neues Diagramm“); Abbrechen bricht „Neu“ ganz ab, das
      bisherige Diagramm bleibt. Der zuletzt gewählte Dialekt wird vorbelegt (QSettings
      `model/dialect`). Neue Tabelle/View/Beziehung sind nie ausgegraut: ohne Modell-Datenbank
      fragt das Programm, ob es eine anlegen soll, und macht danach direkt weiter.
      Tests: ungeplante modale Dialoge lassen einen Test scheitern statt hängen (`conftest.py`)
- [x] Datei-Dialoge merken sich Orte (2026-11-28): letzter Ordner je Zweck (Diagramm öffnen/
      speichern, Export PDF/PNG/SVG, SQL-Skript), Datei → „Zuletzt geöffnet“ (8 Dateien,
      „Liste leeren“; nicht mehr vorhandene Dateien werden mit Hinweis entfernt)
- [x] Notiz mit Tabelle verbinden, ohne vorher etwas zu markieren (2026-11-28): Kontextmenü
      der Notiz → „Verbinden mit“ (alle Tabellen/Views der Ansicht, markierte zuerst,
      aktuelle angehakt; doppelte Namen als `db.tabelle`), Kontextmenü der Tabelle →
      „Notiz verbinden“ (Notizen mit ihrer ersten Zeile, „bisher: …“ bei anderer Verbindung)
  - [ ] Vormerkung, vielleicht später: Notiz mit gedrückter Strg-Taste auf eine Tabelle
        ziehen, um sie zu verbinden
- [x] Passwortspeicher plattformneutral (2026-11-30): Texte nennen den Speicher je
      Betriebssystem (`credentials.store_name()`/`store_location()`); ohne Schlüsselbund
      (z. B. Linux ohne Desktop) gibt `set_password()` False zurück → Hinweis, Einlesen läuft
      weiter, Passwort wird beim nächsten Mal abgefragt. Kein Klartext-Ersatz (`keyrings.alt`).
      Tests: `tests/test_credentials.py`. SQL-Server-Windows-Anmeldung unter Linux nicht geprüft
- [x] Datenbank umbenennen (2026-12-05): Doppelklick auf die Kopfzeile des Datenbank-Rahmens
      oder Modell bearbeiten → „Datenbank umbenennen …“ (nimmt die Datenbank der markierten
      Tabelle, sonst die einzige Modell-Datenbank, sonst Auswahl). Nur Modell-Datenbanken;
      eingelesene behalten ihren Namen (Hinweis „Schreibgeschützt“). Dialog mit Prüfung
      (leer, vergeben, unverändert). Nachgezogen werden FKs (auch aus anderen Datenbanken),
      View-Abhängigkeiten, Positionen, Farbe, Rahmen, Schema-Rahmen, Notiz-Verbindungen,
      Teildiagramme samt deren Layouts und Linien-Überschreibungen; ein Rückgängig-Schritt.
      Code: `model/editing.rename_database`, `model/layout.rename_database_in_layout`,
      `ui/modeling.RenameDatabaseDialog`, Signal `DiagramScene.database_activated`.
      Tests `tests/test_rename_database.py`. Dialektwechsel bewusst nicht
- [ ] Klären: Michael hatte eine Box ohne DB-Rahmen, die nicht bearbeitbar war
      (Weg unbekannt; laut Code bekommt jede Datenbank einen Rahmen)
- [x] Zentraler Diagrammspeicher in PostgreSQL („Repository“, Idee 2026-12-03, umgesetzt
      auf Branch `repository`, getestet und am 2026-12-05 nach `main` übernommen) – optional,
      JSON-Dateien bleiben daneben:
  - **Ablage als Dokument (Variante A, entschieden):** keine Normalisierung des ER-Modells;
    Schema und Layout als `jsonb` im vorhandenen JSON-Format (inkl. Teildiagramme, Notizen).
    Tabellen etwa `erd_repository_info` (Kennung, Schemaversion), `diagram` (id, Name,
    Owner, Versionszähler, geändert am, Inhalt). Verworfen: voll normalisierte Tabellen je
    Entität/Spalte/Index (jede Modelländerung bräuchte eine Migration)
  - **Nur PostgreSQL** als Repository-Dialekt (entschieden); eingelesen werden kann weiter
    aus allen vier Dialekten
  - **Ein Owner je Diagramm, kein schreibender Mehrbenutzerbetrieb (entschieden):** Owner =
    PostgreSQL-Rolle, die das Diagramm angelegt hat (`current_user`). Nur der Owner ändert
    oder löscht, alle anderen mit Zugriff auf das Repository lesen nur. Durchsetzung in der
    Datenbank selbst (Row-Level Security oder Trigger), nicht nur im Programm; im Editor
    öffnen Nicht-Owner das Diagramm schreibgeschützt („Im Repository speichern“ ausgegraut,
    „Speichern unter“ als lokale Datei oder als eigenes Diagramm geht)
  - **Keine Versionshistorie (entschieden):** Speichern überschreibt. Versionszähler nur als
    Schutz, falls derselbe Owner an zwei Rechnern arbeitet (Zähler beim Speichern vergleichen,
    bei Abweichung Hinweis statt stillem Überschreiben)
  - **Menü:** Datei → „Aus Repository öffnen …“ (Liste mit Name, Owner, geändert am),
    „Im Repository speichern …“; Einstellungen → „Repository-Verbindung …“
  - **Passwort** über `keyring`, eigener Eintrag; Repository-Profil getrennt von den
    Einlese-Profilen, damit ein Einlese-Profil nie zum Schreiben benutzt wird
  - **Sicherheitsregel (Abschnitt 13):** einzige erlaubte Ausnahme vom „nie schreiben“ –
    nur in die eigene Repository-Datenbank. Anlegen nur, wenn der Name auf dem Server frei
    ist; geschrieben wird nur, wenn `erd_repository_info` mit passender Kennung vorhanden
    ist – eine fremde Datenbank lässt sich so nicht versehentlich als Repository angeben
  - **Lesen** (entschieden): alle Rollen, die sich mit der Repository-Datenbank verbinden
    dürfen. Beim Anlegen wird `CONNECT` für `PUBLIC` entzogen; der Admin gibt frei mit
    `GRANT CONNECT ON DATABASE erd_repository TO …` – keine eigene Freigabe-Verwaltung
  - **Owner übertragen** (entschieden): vorerst nicht im Programm; Nicht-Owner speichern
    eine eigene Kopie, der Admin kann den Owner per SQL ändern
  - Umsetzung auf Branch `repository`:
    - [x] Schema und Anlegen der Repository-Datenbank, Zugriff (`persistence/repository.py`:
          `create_repository`, `Repository.open/list_diagrams/load/save_new/save/delete`),
          eigener keyring-Eintrag (`credentials.repository_account`); Tests
          `tests/test_repository.py`, live `tests/test_repository_live.py`
    - [x] Einstellungen → „Repository-Verbindung …“ (`ui/repository_dialog.py`): Server, Port,
          Benutzer, Passwort (keyring), Datenbank; „Verbindung testen“ (Benutzer und Anzahl
          Diagramme, bei fremder Datenbank Hinweis), „Neues Repository anlegen …“ (mit
          Rückfrage, danach Hinweis auf `GRANT CONNECT`), „Verbindung entfernen“ (nur im
          Programm, die Datenbank bleibt). Tests `tests/test_repository_dialog.py`
    - [x] Datei → „Aus Repository öffnen …“ (Liste mit Name, Owner, geändert, Version;
          fremde als „nur lesen“, Filter „Nur meine“), „Im Repository speichern“ (überschreibt,
          bei fremden Diagrammen ausgegraut), „Im Repository speichern unter …“ (eigenes
          Diagramm bzw. Kopie; gleicher eigener Name → Rückfrage zum Überschreiben).
          Strg+S schreibt ein Repository-Diagramm zurück, ein fremdes speichert es als Kopie.
          Versionskonflikt → Hinweis, nichts wird überschrieben. Ohne eingerichtete Verbindung
          wird angeboten, sie einzurichten. Tests `tests/test_repository_ui.py`
    - [x] Schalter Einstellungen → „Repository-Funktionen anzeigen“ (2026-12-04, Standard:
          an, gemerkt): blendet die drei Datei-Menüpunkte und „Repository-Verbindung …“ aus –
          für eine schlanke Ausgabe ohne Datenbank-Schreibzugriff, statt eines eigenen Branches
  - **Entschieden (2026-12-04):** nach dem ausführlichen Test nach `main` übernehmen, keine
    getrennte Version ohne Repository; wer es nicht braucht, blendet es mit dem Schalter aus
- [x] Startseite (2026-12-04, Branch `startfenster`, am 2026-12-05 nach `main` übernommen): Start ohne
      Einlese-Dialog; solange kein Diagramm offen ist, zeigt das Fenster links „Beginnen“
      (Neues Diagramm, Diagrammdatei öffnen, Datenbank einlesen, Aus Repository öffnen –
      dieselben QActions wie im Menü), rechts „Zuletzt geöffnet“ (lokale `.erd.json`) und
      „Repository“ (zuletzt geöffnete/gespeicherte Repository-Diagramme des eingerichteten
      Repositorys, mit Owner). Einfacher Klick öffnet; beim Anzeigen wird **nicht**
      verbunden. Gelöschte Repository-Diagramme werden mit Hinweis aus der Liste entfernt.
      Repository-Teil folgt dem Schalter „Repository-Funktionen anzeigen“. Neu: Datei →
      „Schließen“ (Strg+W) führt zurück zur Startseite. Tests `tests/test_start_page.py`
  - Offen, nur bei Bedarf: mehrere Repositories (mehrere Profile, Liste je Repository)
- Ursprüngliche Idee dazu (2026-12-03):
      Programmstart ohne automatischen Einlese-Dialog:
      Heute öffnet der Start ohne Argumente sofort „Datenbank einlesen“ (`main.py`,
      `QTimer.singleShot(0, window.open_connection_dialog)`) – ein Überbleibsel aus Version 1,
      als Einlesen die einzige Funktion war. Seit Modellieren, Dateien und Repository stört
      das: Wer nur lokal ein Diagramm anlegen und als JSON speichern will, landet zuerst in
      einer Verbindungseinrichtung mit vier Dialekten.
  - **Vorschlag (klein):** leeres Fenster beim Start, Statuszeile weist auf „Neu“, „Öffnen“
    und „Datenbank einlesen“ hin. Unabhängig vom Repository – direkt auf `main` umsetzen und
    in den Branch `repository` übernehmen
  - **Später, größer:** Startseite wie in VS Code mit Neu, Öffnen, Datenbank einlesen, Aus
    Repository öffnen und der Liste „Zuletzt geöffnet“
  - Michael (2026-12-03): leeres Fenster zum Start gefällt ihm. Im leeren Fenster direkt
    anklickbar: die zuletzt geöffneten lokalen Diagramme (`.erd.json`) **und** die
    Repository-Diagramme (z. B. zuletzt geöffnete oder eigene; Liste nur, wenn eine
    Repository-Verbindung eingerichtet ist – ohne Passwort im keyring nicht automatisch
    verbinden)
  - Zur Klarstellung (bleibt so): Datei → Neu fragt Name, **Dialekt** und Schema der ersten
    Modell-Datenbank ab. Das ist keine Verbindung – der Dialekt bestimmt nur Datentypen im
    Tabelleneditor und den SQL-Export; das Diagramm bleibt lokal. Das Repository ist
    optional und meldet sich nur über seine drei Menüpunkte; Strg+S speichert ein neues
    Diagramm wie bisher als `.erd.json`
- [ ] Forward Engineering mit Typ-Mapping zwischen Dialekten
- [ ] Mehrseitiger Druck (Poster) für große Diagramme
- [ ] n:m-Zwischentabellen optional als eine Linie
- [ ] Chen-Ansicht
- [ ] Optional: Anbindung an generative KI (Idee 2026-11-30, noch nicht entschieden)
  - Nutzen: Schema in Klartext erklären, Fragen zum Modell beantworten („Was hängt an
    `kunde`?“), Kommentare und Teildiagramme vorschlagen, Designschwächen finden (FK ohne
    Index, Tabellen ohne PK, uneinheitliche Namen), erste Entwürfe für Modell-Datenbanken
  - Weg A (Favorit für den Anfang): Editor als **MCP-Server** – Claude Desktop o. Ä. fragt
    das Modell ab; zuerst nur lesende Werkzeuge (`list_tables`, `describe_table`,
    `find_relations`), später evtl. Modelltabellen anlegen
  - Weg B: Assistent-Fenster im Editor, LLM über Claude-API oder lokal über Ollama
    – Michael findet Weg B inzwischen spannender (2026-12-01, noch nicht entschieden).
    Geplant, falls umgesetzt (eigener Branch, `main` bleibt unberührt):
    - **Oberfläche:** Chatfenster rechts als `QDockWidget`, ein-/ausblendbar per Button in
      der Symbolleiste (wie die Seitenleiste in VS Code); links bleibt das Diagramm
    - **Ablauf („Zauberhand“):** Nutzer beschreibt das Vorhaben („Immobilienverwaltung mit
      Objekten, Mietern und Mietzahlungen“) → „Erstelle mir daraus ein ER-Diagramm“ →
      Claude ruft Werkzeuge auf: erst Tabellen (Boxen erscheinen nacheinander), dann
      Beziehungen, zum Schluss Auto-Layout (Diagramm wird entzerrt)
    - **Werkzeuge** (anbieterneutral, nur Modell-Datenbanken): `create_table(name, columns)`,
      `create_relationship(child, parent, kind)`, `auto_layout()`; ein KI-Durchgang = ein
      Undo-Schritt
    - **Anbieter-Adapter** wie bei den Dialekten: `ki/base.py` (neutral), `ki/claude.py`
      zuerst, später z. B. `ki/ollama.py` – mildert die Herstellerabhängigkeit
    - **Technik:** Claude-Messages-API mit Tool Use, Schleife im Editor selbst (Werkzeuge
      ändern das Modell im laufenden Programm); Aufruf im Hintergrund-Thread, Antwort per
      Streaming; Modell standardmäßig `claude-opus-5-5`
    - **Einstellungen:** Menü „Einstellungen → KI-Assistent“: API-Schlüssel (im `keyring`,
      wie die DB-Passwörter), Modellwahl; ohne Schlüssel bleibt der Editor wie bisher
    - **API-Zugang und Kosten:** Konto auf platform.claude.com (getrennt vom Claude-Abo),
      Zahlungsdaten, Prepaid-Guthaben in US-Dollar, API-Schlüssel erzeugen. Begrenzung:
      Guthaben z. B. 10 $ **ohne automatische Nachladung** – mehr kann nicht verbraucht
      werden; zusätzlich Ausgabenlimits in der Konsole. Grobe Schätzung: ein Diagramm wie die
      Immobilienverwaltung kostet wenige Cent bis ca. 20 Cent
    - **Schritte:** (1) Branch + leeres Chatfenster, Button, Menü (2) Einstellungsdialog mit
      Schlüssel im `keyring` (3) einfacher Chat mit Streaming (4) Werkzeuge: Tabellen und
      Beziehungen, Boxen erscheinen nacheinander (5) Auto-Layout am Schluss, ein Undo-Schritt
      (6) Tests mit simuliertem Claude (keine API-Kosten)
  - Vergleich: MCP-Server (Weg A) verursacht keine Zusatzkosten (läuft über das Claude-Abo,
    keine Zahlungsdaten bei der API) und ist weniger Aufwand, der Chat liegt dann aber in
    Claude Desktop statt im Editor. Der „Zauberhand“-Effekt ist bei beiden gleich, die
    Werkzeuge wären dieselben – Weg A ließe sich später zusätzlich anbieten
  - Regeln: KI sieht nur das Modell im Editor, **nie** eine Datenbankverbindung (Abschnitt 13);
    schreiben höchstens in Modell-Datenbanken, eingelesene bleiben schreibgeschützt;
    Vorschläge statt Automatik, alles über Undo/Redo; Funktion optional, weil das Schema bei
    Cloud-Modellen den Rechner verlässt (Alternative: lokales Modell)

## 11. Testen

Ein gemeinsames **Testschema**, das in MySQL, PostgreSQL und SQL Server eingespielt wird
(lokal installierte Datenbanken, kein Docker nötig). Es enthält alle Sonderfälle:

- schwache Entität mit zusammengesetztem PK (z. B. `bestellposition`)
- n:m-Zwischentabelle (z. B. `artikel_kategorie`)
- Selbstreferenz (`mitarbeiter.vorgesetzter_id`)
- mehrspaltiger FK
- zwei FKs zwischen denselben Tabellen
- 1:1-Beziehung über UNIQUE-FK
- NULL-fähiger und NOT-NULL-FK
- verschiedene Indextypen inkl. FULLTEXT (MySQL)
- Spalten- und Tabellenkommentare
- bei MySQL zusätzlich ein FK in eine zweite Datenbank

CHECK-Constraints stehen bewusst **nicht** im Testschema: `tests/test_checks_live.py` legt je
Server eigene Wegwerf-Datenbanken (`erd_test_checks`, `erd_test_checks_copy`) an und löscht sie
wieder – so muss `erd_test_shop` nicht neu eingespielt werden.

## 12. Hinweise für die Entwicklung

- Umgebung: `.venv` (Python 3.11), Projekt editierbar installiert (`pip install -e .`)
- Tests: `.venv\Scripts\python -m pytest -q` (Qt läuft dabei ohne Fenster)
- Start: `.venv\Scripts\python -m erd_editor.main` (ohne Argumente öffnet „Datenbank einlesen“)
- Testschema `erd_test_shop` ist eingespielt in MySQL 8.4 (Port 3306) und MariaDB 13 (Port 3307),
  jeweils mit `erd_test_stammdaten`, sowie in PostgreSQL und SQL Server (`tests/schema/*.sql`)
- Live-Tests holen Passwörter aus dem keyring, Dienst `erd-editor-test`:
  Konten `root` (MySQL), `root@mariadb` (MariaDB) und `postgres` (PostgreSQL);
  SQL Server per Windows-Anmeldung
- MariaDB läuft über den MySQL-Adapter; er gleicht die Abweichungen an MySQL 8 an
  (Anzeigebreite `int(11)` → `int`, gequotete Defaults `'abc'`/`NULL` → `abc`/None)
- MariaDB ist ein eigener Dialekt (`Dialect.MARIADB`). Wo MySQL und MariaDB gleich
  behandelt werden, `dialect.mysql_family` abfragen statt `is Dialect.MYSQL`;
  Anzeigenamen über `dialect.label`. Dicts je Dialekt (`COMMON_TYPES`, `ID_TYPES`,
  `DEFAULT_SCHEMAS`, `INDEX_KINDS`, `DEFAULT_USERS`) brauchen einen MariaDB-Eintrag
- Dialekt-Auswahl in Tests über `findData(Dialect.X.value)`, nicht über die Listenposition
- Spaltensymbole (`diagram/markers.py`, ohne Qt): `ColumnMarker(icon, extra)` mit
  `KeyIcon` (Hauptsymbol) und `ExtraIcon` (`indexed`, `unique`, `unique_part`; Wert =
  SVG-Name in `resources/icons`), dazu `CheckIcon` (`check`, `check_part`) in eigener
  Spalte hinter dem Datentyp. `column_index_notes()` liefert die Tooltip-Zeilen.
  Neue Symbole: SVG anlegen und in `ExtraIcon`, `KeyIcon` bzw. `CheckIcon` eintragen –
  `test_all_icons_are_valid_svg` prüft alle
- SQL-Export (`export/ddl.py`): `generate_statements()` liefert die Anweisungen inkl. der
  Prüfungen (SQL Server: `IF DB_ID … SET NOEXEC ON`, PostgreSQL: `BEGIN`, `DO $$ … $$`,
  `COMMIT`); `generate_script()` ergänzt Kopf, Hinweise (`SCRIPT_HINTS`) und bei SQL Server
  das abschließende `SET NOEXEC OFF`. Die Live-Tests in `tests/test_ddl_safety.py` legen
  eine Wegwerf-Datenbank `erd_test_safety` an und räumen sie wieder ab
- Die Anwendung selbst speichert Passwörter unter dem Dienst `erd-editor`
- Tests, die ein echtes Menü oder einen Dialog öffnen würden, nicht mit `exec()` schreiben,
  sondern das Menü bauen und Aktionen direkt auslösen (sonst hängt der Testlauf)
- Modale Dialoge nicht direkt aus einem Maus-Handler eines Szenen-Items öffnen, sondern
  per `QTimer.singleShot(0, …)` danach – sonst bleibt das Item Mouse-Grabber und fängt
  alle weiteren Klicks ab (siehe `EntityItem.mouseDoubleClickEvent`)
- `QTest.mouseDClick` schickt nur das DblClick-Ereignis ohne vorheriges Drücken/Loslassen;
  für realistische Doppelklicks `mousePress`, `mouseRelease`, `mouseDClick`, `mouseRelease`
- Views stehen als `Table` mit `kind=VIEW` in derselben Liste wie Tabellen; `definition`
  enthält nur den SELECT-Teil (MySQL: ohne eigenen Datenbanknamen), `view_dependencies`
  die benutzten Objekte. `_tables()` im SQL-Export liefert nur echte Tabellen
- Notizen liegen in `Layout.notes` (`Note`: id, text, frame, entity) und laufen damit über
  `record_layout()`/Rückgängig, Speichern und Teildiagramme; Szene: `apply_notes()`,
  Bedienung im `NotesMixin` (`ui/notes.py`). Verschieben einer Tabelle von Hand nimmt
  ihre Notiz nicht mit, „Automatisch anordnen“ schon
- Testschema enthält drei Views (`v_kunde_land`, `v_bestellsumme`, `v_kunde_bestellungen`)
- Modelländerungen, Rückgängig und Neu einlesen laufen über `show_view(..., keep_view=True)`
  → `DiagramScene.update_diagram()`; nur bei geänderten Datenbanken/Schemas/Farben/
  Darstellungsgröße wird über `load()` komplett neu aufgebaut
- Der Tabelleneditor liefert Indexe **und Checks** mit den **neuen** Spaltennamen
  (`replace_table(..., final_indexes=True)`), Fremdschlüssel mit den alten
- CHECK-Constraints: Ausdruck ist nativer SQL-Text, `CheckConstraint.columns` wird immer aus
  dem Ausdruck berechnet (`model/checks.py`: `expression_columns`, `rename_in_expression`,
  `clean_check_expression`, `add_check` für die Adapter). Genau eine Spalte → Spalte „Check“
  im Tabelleneditor und gefülltes Häkchen; sonst Reiter „Checks“ und leeres Häkchen
- Default-Werte im Tabelleneditor: bei Auto-Increment gesperrt (Wert wird in der Zelle
  geparkt, Rolle `PARKED`), bei PK erlaubt (UUID-Schlüssel)

- Symbolleiste (`ui/toolbar.py`): nutzt dieselben `QAction`s wie die Menüs
  (`named_actions`, beim Menübau über `_named()` gemerkt); Zustände in `_sync_toolbar()`,
  aufgerufen aus `_sync_menus()`. Icons in `resources/toolbar/*.svg`, erzeugt mit
  `tools/make_toolbar_icons.py` (Farben/Formen dort ändern, dann neu erzeugen)
- Einstellungen (z. B. Darstellung der Symbolleiste, zuletzt gewählter Dialekt
  `model/dialect`) über `QSettings` in der Registry (`HKCU\Software\ErdEditor`), immer über
  `toolbar.app_settings()`; Tests leiten sie per `conftest._settings_in_tmp` in eine
  temporäre INI-Datei um
- `conftest._no_modal_dialogs` (autouse): `QDialog.exec` und `QMessageBox.question/
  information/warning/critical` werfen im Test einen Fehler, statt modal zu warten. Tests,
  die einen Dialog brauchen, ersetzen `exec` der jeweiligen Dialogklasse bzw. die
  `QMessageBox`-Funktion selbst (Beispiel: `fake_database_dialog` in `tests/test_modeling.py`)
- Gemerkte Orte (`ui/recent.py`): `last_dir(zweck)`/`remember_dir(zweck, datei)` mit den
  Zwecken `DIAGRAM`, `EXPORT`, `SQL` (Schlüssel `files/dir_<zweck>`; ein nicht mehr
  vorhandener Ordner gilt als nicht gemerkt), `recent_files()`/`add_recent_file()` für
  `files/recent`. Gemerkt wird erst nach erfolgreichem Öffnen, Speichern oder Export.
  QSettings liefert im INI-Format bei einem Eintrag einen String statt einer Liste
- Datei → Neu öffnet `DatabaseDialog` mit Titel „Neues Diagramm“; Abbrechen ändert nichts.
  Ohne Modell-Datenbank führen Neue Tabelle/View/Beziehung über `offer_new_database()`

- Repository (`persistence/repository.py`): Schema in `SCHEMA_STATEMENTS` (ohne `DROP`/
  `IF NOT EXISTS`, geprüft in `tests/test_repository.py`). Tabelle `diagram` mit RLS
  (`FORCE`, Policies `owner = current_user` für INSERT/UPDATE/DELETE), Trigger führt
  `version` und `changed_at`. `Repository.open` prüft `erd_repository_info` (Kennung,
  Schemaversion) – ohne Kennung kein Zugriff. `save()` prüft Owner zusätzlich im Programm,
  weil Superuser RLS umgehen. Bei fehlgeschlagenem Anlegen bleibt die leere Datenbank stehen
  (kein `DROP`). Live-Tests legen Rollen `erd_test_repo_anna`/`_ben` und die Datenbank
  `erd_test_repository` an und löschen sie wieder
- Repository-Profil in QSettings (`repository/host|port|user|database`, Port 0 = Standard),
  über `load_repository_profile()`/`save_repository_profile()` in `ui/repository_dialog.py`;
  Passwort unter `credentials.repository_account()`. Ändert sich das Profil, wird der alte
  Tresor-Eintrag entfernt
- Repository im Hauptfenster (`ui/repository.py`, `RepositoryMixin`): `repo_source`
  (`RepositorySource`: Profil, `DiagramInfo`, angemeldeter Benutzer) merkt die Herkunft;
  `show_document()` und Speichern als Datei setzen sie zurück. Jede Aktion öffnet über
  `repository_opener` (in Tests ersetzt) eine eigene Verbindung. Titel/Fußzeile/Exportname
  über `_document_name()`. Tests müssen `QInputDialog.getText` ersetzen (Name, Passwort)
- Schalter „Repository-Funktionen anzeigen“: QSettings `features/repository` (bewusst nicht
  unter `repository/`, das „Verbindung entfernen“ löscht); `_apply_repository_feature()`
  blendet `REPOSITORY_ACTIONS` und `repository_separator` aus. Ein schon geöffnetes
  Repository-Diagramm bleibt gebunden (Strg+S schreibt weiter ins Repository)
- Erreichbarkeit des Repositorys (`ui/repository.py`): `start_repository_watch()` erst in
  `main()` nach `window.show()` (Tests bauen Fenster ohne Überwachung); Prüfung in einem
  Thread, Ergebnis per Signal (`_ProbeResult`) zurück. `repository_reachable`: None = nicht
  geprüft, False = Server aus. `conftest._repository_server_answers` ersetzt die Prüfung
  (Server antwortet); Tests für „aus“ ersetzen `RepositoryMixin.repository_probe` selbst.
  Startseiten-Einträge bleiben anklickbar, wenn ihre Aktion ausgegraut ist
  (`StartPage.unavailable_clicked`). Live-Tests brauchen laufende Server, sonst warten sie
  je Verbindung bis zum Zeitlimit – bei gestopptem Dienst nur
  `-k "not real_server and not live and not postgres"` laufen lassen
- Startseite (`ui/start_page.py`): `central_stack` (QStackedWidget) mit Startseite (Index 0)
  und Reitern + Ansicht (Index 1). `start_page_visible()`: keine Datenbank, keine Datei,
  kein Repository-Diagramm; umgeschaltet in `_update_start_page()`, aufgerufen aus
  `show_document()`, `_update_title()` und beim Schalter. Gemerkte Repository-Diagramme in
  `recent.py` (`repository/recent` als JSON, `RecentDiagram` mit `profile.label`; „Verbindung
  entfernen“ löscht sie mit), eingetragen in `_bind_repository()`

### Anwendungssymbol und späterer Build

- Symbol: `erd_editor/resources/app.ico` (7 Größen ab 16×16), gesetzt per `app.setWindowIcon()` in `main.py`
- Windows: eigene AppUserModelID (`ErdEditor.ErDiagrammEditor.App`) über
  `SetCurrentProcessExplicitAppUserModelID`, vor dem ersten Fenster – sonst zeigt die
  Taskleiste beim Start mit `python` das Python-Symbol
- PyInstaller-Build (noch nicht eingerichtet): `--icon` setzt das Symbol der `.exe`
  (Explorer), `--add-data` liefert die Ressourcen für Fenster und Diagramm mit:
  ```
  pyinstaller --windowed --name "ER-Diagramm-Editor" ^
      --icon erd_editor/resources/app.ico ^
      --add-data "erd_editor/resources;erd_editor/resources" ^
      erd_editor/main.py
  ```

## 13. Offene Punkte

### Stand 2026-12-05 – hier weitermachen

Zentraler Diagrammspeicher (Repository) und Startseite sind fertig, von Michael nach den
Checklisten unten vollständig getestet und nach `main` übernommen (Vorspulen, `main` hatte
sich seit `949d40a` nicht verändert). Die Branches `repository` und `startfenster` sind
gelöscht, lokal und auf GitHub; ihre Commits stecken in `main`. 768 Tests grün.

Danach fertig: Datenbank umbenennen (Doppelklick auf die Rahmen-Kopfzeile oder Menü
Modell bearbeiten, 780 Tests grün) – Michael probiert es noch aus.

Nächste Kandidaten (Abschnitt 10, „Später“):
- Klären: Box ohne DB-Rahmen, nicht bearbeitbar (Weg unbekannt)
- UNIQUE-Häkchen direkt an der Spalte im Tabelleneditor, gefilterte eindeutige Indexe
- Programm legt eine neue Datenbank selbst an (Variante 2, noch nicht entschieden)
- Idee: Anbindung an generative KI (Abschnitt 10, noch nicht entschieden)

Die Abschnitte darunter halten den Testverlauf von Repository und Startseite fest.

### Test von Repository und Startseite (2026-12-04/05, abgeschlossen)

**Korrekturen beim Test (2026-12-05, auf `startfenster`):**
- Strg+W schloss nicht: `_action` übernahm von Standardkürzeln nur die erste Belegung (Strg+F4)
- Gelöschte Datei verschwand erst später aus „Zuletzt geöffnet“ (Startseite nicht neu aufgebaut)
- Kopie eines fremden Repository-Diagramms: Vorschlag „<Name> (Kopie)“, danach Hinweis
- Repository-Verbindung „Übernehmen“ prüft die Datenbank: fremde abgelehnt, Server aus → Rückfrage
- Leere Datenbank (neues Diagramm ohne Tabellen): Schema-Rahmen lag über der Kopfzeile der
  Datenbank, beide fest bei (0,0); leere Datenbanken ließen sich nicht verschieben und lagen
  über vorhandenen. Jetzt: `ContainerItem.anchor`, `DiagramScene._place_empty_schemas()`,
  leeres Schema verschiebt seine Datenbank mit, erste Tabelle landet im vorhandenen Rahmen
- Repository-Server aus: Klick fror bis zu 20 s ein (psycopg versucht IPv6 und IPv4 mit je
  `connect_timeout`), danach technische Fehlermeldung. Jetzt: Prüfung im Hintergrund beim
  Start und alle 30 s (nur TCP auf Host:Port, ohne Anmeldung/Passwort,
  `server_reachable()`); nicht erreichbar → „Aus Repository öffnen …“ im Menü ausgegraut,
  auf der Startseite grau, aber anklickbar mit Hinweis; Überschrift „… – derzeit nicht
  erreichbar“. Vor jedem Verbinden kurze Prüfung (Sanduhr, ≤ 2 s). Verbindungsfehler in
  verständlichen Worten (`explain_connect_error()`: Passwort, Datenbank fehlt, keine
  Freigabe, Server aus), Treibermeldung unter „Details“

- „Im Repository speichern unter …“ mit vergebenem Namen: statt Ja/Nein-Frage jetzt Dialog
  `NameTakenDialog` mit Textfeld; ein anderer eigener Name überschreibt jenes Diagramm, ein
  freier legt neu an; ist der neue Name inzwischen vergeben, fragt der Dialog erneut

**Starten:** in VS Code unten links den Branch prüfen (`startfenster`), dann im Terminal im
Projektordner `.venv\Scripts\python -m erd_editor.main` – ohne Argumente erscheint die
Startseite.

**Startseite testen**
- [x] Start ohne Argumente → Startseite statt „Datenbank einlesen“
- [x] Die vier Einträge unter „Beginnen“ öffnen dasselbe wie die Menüpunkte
- [x] Datei öffnen, Datei → Schließen (Strg+W) → wieder Startseite, Datei steht unter
      „Zuletzt geöffnet“; Klick darauf öffnet sie (2026-12-05 behoben: Strg+W fehlte,
      `_action` übernahm von Standardkürzeln nur die erste Belegung)
- [x] Datei umbenennen oder löschen, dann in der Liste anklicken → Hinweis, Eintrag
      verschwindet (2026-12-05 behoben: Startseite wurde nicht neu aufgebaut)
- [x] Repository-Diagramm öffnen oder speichern, schließen → steht unter „Repository“ mit
      Owner; Klick verbindet erst jetzt und öffnet es
- [x] Repository-Diagramm in pgAdmin löschen, dann in der Liste anklicken → Hinweis, Eintrag
      verschwindet
- [x] Server aus: Startseite erscheint trotzdem sofort (kein Warten beim Start)
- [x] „Repository-Funktionen anzeigen“ aus → Repository-Teil der Startseite verschwindet
- [x] Ungespeicherte Änderungen, dann Strg+W → Rückfrage; „Abbrechen“ lässt das Diagramm offen

### Stand 2026-12-03

Version 1–3 und die Punkte unter „Später“ bis auf die offenen sind fertig. Zuletzt dazugekommen:
Default-Regeln im Tabelleneditor, CHECK-Constraints (Modell, Editor, Export, Einlesen aller vier
Dialekte, Anzeige in der Box), „Neues Diagramm beginnt mit einer Modell-Datenbank“, gemerkte
Orte in Datei-Dialogen, „Notiz verbinden“ über Kontextmenüs und der plattformneutrale
Passwortspeicher. 695 Tests (zuletzt alle grün, auch live gegen MySQL 8.4, MariaDB 13,
PostgreSQL und SQL Server).

Nächste Kandidaten (Abschnitt 10, „Später“):
- Datenbank umbenennen (Doppelklick auf die Rahmen-Kopfzeile)
- Klären: Box ohne DB-Rahmen, nicht bearbeitbar (Weg unbekannt)
- UNIQUE-Häkchen direkt an der Spalte im Tabelleneditor, gefilterte eindeutige Indexe
- Programm legt eine neue Datenbank selbst an (Variante 2, noch nicht entschieden)
- Idee: Anbindung an generative KI (Abschnitt 10) – entweder Chatfenster im Editor über die
  Claude-API (eigener Branch, Michael tendiert dazu) oder MCP-Server; noch nicht entschieden
- Zentraler Diagrammspeicher in PostgreSQL (Abschnitt 10): Rahmen entschieden (Ablage als
  JSON-Dokument, ein Owner je Diagramm, andere nur lesend, Speichern überschreibt);
  auf Branch `repository` umgesetzt (Datenbankzugriff, Verbindungsdialog, Datei-Menüpunkte),
  733 Tests grün; nach dem Ausprobieren nach `main` übernehmen
- Startseite (Abschnitt 10): umgesetzt auf Branch `startfenster` (745 Tests grün).
  Reihenfolge beim Übernehmen: erst `repository` nach `main`, dann `startfenster`

### Repository ausprobieren (Stand 2026-12-03, Branch `repository`)

Noch ausführlich zu testen, bevor der Branch nach `main` kommt. Die Menüpunkte sind bisher
nur mit einem Ersatz-Repository im Speicher getestet (prüft Owner, Versionen und Namen wie
das echte); gegen den echten Server laufen bisher nur die Tests der Datenbankseite
(`tests/test_repository_live.py`).

**Vorhanden auf dem lokalen PostgreSQL:** Datenbank `erd_repository` (Owner `postgres`) mit
dem Diagramm „Testshop (Beispiel)“ (eingelesenes `erd_test_shop`, 14 Tabellen und Views,
Version 1). Angelegt mit einem Demo-Skript; das leere Layout ordnet der Editor beim Öffnen
selbst an.

**Einstellungen → Repository-Verbindung …** (eigenes Menü rechts neben „Ansicht“)
- Felder Server, Port, Benutzer, Passwort, Datenbank; vorbelegt `localhost`, `5432`,
  `postgres`, `erd_repository`
- „Verbindung testen“: beim Demo-Repository „Verbunden als postgres – 1 Diagramm(e) im
  Repository“; bei einer fremden Datenbank der Hinweis, dass sie kein Repository ist
- „Neues Repository anlegen …“: fragt erst nach, bricht ab, wenn es die Datenbank schon
  gibt, danach Hinweis auf `GRANT CONNECT`
- „Übernehmen“ speichert das Profil in den Programmeinstellungen und das Passwort im
  keyring (eigener Eintrag); ohne Häkchen wird ein gespeichertes Passwort entfernt
- „Verbindung entfernen“ (erst sichtbar, wenn ein Profil eingerichtet ist) löscht nur Profil
  und Passwort im Programm, die Datenbank bleibt unverändert

**Datei-Menü**
- **Aus Repository öffnen …:** Liste mit Name, Owner, Änderungsdatum und Version. Fremde
  Diagramme sind grau und mit „(nur lesen)“ markiert; „Nur meine Diagramme“ blendet sie
  aus; Doppelklick öffnet
- **Im Repository speichern:** überschreibt das geöffnete eigene Diagramm. Bei fremden
  Diagrammen ausgegraut, im Titel steht „schreibgeschützt“
- **Im Repository speichern unter …:** speichert unter einem Namen als eigenes Diagramm,
  auch als Kopie eines fremden. Gibt es schon ein eigenes mit diesem Namen, fragt der Editor,
  ob er es überschreiben soll

**Weiteres Verhalten**
- Strg+S richtet sich nach der Herkunft: eigenes Diagramm → zurück ins Repository; fremdes →
  Frage nach einem Namen für die eigene Kopie
- Versionskonflikt (jemand hat inzwischen gespeichert): Hinweis, nichts wird überschrieben
- Ohne eingerichtete Verbindung bietet der Editor an, sie gleich einzurichten
- Speichern als Datei bindet das Diagramm ab dann an die Datei, nicht mehr ans Repository
- Ist kein Passwort im keyring, wird es bei jedem Zugriff abgefragt

**Erster Test**
1. Branch prüfen (`git branch --show-current` → `repository` oder `startfenster`), Editor starten:
   `.venv\Scripts\python -m erd_editor.main`
2. Einstellungen → Repository-Verbindung …, Passwort eintragen, „Verbindung testen“,
   „Übernehmen“
3. Datei → „Aus Repository öffnen …“ → „Testshop (Beispiel)“
4. Ein paar Boxen verschieben, Strg+S
5. Erneut aus dem Repository öffnen: das Layout ist erhalten; in pgAdmin steht in `diagram`
   die Version 2

**Ausführlich testen (Vorschläge)**
- [x] Neues Diagramm (Datei → Neu), Tabellen anlegen, „Im Repository speichern unter …“,
      wieder öffnen: Tabellen, Teildiagramme, Notizen, Farben und Darstellung vollständig
- [x] Gleichen Namen noch einmal speichern → Rückfrage; „Nein“ ändert nichts, „Ja“ erhöht
      die Version (2026-12-05 verbessert: Dialog „Name schon vergeben“ mit Textfeld, vorbelegt
      mit dem Namen; unverändert → „Überschreiben“, geändert → „Speichern“ legt neu an)
- [x] Zweiter Benutzer: in pgAdmin eine Rolle anlegen (`CREATE ROLE kollegin LOGIN PASSWORD
      '…'`, `GRANT CONNECT ON DATABASE erd_repository TO kollegin`), im Dialog als diese
      Rolle verbinden. Diagramme von `postgres` erscheinen grau, öffnen sich schreibgeschützt,
      „Im Repository speichern“ ist ausgegraut, Strg+S legt eine eigene Kopie an
      (2026-12-05 verbessert: Namensvorschlag „<Name> (Kopie)“, danach Hinweis „Eigene Kopie
      angelegt – das Original bleibt unverändert“)
- [x] Ohne `GRANT CONNECT`: Verbindung wird abgelehnt (2026-12-05: Meldung „kollegin darf sich nicht mit … verbinden“)
- [x] Konflikt: dasselbe Diagramm in zwei Editor-Fenstern öffnen, in beiden ändern, erst im
      einen, dann im anderen speichern → zweites meldet „Inzwischen geändert“
- [x] „Verbindung testen“ gegen eine fremde Datenbank (z. B. `erd_test_shop`) → Hinweis
      „kein Repository“ (2026-12-05 ergänzt: „Übernehmen“ prüft jetzt ebenfalls – fremde
      Datenbank wird abgelehnt, bei nicht erreichbarem Server Rückfrage)
- [x] „Neues Repository anlegen …“ mit dem Namen einer vorhandenen Datenbank → Abbruch,
      nichts verändert; mit neuem Namen → neue Datenbank in pgAdmin sichtbar
- [x] Falsches Passwort, Server aus → verständliche Fehlermeldung, kein Absturz
- [x] Repository-Diagramm als Datei speichern → Titel zeigt danach den Dateinamen,
      Strg+S schreibt in die Datei
- [x] Ungespeicherte Änderungen und dann „Aus Repository öffnen …“ → Rückfrage
- [x] Drucken/PDF-Export eines Repository-Diagramms: Fußzeile und Dateivorschlag tragen den
      Namen aus dem Repository
- [x] Einstellungen → „Repository-Funktionen anzeigen“ abschalten: die drei Datei-Menüpunkte
      und „Repository-Verbindung …“ verschwinden; nach Neustart weiterhin aus; wieder
      einschalten → alles zurück, die eingerichtete Verbindung ist noch da

### Entscheidungen und Rahmen

- Endgültiger Projektname
- Sprache der Oberfläche (Deutsch, später mehrsprachig?) – Code-Bezeichner: Englisch, Kommentare: Deutsch (entschieden)
- Lizenz: MIT (entschieden, `LICENSE`)
- Sicherheit (entschieden, 2026-11-22): Das Programm verändert **niemals** eine bestehende
  Datenbank – kein `ALTER`, `DROP`, `INSERT` o. Ä. gegen vorhandene Datenbanken, auch nicht
  auf Wunsch. Adapter lesen nur (geprüft 2026-11-22: alle `execute`-Aufrufe sind die
  `SELECT`-Abfragen der Adapter). Schreiben kommt höchstens für ein neu modelliertes Modell
  in eine **neu angelegte** Datenbank in Frage. Das gilt auch für erzeugte SQL-Skripte:
  kein `DROP`, Abbruch bei vorhandener Datenbank (Abschnitt 9)
  - Einzige Ausnahme (entschieden 2026-12-03, Branch `repository`): der zentrale
    Diagrammspeicher (Abschnitt 10). Das Programm schreibt dann **nur** in seine eigene
    PostgreSQL-Repository-Datenbank, erkennbar an `erd_repository_info`, über ein eigenes,
    von den Einlese-Profilen getrenntes Verbindungsprofil – nie in eingelesene Datenbanken
  - Für die Entwicklung: keine Option, keinen Schalter und keine Anweisung einbauen, die
    das umgeht (`DROP`, `IF NOT EXISTS` beim Anlegen, `ALTER` an vorhandenen Tabellen,
    Skript ohne `CREATE DATABASE`); `tests/test_ddl_safety.py` sichert das ab
- Repository: privat auf GitHub, `havefuntocode/try-to-make-an-erd-modeler-with-agentic-coding`
  (Remote `origin`, Branch `main`); Commits nur mit der Repo-eigenen Git-Identität
