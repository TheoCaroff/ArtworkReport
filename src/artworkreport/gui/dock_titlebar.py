"""Custom dock title bars: lock and "non-dockable" buttons next to the
standard float/close buttons.

Replacing the QDockWidget title bar (``setTitleBarWidget``) gives full
control: an unchecked lock lets mouse events propagate (``ignore()``) to the
QDockWidget which handles the drag as usual, while a locked title bar
consumes them so the window cannot be moved by mistake. Floating docks keep
no native decoration when a custom title bar is set, therefore the same
consumption freezes a floating window as well.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QDockWidget,
    QSizePolicy,
    QStyle,
    QToolButton,
    QWidget,
)

from artworkreport.i18n import _

_DockFeature = QDockWidget.DockWidgetFeature


class DockTitleBar(QWidget):
    """Title bar of a QDockWidget with lock / non-dockable buttons.

    Buttons, left to right after the title: ``🔓/🔒`` (verrouiller la
    fenêtre dans sa position), ``⚓`` (indocable : interdire le
    re-ancrage à la fenêtre principale), ``⧉`` (détacher / ré-ancrer) and
    ``✕`` (fermer, réaffichable depuis le menu Affichage).
    """

    def __init__(self, dock: QDockWidget):
        super().__init__(dock)
        self.dock = dock
        self.locked = False
        self.dockable_allowed = True

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 2, 2)
        layout.setSpacing(2)

        self.title_label = QLabel(dock.windowTitle(), self)
        # The title must never dictate the dock's minimum width: with the
        # proportional default layout (1/6 - 4/6 - 1/6) a long title like
        # "Visuel du panneau" would clamp the whole dock column. The text
        # is clipped when the dock is too narrow instead.
        self.title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.title_label)
        layout.addStretch(1)
        dock.windowTitleChanged.connect(self._on_title_changed)

        style = self.style()

        self.lock_button = QToolButton(self)
        self.lock_button.setCheckable(True)
        self.lock_button.setAutoRaise(True)
        self.lock_button.setText("🔒")
        self.lock_button.setToolTip(
            _(_("Verrouiller la fenêtre dans sa position actuelle "
                "(empêcher de la déplacer par erreur)."))
        )
        self.lock_button.toggled.connect(self._on_lock_toggled)
        layout.addWidget(self.lock_button)

        self.dockable_button = QToolButton(self)
        self.dockable_button.setCheckable(True)
        self.dockable_button.setAutoRaise(True)
        self.dockable_button.setText("⚓")
        self.dockable_button.setToolTip(
            _(_("Rendre indocable : la fenêtre ne peut plus être ancrée à la\n"
                "fenêtre principale (re-cliquer pour réautoriser l'ancrage)."))
        )
        self.dockable_button.toggled.connect(self._on_dockable_toggled)
        layout.addWidget(self.dockable_button)

        self.float_button = QToolButton(self)
        self.float_button.setAutoRaise(True)
        self.float_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarNormalButton)
        )
        self.float_button.setToolTip(
            _("Détacher la fenêtre / la ré-ancrer à sa dernière position.")
        )
        self.float_button.clicked.connect(self._toggle_floating)
        layout.addWidget(self.float_button)

        self.close_button = QToolButton(self)
        self.close_button.setAutoRaise(True)
        self.close_button.setIcon(
            style.standardIcon(QStyle.StandardPixmap.SP_TitleBarCloseButton)
        )
        self.close_button.setToolTip(
            _("Fermer la fenêtre (réaffichable depuis le menu Affichage).")
        )
        self.close_button.clicked.connect(self.dock.close)
        layout.addWidget(self.close_button)

        self._update_features()

    # ---------- state changes ----------

    def _on_lock_toggled(self, locked: bool) -> None:
        self.locked = locked
        self.lock_button.setText("🔒" if locked else "🔓")
        self.float_button.setEnabled(not locked)
        self._update_features()

    def _on_dockable_toggled(self, checked: bool) -> None:
        self.dockable_allowed = not checked
        # Switching to "indocable" detaches a docked window first so that the
        # option really means "cannot be docked again". NB: dropping a floating
        # dock over the main window is accepted by QMainWindowLayout::plug()
        # regardless of the features; the real switch is setAllowedAreas():
        # with NoDockWidgetArea no dock gap ever appears, the failed drop keeps
        # the window floating (hence DockWidgetFloatable must be kept).
        if checked and not self.dock.isFloating():
            self.dock.setFloating(True)
        self._update_features()

    def _toggle_floating(self) -> None:
        self.dock.setFloating(not self.dock.isFloating())

    def _update_features(self) -> None:
        from PySide6.QtCore import Qt as _Qt

        features = _DockFeature.DockWidgetClosable
        if not self.locked:
            features |= _DockFeature.DockWidgetMovable
            features |= _DockFeature.DockWidgetFloatable
        self.dock.setFeatures(features)
        if not self.locked:
            if self.dockable_allowed:
                self.dock.setAllowedAreas(_Qt.DockWidgetArea.AllDockWidgetAreas)
            else:
                self.dock.setAllowedAreas(_Qt.DockWidgetArea.NoDockWidgetArea)

    def _on_title_changed(self, title: str) -> None:
        self.title_label.setText(title)

    # ---------- drag pass-through (per Qt documentation) ----------

    def mousePressEvent(self, event) -> None:
        if self.locked:
            event.accept()  # frozen: no drag at all
        else:
            event.ignore()  # QDockWidget initiates the move/dock drag

    def mouseDoubleClickEvent(self, event) -> None:
        if self.locked:
            event.accept()
        else:
            event.ignore()  # double-click detach/re-dock, standard behaviour

    def mouseReleaseEvent(self, event) -> None:
        if self.locked:
            event.accept()
        else:
            event.ignore()

    def mouseMoveEvent(self, event) -> None:
        if self.locked:
            event.accept()
        else:
            event.ignore()
