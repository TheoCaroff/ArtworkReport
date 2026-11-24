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
    measurement_removed = Signal(str)  # measurement id
    status_message = Signal(str)
    place_point = Signal(str)        # measurement id: start point placement
    open_measurement = Signal(str)   # measurement id: open the spectrum viewer

    def __init__(self, parent=None):
        super().__init__(parent)
        self._panel = None
        self._panel_dir = None
        self._zone = None
        self._factory = None
        self._measurement_id: str | None = None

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
        self.measurements_list.itemSelectionChanged.connect(self.on_measurement_selected)
        self.measurements_list.itemDoubleClicked.connect(self._on_measurement_double_clicked)

        self.measurement_matching_label = QLabel(
            "Noms matching (association automatique, une chaîne par ligne)"
        )
        layout.addWidget(self.measurement_matching_label)
        self.measurement_matching_edit = QPlainTextEdit()
        self.measurement_matching_edit.setPlaceholderText(
            "Si renseignés, ces noms (un par ligne) servent à associer les fichiers"
        )
        self.measurement_matching_edit.setMaximumHeight(70)
        self.measurement_matching_edit.setEnabled(False)
        layout.addWidget(self.measurement_matching_edit)

        self.measurement_note_label = QLabel("Commentaire de la mesure sélectionnée")
        layout.addWidget(self.measurement_note_label)
        self.measurement_notes_edit = QPlainTextEdit()
        self.measurement_notes_edit.setMaximumHeight(70)
        self.measurement_notes_edit.setEnabled(False)
        layout.addWidget(self.measurement_notes_edit)
        self.measurement_note_button = QPushButton(
            "Enregistrer la mesure (commentaire, noms matching)"
        )
        self.measurement_note_button.setEnabled(False)
        layout.addWidget(self.measurement_note_button)
        self.measurement_note_button.clicked.connect(self.apply_measurement_notes)
        self.measurement_name_label = QLabel("Nom du point (localisation de la mesure)")
        layout.addWidget(self.measurement_name_label)
        self.measurement_name_edit = QLineEdit()
        self.measurement_name_edit.setPlaceholderText("Ex. OAS_1, Raman_2")
        self.measurement_name_edit.setEnabled(False)
        layout.addWidget(self.measurement_name_edit)
        point_buttons = QHBoxLayout()
        self.place_point_button = QPushButton("Placer le point sur la photo…")
        self.remove_point_button = QPushButton("Retirer le point")
        self.place_point_button.setEnabled(False)
        self.remove_point_button.setEnabled(False)
        point_buttons.addWidget(self.place_point_button)
        point_buttons.addWidget(self.remove_point_button)
        layout.addLayout(point_buttons)
        self.place_point_button.clicked.connect(self._emit_place_point)
        self.remove_point_button.clicked.connect(self.remove_selected_point)
        self.delete_measurement_button = QPushButton("Supprimer la mesure sélectionnée…")
        self.delete_measurement_button.setEnabled(False)
        layout.addWidget(self.delete_measurement_button)
        self.delete_measurement_button.clicked.connect(self.delete_selected_measurement)

        self._measurement_id = None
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
            self._measurement_id = None
            self.measurement_notes_edit.clear()
            self.measurement_notes_edit.setEnabled(False)
            self.measurement_note_button.setEnabled(False)
            self.measurement_matching_edit.clear()
            self.measurement_matching_edit.setEnabled(False)
            self.delete_measurement_button.setEnabled(False)
            self.measurement_name_edit.clear()
            self.measurement_name_edit.setEnabled(False)
            self.place_point_button.setEnabled(False)
            self.remove_point_button.setEnabled(False)
            return
        self.id_label.setText(zone.id)
        self.name_edit.setText(zone.name)
        self.group_edit.setText(zone.color_group)
        self.subgroup_edit.setText(zone.color_subgroup)
        self.notes_edit.setPlainText(zone.notes)
        self._measurement_id = None
        self.measurement_notes_edit.clear()
        self.measurement_notes_edit.setEnabled(False)
        self.measurement_note_button.setEnabled(False)
        self.measurement_matching_edit.clear()
        self.measurement_matching_edit.setEnabled(False)
        self.delete_measurement_button.setEnabled(False)
        self.measurement_name_edit.clear()
        self.measurement_name_edit.setEnabled(False)
        self.place_point_button.setEnabled(False)
        self.remove_point_button.setEnabled(False)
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
            caption = (
                f"{measurement.type} · {measurement.status} · "
                f"{measurement.source_file.filename}\n"
            )
            if measurement.name:
                caption += f"point : {measurement.name}"
                caption += " (placé)" if measurement.point is not None else " (non placé)"
                caption += "\n"
            if measurement.matching_names:
                caption += (
                    "nom(s) matching : "
                    + ", ".join(measurement.matching_names) + "\n"
                )
            caption += f"{label} — profil {measurement.profile}"
            item = QListWidgetItem(caption)
            item.setData(Qt.UserRole, measurement.id)
            if state not in ("resolved", ""):
                item.setForeground(Qt.red)
            self.measurements_list.addItem(item)

    def on_measurement_selected(self) -> None:
        rows = self.measurements_list.selectedItems()
        if not rows or self._panel is None:
            self._measurement_id = None
            self.measurement_notes_edit.clear()
            self.measurement_notes_edit.setEnabled(False)
            self.measurement_note_button.setEnabled(False)
            self.measurement_matching_edit.clear()
            self.measurement_matching_edit.setEnabled(False)
            self.delete_measurement_button.setEnabled(False)
            self.measurement_name_edit.clear()
            self.measurement_name_edit.setEnabled(False)
            self.place_point_button.setEnabled(False)
            self.remove_point_button.setEnabled(False)
            return
        self._measurement_id = rows[0].data(Qt.UserRole)
        measurement = self._panel.measurement(self._measurement_id)
        if measurement is None:
            self._measurement_id = None
            return
        self.measurement_notes_edit.setPlainText(measurement.notes)
        self.measurement_notes_edit.setEnabled(True)
        self.measurement_note_button.setEnabled(True)
        self.measurement_matching_edit.setPlainText(
            "\n".join(measurement.matching_names)
        )
        self.measurement_matching_edit.setEnabled(True)
        self.measurement_name_edit.setText(measurement.name)
        self.measurement_name_edit.setEnabled(True)
        self.place_point_button.setEnabled(True)
        self.remove_point_button.setEnabled(measurement.point is not None)
        self.delete_measurement_button.setEnabled(True)

    def apply_measurement_notes(self) -> None:
        if self._measurement_id is None or self._panel is None:
            return
        measurement = self._panel.measurement(self._measurement_id)
        if measurement is None:
            return
        panel_service.update_measurement(
            self._panel, self._measurement_id,
            name=self.measurement_name_edit.text().strip(),
        )
        measurement.notes = self.measurement_notes_edit.toPlainText()
        measurement.matching_names = [
            line.strip()
            for line in self.measurement_matching_edit.toPlainText().splitlines()
            if line.strip()
        ]
        panel_service.record(
            self._panel,
            f"measurement {self._measurement_id} notes and matching names updated",
        )
        self.remove_point_button.setEnabled(measurement.point is not None)
        self.status_message.emit(
            "Mesure enregistrée (commentaire, noms matching, nom du point)."
        )
        self.refresh_measurements()
        rows = self.measurements_list.findItems(
            f"{measurement.type} · {measurement.status} · "
            f"{measurement.source_file.filename}\n",
            Qt.MatchStartsWith,
        )
        if rows:
            self.measurements_list.setCurrentItem(rows[0])

    def delete_selected_measurement(self) -> None:
        if self._measurement_id is None or self._panel is None:
            return
        measurement = self._panel.measurement(self._measurement_id)
        if measurement is None:
            return
        answer = QMessageBox.question(
            self, "Supprimer la mesure",
            f"Supprimer la mesure « {measurement.type} · "
            f"{measurement.source_file.filename} » ?\n"
            "Le fichier d'origine n'est pas supprimé du disque.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._do_delete_measurement(measurement.id)

    def _do_delete_measurement(self, measurement_id: str) -> None:
        if self._panel is None:
            return
        panel_service.remove_measurement(self._panel, measurement_id)
        if self._measurement_id == measurement_id:
            self._measurement_id = None
            self.measurement_notes_edit.clear()
            self.measurement_notes_edit.setEnabled(False)
            self.measurement_note_button.setEnabled(False)
            self.measurement_matching_edit.clear()
            self.measurement_matching_edit.setEnabled(False)
            self.measurement_name_edit.clear()
            self.measurement_name_edit.setEnabled(False)
            self.place_point_button.setEnabled(False)
            self.remove_point_button.setEnabled(False)
            self.delete_measurement_button.setEnabled(False)
        self.refresh_measurements()
        self.measurement_removed.emit(measurement_id)

    def _emit_place_point(self) -> None:
        if self._measurement_id is None:
            return
        name = self.measurement_name_edit.text().strip()
        if name and name != self._panel.measurement(self._measurement_id).name:
            panel_service.update_measurement(self._panel, self._measurement_id, name=name)
            self.refresh_measurements()
            self.select_measurement(self._measurement_id)
        self.place_point.emit(self._measurement_id)

    def remove_selected_point(self) -> None:
        if self._measurement_id is None or self._panel is None:
            return
        panel_service.clear_measurement_point(self._panel, self._measurement_id)
        self.remove_point_button.setEnabled(False)
        self.status_message.emit("Point de la mesure retiré.")
        self.refresh_measurements()
        self.measurement_removed.emit(self._measurement_id)  # refresh overlays

    def _on_measurement_double_clicked(self, item) -> None:
        measurement_id = item.data(Qt.UserRole)
        if measurement_id:
            self.open_measurement.emit(measurement_id)

    def select_measurement(self, measurement_id: str) -> None:
        """Select a measurement row from its id (tree click, viewer open)."""
        for row in range(self.measurements_list.count()):
            item = self.measurements_list.item(row)
            if item.data(Qt.UserRole) == measurement_id:
                self.measurements_list.setCurrentItem(item)
                return

    def selected_measurement_id(self) -> str | None:
        return self._measurement_id

    def current_zone_id(self) -> str | None:
        return self._zone.id if self._zone is not None else None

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
