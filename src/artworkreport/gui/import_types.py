"""Dialog: optional source directories per instrumental data type (several
are allowed for one type), then automatic import of the files of the
declared directories. The block list is driven by the reading profiles:
each profile declares its block (``import:`` section of its YAML) and the
profiles sharing a key share one row. Directories recorded in the panel
under legacy keys keep their row (merged into their block when the block
key is a prefix of the legacy key). Paths live in the panel JSON, never in
the profiles."""

from __future__ import annotations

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

from artworkreport.profile_service import import_blocks, load_builtin_profiles
from artworkreport.services import instrument_types, panel_service
from artworkreport.i18n import _


class _TypeRow(QWidget):
    def __init__(self, keys, label, available=True, parent=None):
        super().__init__(parent)
        self.keys = list(keys)
        self.key = self.keys[0]
        self.label = label
        self.available = available
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        caption = (
            label
            if available
            else _(_("{label} — (à venir, ignoré)")).format(label=label)
        )
        name_label = QLabel(caption)
        name_label.setMinimumWidth(220)
        layout.addWidget(name_label)
        self.dir_edit = QPlainTextEdit()
        self.dir_edit.setPlaceholderText(
            _(_('Dossiers (un par ligne, facultatif)'))
        )
        self.dir_edit.setMaximumHeight(56)
        layout.addWidget(self.dir_edit, 1)
        self.browse_button = QPushButton(_(_('Ajouter un dossier…')))
        layout.addWidget(self.browse_button)
        self.browse_button.clicked.connect(self.browse)
        self.clear_button = QPushButton(_(_('Vider')))
        layout.addWidget(self.clear_button)
        self.clear_button.clicked.connect(self.clear_directories)
        if not available:
            self.dir_edit.setEnabled(False)
            self.browse_button.setEnabled(False)
            self.clear_button.setEnabled(False)

    def browse(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self, f"Dossier — {self.key}"
        )
        if directory:
            self.add_directory(directory)

    def add_directory(self, directory) -> None:
        if not directory:
            return
        current = self.directories()
        if str(directory) not in current:
            current.append(str(directory))
            self.set_directories(current)

    def clear_directories(self) -> None:
        self.set_directories([])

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
    """List of import blocks with optional directories each.

    The rows come from the reading profiles (built-ins and user profiles
    alike); profiles sharing a block key share one row. Directories
    already recorded in the panel keep their row.
    """

    def __init__(self, panel, panel_dir, factory=None, parent=None):
        super().__init__(parent)
        self.panel = panel
        self.panel_dir = panel_dir
        self.factory = factory
        self.setWindowTitle(_(_('Dossiers des données instrumentales')))

        outer = QVBoxLayout(self)
        outer.addWidget(QLabel(
            "Déclarez le ou les dossiers de chaque type de données ; seule la mesure "
            "dont le nom de fichier correspond à une zone est importée. "
            "Les images présentes dans les dossiers sont attachées à la zone "
            "dont le nom (ou un nom alternatif) fait partie du nom de l'image. "
            "Un type sans dossier est passé. La ligne « OAS brut » couvre "
            "TVIS et TNIR (même dossier)."
        ))

        inner = QWidget()
        self.rows_layout = QVBoxLayout(inner)
        rows_host = QScrollArea()
        rows_host.setWidgetResizable(True)
        rows_host.setWidget(inner)
        outer.addWidget(rows_host, 1)

        self.rows: list[_TypeRow] = []
        self._add_block_rows()
        add_button = QPushButton(_("Ajouter un champ libre…"))
        add_button.clicked.connect(self.add_free_row)
        outer.addWidget(add_button)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Ok).setText(_(_('Importer')))
        buttons.button(QDialogButtonBox.Cancel).setText(_(_('Annuler')))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

    def _existing_dirs_for(self, keys) -> list[str]:
        found: list[str] = []
        for key in keys:
            if self.panel is None:
                continue
            for path in panel_service.instrument_root_paths(
                self.panel, key, self.panel_dir
            ):
                if str(path) not in found:
                    found.append(str(path))
        return found

    def _profile_blocks(self) -> list:
        profiles = (
            self.factory.profiles
            if self.factory is not None else load_builtin_profiles()
        )
        return import_blocks(profiles)

    def _add_block_rows(self) -> None:
        roots = getattr(self.panel, "instrument_roots", {}) or {}
        covered: set[str] = set()
        for block in self._profile_blocks():
            legacy = [
                key for key in sorted(roots)
                if key not in covered and key.startswith(block.key + "_")
            ]
            keys = [block.key] + legacy
            covered.update(keys)
            self._add_row(keys, _(block.label))
        for key in sorted(roots):
            if key in covered:
                continue
            self._add_row([key], _(instrument_types.label_for_key(key)))
            covered.add(key)

    def _add_row(self, keys, label: str) -> None:
        row = _TypeRow(keys, label, True, self)
        row.set_directories(self._existing_dirs_for(keys))
        self.rows_layout.addWidget(row)
        self.rows.append(row)

    def add_free_row(self, default_label: str = "") -> None:
        label, ok = QInputDialog.getText(
            self, _(_('Champ libre')), _(_('Nom du type de données :')),
            text=default_label,
        )
        if not ok or not label.strip():
            return
        key = instrument_types.type_key_for_label(label)
        for existing in self.rows:
            if key in existing.keys:
                existing.browse()
                return
        row = _TypeRow([key], label.strip(), True, self)
        row.set_directories(self._existing_dirs_for(row.keys))
        self.rows_layout.addWidget(row)
        self.rows.append(row)

    def collect(self) -> dict[str, "list[str] | None"]:
        """Map type key -> declared directories (None when empty)."""
        collected: dict[str, "list[str] | None"] = {}
        for row in self.rows:
            for key in row.keys:
                collected[key] = row.directories() or None
        return collected
