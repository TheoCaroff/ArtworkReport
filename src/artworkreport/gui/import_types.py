"""Dialog: optional source directories per instrumental data type (several
are allowed for one type; TVIS and TNIR share the same directory), then
automatic import of the files of the declared directories."""

from __future__ import annotations

import pathlib

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
    QDialog,
    QDialogButtonBox,
)

from artworkreport.services import instrument_types, panel_service


class _TypeRow(QWidget):
    def __init__(self, key: str, label: str, available: bool = True, parent=None):
        super().__init__(parent)
        self.key = key
        self.available = available
        self.on_change = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        caption = label if available else f"{label} — (à venir, ignoré)"
        name_label = QLabel(caption)
        name_label.setMinimumWidth(220)
        layout.addWidget(name_label)
        self.dir_edit = QPlainTextEdit()
        self.dir_edit.setPlaceholderText(
            "Dossiers (un par ligne, facultatif)"
        )
        self.dir_edit.setMaximumHeight(56)
        layout.addWidget(self.dir_edit, 1)
        self.browse_button = QPushButton("Ajouter un dossier…")
        layout.addWidget(self.browse_button)
        self.browse_button.clicked.connect(self.browse)
        self.clear_button = QPushButton("Vider")
        layout.addWidget(self.clear_button)
        self.clear_button.clicked.connect(
            lambda: (self.set_directories([]), self.notify_change())
        )
        if not available:
            self.dir_edit.setEnabled(False)
            self.browse_button.setEnabled(False)
            self.clear_button.setEnabled(False)

    def notify_change(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def browse(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, f"Dossier — {self.key}")
        self.add_directory(directory)

    def add_directory(self, directory) -> None:
        if not directory:
            return
        current = self.directories()
        if str(directory) not in current:
            current.append(str(directory))
            self.set_directories(current)
        self.notify_change()

    def directories(self) -> list[str]:
        return [
            line.strip()
            for line in self.dir_edit.toPlainText().splitlines()
            if line.strip()
        ]

    def set_directories(self, directories) -> None:
        self.dir_edit.setPlainText(
            "\n".join(str(d) for d in (directories or []) if d)
        )


class ImportTypesDialog(QDialog):
    """List of instrumental types with one optional directory each."""

    def __init__(self, panel, panel_dir, parent=None):
        super().__init__(parent)
        self.panel = panel
        self.panel_dir = panel_dir
        self.setWindowTitle("Dossiers des données instrumentales")

        outer = QVBoxLayout(self)
        outer.addWidget(QLabel(
            "Déclarez le dossier de chaque type de données ; seule la mesure "
            "dont le nom de fichier correspond à une zone est importée. "
            "Un type sans dossier est passé."
        ))

        inner = QWidget()
        self.rows_layout = QVBoxLayout(inner)
        rows_host = QScrollArea()
        rows_host.setWidgetResizable(True)
        rows_host.setWidget(inner)
        outer.addWidget(rows_host, 1)

        self.rows: list[_TypeRow] = []
        self._add_catalogue_rows()
        add_button = QPushButton("Ajouter un champ libre…")
        add_button.clicked.connect(self.add_free_row)
        outer.addWidget(add_button)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Ok).setText("Importer")
        buttons.button(QDialogButtonBox.Cancel).setText("Annuler")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

    def _add_catalogue_rows(self) -> None:
        for item in instrument_types.INSTRUMENT_TYPES:
            row = _TypeRow(item.key, item.label, item.available, self)
            if self.panel is not None:
                row.set_directories(
                    panel_service.instrument_root_paths(
                        self.panel, item.key, self.panel_dir
                    )
                )
            self.rows_layout.addWidget(row)
            self.rows.append(row)
        tvis = next(
            (row for row in self.rows if row.key == "oas_raw_tvis"), None
        )
        tnir = next(
            (row for row in self.rows if row.key == "oas_raw_tnir"), None
        )
        if tvis is not None and tnir is not None:
            note = "Le dossier est forcément identique à celui de l'autre ligne."
            tvis.setToolTip(note)
            tnir.setToolTip(note)
            tvis.on_change = lambda: tnir.set_directories(tvis.directories())
            tnir.on_change = lambda: tvis.set_directories(tnir.directories())

    def add_free_row(self, default_label: str = "") -> None:
        label, ok = QInputDialog.getText(
            self, "Champ libre", "Nom du type de données :",
            text=default_label,
        )
        if not ok or not label.strip():
            return
        key = instrument_types.type_key_for_label(label)
        for existing in self.rows:
            if existing.key == key:
                existing.browse()
                return
        row = _TypeRow(key, label.strip(), True, self)
        if self.panel is not None:
            row.set_directories(
                panel_service.instrument_root_paths(self.panel, key, self.panel_dir)
            )
        self.rows_layout.addWidget(row)
        self.rows.append(row)

    def collect(self) -> dict[str, "list[str] | None"]:
        """Map type key -> declared directories (None when empty)."""
        return {
            row.key: (row.directories() or None)
            for row in self.rows
        }
