"""Selected-measurement panel ("Mesure"): options of the measurement that is
selected in the zone's measurement list (Zone d'analyse). Docked below the
"Zone d'analyse" panel.
"""

from __future__ import annotations

import pathlib

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from artworkreport.gui.image_block import AttachedImagesBlock
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import panel_service
from artworkreport.i18n import _


class MeasurementPanel(QWidget):
    status_message = Signal(str)
    place_point = Signal(str)          # measurement id: start (re)placement
    measurement_removed = Signal(str)  # measurement id
    measurement_changed = Signal(str)  # measurement id after any edit
    open_image = Signal(str)           # image id ("" = viewer at first image)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._panel = None
        self._panel_dir = None
        self._zone = None
        self._factory = None
        self._measurement_id: str | None = None

        layout = QVBoxLayout(self)
        # Default placement: this dock sits under "Zone d'analyse" in the
        # right column (one sixth of the window width) -- long texts must
        # not dictate the column width.
        self.setMinimumWidth(160)
        self.title = QLabel(_("Mesure sélectionnée"))
        # Long file names ("Mesure sélectionnée — type · fichier.txt") must
        # wrap over several lines instead of widening the floating window:
        # the label never dictates the window width (Ignored) and the text
        # flows according to the available space.
        self.title.setWordWrap(True)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        layout.addWidget(self.title)
        self.no_measurement_hint = QLabel(_("— aucune mesure sélectionnée —"))
        self.no_measurement_hint.setWordWrap(True)
        layout.addWidget(self.no_measurement_hint)

        # Comment stays above the tabs: common to the point and the images
        self.measurement_note_label = QLabel(_("Commentaire de la mesure"))
        layout.addWidget(self.measurement_note_label)
        self.measurement_notes_edit = QPlainTextEdit()
        self.measurement_notes_edit.setMaximumHeight(70)
        self.measurement_notes_edit.setEnabled(False)
        layout.addWidget(self.measurement_notes_edit)
        # No save button: comment, point name and λ commit live (see the
        # signal wiring at the end of __init__).

        self.measurement_name_label = QLabel(_("Nom du point (localisation de la mesure)"))
        self.measurement_name_edit = QLineEdit()
        self.measurement_name_edit.setPlaceholderText("Ex. OAS_1, Raman_2")
        self.measurement_name_edit.setEnabled(False)

        # Raman laser excitation wavelength (visible for Raman only)
        self.excitation_label = QLabel("λ d'excitation (nm, Raman)")
        self.excitation_label.setVisible(False)
        self.excitation_edit = QLineEdit()
        self.excitation_edit.setPlaceholderText("532")
        self.excitation_edit.setEnabled(False)
        self.excitation_edit.setVisible(False)  # shown for Raman only
        # X-ray tube wavelength (visible for XRD only): read from the
        # file metadata, editable per measurement like the Raman lambda.
        self.wavelength_label = QLabel("λ du tube (Å, XRD)")
        self.wavelength_label.setVisible(False)
        self.wavelength_edit = QLineEdit()
        self.wavelength_edit.setPlaceholderText("1.5406")
        self.wavelength_edit.setEnabled(False)
        self.wavelength_edit.setVisible(False)  # shown for XRD only

        point_buttons = QHBoxLayout()
        self.place_point_button = QPushButton(_(_('Placer le point sur la photo…')))
        self.remove_point_button = QPushButton(_(_('Retirer le point')))
        self.place_point_button.setEnabled(False)
        self.remove_point_button.setEnabled(False)
        point_buttons.addWidget(self.place_point_button)
        point_buttons.addWidget(self.remove_point_button)
        self.place_point_button.clicked.connect(self._emit_place_point)
        self.remove_point_button.clicked.connect(self.remove_selected_point)


        # Deletion lives in the "Mesures de la zone" tab of the analysis
        # window, under "Ajouter une mesure…"; the logic stays here.

        # Attached pictures of the measurement (e.g. the image captured by
        # the instrument alongside the data file), referenced in place. The
        # in-block title is redundant with the tab label: hidden here but
        # kept for the confirmation message of the removal.
        self.images_block = AttachedImagesBlock(
            _(_('Images de la mesure')), "measurement", _(_('Images à attacher à la mesure')),
            show_title=False,
        )
        self.images_block.open_image.connect(self.open_image)
        self.images_block.status_message.connect(self.status_message)

        # Two tabs sharing the remaining height: point & comments, images.
        point_page = QWidget()
        point_layout = QVBoxLayout(point_page)
        point_layout.setContentsMargins(0, 0, 0, 0)
        point_layout.addWidget(self.measurement_name_label)
        point_layout.addWidget(self.measurement_name_edit)
        point_layout.addWidget(self.excitation_label)
        point_layout.addWidget(self.excitation_edit)
        point_layout.addWidget(self.wavelength_label)
        point_layout.addWidget(self.wavelength_edit)
        point_layout.addLayout(point_buttons)
        point_layout.addStretch(1)
        images_page = QWidget()
        images_layout = QVBoxLayout(images_page)
        images_layout.setContentsMargins(0, 0, 0, 0)
        images_layout.addWidget(self.images_block)
        # Third tab: the reading profile of the measurement — the user
        # can re-assign the measurement to another profile (the file is
        # re-read with the new declarations).
        self.profile_label = QLabel(_(_("Profil de lecture")))
        self.profile_combo = QComboBox()
        self.profile_combo.setEnabled(False)
        self.reassign_button = QPushButton(_(_("Réassigner au profil sélectionné")))
        self.reassign_button.setEnabled(False)
        self.reassign_button.clicked.connect(self.reassign_profile)
        self.profile_combo.currentIndexChanged.connect(self._sync_reassign_button)
        profile_page = QWidget()
        profile_layout = QVBoxLayout(profile_page)
        profile_layout.setContentsMargins(0, 0, 0, 0)
        profile_layout.addWidget(self.profile_label)
        profile_layout.addWidget(self.profile_combo)
        profile_layout.addWidget(self.reassign_button)
        profile_layout.addStretch(1)

        self.tabs = QTabWidget()
        self.tabs.addTab(point_page, _("Point d'analyse"))
        self.tabs.addTab(images_page, _(_('Images de la mesure')))
        self.tabs.addTab(profile_page, _(_("Profil")))
        layout.addWidget(self.tabs, 1)

        # Live edits (no save button): line edits commit on focus loss /
        # Enter, the multi-line comment commits through a short debounce
        # timer; a pending edit is flushed before the selection switches.
        self.measurement_name_edit.editingFinished.connect(self.apply_measurement_notes)
        self.excitation_edit.editingFinished.connect(self.apply_measurement_notes)
        self.wavelength_edit.editingFinished.connect(self.apply_measurement_notes)
        self._notes_timer = QTimer(self)
        self._notes_timer.setSingleShot(True)
        self._notes_timer.setInterval(400)
        self._notes_timer.timeout.connect(self.apply_measurement_notes)
        self.measurement_notes_edit.textChanged.connect(self._schedule_notes)
        self._loading = False

        self._refresh_title()

    def show_point_tab(self) -> None:
        """Auto-activation: the selection propagated here must be visible
        even when the user was browsing the images tab."""
        self.tabs.setCurrentIndex(0)

    def show_images_tab(self) -> None:
        self.tabs.setCurrentIndex(1)

    def setup(self, panel, panel_dir, factory: ReaderFactory) -> None:
        self._panel = panel
        self._panel_dir = pathlib.Path(panel_dir)
        self._factory = factory
        self.images_block.configure(panel, panel_dir)
        self._fill_profile_combo()

    def _fill_profile_combo(self) -> None:
        """List the profiles the factory carries (built-ins + user ones)."""
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        if self._factory is not None:
            self.profile_combo.addItems(sorted(self._factory.profiles))
        self.profile_combo.blockSignals(False)
        self.profile_combo.setEnabled(self._measurement_id is not None)
        self._sync_reassign_button()

    def _schedule_notes(self) -> None:
        if not self._loading:
            self._notes_timer.start()

    def _flush_pending_notes(self) -> None:
        """Commit a pending comment edit before the selection switches."""
        if self._notes_timer.isActive():
            self._notes_timer.stop()
            self.apply_measurement_notes()

    def set_zone(self, zone) -> None:
        self._flush_pending_notes()
        self._zone = zone
        self.select_measurement(None)
        self.images_block.set_owner(None)

    def select_measurement(self, measurement_id: str | None) -> None:
        """Show the options of the given measurement (or clear them)."""
        self._flush_pending_notes()
        self._loading = True
        try:
            self._select_measurement_locked(measurement_id)
        finally:
            self._loading = False

    def _select_measurement_locked(self, measurement_id: str | None) -> None:
        self._measurement_id = measurement_id
        measurement = (
            self._panel.measurement(measurement_id)
            if measurement_id and self._panel is not None else None
        )
        if measurement is None:
            self._measurement_id = None
            self._reset_measurement_fields()
            return
        self.no_measurement_hint.hide()
        # profil de lecture : sélection courante + bouton
        index = self.profile_combo.findText(measurement.profile)
        if index >= 0:
            self.profile_combo.setCurrentIndex(index)
        self.profile_combo.setEnabled(True)
        self._sync_reassign_button()
        self.measurement_notes_edit.setPlainText(measurement.notes)
        self.measurement_notes_edit.setEnabled(True)
        self.measurement_name_edit.setText(measurement.name)
        self.measurement_name_edit.setEnabled(True)
        # λ d'excitation : shown only for Raman measurements (532 nm
        # default, editable per measure); hidden for every other type.
        is_raman = (measurement.type or "").casefold().startswith("raman")
        self.excitation_label.setVisible(is_raman)
        self.excitation_edit.setVisible(is_raman)
        self.excitation_edit.setEnabled(is_raman)
        self.excitation_edit.setText(
            str(getattr(measurement, "excitation_nm", 532.0) or 532.0)
            if is_raman else ""
        )
        # λ du tube : shown only for XRD measurements (read from the
        # file, editable per measure); hidden for every other type.
        is_xrd = (measurement.type or "").casefold().startswith("xrd")
        self.wavelength_label.setVisible(is_xrd)
        self.wavelength_edit.setVisible(is_xrd)
        self.wavelength_edit.setEnabled(is_xrd)
        wavelength = getattr(measurement, "wavelength_a", None)
        self.wavelength_edit.setText(
            f"{wavelength:.4f}".rstrip("0").rstrip(".") if is_xrd and wavelength else ""
        )
        self.place_point_button.setEnabled(True)
        self.place_point_button.setText(
            _("Déplacer le point sur la photo…")
            if measurement.point is not None
            else _(_('Placer le point sur la photo…'))
        )
        self.remove_point_button.setEnabled(measurement.point is not None)
        self.images_block.set_owner(measurement)
        # auto-activation: propagate the selection visibly — bring the
        # "Point d'analyse" tab forward whenever a measurement gets
        # selected (point click, list click, menu action)
        self.show_point_tab()
        self._refresh_title()

    def selected_measurement_id(self) -> str | None:
        return self._measurement_id

    def current_zone_id(self) -> str | None:
        return self._zone.id if self._zone is not None else None

    def _reset_measurement_fields(self) -> None:
        self.images_block.set_owner(None)
        self.profile_combo.setEnabled(False)
        self.reassign_button.setEnabled(False)
        self.excitation_label.setVisible(False)
        self.excitation_edit.setVisible(False)
        self.no_measurement_hint.show()
        self.measurement_notes_edit.clear()
        self.measurement_notes_edit.setEnabled(False)
        self.measurement_name_edit.clear()
        self.measurement_name_edit.setEnabled(False)
        self.excitation_edit.clear()
        self.excitation_edit.setEnabled(False)
        self.excitation_label.setEnabled(False)
        self.wavelength_edit.clear()
        self.wavelength_edit.setEnabled(False)
        self.wavelength_edit.setVisible(False)
        self.wavelength_label.setVisible(False)
        self.place_point_button.setEnabled(False)
        self.place_point_button.setText(_(_('Placer le point sur la photo…')))
        self.remove_point_button.setEnabled(False)
        self._refresh_title()

    def _refresh_title(self) -> None:
        label = _("Mesure sélectionnée")
        if self._measurement_id and self._panel is not None:
            measurement = self._panel.measurement(self._measurement_id)
            if measurement is not None:
                label += f" — {measurement.type} · {measurement.source_file.filename}"
        self.title.setText(label)

    def apply_measurement_notes(self) -> None:
        if self._measurement_id is None or self._panel is None:
            return
        measurement = self._panel.measurement(self._measurement_id)
        if measurement is None:
            return
        kw = dict(
            name=self.measurement_name_edit.text().strip(),
            notes=self.measurement_notes_edit.toPlainText(),
        )
        if self.excitation_edit.isEnabled():
            try:
                kw["excitation_nm"] = float(
                    self.excitation_edit.text().replace(",", ".") or "532"
                )
            except ValueError:
                self.status_message.emit(
                    _("λ d'excitation invalide (nombre attendu, ex. 532) : non enregistrée.")
                )
                return
        if self.wavelength_edit.isEnabled():
            text = self.wavelength_edit.text().replace(",", ".").strip()
            if not text:
                kw["wavelength_a"] = None
            else:
                try:
                    kw["wavelength_a"] = float(text)
                except ValueError:
                    self.status_message.emit(
                        _("λ du tube invalide (nombre attendu, ex. 1.5406) : non enregistrée.")
                    )
                    return
        panel_service.update_measurement(self._panel, self._measurement_id, **kw)
        self.status_message.emit(_("Mesure mise à jour (commentaire, nom du point, λ)."))
        self.measurement_changed.emit(self._measurement_id)

    def delete_selected_measurement(self) -> None:
        if self._measurement_id is None or self._panel is None:
            return
        measurement = self._panel.measurement(self._measurement_id)
        if measurement is None:
            return
        answer = QMessageBox.question(
            self, _(_("Supprimer la mesure")),
            _("Supprimer la mesure « {type} · {filename} » ?\n"
              "Le fichier d'origine n'est pas supprimé du disque.").format(
                type=measurement.type,
                filename=measurement.source_file.filename,
            ),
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
            self.select_measurement(None)
        self.measurement_removed.emit(measurement_id)

    def _emit_place_point(self) -> None:
        if self._measurement_id is None:
            return
        name = self.measurement_name_edit.text().strip()
        if (
            name and self._panel is not None
            and name != self._panel.measurement(self._measurement_id).name
        ):
            panel_service.update_measurement(self._panel, self._measurement_id, name=name)
        self.place_point.emit(self._measurement_id)

    def remove_selected_point(self) -> None:
        if self._measurement_id is None or self._panel is None:
            return
        panel_service.clear_measurement_point(self._panel, self._measurement_id)
        self.remove_point_button.setEnabled(False)
        self.place_point_button.setText(_(_('Placer le point sur la photo…')))
        self.status_message.emit(_("Point de la mesure retiré."))
        self.measurement_removed.emit(self._measurement_id)  # refresh overlays

    # ---------- reading profile (third tab) ----------

    def _sync_reassign_button(self) -> None:
        """The button is live only when a measurement is selected and the
        chosen profile differs from its current one."""
        measurement = (
            self._panel.measurement(self._measurement_id)
            if self._measurement_id and self._panel is not None else None
        )
        self.reassign_button.setEnabled(
            measurement is not None
            and self.profile_combo.isEnabled()
            and self.profile_combo.currentText() != measurement.profile
        )

    def reassign_profile(self) -> None:
        """Re-assign the selected measurement to the chosen profile: the
        source file is re-read with the new declarations (type, quantities
        and status follow the profile; point, name, notes are kept)."""
        if self._measurement_id is None or self._panel is None:
            return
        measurement = self._panel.measurement(self._measurement_id)
        if measurement is None or self._factory is None:
            return
        profile_key = self.profile_combo.currentText()
        if not profile_key or profile_key == measurement.profile:
            return
        self._flush_pending_notes()
        answer = QMessageBox.question(
            self, _(_("Changer le profil de lecture")),
            _(
                "Réassigner la mesure « {type} · {filename} » au profil "
                "« {profile} » ?\n"
                "Le fichier source sera relu avec ce profil : type, "
                "grandeurs et statut suivront le nouveau profil (λ et "
                "champs déclarés réappliqués). Le point, le nom et le "
                "commentaire sont conservés ; le fichier d'origine n'est "
                "pas modifié."
            ).format(
                type=measurement.type,
                filename=measurement.source_file.filename,
                profile=profile_key,
            ),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            panel_service.reassign_measurement_profile(
                self._panel, self._measurement_id, self._panel_dir,
                self._factory, profile_key,
            )
        except Exception as error:
            QMessageBox.warning(self, _(_("Réassignation impossible")), str(error))
            return
        self.status_message.emit(
            _("Mesure réassignée au profil {profile}.").format(profile=profile_key)
        )
        self.select_measurement(self._measurement_id)
        self.tabs.setCurrentIndex(2)
        self.measurement_changed.emit(self._measurement_id)
