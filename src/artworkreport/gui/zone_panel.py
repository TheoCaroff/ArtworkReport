"""Right-hand panel of the main window: analysis zone properties."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from artworkreport.services import panel_service


class ZonePanel(QWidget):
    zone_updated = Signal(str)  # zone id after save
    status_message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._panel = None
        self._zone = None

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

        self.alternate_label = QLabel(
            "Noms alternatifs (association automatique, une chaîne par ligne)"
        )
        layout.addWidget(self.alternate_label)
        self.alternate_edit = QPlainTextEdit()
        self.alternate_edit.setPlaceholderText(
            "Noms alternatifs de la zone : tous les fichiers qui s'y rapportent\n"
            "sont captés par l'association automatique"
        )
        self.alternate_edit.setMaximumHeight(70)
        layout.addWidget(self.alternate_edit)

        self.apply_button = QPushButton("Mettre à jour la zone")
        layout.addWidget(self.apply_button)
        layout.addStretch(1)

        self.apply_button.clicked.connect(self.apply_changes)
        self.set_zone(None)

    def setup(self, panel, panel_dir=None, factory=None) -> None:
        self._panel = panel

    def set_zone(self, zone) -> None:
        self._zone = zone
        has_zone = zone is not None
        for widget in (self.name_edit, self.group_edit, self.subgroup_edit,
                       self.notes_edit, self.alternate_edit, self.apply_button):
            widget.setEnabled(has_zone)
        if not has_zone:
            self.id_label.setText("— aucune zone sélectionnée —")
            self.name_edit.clear(); self.group_edit.clear()
            self.subgroup_edit.clear(); self.notes_edit.clear()
            self.alternate_edit.clear()
            return
        self.id_label.setText(zone.id)
        self.name_edit.setText(zone.name)
        self.group_edit.setText(zone.color_group)
        self.subgroup_edit.setText(zone.color_subgroup)
        self.notes_edit.setPlainText(zone.notes)
        self.alternate_edit.setPlainText("\n".join(zone.alternate_names))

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
        self._zone.alternate_names = [
            line.strip()
            for line in self.alternate_edit.toPlainText().splitlines()
            if line.strip()
        ]
        panel_service.record(
            self._panel, f"zone {self._zone.id} properties updated"
        )
        self.status_message.emit(
            "Zone enregistrée (nom, groupe, commentaire, noms alternatifs)."
        )
        self.zone_updated.emit(self._zone.id)

    def current_zone_id(self) -> str | None:
        return self._zone.id if self._zone is not None else None
