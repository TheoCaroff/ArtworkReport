"""Export options dialog: attachment and picture modes, size estimation.

Opened by the main window before every HTML export: the user picks how
the zone/measurement pictures leave the panel (embedded in the page,
separate ``pieces/`` folder, or references only) and whether the
measurement source files travel inside the page. The estimated size of
the future document is recomputed on every change.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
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

        attachments_group = QGroupBox(_("Fichiers de mesures"), self)
        attachments_layout = QVBoxLayout(attachments_group)
        self.radio_att_embedded = QRadioButton(
            _("Embarqués dans la page (base64)"), attachments_group
        )
        self.radio_att_separate = QRadioButton(
            _("Dossier séparé « pieces/ » (même dossier que les images)"),
            attachments_group,
        )
        self.radio_att_none = QRadioButton(
            _("Références seules (fichiers absents de la page)"),
            attachments_group,
        )
        self.radio_att_embedded.setChecked(True)
        attachments_layout.addWidget(self.radio_att_embedded)
        attachments_layout.addWidget(self.radio_att_separate)
        attachments_layout.addWidget(self.radio_att_none)
        self.radio_att_embedded.toggled.connect(self.update_estimate)
        self.radio_att_separate.toggled.connect(self.update_estimate)
        self.radio_att_none.toggled.connect(self.update_estimate)

        self.estimate_label = QLabel(self)
        self.estimate_label.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(images_group)
        layout.addWidget(attachments_group)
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
        return self.attachments_mode() != "none"

    def attachments_mode(self) -> str:
        if self.radio_att_separate.isChecked():
            return "separate"
        if self.radio_att_none.isChecked():
            return "none"
        return "embedded"

    def options(self) -> dict:
        return {
            "include_attachments": self.include_attachments(),
            "attachments_mode": self.attachments_mode(),
            "images_mode": self.images_mode(),
        }

    # ---------- estimation ----------

    def update_estimate(self) -> None:
        sizes = html_export.estimate_export_sizes(
            self.panel, self.panel_dir,
            attachments_mode=self.attachments_mode(),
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
        if self.images_mode() == "separate" or self.attachments_mode() == "separate":
            lines.append(
                _("Dossier « pieces/ » (images et fichiers de mesures) : {size}").format(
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


class ExportHashDialog(QDialog):
    """Integrity hash of the freshly exported report.

    Shown at the end of the export: the SHA-256 of the ``.html`` file
    alone (the separate ``pieces/`` folder is not covered) in a read-only,
    copyable field, so it can be distributed with the report and used to
    verify the file has not been altered between export and diffusion.
    """

    def __init__(self, path, digest, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_("Empreinte SHA-256 du rapport export\u00e9"))
        self.digest = digest

        header = QLabel(
            _("Rapport export\u00e9 : {target}").format(target=path), self
        )
        header.setWordWrap(True)
        info = QLabel(
            _(
                "Distribuez cette empreinte avec le rapport : elle permet de "
                "v\u00e9rifier que le fichier HTML n'a pas \u00e9t\u00e9 modifi\u00e9 entre "
                "l'export et la diffusion (le dossier \u00ab pieces/ \u00bb n'est "
                "pas couvert)."
            ),
            self,
        )
        info.setWordWrap(True)

        self.hash_edit = QLineEdit(digest, self)
        self.hash_edit.setReadOnly(True)
        self.hash_edit.setFont(self.hash_edit.font())
        self.hash_edit.selectAll()

        self.copy_button = QPushButton(_("Copier"), self)
        self.copy_button.clicked.connect(self._copy)
        self.copied_label = QLabel(self)
        self.copied_label.setStyleSheet("color: #2e7d32;")

        buttons = QDialogButtonBox(QDialogButtonBox.Ok, parent=self)
        buttons.accepted.connect(self.accept)

        hash_row = QHBoxLayout()
        hash_row.addWidget(self.hash_edit, 1)
        hash_row.addWidget(self.copy_button)

        layout = QVBoxLayout(self)
        layout.addWidget(header)
        layout.addWidget(info)
        layout.addLayout(hash_row)
        layout.addWidget(self.copied_label)
        layout.addWidget(buttons)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.digest)
        self.copied_label.setText(_("Copi\u00e9 dans le presse-papiers."))
