"""Startseite: erscheint, solange kein Diagramm offen ist (beim Start, nach Datei → Schließen).

Links die Aktionen (dieselben QActions wie in den Menüs), rechts die zuletzt geöffneten
Diagrammdateien und – wenn die Repository-Funktionen eingeschaltet und eine Verbindung
eingerichtet ist – die zuletzt benutzten Repository-Diagramme. Beim Anzeigen wird
**nicht** mit dem Repository verbunden; erst ein Klick verbindet.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QFont, QIcon, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from erd_editor.ui.recent import RecentDiagram

# (Aktionsname, Beschriftung)
START_ACTIONS = [
    ("new", "Neues Diagramm …"),
    ("open", "Diagrammdatei öffnen …"),
    ("read_database", "Datenbank einlesen …"),
    ("open_repository", "Aus Repository öffnen …"),
]


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    font = label.font()
    font.setPointSizeF(font.pointSizeF() * 1.15)
    font.setWeight(QFont.Weight.DemiBold)
    label.setFont(font)
    return label


class StartPage(QWidget):
    file_chosen = Signal(Path)
    repository_diagram_chosen = Signal(object)  # RecentDiagram
    unavailable_clicked = Signal(str)  # Aktionsname: Eintrag angeklickt, obwohl die Aktion ausgegraut ist

    def __init__(self, actions: dict[str, QAction], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._actions = actions

        title = QLabel("ER-Diagramm-Editor")
        font = title.font()
        font.setPointSizeF(font.pointSizeF() * 2.0)
        font.setWeight(QFont.Weight.Light)
        title.setFont(font)
        subtitle = QLabel("Datenbankschemas als ER-Diagramm darstellen und modellieren")
        subtitle.setStyleSheet("color:#667085")

        # Aktionen
        left = QVBoxLayout()
        left.addWidget(_heading("Beginnen"))
        self.buttons: dict[str, QPushButton] = {}
        for name, text in START_ACTIONS:
            action = actions.get(name)
            if action is None:
                continue
            button = QPushButton(text)
            button.setFlat(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            if action.icon().isNull():  # leerer Platzhalter, damit die Texte bündig stehen
                blank = QPixmap(16, 16)
                blank.fill(Qt.GlobalColor.transparent)
                button.setIcon(QIcon(blank))
            else:
                button.setIcon(action.icon())
            # bleibt anklickbar, auch wenn die Aktion ausgegraut ist: dann sagt das Programm, warum
            button.clicked.connect(lambda _=False, n=name, a=action: a.trigger() if a.isEnabled()
                                   else self.unavailable_clicked.emit(n))
            action.changed.connect(lambda b=button, a=action: self._style_button(b, a))
            self._style_button(button, action)
            left.addWidget(button)
            self.buttons[name] = button
        left.addStretch(1)

        # Listen
        self.files = self._list()
        self.files.itemClicked.connect(lambda item: self.file_chosen.emit(item.data(Qt.ItemDataRole.UserRole)))
        self.no_files = QLabel("Noch keine Diagrammdateien geöffnet.")
        self.no_files.setStyleSheet("color:#667085")
        self.repository_heading = _heading("Repository")
        self.repository_label = QLabel()
        self.repository_label.setStyleSheet("color:#667085")
        self.diagrams = self._list()
        self.diagrams.itemClicked.connect(
            lambda item: self.repository_diagram_chosen.emit(item.data(Qt.ItemDataRole.UserRole)))
        self.no_diagrams = QLabel("Noch keine Repository-Diagramme geöffnet – "
                                  "alle Diagramme unter „Aus Repository öffnen …“.")
        self.no_diagrams.setWordWrap(True)
        self.no_diagrams.setStyleSheet("color:#667085")

        right = QVBoxLayout()
        right.addWidget(_heading("Zuletzt geöffnet"))
        right.addWidget(self.files)
        right.addWidget(self.no_files)
        right.addSpacing(16)
        right.addWidget(self.repository_heading)
        right.addWidget(self.repository_label)
        right.addWidget(self.diagrams)
        right.addWidget(self.no_diagrams)
        right.addStretch(1)

        columns = QHBoxLayout()
        columns.addLayout(left, 2)
        columns.addSpacing(32)
        columns.addLayout(right, 3)

        content = QWidget()
        content.setMaximumWidth(860)
        inner = QVBoxLayout(content)
        inner.addWidget(title)
        inner.addWidget(subtitle)
        inner.addSpacing(24)
        inner.addLayout(columns, 1)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(48, 40, 48, 40)
        outer.addStretch(1)
        outer.addWidget(content, 8)
        outer.addStretch(1)

    @staticmethod
    def _style_button(button: QPushButton, action: QAction) -> None:
        """Ausgegraute Aktion: grauer Text und Tooltip mit dem Grund (z. B. Server aus)."""
        color = "#1849A9" if action.isEnabled() else "#98A2B3"
        button.setStyleSheet(f"QPushButton {{ text-align:left; padding:4px 2px; color:{color} }}")
        button.setToolTip("" if action.isEnabled() else action.toolTip())

    @staticmethod
    def _list() -> QListWidget:
        widget = QListWidget()
        widget.setFrameShape(QListWidget.Shape.NoFrame)
        widget.setCursor(Qt.CursorShape.PointingHandCursor)
        widget.setStyleSheet("QListWidget { background:transparent } QListWidget::item { padding:3px 0 }")
        return widget

    def refresh(self, files: list[Path], repository: str | None, diagrams: list[RecentDiagram],
                repository_enabled: bool, reachable: bool | None = None) -> None:
        """Listen neu füllen. `repository` = Bezeichnung des eingerichteten Repositorys oder None;
        `reachable` = Ergebnis der Hintergrundprüfung (None = noch nicht geprüft)."""
        self.files.clear()
        for path in files:
            item = QListWidgetItem(f"{path.name}   —   {path.parent}")
            item.setToolTip(str(path))
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.files.addItem(item)
        self._fit(self.files)
        self.files.setVisible(bool(files))
        self.no_files.setVisible(not files)

        if "open_repository" in self.buttons:
            self.buttons["open_repository"].setVisible(repository_enabled)
        show_repository = repository_enabled and repository is not None
        self.diagrams.clear()
        for entry in diagrams if show_repository else []:
            item = QListWidgetItem(f"{entry.name}   —   {entry.owner}")
            item.setToolTip(f"{entry.name} (Owner {entry.owner}) in {entry.repository}")
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.diagrams.addItem(item)
        self._fit(self.diagrams)
        self.repository_heading.setVisible(show_repository)
        self.repository_label.setVisible(show_repository)
        unreachable = reachable is False
        self.repository_label.setText((repository or "") + ("  –  derzeit nicht erreichbar" if unreachable else ""))
        self.repository_label.setStyleSheet(f"color:{'#B42318' if unreachable else '#667085'}")
        self.diagrams.setVisible(show_repository and bool(diagrams))
        self.no_diagrams.setVisible(show_repository and not diagrams)

    @staticmethod
    def _fit(widget: QListWidget) -> None:
        """Liste so hoch wie ihr Inhalt (kein eigener Rollbalken auf der Startseite)."""
        rows = sum(widget.sizeHintForRow(i) for i in range(widget.count()))
        widget.setFixedHeight(rows + 2 * widget.frameWidth() + 4)
