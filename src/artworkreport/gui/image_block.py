"""Reusable "images attachées" block used by the zone panel and the
measurement panel.

Shows the ``ImageRef`` list of its owner (a Zone or a Measurement) with
free labels (MEB, zoom, détail…), lets the user attach new picture files
(multi-selection, referenced in place — never copied) and open the
standalone viewer via the ``open_image`` signal.

Known pitfall respected: lists are never rebuilt synchronously inside a
click handler — the refresh is deferred with ``QTimer.singleShot(0, ...)``.
"""

from __future__ import annotations

import pathlib

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from artworkreport.services import panel_service
from artworkreport.i18n import _

STATE_LABEL = {
    "resolved": _("fichier trouvé"),
    "needs_relocation": _("fichier déplacé — à relocaliser"),
    "missing": _("fichier manquant"),
    "changed": _("⚠ fichier modifié depuis l'enrôlement"),
}

IMAGE_FILTER = (
    "Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif *.webp);;"
    "Tous les fichiers (*)"
)


class AttachedImagesBlock(QWidget):
    """List + controls of the images attached to one zone or measurement.

    ``kind`` is ``"zone"`` or ``"measurement"`` and only selects which
    ``panel_service`` functions handle the changes; the UI is identical.
    """

    open_image = Signal(str)  # image id ("" = open the viewer at the first image)
    status_message = Signal(str)

    def __init__(
        self, title: str, kind: str, add_dialog_title: str,
        parent=None, show_title: bool = True,
    ):
        super().__init__(parent)
        if kind not in ("zone", "measurement"):
            raise ValueError(f"Unknown image block kind {kind!r}")
        self._kind = kind
        self._panel = None
        self._panel_dir = None
        self._owner = None
        self._add_dialog_title = add_dialog_title

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        # The title doubles as the owner description used in the removal
        # confirmation: keep it even when not displayed (tabbed panels).
        self.title_label = QLabel(title)
        if show_title:
            layout.addWidget(self.title_label)

        self.images_list = QListWidget()
        # Long file names / labels must wrap inside the dock instead of
        # stretching it; ResizeMode.Adjust keeps the wrapping up to date.
        self.images_list.setWordWrap(True)
        self.images_list.setResizeMode(QListView.ResizeMode.Adjust)
        layout.addWidget(self.images_list, 1)

        label_row = QHBoxLayout()
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText(_(_('Libellé (MEB, zoom, détail…)')))
        self.apply_label_button = QPushButton(_(_('Appliquer le libellé')))
        self.apply_label_button.setEnabled(False)
        label_row.addWidget(self.label_edit, 1)
        label_row.addWidget(self.apply_label_button)
        layout.addLayout(label_row)

        buttons = QHBoxLayout()
        self.add_button = QPushButton(_(_('Ajouter des images…')))
        self.remove_button = QPushButton(_("Retirer"))
        self.view_button = QPushButton("Voir…")
        for button in (self.remove_button, self.view_button):
            button.setEnabled(False)
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        buttons.addWidget(self.view_button)
        layout.addLayout(buttons)

        self.add_button.clicked.connect(self.add_images)
        self.remove_button.clicked.connect(self.remove_selected)
        self.view_button.clicked.connect(self._emit_open_selected)
        self.apply_label_button.clicked.connect(self.apply_label)
        self.images_list.itemSelectionChanged.connect(self.on_selection_changed)
        self.images_list.itemDoubleClicked.connect(self._on_double_clicked)

    # ---------- wiring ----------

    def configure(self, panel, panel_dir) -> None:
        self._panel = panel
        self._panel_dir = pathlib.Path(panel_dir) if panel_dir is not None else None

    def set_owner(self, owner) -> None:
        """Point the block at a Zone / Measurement (or None to clear it)."""
        self._owner = owner
        self.label_edit.clear()
        self.refresh_images()

    # ---------- selection helpers ----------

    def selected_image_id(self) -> str | None:
        rows = self.images_list.selectedItems()
        return rows[0].data(Qt.UserRole) if rows else None

    def selected_image(self):
        image_id = self.selected_image_id()
        if image_id is None or self._owner is None:
            return None
        for image in self._owner_images():
            if image.id == image_id:
                return image
        return None

    def _owner_images(self) -> list:
        if self._owner is None:
            return []
        return list(getattr(self._owner, "images", []) or [])

    # ---------- display ----------

    def refresh_images(self) -> None:
        previous = self.selected_image_id()
        self.images_list.blockSignals(True)
        self.images_list.clear()
        for image in self._owner_images():
            state = image.file.resolve_state
            label_part = f"{image.label} — " if image.label else ""
            caption = (
                f"{label_part}{image.file.filename}"
                f" ({STATE_LABEL.get(state, state)})"
            )
            item = QListWidgetItem(caption)
            item.setData(Qt.UserRole, image.id)
            if state not in ("resolved", ""):
                item.setForeground(Qt.red)
            self.images_list.addItem(item)
        self.images_list.blockSignals(False)
        if previous is not None and self.selected_image() is not None:
            self._select_id(previous)
        elif self.images_list.count() > 0:
            # auto-select the first image: its caption and label become
            # visible/editable immediately, without a prior manual click
            self.images_list.setCurrentRow(0)
        self._update_buttons_enabled()

    def _select_id(self, image_id: str) -> None:
        for row in range(self.images_list.count()):
            item = self.images_list.item(row)
            if item.data(Qt.UserRole) == image_id:
                self.images_list.blockSignals(True)
                self.images_list.setCurrentItem(item)
                self.images_list.blockSignals(False)
                return

    def _update_buttons_enabled(self) -> None:
        has_owner = self._owner is not None
        self.add_button.setEnabled(has_owner)
        has_items = self.images_list.count() > 0
        self.remove_button.setEnabled(has_items)
        self.view_button.setEnabled(has_items)
        self.apply_label_button.setEnabled(
            has_items and self.selected_image_id() is not None
        )

    def on_selection_changed(self) -> None:
        self._update_buttons_enabled()
        image = self.selected_image()
        if image is not None:
            self.label_edit.setText(image.label)

    # ---------- actions ----------

    def add_images(self) -> None:
        if self._panel is None or self._owner is None:
            return
        if self._panel_dir is None:
            self.status_message.emit(
                _(_("Enregistrez le panneau avant d'y attacher des images."))
            )
            return
        paths, _filter = QFileDialog.getOpenFileNames(
            self, self._add_dialog_title, str(self._panel_dir), IMAGE_FILTER
        )
        if not paths:
            return
        label = self.label_edit.text()
        for path in paths:
            try:
                self._service_add(path, label)
            except Exception as error:
                QMessageBox.warning(self, _(_('Image impossible à attacher')), str(error))
        self.status_message.emit(
            _(_("{n} image(s) attachée(s) (fichier(s) conservé(s) sur place)."))
            + _(_(" Pensez à enregistrer le panneau.")).format(n=len(paths))
        )
        # Never rebuild a list synchronously inside a click handler.
        QTimer.singleShot(0, self.refresh_images)

    def remove_selected(self) -> None:
        image_id = self.selected_image_id()
        image = self.selected_image()
        if image_id is None or image is None or self._panel is None or self._owner is None:
            return
        answer = QMessageBox.question(
            self, _(_("Retirer l'image")),
            _("Détacher « {filename} » de {owner} ?\n"
              "Le fichier d'origine n'est jamais supprimé du disque.").format(
                filename=image.file.filename,
                owner=self.title_label.text().casefold(),
            ),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._service_remove(image_id)
        self.status_message.emit(
            _(_("Image détachée du panneau (fichier conservé sur place)."))
            + _(" Pensez à enregistrer le panneau.")
        )
        QTimer.singleShot(0, self.refresh_images)

    def apply_label(self) -> None:
        image_id = self.selected_image_id()
        if image_id is None or self._panel is None or self._owner is None:
            return
        self._service_update(image_id, label=self.label_edit.text())
        self.status_message.emit(_(_("Libellé de l'image enregistré.")))
        QTimer.singleShot(0, self.refresh_images)

    def open_selected_or_first(self) -> None:
        self._emit_open_selected()

    def _emit_open_selected(self) -> None:
        if self.images_list.count() == 0:
            return
        self.open_image.emit(self.selected_image_id() or "")

    def _on_double_clicked(self, item) -> None:
        image_id = item.data(Qt.UserRole)
        self.open_image.emit(image_id or "")

    def open_external(self, path) -> None:
        path = pathlib.Path(path)
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # ---------- panel_service dispatch (zone vs measurement) ----------

    def _service_add(self, path, label: str):
        if self._kind == "zone":
            return panel_service.add_zone_image(
                self._panel, self._owner.id, path, self._panel_dir, label=label
            )
        return panel_service.add_measurement_image(
            self._panel, self._owner.id, path, self._panel_dir, label=label
        )

    def _service_update(self, image_id: str, *, label: str) -> None:
        if self._kind == "zone":
            panel_service.update_zone_image(
                self._panel, self._owner.id, image_id, label=label
            )
        else:
            panel_service.update_measurement_image(
                self._panel, self._owner.id, image_id, label=label
            )

    def _service_remove(self, image_id: str) -> None:
        if self._kind == "zone":
            panel_service.remove_zone_image(self._panel, self._owner.id, image_id)
        else:
            panel_service.remove_measurement_image(
                self._panel, self._owner.id, image_id
            )
