"""Datenbank umbenennen: Modell, Layout und Hauptfenster (Doppelklick auf die Rahmen-Kopfzeile)."""

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QMessageBox

from erd_editor.analysis.overrides import RelationshipOverride
from erd_editor.model import Column, Dialect, Layout, Note, Table, TableRef
from erd_editor.model.editing import EditError, rename_database, take_over_as_model
from erd_editor.model.layout import rename_database_in_layout
from erd_editor.persistence.document import DiagramDocument, document_to_dict
from erd_editor.ui.modeling import RenameDatabaseDialog


def shop(table: str, db: str = "shop") -> TableRef:
    return TableRef(db, None, table)


# ---------------------------------------------------------------------- Modell


@pytest.fixture
def model(test_schema):
    return take_over_as_model(take_over_as_model(test_schema, "shop"), test_schema.databases[1].name)


def test_rename_updates_foreign_keys_and_views(model):
    before = document_to_dict(DiagramDocument(model))
    d = rename_database(model, "shop", " laden ")
    assert d.database("shop") is None and d.database("laden").modeled
    refs = [fk.referenced_table for _, t in d.tables() for fk in t.foreign_keys]
    refs += [dep for _, t in d.tables() for dep in t.view_dependencies]
    assert refs and not any(r.database == "shop" for r in refs)
    assert d.validate() == []
    assert document_to_dict(DiagramDocument(model)) == before  # Original unverändert


def test_rename_other_database_updates_cross_database_fk(model):
    master = model.databases[1].name
    d = rename_database(model, master, "stamm")
    fk = next(fk for _, t in d.tables() for fk in t.foreign_keys if fk.name == "fk_kunde_land")
    assert fk.referenced_table == TableRef("stamm", None, "land")
    assert d.validate() == []


def test_rename_refusals(test_schema, model):
    with pytest.raises(EditError, match="schreibgeschützt"):
        rename_database(test_schema, "shop", "laden")  # eingelesen
    with pytest.raises(EditError, match="gibt es schon"):
        rename_database(model, "shop", model.databases[1].name)
    with pytest.raises(EditError, match="Namen"):
        rename_database(model, "shop", "  ")
    assert rename_database(model, "shop", "shop") is model


def test_layout_follows_rename():
    layout = Layout(
        positions={shop("kunde"): (1, 2), shop("land", "master"): (3, 4)},
        database_colors={"shop": 2, "master": 0},
        frames={"shop": (0, 0, 10, 10)},
        schema_frames={("shop", "public"): (1, 1, 5, 5)},
        notes=[Note("n1", "Hallo", (0, 0, 50, 20), shop("kunde")), Note("n2", "frei", (0, 0, 50, 20))],
    )
    new = rename_database_in_layout(layout, "shop", "laden")
    assert new.positions == {shop("kunde", "laden"): (1, 2), shop("land", "master"): (3, 4)}
    assert new.database_colors == {"laden": 2, "master": 0}
    assert new.frames == {"laden": (0, 0, 10, 10)}
    assert new.schema_frames == {("laden", "public"): (1, 1, 5, 5)}
    assert [n.entity for n in new.notes] == [shop("kunde", "laden"), None]
    assert layout.positions[shop("kunde")] == (1, 2)  # altes Layout bleibt (Rückgängig)


# ---------------------------------------------------------------------- Dialog


def test_dialog_validates_name(qapp):
    dialog = RenameDatabaseDialog("lager", {"lager", "shop"})
    ok = dialog.box.button(QDialogButtonBox.StandardButton.Ok)
    assert dialog.name.text() == "lager" and not ok.isEnabled()  # unverändert
    dialog.name.setText("shop")
    assert not ok.isEnabled() and "gibt es schon" in dialog.message.text()
    dialog.name.setText(" ")
    assert not ok.isEnabled()
    dialog.name.setText(" lager2 ")
    assert ok.isEnabled() and dialog.new_name() == "lager2"


# ---------------------------------------------------------------------- Hauptfenster


@pytest.fixture
def window(qapp):
    from erd_editor.main import MainWindow

    w = MainWindow()
    yield w
    w.setWindowModified(False)
    w.close()


def lager(table: str, db: str = "lager") -> TableRef:
    return TableRef(db, None, table)


@pytest.fixture
def modeled(window):
    window.create_database("lager", Dialect.MYSQL)
    window.create_table(lager("regal"), Table("regal", [Column("id", "int", nullable=False)]))
    window.create_table(lager("fach"), Table("fach", [Column("id", "int", nullable=False)]))
    for name in ("regal", "fach"):  # Primärschlüssel für die Beziehung
        table = window.document.diagram.find_table(lager(name))
        from erd_editor.model import Index, IndexKind

        window.update_table(lager(name), Table(name, table.columns, [Index("PRIMARY", IndexKind.PRIMARY, ("id",))]), {})
    window.create_relationship(lager("fach"), lager("regal"))
    return window


def answer_rename(monkeypatch, new_name):
    asked = []

    def fake_exec(dialog):
        asked.append(dialog.name.text())
        if new_name is None:
            return QDialog.DialogCode.Rejected
        dialog.name.setText(new_name)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(RenameDatabaseDialog, "exec", fake_exec)
    return asked


def test_rename_in_window_keeps_everything(modeled, monkeypatch):
    w = modeled
    w.scene.entities[lager("regal")].setPos(400, 300)
    color = w.scene.containers["lager"].color_index
    w.add_note(entity=lager("regal"), text="Notiz")
    fk = w.document.diagram.find_table(lager("fach")).foreign_keys[0].name
    w.document.overrides[(lager("fach"), fk)] = RelationshipOverride(child_min_one=True)
    w.add_subdiagram("Teil", [lager("regal"), lager("fach")])
    w.activate_view(None)

    asked = answer_rename(monkeypatch, "depot")
    w.scene.database_activated.emit("lager")  # wie Doppelklick auf die Kopfzeile
    assert asked == ["lager"]

    doc = w.document
    assert [db.name for db in doc.diagram.databases] == ["depot"]
    assert set(w.scene.containers) == {"depot"} and w.scene.containers["depot"].color_index == color
    assert w.scene.entities[lager("regal", "depot")].pos() == QPointF(400, 300)
    assert doc.subdiagram("Teil").tables == [lager("regal", "depot"), lager("fach", "depot")]
    assert [n.entity for n in doc.layout.notes] == [lager("regal", "depot")]
    assert (lager("fach", "depot"), fk) in doc.overrides
    assert len(w.scene.relations) == 1
    assert w.undo_stack.undoText() == "Datenbank „lager“ in „depot“ umbenennen"

    w.undo_stack.undo()
    assert [db.name for db in w.document.diagram.databases] == ["lager"]
    assert w.scene.entities[lager("regal")].pos() == QPointF(400, 300)
    assert w.document.subdiagram("Teil").tables == [lager("regal"), lager("fach")]
    w.undo_stack.redo()
    assert set(w.scene.containers) == {"depot"}


def test_cancel_changes_nothing(modeled, monkeypatch):
    answer_rename(monkeypatch, None)
    count = modeled.undo_stack.count()
    modeled.rename_database_dialog("lager")
    assert modeled.document.diagram.database("lager") is not None and modeled.undo_stack.count() == count


def test_read_in_database_is_refused(window, test_schema, monkeypatch):
    window.load_diagram(test_schema)
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[1]))
    answer_rename(monkeypatch, "laden")
    window.rename_database_dialog("shop")
    assert shown == ["Schreibgeschützt"] and window.document.diagram.database("shop") is not None


def test_menu_without_model_database_explains(window, test_schema, monkeypatch):
    window.load_diagram(test_schema)
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    window.named_actions["rename_database"].trigger()
    assert shown and "keine Modell-Datenbank" in shown[0]


def test_menu_asks_which_database(modeled, monkeypatch):
    modeled.create_database("archiv", Dialect.MYSQL)
    modeled.scene.clearSelection()
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("archiv", True))
    asked = answer_rename(monkeypatch, "altlager")
    modeled.named_actions["rename_database"].trigger()
    assert asked == ["archiv"]
    assert {db.name for db in modeled.document.diagram.databases} == {"lager", "altlager"}


def test_menu_uses_database_of_selected_table(modeled, monkeypatch):
    modeled.create_database("archiv", Dialect.MYSQL)
    modeled.scene.clearSelection()
    modeled.scene.entities[lager("regal")].setSelected(True)
    asked = answer_rename(monkeypatch, "depot")
    modeled.named_actions["rename_database"].trigger()
    assert asked == ["lager"]


def test_double_click_on_header_emits_signal(modeled, qapp):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtWidgets import QGraphicsSceneMouseEvent

    container = modeled.scene.containers["lager"]
    received = []
    modeled.scene.database_activated.disconnect()
    modeled.scene.database_activated.connect(received.append)
    event = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseDoubleClick)
    event.setButton(Qt.MouseButton.LeftButton)
    event.setPos(container.header_rect.center())
    container.mouseDoubleClickEvent(event)
    qapp.processEvents()
    assert received == ["lager"]
    assert "umbenennen" in container.toolTip()
