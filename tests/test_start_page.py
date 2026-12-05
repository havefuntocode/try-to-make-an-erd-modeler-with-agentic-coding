"""Startseite: erscheint ohne offenes Diagramm, listet lokale und Repository-Diagramme."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from erd_editor.persistence import credentials
from erd_editor.persistence.document import DiagramDocument, save_document
from erd_editor.ui import recent
from erd_editor.ui.recent import RecentDiagram
from erd_editor.ui.repository_dialog import save_repository_profile
from tests.test_repository_ui import PROFILE, FakeRepo, Store


@pytest.fixture
def window(qapp, monkeypatch):
    from erd_editor.main import MainWindow

    monkeypatch.setattr(credentials, "get_repository_password", lambda p: "pw")
    w = MainWindow()
    yield w
    w.setWindowModified(False)
    w.close()


def on_start_page(w) -> bool:
    return w.central_stack.currentWidget() is w.start_page


def items(widget):
    return [widget.item(i).text() for i in range(widget.count())]


def test_starts_with_start_page(window):
    assert on_start_page(window)
    assert window.start_page.no_files.isVisibleTo(window.start_page)
    assert not window.start_page.repository_heading.isVisibleTo(window.start_page)  # kein Repository eingerichtet


def test_buttons_trigger_menu_actions(window):
    triggered = []
    window.named_actions["read_database"].triggered.disconnect()
    window.named_actions["read_database"].triggered.connect(lambda: triggered.append(True))
    window.start_page.buttons["read_database"].click()
    assert triggered == [True]


def test_opening_file_from_list_and_closing_again(window, tmp_path, test_schema):
    path = tmp_path / "shop.erd.json"
    save_document(DiagramDocument(test_schema), path)
    recent.add_recent_file(path)
    window._update_start_page()
    assert items(window.start_page.files)[0].startswith("shop.erd.json")

    window.start_page.files.itemClicked.emit(window.start_page.files.item(0))
    assert not on_start_page(window) and window.path == path

    assert window.close_document()
    assert on_start_page(window) and window.path is None


def test_close_shortcut_ctrl_w(window, test_schema):
    """Strg+W schließt (Standardkürzel mit mehreren Belegungen bleiben vollständig)."""
    shortcuts = [s.toString() for s in window.named_actions["close"].shortcuts()]
    assert "Ctrl+W" in shortcuts and "Ctrl+F4" in shortcuts
    window.load_diagram(test_schema)
    window.setWindowModified(False)
    window.show()
    QTest.qWaitForWindowExposed(window)
    window.view.setFocus()
    QTest.keyClick(window.view, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    assert on_start_page(window)


def test_close_asks_when_modified(window, test_schema, monkeypatch):
    window.load_diagram(test_schema)
    assert not on_start_page(window)  # Diagramm ohne Datei ist offen
    window.setWindowModified(True)  # wie nach dem Einlesen (add_databases)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel)
    assert not window.close_document()
    assert not on_start_page(window)


def test_new_document_leaves_start_page(window, monkeypatch):
    from erd_editor.ui.modeling import DatabaseDialog

    def fake_exec(self):
        self.name.setText("shop")
        return DatabaseDialog.DialogCode.Accepted

    monkeypatch.setattr(DatabaseDialog, "exec", fake_exec)
    window.new_document()
    assert not on_start_page(window)


def repo_window(window, store, user="anna"):
    save_repository_profile(PROFILE)
    window.repository_opener = lambda profile, pw: FakeRepo(store, user)
    window._update_start_page()


def test_repository_diagrams_listed_after_save_and_opened_by_click(window, monkeypatch, test_schema):
    store = Store()
    repo_window(window, store)
    assert window.start_page.no_diagrams.isVisibleTo(window.start_page)

    window.load_diagram(test_schema)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Shop", True))
    assert window.save_to_repository_as()
    assert window.close_document()
    assert on_start_page(window)
    assert items(window.start_page.diagrams) == ["Shop   —   anna"]
    assert window.start_page.repository_label.text() == PROFILE.label

    entry = window.start_page.diagrams.item(0).data(Qt.ItemDataRole.UserRole)
    assert window.open_recent_repository_diagram(entry)
    assert not on_start_page(window) and window.repo_source.info.name == "Shop"


def test_deleted_file_is_removed_from_list(window, tmp_path, test_schema, monkeypatch):
    path = tmp_path / "weg.erd.json"
    save_document(DiagramDocument(test_schema), path)
    recent.add_recent_file(path)
    window._update_start_page()
    assert items(window.start_page.files)[0].startswith("weg.erd.json")
    path.unlink()
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[1]))
    window.start_page.files.itemClicked.emit(window.start_page.files.item(0))
    assert warned == ["Datei nicht gefunden"]
    assert items(window.start_page.files) == []  # Liste auf der Startseite sofort aktualisiert


def test_deleted_repository_diagram_is_removed_from_list(window, monkeypatch):
    repo_window(window, Store())
    recent.add_recent_repository_diagram(RecentDiagram(PROFILE.label, 42, "Weg", "anna"))
    window._update_start_page()
    assert items(window.start_page.diagrams) == ["Weg   —   anna"]
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[1]))
    assert not window.open_recent_repository_diagram(recent.recent_repository_diagrams(PROFILE.label)[0])
    assert warned == ["Diagramm nicht gefunden"]
    assert recent.recent_repository_diagrams(PROFILE.label) == []
    assert window.start_page.no_diagrams.isVisibleTo(window.start_page)


def test_only_entries_of_configured_repository(window):
    repo_window(window, Store())
    recent.add_recent_repository_diagram(RecentDiagram("ben@anderer/erd_repository", 1, "Fremd", "ben"))
    recent.add_recent_repository_diagram(RecentDiagram(PROFILE.label, 2, "Meins", "anna"))
    window._update_start_page()
    assert items(window.start_page.diagrams) == ["Meins   —   anna"]


def test_feature_switch_hides_repository_on_start_page(window):
    repo_window(window, Store())
    page = window.start_page
    assert page.buttons["open_repository"].isVisibleTo(page) and page.repository_heading.isVisibleTo(page)
    window.named_actions["repository_feature"].setChecked(False)
    assert not page.buttons["open_repository"].isVisibleTo(page)
    assert not page.repository_heading.isVisibleTo(page)


def test_corrupt_recent_entry_does_not_break_start(window):
    from erd_editor.ui import toolbar

    toolbar.app_settings().setValue(recent.REPOSITORY_RECENT, "{kaputt")
    assert recent.recent_repository_diagrams(PROFILE.label) == []
