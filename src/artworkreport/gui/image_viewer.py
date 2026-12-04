"""Standalone viewer for the images attached to a zone or a measurement.

Reuses the zoom/pan `PhotoViewer` component (no editing mode) and shows
the resolved file of each attached `ImageRef` with its free label and
notes. Same conventions as the spectrum viewer window: not modal,
WA_DeleteOnClose, kept alive by a window list in the main window.

Files are read in place and never modified; a missing reference shows an
explicit message instead of an empty window.
"""

from __future__ import annotations

import pathlib

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from artworkreport.gui.photo_viewer import PhotoViewer
from artworkreport.i18n import _


class ImageViewerWindow(QMainWindow):
    """Zoom/pan viewer of the attached images of a zone or a measurement.

    ``entries``: list of dicts ``{"id", "path": str|None, "label",
    "notes", "filename", "state"}`` as built by
    ``MainWindow._image_entries`` (paths already resolved against the
    panel directory). Navigation crosses the entries in order;
    ``start_index`` selects the first shown image.
    """

    def __init__(
        self, title: str, entries: list[dict], parent=None, start_index: int = 0,
    ):
        super().__init__(parent)
        self._entries = list(entries or [])
        self._index = 0
        if self._entries:
            self._index = max(0, min(start_index, len(self._entries) - 1))
        self.setWindowTitle(title)
        self.setCentralWidget(self._build_ui())

    def _build_ui(self) -> QWidget:
        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        self._caption = QLabel("")
        self._caption.setWordWrap(True)
        layout.addWidget(self._caption)

        self._viewer = PhotoViewer(content)
        self._viewer.set_drawing_mode(None)
        # the picture follows the window size (user can still wheel-zoom)
        self._viewer.auto_fit = True
        layout.addWidget(self._viewer, 1)

        nav = QHBoxLayout()
        prev = QPushButton(_("◀ Précédente"))
        prev.clicked.connect(lambda: self._go(-1))
        next = QPushButton(_(_("Suivante ▶")))
        next.clicked.connect(lambda: self._go(+1))
        rotate_left = QPushButton(_(_("⟲ Rotation gauche")))
        rotate_left.clicked.connect(lambda: self._rotate(False))
        rotate_right = QPushButton(_(_("Rotation droite ⟳")))
        rotate_right.clicked.connect(lambda: self._rotate(True))
        open_external = QPushButton(_("Ouvrir le fichier original"))
        open_external.clicked.connect(self._open_external)
        nav.addWidget(prev)
        nav.addWidget(next)
        nav.addWidget(rotate_left)
        nav.addWidget(rotate_right)
        nav.addStretch(1)
        nav.addWidget(open_external)
        layout.addLayout(nav)

        zoom_row = QHBoxLayout()
        zoom_in = QPushButton("+")
        zoom_in.setToolTip(_(_("Zoom avant (molette, Ctrl++)")))
        zoom_in.clicked.connect(lambda: self._viewer.zoom_by(1.25))
        zoom_out = QPushButton("−")
        zoom_out.setToolTip(_(_("Zoom arrière (molette, Ctrl+-)")))
        zoom_out.clicked.connect(lambda: self._viewer.zoom_by(0.8))
        fit = QPushButton(_(_("Ajuster la vue")))
        fit.setToolTip(_(_("Ajuster l'image à la fenêtre (Ctrl+0)")))
        fit.clicked.connect(self._viewer.fit_in_view)
        zoom_row.addWidget(zoom_in)
        zoom_row.addWidget(zoom_out)
        zoom_row.addWidget(fit)
        zoom_row.addStretch(1)
        layout.addLayout(zoom_row)

        self._add_zoom_shortcuts()
        self._show_entry()
        return content

    def _add_zoom_shortcuts(self) -> None:
        """Keyboard zoom: Ctrl++/Ctrl+- (and plain +/-), Ctrl+0 to fit."""
        for sequence, factor in (
            (QKeySequence.ZoomIn, 1.25),
            (QKeySequence("+"), 1.25),
            (QKeySequence.ZoomOut, 0.8),
            (QKeySequence("-"), 0.8),
            (QKeySequence("Ctrl+0"), None),
        ):
            action = QAction(self)
            action.setShortcut(sequence)
            if factor is None:
                action.triggered.connect(self._viewer.fit_in_view)
            else:
                action.triggered.connect(
                    lambda checked=False, f=factor: self._viewer.zoom_by(f)
                )
            self.addAction(action)

    # ---------- navigation ----------

    def _go(self, delta: int) -> None:
        if not self._entries:
            return
        self._index = (self._index + delta) % len(self._entries)
        self._show_entry()

    def _rotate(self, clockwise: bool) -> None:
        """Rotate the displayed picture by 90° (display only, never the file)."""
        self._viewer.rotate_90(clockwise)

    def _show_entry(self) -> None:
        if not self._entries:
            self._caption.setText(_(_('Aucune image attachée.')))
            return
        entry = self._entries[self._index]
        label = entry.get("label") or ""
        notes = entry.get("notes") or ""
        position = (
            f"{self._index + 1} / {len(self._entries)} — "
            f"{entry.get('filename', '')}"
            + (f" ({label})" if label else "")
        )
        caption = position
        if notes:
            caption += f"\n{notes}"
        state = entry.get("state", "")
        if state == "missing":
            caption += _("\nFichier introuvable — Outils → Relocaliser")
        elif state == "changed":
            caption += _("\nFichier modifié depuis l'import (SHA-256 différent).")
        elif state == "needs_relocation":
            caption += _("\nFichier à relocaliser — Outils → Relocaliser")
        self._caption.setText(caption)
        path = entry.get("path")
        if path and pathlib.Path(path).exists():
            # each image starts upright at its fitted size: discard the
            # rotation/zoom left by the previously shown one
            self._viewer.resetTransform()
            if not self._viewer.load_photo(path):
                # pixmap could not be decoded (rare exotic format)
                self._caption.setText(
                    caption + _("\nFormat d'image non supporté par Qt.")
                )
            self._viewer.fit_in_view()
        # without a resolvable path the viewer keeps its previous picture
        # or nothing at all: the caption carries the explanation.

    def _open_external(self) -> None:
        if not self._entries:
            return
        path = pathlib.Path(self._entries[self._index].get("path") or "")
        if not path.exists():
            return
        from PySide6.QtCore import QUrl  # local imports: only used on click
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
