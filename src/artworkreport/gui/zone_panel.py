"""Right-hand panel of the main window: zone properties + measurements."""

from __future__ import annotations

import pathlib

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import panel_service

STATE_LABEL = {
    "resolved": "fichier trouvé",
    "needs_relocation": "fichier déplacé — à relocaliser",
    "missing": "fichier manquant",
    "changed": "⚠ fichier modifié depuis l'enrôlement",
}


class ZonePanel(QWidget):
    zone_updated = Signal(str)       # zone id after save
    measurement_added = Signal(str)  # measurement id

    def __init__(self, parent=None):
        super().__init__(parent)
        self._panel = None
        self._panel_dir = None
        self._zone = None
        self._factory = None

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.id_label = QLabel()
        self.id_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.name_edit = QLineEdit()
        self.group_edit = QLineEdit()
        self.subgroup_edit = QLineEdit()
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setMaximumHeight(80)
        form.addRow("Identifiant", self.id_label)
        form.addRow("Nom", self.name_edit)
        form.addRow("Groupe", self.group_edit)
        form.addRow("Sous-groupe", self.subgroup_edit)
        form.addRow("Commentaire", self.notes_edit)
        layout.addLayout(form)

        self.apply_button = QPushButton("Mettre à jour la zone")
        layout.addWidget(self.apply_button)

        layout.addWidget(QLabel("Mesures de la zone"))
        self.measurements_list = QListWidget()
        layout.addWidget(self.measurements_list, 1)
        buttons = QHBoxLayout()
        self.add_measurement_button = QPushButton("Ajouter une mesure…")
        self.refresh_button = QPushButton("Revérifier les fichiers")
        buttons.addWidget(self.add_measurement_button)
        buttons.addWidget(self.refresh_button)
        layout.addLayout(buttons)

        self.apply_button.clicked.connect(self.apply_changes)
        self.add_measurement_button.clicked.connect(self.add_measurement)
        self.refresh_button.clicked.connect(self.refresh_measurements)
        self.set_zone(None)

    def setup(self, panel, panel_dir, factory: ReaderFactory) -> None:
        self._panel = panel
        self._panel_dir = pathlib.Path(panel_dir)
        self._factory = factory

    def set_zone(self, zone) -> None:
        self._zone = zone
        has_zone = zone is not None
        for widget in (self.name_edit, self.group_edit, self.subgroup_edit,
                       self.notes_edit, self.apply_button, self.add_measurement_button):
            widget.setEnabled(has_zone)
        if not has_zone:
            self.id_label.setText("— aucune zone sélectionnée —")
            self.name_edit.clear(); self.group_edit.clear()
            self.subgroup_edit.clear(); self.notes_edit.clear()
            self.measurements_list.clear()
            return
        self.id_label.setText(zone.id)
        self.name_edit.setText(zone.name)
        self.group_edit.setText(zone.color_group)
        self.subgroup_edit.setText(zone.color_subgroup)
        self.notes_edit.setPlainText(zone.notes)
        self.refresh_measurements()

    def apply_changes(self) -> None:
        if self._zone is None or self._panel is None:
            return
        old_name = self._zone.name
        new_name = self.name_edit.text().strip()
        if new_name and new_name != old_name:
            panel_service.rename_zone(self._panel, self._zone.id, new_name)
        self._zone.color_group = self.group_edit.text().strip()
        self._zone.color_subgroup = self.subgroup_edit.text().strip()
        self._zone.notes = self.notes_edit.toPlainText()
        self.zone_updated.emit(self._zone.id)

    def add_measurement(self) -> None:
        if self._zone is None or self._panel is None or self._factory is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Fichier de mesure", str(self._panel_dir),
            "Données scientifiques (*.mca *.txt *.csv *.dat *.TXT *.CSV);;Tous les fichiers (*)",
        )
        if not path:
            return
        try:
            measurement = panel_service.add_measurement(
                self._panel, path, self._zone.id, self._factory, self._panel_dir
            )
        except Exception as error:
            QMessageBox.warning(self, "Lecture impossible", str(error))
            return
        self.measurement_added.emit(measurement.id)
        self.refresh_measurements()

    def refresh_measurements(self) -> None:
        self.measurements_list.clear()
        if self._zone is None or self._panel is None:
            return
        for measurement in self._panel.measurements:
            if measurement.zone_id != self._zone.id:
                continue
            state = measurement.source_file.resolve_state
            label = STATE_LABEL.get(state, state)
            item = QListWidgetItem(
                f"{measurement.type} · {measurement.status} · "
                f"{measurement.source_file.filename}\n{label} — profil {measurement.profile}"
            )
            item.setData(Qt.UserRole, measurement.id)
            if state not in ("resolved", ""):
                item.setForeground(Qt.red)
            self.measurements_list.addItem(item)

    def resolve_measurement_at(self, row: int, search_dirs) -> bool:
        if self._panel is None or self._zone is None:
            return False
        if row < 0 or row >= self.measurements_list.count():
            return False
        measurement_id = self.measurements_list.item(row).data(Qt.UserRole)
        path = panel_service.resolve_measurement(
            self._panel, measurement_id, self._panel_dir, search_dirs
        )
        self.refresh_measurements()
        return path is not None
