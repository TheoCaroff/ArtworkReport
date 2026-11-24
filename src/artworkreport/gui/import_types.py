"""Dialog: one optional source directory per instrumental data type, then
automatic import of the files of the declared directories."""

from __future__ import annotations

import pathlib

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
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
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        caption = label if available else f"{label} — (à venir, ignoré)"
        name_label = QLabel(caption)
        name_label.setMinimumWidth(220)
        layout.addWidget(name_label)
        self.dir_edit = QLineEdit()
        self.dir_edit.setPlaceholderText("Dossier à parcourir (facultatif)")
        layout.addWidget(self.dir_edit, 1)
        self.browse_button = QPushButton("Parcourir…")
        layout.addWidget(self.browse_button)
        self.browse_button.clicked.connect(self.browse)
        if not available:
            self.dir_edit.setEnabled(False)
            self.browse_button.setEnabled(False)

    def browse(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, f"Dossier — {self.key}")
        if directory:
            self.dir_edit.setText(directory)

    def directory(self) -> str:
        return self.dir_edit.text().strip()

    def set_directory(self, directory) -> None:
        self.dir_edit.setText(str(directory) if directory else "")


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
            directory = panel_service.instrument_root_path(
                self.panel, item.key, self.panel_dir
            ) if self.panel is not None else None
            row.set_directory(directory)
            self.rows_layout.addWidget(row)
            self.rows.append(row)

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
        directory = panel_service.instrument_root_path(
            self.panel, key, self.panel_dir
        ) if self.panel is not None else None
        row.set_directory(directory)
        self.rows_layout.addWidget(row)
        self.rows.append(row)

    def collect(self) -> dict[str, "str | None"]:
        """Map type key -> directory (None when empty)."""
        return {
            row.key: row.directory() or None
            for row in self.rows
        }
