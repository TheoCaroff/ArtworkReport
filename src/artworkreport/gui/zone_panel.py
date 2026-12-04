"""Right-hand panel of the main window: analysis zone properties and the
list of the zone's measurements."""

from __future__ import annotations

import pathlib

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from artworkreport.gui.image_block import AttachedImagesBlock
from artworkreport.services import panel_service
from artworkreport.i18n import _

STATE_LABEL = {
    "resolved": _("fichier trouvé"),
    "needs_relocation": _("fichier déplacé — à relocaliser"),
    "missing": _("fichier manquant"),
    "changed": _("⚠ fichier modifié depuis l'enrôlement"),
}


class ZonePanel(QWidget):
    zone_updated = Signal(str)  # zone id after save
    status_message = Signal(str)
    measurement_selected = Signal(str)  # measurement id picked in the list
    measurement_added = Signal(str)     # measurement id after creation
    open_measurement = Signal(str)      # measurement id (double-click -> viewer)
    open_image = Signal(str)            # image id ("" = viewer at first image)
    delete_measurement_requested = Signal()  # delete the selected measurement

    def __init__(self, parent=None):
        super().__init__(parent)
        self._panel = None
        self._panel_dir = None
        self._factory = None
        self._zone = None
        self._selected_measurement_id: str | None = None

        layout = QVBoxLayout(self)
        # Default placement: this dock gets one sixth of the window
        # width. Long helper texts must not impose a huge minimum width
        # on the dock column (a 790 px minimum made the right column
        # swallow half the window), so cap it and let texts wrap/clip.
        self.setMinimumWidth(160)
        form = QFormLayout()
        self.id_label = QLabel()
        self.id_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.id_label.setWordWrap(True)
        self.name_edit = QLineEdit()
        self.group_edit = QLineEdit()
        self.subgroup_edit = QLineEdit()
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setMaximumHeight(80)
        form.addRow(_(_('Identifiant')), self.id_label)
        form.addRow(_(_('Nom')), self.name_edit)
        form.addRow(_(_('Groupe')), self.group_edit)
        form.addRow(_(_('Sous-groupe')), self.subgroup_edit)
        form.addRow(_(_('Commentaire')), self.notes_edit)
        layout.addLayout(form)

        self.alternate_label = QLabel(
            _(_('Noms alternatifs (association automatique, une chaîne par ligne)'))
        )
        self.alternate_label.setWordWrap(True)
        layout.addWidget(self.alternate_label)
        self.alternate_edit = QPlainTextEdit()
        self.alternate_edit.setPlaceholderText(
            _(_("Noms alternatifs de la zone : tous les fichiers qui s'y rapportent\n"
                "sont captés par l'association automatique"))
        )
        self.alternate_edit.setMaximumHeight(70)
        layout.addWidget(self.alternate_edit)

        # No save button: every edit is applied immediately to the in-memory
        # model (panel_service.record marks the panel modified) and is
        # captured by the next JSON save (Ctrl+S / Fichier > Enregistrer).

        measurements_row = QHBoxLayout()
        self.measurements_label = QLabel(_(_('Mesures de la zone')))
        self.show_raw_checkbox = QCheckBox(_("données brutes"))
        self.show_raw_checkbox.setChecked(True)
        self.show_raw_checkbox.setToolTip(
            _(_("Afficher aussi les mesures brutes ; décoché, seules les "
                "mesures traitées sont listées"))
        )
        measurements_row.addWidget(self.measurements_label)
        measurements_row.addStretch(1)
        measurements_row.addWidget(self.show_raw_checkbox)

        self.measurements_list = QListWidget()
        # Long file names in the captions must wrap inside the fixed-width
        # window instead of stretching the dock; ResizeMode.Adjust keeps
        # the wrapping up to date while the dock is resized.
        self.measurements_list.setWordWrap(True)
        self.measurements_list.setResizeMode(QListView.ResizeMode.Adjust)
        self.add_measurement_button = QPushButton(_(_('Ajouter une mesure…')))
        self.add_measurement_button.setEnabled(False)
        # Deletion of the measurement selected in the list above, grouped
        # with the creation button; the confirmation dialog stays in the
        # measures window (delete_selected_measurement).
        self.delete_measurement_button = QPushButton(_(_('Supprimer la mesure sélectionnée…')))
        self.delete_measurement_button.setEnabled(False)

        # Attached pictures of the zone (MEB, detail shots, …), referenced
        # in place: never copied, SHA-256 checked, relocation-aware. The
        # in-block title is redundant with the tab label: hidden here but
        # kept for the confirmation message of the removal.
        self.images_block = AttachedImagesBlock(
            _(_('Images de la zone')), "zone", _(_('Images à attacher à la zone')),
            show_title=False,
        )
        self.images_block.open_image.connect(self.open_image)
        self.images_block.status_message.connect(self.status_message)

        # Two tabs sharing the remaining height: measurements and images.
        measurements_page = QWidget()
        measurements_layout = QVBoxLayout(measurements_page)
        measurements_layout.setContentsMargins(0, 0, 0, 0)
        measurements_layout.addLayout(measurements_row)
        measurements_layout.addWidget(self.measurements_list, 1)
        measurements_layout.addWidget(self.add_measurement_button)
        measurements_layout.addWidget(self.delete_measurement_button)
        images_page = QWidget()
        images_layout = QVBoxLayout(images_page)
        images_layout.setContentsMargins(0, 0, 0, 0)
        images_layout.addWidget(self.images_block)
        self.tabs = QTabWidget()
        self.tabs.addTab(measurements_page, _(_('Mesures de la zone')))
        self.tabs.addTab(images_page, _(_('Images de la zone')))
        layout.addWidget(self.tabs, 1)

        self.add_measurement_button.clicked.connect(self.add_measurement)
        self.delete_measurement_button.clicked.connect(
            self.delete_measurement_requested.emit
        )
        self.show_raw_checkbox.toggled.connect(self.refresh_measurements)
        self.measurements_list.itemSelectionChanged.connect(self.on_measurement_selected)
        self.measurements_list.itemDoubleClicked.connect(self._on_measurement_double_clicked)

        # Live edits: line edits commit on focus loss / Enter; the two
        # multi-line editors (commentaire, noms alternatifs) commit through
        # a short debounce timer so each keystroke does not rewrite the
        # model, and a pending edit is flushed before switching zone.
        self.name_edit.editingFinished.connect(self.apply_changes)
        self.group_edit.editingFinished.connect(self.apply_changes)
        self.subgroup_edit.editingFinished.connect(self.apply_changes)
        self._text_edits_timer = QTimer(self)
        self._text_edits_timer.setSingleShot(True)
        self._text_edits_timer.setInterval(400)
        self._text_edits_timer.timeout.connect(self.apply_changes)
        self.notes_edit.textChanged.connect(self._schedule_text_edits)
        self.alternate_edit.textChanged.connect(self._schedule_text_edits)
        self._loading = False

        self.set_zone(None)

    def _schedule_text_edits(self) -> None:
        if not self._loading:
            self._text_edits_timer.start()

    def _flush_pending_edits(self) -> None:
        """Commit a pending multi-line edit before the zone switches."""
        if self._text_edits_timer.isActive():
            self._text_edits_timer.stop()
            self.apply_changes()

    def show_measurements_tab(self) -> None:
        self.tabs.setCurrentIndex(0)

    def show_images_tab(self) -> None:
        self.tabs.setCurrentIndex(1)

    def setup(self, panel, panel_dir=None, factory=None) -> None:
        self._panel = panel
        self._panel_dir = pathlib.Path(panel_dir) if panel_dir is not None else None
        self._factory = factory
        self.images_block.configure(panel, panel_dir)

    def set_zone(self, zone) -> None:
        self._flush_pending_edits()
        self._loading = True
        try:
            self._set_zone_locked(zone)
        finally:
            self._loading = False

    def _set_zone_locked(self, zone) -> None:
        self._zone = zone
        has_zone = zone is not None
        for widget in (self.name_edit, self.group_edit, self.subgroup_edit,
                       self.notes_edit, self.alternate_edit):
            widget.setEnabled(has_zone)
        if not has_zone:
            self.id_label.setText(_("— aucune zone sélectionnée —"))
            self.name_edit.clear(); self.group_edit.clear()
            self.subgroup_edit.clear(); self.notes_edit.clear()
            self.alternate_edit.clear()
            self.measurements_list.clear()
            self.measurements_list.setEnabled(False)
            self.show_raw_checkbox.setEnabled(False)
            self.add_measurement_button.setEnabled(False)
            self._selected_measurement_id = None
            self._update_delete_button()
            self.images_block.set_owner(None)
            return
        self.id_label.setText(zone.id)
        self.name_edit.setText(zone.name)
        self.group_edit.setText(zone.color_group)
        self.subgroup_edit.setText(zone.color_subgroup)
        self.notes_edit.setPlainText(zone.notes)
        self.alternate_edit.setPlainText("\n".join(zone.alternate_names))
        self.measurements_list.setEnabled(True)
        self.show_raw_checkbox.setEnabled(True)
        self.add_measurement_button.setEnabled(True)
        self._selected_measurement_id = None
        self.refresh_measurements()
        self.images_block.set_owner(zone)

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
            _("Zone mise à jour (nom, groupe, commentaire, noms alternatifs).")
        )
        self.zone_updated.emit(self._zone.id)

    def current_zone_id(self) -> str | None:
        return self._zone.id if self._zone is not None else None

    # ---------- measurements of the current zone ----------

    def refresh_measurements(self) -> None:
        previous = self._selected_measurement_id
        self.measurements_list.blockSignals(True)
        self.measurements_list.clear()
        show_raw = self.show_raw_checkbox.isChecked()
        if self._zone is not None and self._panel is not None:
            for measurement in self._panel.measurements:
                if measurement.zone_id != self._zone.id:
                    continue
                if not show_raw and measurement.status == "raw":
                    continue
                state = measurement.source_file.resolve_state
                label = STATE_LABEL.get(state, state)
                caption = (
                    f"{measurement.type} · {measurement.status} · "
                    f"{measurement.source_file.filename}\n"
                )
                if measurement.name:
                    caption += _(_("point : {name}")).format(name=measurement.name)
                    caption += (
                        _(_(" (placé)")) if measurement.point is not None
                        else _(_(" (non placé)"))
                    )
                    caption += "\n"
                caption += _(_("{label} — profil {profile}")).format(
                    label=label, profile=measurement.profile
                )
                item = QListWidgetItem(caption)
                item.setData(Qt.UserRole, measurement.id)
                if state not in ("resolved", ""):
                    item.setForeground(Qt.red)
                self.measurements_list.addItem(item)
        self.measurements_list.blockSignals(False)
        self._selected_measurement_id = None
        self._update_delete_button()
        if previous is not None and self.panel_measurement(previous) is not None:
            self.select_measurement(previous)

    def panel_measurement(self, measurement_id: str):
        if self._panel is None:
            return None
        return self._panel.measurement(measurement_id)

    def on_measurement_selected(self) -> None:
        rows = self.measurements_list.selectedItems()
        self._selected_measurement_id = rows[0].data(Qt.UserRole) if rows else None
        self._update_delete_button()
        if self._selected_measurement_id:
            self.measurement_selected.emit(self._selected_measurement_id)

    def _on_measurement_double_clicked(self, item) -> None:
        measurement_id = item.data(Qt.UserRole)
        if measurement_id:
            self.open_measurement.emit(measurement_id)

    def select_measurement(self, measurement_id: str) -> None:
        """Highlight a measurement row from its id (point click, tree click)."""
        self._selected_measurement_id = measurement_id
        self._update_delete_button()
        for row in range(self.measurements_list.count()):
            item = self.measurements_list.item(row)
            if item.data(Qt.UserRole) == measurement_id:
                self.measurements_list.blockSignals(True)
                self.measurements_list.setCurrentItem(item)
                self.measurements_list.blockSignals(False)
                return

    def selected_measurement_id(self) -> str | None:
        return self._selected_measurement_id

    def _update_delete_button(self) -> None:
        """Deletion needs a zone AND a measurement selected in the list."""
        self.delete_measurement_button.setEnabled(
            self._zone is not None and self._selected_measurement_id is not None
        )

    def add_measurement(self) -> None:
        if self._zone is None or self._panel is None or self._factory is None:
            return
        path, _filter = QFileDialog.getOpenFileName(
            self, _(_('Fichier de mesure')), str(self._panel_dir),
            _(_('Données scientifiques (*.mca *.txt *.csv *.dat *.xrdml *.arch *.TXT *.CSV);;Tous les fichiers (*)')),
        )
        if not path:
            return
        try:
            measurement = panel_service.add_measurement(
                self._panel, path, self._zone.id, self._factory, self._panel_dir
            )
        except Exception as error:
            QMessageBox.warning(self, _(_('Lecture impossible')), str(error))
            return
        self.measurement_added.emit(measurement.id)
        self.refresh_measurements()
        self.select_measurement(measurement.id)
