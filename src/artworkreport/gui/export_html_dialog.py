"""Export options dialog: attachment and picture modes, size estimation.

Opened by the main window before every HTML export: the user picks how
the zone/measurement pictures leave the panel (embedded in the page,
separate ``pieces/`` folder, or references only) and whether the
measurement source files travel inside the page. The estimated size of
the future document is recomputed on every change.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QLabel,
    QRadioButton,
    QVBoxLayout,
)

from artworkreport.i18n import _
from artworkreport.services import html_export


def _format_size(size: int) -> str:
    value = float(size)
    unit = "o"
    for unit in ("o", "Ko", "Mo", "Go"):
        if value < 1024 or unit == "Go":
            break
        value /= 1024
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return f"{text} {unit}"


class ExportHtmlDialog(QDialog):
    """Export options: picture mode, attachments, size estimation."""

    def __init__(self, panel, panel_dir, factory, parent=None):
        super().__init__(parent)
        self.panel = panel
        self.panel_dir = panel_dir
        self.factory = factory
        self.setWindowTitle(_("Exporter le rapport HTML"))

        images_group = QGroupBox(_("Images des zones et mesures"), self)
        images_layout = QVBoxLayout(images_group)
        self.radio_embedded = QRadioButton(
            _("Embarquées dans la page (base64)"), images_group
        )
        self.radio_separate = QRadioButton(
            _("Dossier séparé « pieces/ » à côté du fichier"), images_group
        )
        self.radio_none = QRadioButton(
            _("Références seules (images absentes de la page)"), images_group
        )
        self.radio_embedded.setChecked(True)
        images_layout.addWidget(self.radio_embedded)
        images_layout.addWidget(self.radio_separate)
        images_layout.addWidget(self.radio_none)
        self.radio_embedded.toggled.connect(self.update_estimate)
        self.radio_separate.toggled.connect(self.update_estimate)
        self.radio_none.toggled.connect(self.update_estimate)

        self.attachments_box = QCheckBox(
            _("Embarquer les fichiers de mesures (pièces jointes)"), self
        )
        self.attachments_box.setChecked(True)
        self.attachments_box.toggled.connect(self.update_estimate)

        self.estimate_label = QLabel(self)
        self.estimate_label.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(images_group)
        layout.addWidget(self.attachments_box)
        layout.addWidget(self.estimate_label)
        layout.addStretch(1)
        layout.addWidget(buttons)
        self.update_estimate()

    # ---------- state ----------

    def images_mode(self) -> str:
        if self.radio_separate.isChecked():
            return "separate"
        if self.radio_none.isChecked():
            return "none"
        return "embedded"

    def include_attachments(self) -> bool:
        return self.attachments_box.isChecked()

    def options(self) -> dict:
        return {
            "include_attachments": self.include_attachments(),
            "images_mode": self.images_mode(),
        }

    # ---------- estimation ----------

    def update_estimate(self) -> None:
        sizes = html_export.estimate_export_sizes(
            self.panel, self.panel_dir,
            include_attachments=self.include_attachments(),
            images_mode=self.images_mode(),
            factory=self.factory,
        )
        lines = [
            _("Photo du panneau : {size}").format(
                size=_format_size(sizes["photo"])
            ),
            _("Pièces jointes (fichiers de mesures) : {size}").format(
                size=_format_size(sizes["attachments"])
            ),
        ]
        if self.images_mode() == "separate":
            lines.append(
                _("Dossier « pieces/ » (images) : {size}").format(
                    size=_format_size(sizes["pieces"])
                )
            )
        else:
            lines.append(
                _("Images embarquées : {size}").format(
                    size=_format_size(sizes["images"])
                )
            )
        lines.append(
            _("Hors données (moteur d'affichage) : {size}").format(
                size=_format_size(sizes["fixed"])
            )
        )
        lines.append(
            _("<b>Taille totale estimée : {size}</b>").format(
                size=_format_size(sizes["total"])
            )
        )
        self.estimate_label.setText("<br>".join(lines))
