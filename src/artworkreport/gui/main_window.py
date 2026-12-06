"""Main window of ArtworkReport: panel lifecycle, photo viewer, zone tree,
zone properties and measurements."""

from __future__ import annotations

import os
import pathlib
import sys
import traceback

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDockWidget,
    QFileDialog,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from artworkreport.gui.dock_titlebar import DockTitleBar
from artworkreport.gui.export_html_dialog import (
    ExportHashDialog,
    ExportHtmlDialog,
)
from artworkreport.gui.panel_context import PanelContext
from artworkreport.gui.analysis_window import AnalysisWindow
from artworkreport.gui.import_types import ImportTypesDialog
from artworkreport.gui.photo_viewer import PhotoViewer
from artworkreport.gui.measures_panel import MeasurementPanel
from artworkreport.gui.zone_panel import ZonePanel
from artworkreport.model.panel import Photo
from artworkreport.i18n import (
    _,
    apply_startup_language,
    current_language,
    set_language,
)
from artworkreport.persistence import panel_repository
from artworkreport.plots.payload import (
    DEFAULT_EXCITATION_NM,
    PAYLOAD_FORMAT,
    PAYLOAD_VERSION,
    analysis_types,
    build_analysis_payload,
)
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport import profile_service, window_session
from artworkreport.profile_service import load_builtin_families
from artworkreport.services import (
    batch_import,
    file_integrity,
    html_export,
    html_import,
    instrument_types,
    panel_service,
)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # Multi-object management: one context per open object, one of
        # them ACTIVE. The legacy single-object attributes (self.panel,
        # self.panel_dir, self.factory, self.viewer, self.current_photo_id)
        # remain available as properties bound to the active context.
        self.contexts: list[PanelContext] = []
        self._active: PanelContext | None = None
        self._default_factory = ReaderFactory()
        self._extra_view_actions: list = []

        self.setWindowTitle("ArtworkReport")
        self.resize(1200, 800)

        # Idle viewer: hosted by the base viewer dock while no object
        # uses it; the first open object claims it (viewer + dock), the
        # following ones get their own dock.
        self._idle_viewer = PhotoViewer()
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._idle_viewer)

        self.zone_tree = QTreeWidget()
        self.zone_tree.setHeaderLabel(_(_('Objet, zones  ☑ = visible')))
        from PySide6.QtWidgets import QAbstractItemView

        self.zone_tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.zone_tree.itemClicked.connect(self.on_tree_clicked)
        self.zone_tree.itemChanged.connect(self.on_tree_item_changed)
        self._updating_tree = False
        self._default_dock_sizes_applied = False

        self.panel_dock = QDockWidget(_(_('Liste objet')), self)
        self.panel_dock.setObjectName("panelDock")
        self.panel_dock.setWidget(self.zone_tree)
        # Panneau  |  photo  |  Zone d'analyse + Mesure : the photo itself is a
        # dockable window so that several dock windows can be arranged side by
        # side (nesting enabled) around it, overlapping docks become tabs.
        self.setDockNestingEnabled(True)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.panel_dock)

        # Base viewer dock: claimed by the first open object, which renames
        # it after the object; the following objects get their own dock,
        # tabified with this one.
        self._base_dock_free = True
        self.viewer_dock = QDockWidget(_(_('Visuel du panneau')), self)
        self.viewer_dock.setObjectName("viewerDock")
        self.viewer_dock.setWidget(central)
        self.splitDockWidget(
            self.panel_dock, self.viewer_dock, Qt.Orientation.Horizontal
        )
        # Custom title bars: lock (freeze position) and "indocable" buttons
        # next to the standard float/close buttons.
        self.panel_dock.setTitleBarWidget(DockTitleBar(self.panel_dock))
        self.viewer_dock.setTitleBarWidget(DockTitleBar(self.viewer_dock))

        self.zone_panel = ZonePanel()
        self.zone_panel.zone_updated.connect(self.on_zone_updated)
        self.zone_panel.status_message.connect(
            lambda text: self.statusBar().showMessage(text)
        )
        self.properties_dock = QDockWidget(_(_("Zone d'analyse")), self)
        self.properties_dock.setObjectName("propertiesDock")
        self.properties_dock.setWidget(self.zone_panel)
        self.addDockWidget(Qt.RightDockWidgetArea, self.properties_dock)
        self.properties_dock.setTitleBarWidget(DockTitleBar(self.properties_dock))

        self.measures_panel = MeasurementPanel()
        self.zone_panel.measurement_selected.connect(
            self._on_zone_panel_measurement_selected
        )
        self.zone_panel.measurement_added.connect(self.on_measurement_added)
        self.zone_panel.open_measurement.connect(self.open_measurement_viewer)
        self.measures_panel.measurement_removed.connect(self.on_measurement_removed)
        # Deletion of a measurement is requested from the analysis window
        # (under "Ajouter une mesure…") but executed by the measure panel.
        self.zone_panel.delete_measurement_requested.connect(
            self.measures_panel.delete_selected_measurement
        )
        self.measures_panel.status_message.connect(
            lambda text: self.statusBar().showMessage(text)
        )
        self.measures_panel.place_point.connect(self.start_point_placement)
        self.measures_panel.measurement_changed.connect(self.on_measurement_changed)
        self.spectrum_windows: list = []
        self.image_windows: list = []
        # Attached-image viewer: opened from the zone panel or the
        # measurement panel (double-click or «Voir…» on an image).
        self.zone_panel.open_image.connect(
            lambda image_id: self.open_image_viewer(
                zone_id=self.zone_panel.current_zone_id(), image_id=image_id
            )
        )
        self.measures_panel.open_image.connect(
            lambda image_id: self.open_image_viewer(
                measurement_id=self.measures_panel.selected_measurement_id(),
                image_id=image_id,
            )
        )
        self.measures_dock = QDockWidget(_(_('Mesure')), self)
        self.measures_dock.setObjectName("measuresDock")
        self.measures_dock.setWidget(self.measures_panel)
        self.addDockWidget(Qt.RightDockWidgetArea, self.measures_dock)
        self.measures_dock.setTitleBarWidget(DockTitleBar(self.measures_dock))
        self.splitDockWidget(
            self.properties_dock, self.measures_dock, Qt.Vertical
        )

        # Analysis windows (XRF / OAS / Raman): created lazily at the first
        # activation of their Affichage menu action, floating and dockable;
        # hidden by default and never created when unused.
        self._analysis_refresh_timer = QTimer(self)
        self._analysis_refresh_timer.setSingleShot(True)
        self._analysis_refresh_timer.timeout.connect(self.refresh_analysis_windows)
        self.analysis_windows = {}
        # Analysis families: the built-in declarations (XRF / OAS / Raman),
        # extended with the families carried by the factories of the opened
        # objects (user families, e.g. materialized from an HTML import).
        self._analysis_families = load_builtin_families()

        self._build_menus()
        self._update_title()

        # Session: factory layout captured before any user change, then
        # the layout saved at the previous closing (if any) and the last
        # opened panel are restored. The deferred timer lets the window
        # finish its show/layout cycle before the panel loads.
        self._default_window_state = self.saveState()
        # Objects of the previous session are reopened BEFORE the Qt state
        # restore: like the analysis windows, a viewer dock only finds its
        # saved place back (tabs included) if it already exists with its
        # objectName when restoreState runs. Photos load deferred.
        self._preopen_session_contexts()
        # Analysis windows are recreated BEFORE the Qt state restore: a
        # docked one only gets its place back if it already exists (with
        # its objectName) when restoreState runs. Floating ones are shown
        # staggered afterwards so the Chromium contexts do not pile up.
        self._reopened_floating, self._reopened_docked = (
            self._recreate_analysis_windows()
        )
        self._saved_state_applied = self._restore_saved_window_state()
        self._show_reopened_analysis_windows()
        QTimer.singleShot(0, self._open_last_panel)

    # ---------- multi-object management (contexts) ----------

    # The historic single-object attributes remain available: they are
    # bound to the ACTIVE object, so every handler written before the
    # multi-object management keeps working unchanged.

    @property
    def panel(self):
        return self._active.panel if self._active is not None else None

    @panel.setter
    def panel(self, value):
        if value is None:
            if self._active is not None:
                self._active.panel = None
            return
        if self._active is None:
            self._create_context(value, None)
        else:
            self._active.panel = value
            self._sync_context_title(self._active)
            self._update_title()

    @property
    def panel_dir(self):
        return self._active.panel_dir if self._active is not None else None

    @panel_dir.setter
    def panel_dir(self, value):
        if self._active is not None:
            self._active.panel_dir = value

    @property
    def factory(self):
        if self._active is not None:
            return self._active.factory
        return self._default_factory

    @factory.setter
    def factory(self, value):
        if self._active is not None:
            self._active.factory = value
        else:
            self._default_factory = value

    @property
    def viewer(self):
        if self._active is not None and self._active.viewer is not None:
            return self._active.viewer
        return self._idle_viewer

    @viewer.setter
    def viewer(self, value):
        if self._active is not None:
            self._active.viewer = value

    @property
    def current_photo_id(self):
        return self._active.current_photo_id if self._active is not None else None

    @current_photo_id.setter
    def current_photo_id(self, value):
        if self._active is not None:
            self._active.current_photo_id = value

    def _create_context(self, panel, panel_dir) -> PanelContext:
        """Register a newly opened object and give it its viewer dock."""
        context = PanelContext(panel=panel, panel_dir=panel_dir,
                               factory=self._default_factory)
        self._attach_viewer_dock(context)
        self.contexts.append(context)
        if self._active is None:
            self._active = context
        return context

    def _context_title(self, context: PanelContext) -> str:
        if context.panel is not None:
            return context.panel.name
        return _(_('Visuel du panneau'))

    def _sync_context_title(self, context: PanelContext) -> None:
        """The object view window carries the name of the object."""
        if context.viewer_dock is None:
            return
        context.viewer_dock.setWindowTitle(self._context_title(context))
        context.viewer_dock.toggleViewAction().setText(
            context.viewer_dock.windowTitle()
        )

    def _attach_viewer_dock(self, context: PanelContext) -> None:
        """Give the context its photo viewer and its dock window: the first
        object claims the base dock, the following ones get their own dock,
        tabified with the already-open one."""
        if self._base_dock_free:
            context.viewer = self._idle_viewer
            self._idle_viewer = None
            context.viewer_dock = self.viewer_dock
            self._base_dock_free = False
            context.viewer_dock.show()
        else:
            context.viewer = PhotoViewer()
            holder = QWidget()
            holder_layout = QVBoxLayout(holder)
            holder_layout.setContentsMargins(0, 0, 0, 0)
            holder_layout.addWidget(context.viewer)
            dock = QDockWidget(self._context_title(context), self)
            dock.setObjectName(f"viewerDock{context.panel.id}")
            dock.setWidget(holder)
            dock.setTitleBarWidget(DockTitleBar(dock))
            anchor = self.viewer_dock
            if self._active is not None and self._active.viewer_dock is not None:
                anchor = self._active.viewer_dock
            self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
            # Default behaviour: the image of a newly opened object groups
            # with the view window already open (tabbed docking).
            self.tabifyDockWidget(anchor, dock)
            dock.raise_()
            action = dock.toggleViewAction()
            action.setText(dock.windowTitle())
            self.view_menu.insertAction(self._view_docks_separator, action)
            self._extra_view_actions.append(action)
            context.viewer_dock = dock
        self._connect_viewer(context)
        self._sync_context_title(context)

    def _connect_viewer(self, context: PanelContext) -> None:
        """Wire one viewer's signals so they activate their own object
        before reaching the historic handlers (which work on the active
        context)."""
        context.viewer.zone_drawn.connect(
            lambda shape, points, c=context:
                self._viewer_zone_drawn(c, shape, points)
        )
        context.viewer.zone_resized.connect(
            lambda zone_id, points, c=context:
                self._viewer_zone_resized(c, zone_id, points)
        )
        context.viewer.zone_clicked.connect(
            lambda zone_id, c=context: self._viewer_zone_clicked(c, zone_id)
        )
        context.viewer.measurement_point_placed.connect(
            lambda measurement_id, x, y, c=context:
                self._viewer_point_placed(c, measurement_id, x, y)
        )
        context.viewer.measurement_point_clicked.connect(
            lambda measurement_id, c=context:
                self._viewer_point_clicked(c, measurement_id)
        )

    def _viewer_zone_drawn(self, context, shape, points):
        self._activate(context)
        self.on_zone_drawn(shape, points)

    def _viewer_zone_resized(self, context, zone_id, points):
        self._activate(context)
        self.on_zone_resized(zone_id, points)

    def _viewer_zone_clicked(self, context, zone_id):
        self._activate(context)
        self.on_viewer_zone_clicked(zone_id)

    def _viewer_point_placed(self, context, measurement_id, x, y):
        self._activate(context)
        self.on_measurement_point_placed(measurement_id, x, y)

    def _viewer_point_clicked(self, context, measurement_id):
        self._activate(context)
        self.on_measurement_point_clicked(measurement_id)

    def _activate(self, context: PanelContext | None) -> None:
        """Make an object the active one (rebound side panels, title)."""
        if context is None or context is self._active:
            return
        self._active = context
        if context.panel is not None and context.panel_dir is not None:
            self.zone_panel.setup(context.panel, context.panel_dir, context.factory)
            self.measures_panel.setup(context.panel, context.panel_dir, context.factory)
            self.zone_panel.set_zone(None)
            self.measures_panel.set_zone(None)
        if context.viewer_dock is not None:
            context.viewer_dock.raise_()
        self._update_title()
        self.schedule_analysis_refresh()

    def _close_context(self, context: PanelContext) -> None:
        """Remove one open object: its viewer dock goes away, the base dock
        returns to its empty state when it was the one claimed."""
        if context not in self.contexts:
            return
        self.contexts.remove(context)
        if context.viewer_dock is self.viewer_dock:
            previous = self.viewer_dock.widget()
            if previous is not None:
                previous.setParent(None)
                previous.deleteLater()
            self._idle_viewer = PhotoViewer()
            holder = QWidget()
            holder_layout = QVBoxLayout(holder)
            holder_layout.setContentsMargins(0, 0, 0, 0)
            holder_layout.addWidget(self._idle_viewer)
            self.viewer_dock.setWidget(holder)
            self.viewer_dock.setWindowTitle(_(_('Visuel du panneau')))
            self.viewer_dock.toggleViewAction().setText(
                self.viewer_dock.windowTitle()
            )
            self._base_dock_free = True
            if any(
                c.viewer_dock is not None and c.viewer_dock is not self.viewer_dock
                for c in self.contexts
            ):
                self.viewer_dock.hide()
        elif context.viewer_dock is not None:
            action = context.viewer_dock.toggleViewAction()
            if action in self._extra_view_actions:
                self._extra_view_actions.remove(action)
                self.view_menu.removeAction(action)
            self.removeDockWidget(context.viewer_dock)
        if self._active is context:
            self._active = None
            for candidate in self.contexts:
                if candidate.panel is not None:
                    self._activate(candidate)
                    break
        if not self.contexts:
            self.viewer_dock.show()
        self.refresh_zone_tree()
        self._update_title()
        self.schedule_analysis_refresh()

    def close_panel(self) -> None:
        """Close the active object (its base stays untouched on disk)."""
        context = self._active
        if context is None or context.panel is None:
            return
        answer = QMessageBox.question(
            self, _(_("Fermer l'objet")),
            _(_("Fermer l'objet « {name} » ?\n"
                 "Les modifications non enregistrées seront perdues.")).format(
                    name=context.panel.name
                 ),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        name = context.panel.name
        self._close_context(context)
        self.statusBar().showMessage(
            _(_("Objet fermé : {name}")).format(name=name)
        )

    def _context_for_panel(self, panel_id: str) -> PanelContext | None:
        for context in self.contexts:
            if context.panel is not None and context.panel.id == panel_id:
                return context
        return None

    def _context_for_zone(self, zone_id: str) -> PanelContext | None:
        for context in self.contexts:
            if context.panel is not None and context.panel.zone(zone_id) is not None:
                return context
        return None

    def _context_for_measurement(self, measurement_id: str) -> PanelContext | None:
        for context in self.contexts:
            if context.panel is not None \
                    and context.panel.measurement(measurement_id) is not None:
                return context
        return None

    # ---------- session (last panel, window layout) ----------

    def _restore_saved_window_state(self) -> bool:
        """Re-apply the dock arrangement saved at the previous closing."""
        encoded = window_session.window_state_b64()
        if not encoded:
            return False
        try:
            state = QByteArray.fromBase64(encoded.encode("ascii"))
        except Exception:
            return False
        return self.restoreState(state)

    def _session_panel_paths(self) -> list[str]:
        """Panel paths saved by the previous session (multi-object aware,
        falling back to the historic single-panel key)."""
        paths = window_session.open_panels()
        if not paths:
            last = window_session.last_panel_path()
            paths = [last] if last else []
        return paths

    def _preopen_session_contexts(self) -> None:
        """Create (hidden, photo-free) the contexts of the previous session
        BEFORE the Qt state restore: like the analysis windows, the viewer
        docks only find their saved place back if they already exist."""
        for path in self._session_panel_paths():
            try:
                self._open_panel_path(path, activate=False, load_photo=False)
            except Exception:
                continue

    def _open_last_panel(self) -> None:
        """Silently reopen the objects of the previous session.

        Nothing found (first launch, moved or deleted files): the window
        simply starts empty, without any error. Contexts created before
        the Qt state restore only get their photo loaded here.
        """
        if not self.contexts:
            for path in self._session_panel_paths():
                try:
                    self._open_panel_path(path, activate=False, load_photo=False)
                except Exception:
                    continue
        for context in list(self.contexts):
            self._finish_context_load(context)
        active_path = window_session.active_panel_path()
        if active_path:
            for context in self.contexts:
                if context.source_path == active_path:
                    self._activate(context)
                    break
        if self._active is not None and self._active.panel is not None \
                and self._active.panel_dir is not None:
            self.zone_panel.setup(
                self._active.panel, self._active.panel_dir, self._active.factory
            )
            self.measures_panel.setup(
                self._active.panel, self._active.panel_dir, self._active.factory
            )
        self.refresh_zone_tree()
        self._update_title()
        opened = [c.panel.name for c in self.contexts if c.panel is not None]
        if not opened:
            return
        if len(opened) == 1:
            message = _("Dernier objet rouvert : « {name} »").format(name=opened[0])
        else:
            message = _("{n} objets rouverts : {names}").format(
                n=len(opened), names=", ".join(opened)
            )
        self.statusBar().showMessage(message)

    def _open_panel_path(self, path, *, activate: bool = True,
                         load_photo: bool = True) -> PanelContext:
        """Open one panel file as a new object (or focus it when already
        open); returns its context."""
        for context in self.contexts:
            if context.source_path == str(path):
                if activate:
                    self._activate(context)
                return context
        panel = panel_repository.load(path)
        context = self._create_context(panel, pathlib.Path(path).parent)
        context.source_path = str(path)
        # Fresh state for this object: the per-directory filename indexes
        # used by file resolution are rebuilt lazily.
        file_integrity.clear_scan_cache()
        context.factory = self._build_factory(panel, context.panel_dir)
        self._register_families(context.factory)
        try:
            panel_service.refresh_measurement_profiles(context.panel, context.factory)
        except Exception:
            pass
        if load_photo:
            self._finish_context_load(context)
        if activate:
            self._activate(context)
        return context

    def _finish_context_load(self, context: PanelContext) -> None:
        """Load the main photo of a context (deferred at startup)."""
        if context.panel is None or context.photo_loaded:
            return
        main_photo = next(
            (p for p in context.panel.photos if p.id == context.panel.main_photo_id),
            context.panel.photos[0] if context.panel.photos else None,
        )
        context.current_photo_id = main_photo.id if main_photo else None
        if main_photo:
            self._load_photo_display(context, main_photo)
        context.photo_loaded = True

    def _restore_default_layout(self) -> None:
        """Put every dock back to the factory arrangement (1/6 - 4/6 - 1/6);
        the object views regroup as tabs on the base viewer dock."""
        self.restoreState(self._default_window_state)
        self._saved_state_applied = False
        self._apply_default_dock_sizes()
        for dock in (self.viewer_dock, self.panel_dock,
                     self.properties_dock, self.measures_dock):
            dock.show()
        for context in self.contexts:
            dock = context.viewer_dock
            if dock is None or dock is self.viewer_dock:
                continue
            self.tabifyDockWidget(self.viewer_dock, dock)
            dock.show()
        self.statusBar().showMessage(
            _("Disposition par défaut rétablie.")
        )

    def _apply_default_dock_sizes(self) -> None:
        """Proportional dock sizes: 1/6 - 4/6 - 1/6, right column 7:4."""
        side = max(self.width(), 900) // 6
        center = max(self.width(), 900) - 2 * side
        self.resizeDocks(
            [self.panel_dock, self.viewer_dock, self.properties_dock],
            [side, center, side],
            Qt.Orientation.Horizontal,
        )
        self.resizeDocks(
            [self.properties_dock, self.measures_dock],
            [side * 7 // 11, side * 4 // 11],
            Qt.Orientation.Vertical,
        )

    def _register_families(self, factory) -> None:
        """Add the analysis families of a factory (user families) to the
        registry and the Affichage menu; known families are ignored."""
        for key, family in (getattr(factory, "families", None) or {}).items():
            if key in self._analysis_families:
                continue
            self._analysis_families[key] = family
            self._add_analysis_action(family)

    def _recreate_analysis_windows(self) -> tuple[list, list]:
        """Recreate (hidden) the analysis windows that were open at the
        previous closing; docked ones are added to the main window so
        restoreState can put them back exactly where they were. Returns
        the (floating, docked) keys; floating ones are shown later,
        staggered."""
        floating, docked = [], []
        for key in window_session.analysis_windows():
            if key not in self._analysis_families:
                continue
            window = self._create_analysis_window(key)
            if window_session.analysis_window_info(key).get("floating", True):
                floating.append(key)
            else:
                area = window_session.analysis_window_info(key).get("area")
                self.addDockWidget(
                    Qt.DockWidgetArea(area) if area
                    else Qt.DockWidgetArea.RightDockWidgetArea,
                    window,
                )
                docked.append(key)
        return floating, docked

    def _show_reopened_analysis_windows(self, delay_ms: int = 200) -> None:
        """Show the floating analysis windows one by one (staggered): each
        show triggers a Chromium context creation, and piling them up in
        the same event-loop pass freezes the interface at startup."""
        offset = len(self._reopened_floating)
        for index, key in enumerate(self._reopened_floating):
            window = self.analysis_windows.get(key)
            if window is None:
                continue
            geometry = window_session.analysis_window_info(key).get("geometry")
            QTimer.singleShot(
                delay_ms * (index + 1),
                lambda w=window, geo=geometry: self._show_analysis_window(w, geo),
            )
        # Docked windows are normally made visible by restoreState; if the
        # saved state is missing or predates them, show them at their
        # anchor too (staggered, after the floating ones).
        for index, key in enumerate(self._reopened_docked):
            window = self.analysis_windows.get(key)
            if window is None or window.isVisible():
                continue
            QTimer.singleShot(
                delay_ms * (offset + index + 1), window.show
            )

    def _show_analysis_window(self, window, geometry_b64: str | None) -> None:
        if geometry_b64:
            window.restoreGeometry(
                QByteArray.fromBase64(geometry_b64.encode("ascii"))
            )
        window.show()

    def closeEvent(self, event) -> None:
        if not self._confirm_unsaved_changes(event):
            return
        # Remember the session: every open object (in opening order), the
        # active one, the dock arrangement, and which analysis windows were
        # open (with their geometry), so the next start reopens the same
        # context.
        open_paths = [
            str(context.panel_dir / f"{context.panel.name}.panel.json")
            for context in self.contexts
            if context.panel is not None and context.panel_dir is not None
        ]
        window_session.remember_open_panels(open_paths)
        active_path = None
        if (
            self._active is not None and self._active.panel is not None
            and self._active.panel_dir is not None
        ):
            active_path = str(
                self._active.panel_dir
                / f"{self._active.panel.name}.panel.json"
            )
        window_session.remember_active_panel(active_path)
        window_session.remember_last_panel(active_path)
        open_analysis = [
            key for key, window in self.analysis_windows.items()
            if window.isVisible()
        ]
        window_session.remember_analysis_windows(open_analysis)
        for key in open_analysis:
            window = self.analysis_windows[key]
            area = self.dockWidgetArea(window)
            window_session.remember_analysis_window_info(
                key,
                floating=window.isFloating(),
                area=int(getattr(area, "value", area)),
                geometry=bytes(window.saveGeometry()),
            )
        window_session.remember_window_state(bytes(self.saveState()))
        super().closeEvent(event)

    def _build_menus(self) -> None:
        self.file_menu = self.menuBar().addMenu(_(_('&Fichier')))
        act_new = QAction(_(_('Nouvel objet…')), self)
        act_new.triggered.connect(self.new_panel)
        self.file_menu.addAction(act_new)
        act_open = QAction(_(_('Ouvrir un objet…')), self)
        act_open.setShortcut(QKeySequence.StandardKey.Open)
        act_open.triggered.connect(self.open_panel)
        self.file_menu.addAction(act_open)
        act_save = QAction(_("Enregistrer l'objet"), self)
        act_save.setShortcut(QKeySequence.StandardKey.Save)  # Ctrl+S
        act_save.triggered.connect(self.save_panel)
        self.file_menu.addAction(act_save)
        act_close = QAction(_(_("Fermer l'objet")), self)
        act_close.triggered.connect(self.close_panel)
        self.file_menu.addAction(act_close)
        act_export_html = QAction(_(_('Exporter le rapport HTML…')), self)
        act_export_html.triggered.connect(self.export_html_report)
        self.file_menu.addAction(act_export_html)
        act_import_html = QAction(_(_('Importer un rapport HTML…')), self)
        act_import_html.triggered.connect(self.import_html_report)
        self.file_menu.addAction(act_import_html)
        self.file_menu.addSeparator()
        act_photo = QAction(_(_('Ajouter une photo du panneau…')), self)
        act_photo.triggered.connect(self.add_photo)
        self.file_menu.addAction(act_photo)

        self.view_menu = self.menuBar().addMenu(_('Affic&hage'))
        for dock in (
            self.viewer_dock,
            self.panel_dock,
            self.properties_dock,
            self.measures_dock,
        ):
            toggle = dock.toggleViewAction()
            toggle.setText(dock.windowTitle())
            self.view_menu.addAction(toggle)
        # Extra viewer docks (one per additional open object) insert their
        # toggle action before this separator, next to the base ones.
        self._view_docks_separator = self.view_menu.addSeparator()
        # Floating analysis windows, one per analysis family, created on
        # demand; user families register their action when their object
        # opens (inserted before this separator).
        self._analysis_actions = {}
        for family in sorted(
            self._analysis_families.values(),
            key=lambda family: (family.order, family.id),
        ):
            self._add_analysis_action(family)
        self._analysis_menu_end = self.view_menu.addSeparator()
        act_pin_docks = QAction(_(_('Arrimer tous les panneaux à la fenêtre')), self)
        act_pin_docks.triggered.connect(self._fix_docks)
        self.view_menu.addAction(act_pin_docks)
        act_default_layout = QAction(
            _("Rétablir la disposition par défaut"), self
        )
        act_default_layout.triggered.connect(self._restore_default_layout)
        self.view_menu.addAction(act_default_layout)
        self.view_menu.addSeparator()
        self.language_menu = self.view_menu.addMenu(_(_("Langue")))
        for lang, label in (("fr", _("Français")), ("en", _("English"))):
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(current_language() == lang)
            action.toggled.connect(
                lambda checked, l=lang: self._change_language(l, checked)
            )
            self.language_menu.addAction(action)

        self.zone_menu = self.menuBar().addMenu("&Zone")
        act_poly = QAction(_(_('Nouvelle zone (polygone)…')), self)
        act_poly.triggered.connect(lambda: self.start_drawing("polygon"))
        self.zone_menu.addAction(act_poly)
        act_rect = QAction(_(_('Nouvelle zone (rectangle)…')), self)
        act_rect.triggered.connect(lambda: self.start_drawing("rectangle"))
        self.zone_menu.addAction(act_rect)
        act_point = QAction(_(_('Nouvelle zone (point)…')), self)
        act_point.triggered.connect(lambda: self.start_drawing("point"))
        self.zone_menu.addAction(act_point)
        self.zone_menu.addSeparator()
        act_resize = QAction(_(_('Redimensionner la zone sélectionnée…')), self)
        act_resize.triggered.connect(self.resize_selected_zone)
        self.zone_menu.addAction(act_resize)
        act_delete = QAction(_(_('Supprimer la zone sélectionnée…')), self)
        act_delete.triggered.connect(self.delete_selected_zone)
        self.zone_menu.addAction(act_delete)
        self.zone_menu.addSeparator()
        act_place_point = QAction(_(_('Placer le point de la mesure sélectionnée…')), self)
        act_place_point.triggered.connect(
            lambda: self.start_point_placement(self.measures_panel.selected_measurement_id())
        )
        self.zone_menu.addAction(act_place_point)
        act_move_point = QAction(_(_('Déplacer le point de la mesure sélectionnée…')), self)
        act_move_point.triggered.connect(
            lambda: self.start_point_placement(self.measures_panel.selected_measurement_id())
        )
        self.zone_menu.addAction(act_move_point)
        act_remove_point = QAction(_(_('Retirer le point de la mesure sélectionnée')), self)
        act_remove_point.triggered.connect(self.clear_selected_measurement_point)
        self.zone_menu.addAction(act_remove_point)
        self.zone_menu.addSeparator()
        act_spectrum = QAction(_(_('Ouvrir la mesure sélectionnée (lecteur de spectre)')), self)
        act_spectrum.triggered.connect(
            lambda: self.open_measurement_viewer(self.measures_panel.selected_measurement_id())
        )
        self.zone_menu.addAction(act_spectrum)

        self.tools_menu = self.menuBar().addMenu(_(_('&Outils')))
        act_reloc = QAction(_("Relocaliser les fichiers (rapport)"), self)
        act_reloc.triggered.connect(self.relocate_all)
        self.tools_menu.addAction(act_reloc)
        act_types = QAction(_("Importer les données par type…"), self)
        act_types.triggered.connect(self.import_by_types_action)
        self.tools_menu.addAction(act_types)
        act_fit = QAction(_("Ajuster la vue"), self)
        act_fit.triggered.connect(lambda: self.viewer.fit_in_view())
        self.tools_menu.addAction(act_fit)

    def _change_language(self, lang: str, checked: bool) -> None:
        if not checked:
            return
        if current_language() != lang:
            set_language(lang)
            QMessageBox.information(
                self,
                _(_("Langue")),
                _(_("La nouvelle langue sera appliquée au prochain démarrage.")),
            )

    def _update_title(self) -> None:
        context = self._active
        if context is None or context.panel is None:
            self.setWindowTitle(f"ArtworkReport — {_('sans objet')}")
            return
        opened = sum(1 for c in self.contexts if c.panel is not None)
        if opened > 1:
            self.setWindowTitle(
                _(_("ArtworkReport — {name} (+{n})")).format(
                    name=context.panel.name, n=opened - 1
                )
            )
        else:
            self.setWindowTitle(f"ArtworkReport — {context.panel.name}")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._default_dock_sizes_applied:
            self._default_dock_sizes_applied = True
            # Factory layout (1/6 - 4/6 - 1/6, right column 7:4), unless
            # the dock arrangement saved at the previous closing was
            # already restored at startup.
            if not self._saved_state_applied:
                self._apply_default_dock_sizes()

    # ---------- panel lifecycle ----------

    def new_panel(self) -> None:
        name, ok = QInputDialog.getText(self, _(_('Nouvel objet')), _(_('Nom de l\'objet :')))
        if not ok or not name.strip():
            return
        directory = QFileDialog.getExistingDirectory(
            self, _(_('Dossier du projet (contiendra le .panel.json)'))
        )
        if not directory:
            return
        panel = panel_service.create_panel(name.strip())
        context = self._create_context(panel, pathlib.Path(directory))
        self._activate(context)
        self.refresh_zone_tree()
        self.zone_panel.setup(context.panel, context.panel_dir, context.factory)
        self.measures_panel.setup(context.panel, context.panel_dir, context.factory)
        self._update_title()
        self.statusBar().showMessage(_("Objet créé — ajoutez une photo pour commencer."))
        self.add_photo()

    def open_panel(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self, _(_('Ouvrir un objet')), str(pathlib.Path.home()),
            _("Bases d'objet ArtworkReport (*.panel.json);;Tous les fichiers (*)"),
        )
        if not path:
            return
        try:
            context = self._open_panel_path(path)
        except Exception as error:
            QMessageBox.critical(self, _(_('Ouverture impossible')), str(error))
            return
        # Profile files may have changed since the last session: re-apply
        # their declarations to the stored measurements (status, quantities).
        try:
            adapted = panel_service.refresh_measurement_profiles(
                context.panel, context.factory
            )
        except Exception as error:
            adapted = 0
            self.statusBar().showMessage(
                _(_("Adaptation aux profils impossible : {error}")).format(error=error)
            )
        self.zone_panel.setup(context.panel, context.panel_dir, context.factory)
        self.measures_panel.setup(context.panel, context.panel_dir, context.factory)
        self.refresh_zone_tree()
        self._update_title()
        self.statusBar().showMessage(
            _(_("Objet « {name} » — {nzones} zones, {nmeasures} mesures")).format(
                name=context.panel.name,
                nzones=len(context.panel.zones),
                nmeasures=len(context.panel.measurements),
            )
            + (_(_(" — {n} mesure(s) adaptée(s) aux profils récents")).format(n=adapted) if adapted else "")
        )

    def save_panel(self) -> None:
        if self.panel is None:
            return
        if self.panel_dir is None:
            directory = QFileDialog.getExistingDirectory(self, _("Dossier du projet"))
            if not directory:
                return
            self.panel_dir = pathlib.Path(directory)
            self.zone_panel.setup(self.panel, self.panel_dir, self.factory)
            self.measures_panel.setup(self.panel, self.panel_dir, self.factory)
        target = self.panel_dir / f"{self.panel.name}.panel.json"
        try:
            panel_repository.save(self.panel, target)
        except Exception as error:
            QMessageBox.critical(self, _(_('Enregistrement impossible')), str(error))
            return
        self.statusBar().showMessage(
            _(_("Objet enregistré : {target}")).format(target=target)
        )

    def export_html_report(self):
        if self.panel is None:
            QMessageBox.information(
                self, _(_('Aucun panneau')), _(_("Créez ou ouvrez d'abord un panneau."))
            )
            return
        options = {"include_attachments": True, "images_mode": "embedded"}
        try:
            dialog = ExportHtmlDialog(
                self.panel, self.panel_dir, self.factory, parent=self
            )
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            options = dialog.options()
        except Exception as error:
            traceback.print_exc()
            QMessageBox.warning(
                self, _(_("Options d'export")),
                _(_("Dialogue d'options indisponible ({error}) — "
                     "export avec les options par défaut.")).format(error=error),
            )
        target, _filter = QFileDialog.getSaveFileName(
            self,
            "Exporter le rapport HTML",
            f"{self.panel.name if self.panel else 'panneau'}.html",
            _(_('Rapport HTML (*.html)')),
        )
        if not target:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            path = html_export.write_html_export(
                self.panel, self.panel_dir, target,
                attachments_mode=options.get("attachments_mode"),
                images_mode=options["images_mode"],
                factory=self.factory,
            )
        finally:
            QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(
            _(_("Rapport HTML exporté : {target}")).format(target=target)
        )
        self._update_title()
        self._show_export_hash(path)

    def _show_export_hash(self, path) -> None:
        """SHA-256 of the freshly exported report, in a copyable field."""
        try:
            digest = file_integrity.sha256_of(path)
        except OSError:
            return
        ExportHashDialog(path, digest, parent=self).exec()

    def import_html_report(self) -> None:
        """Rebuild a panel from a self-contained HTML export."""
        html_path, _filter = QFileDialog.getOpenFileName(
            self, _(_('Importer un rapport HTML')), str(pathlib.Path.home()),
            _(_('Rapport HTML (*.html);;Tous les fichiers (*)')),
        )
        if not html_path:
            return
        try:
            manifest = html_import.read_manifest(html_path)
        except html_import.HtmlImportError as error:
            QMessageBox.critical(self, _(_('Import impossible')), str(error))
            return
        name = manifest.get("panel_name") or "panneau"
        target, _filter = QFileDialog.getSaveFileName(
            self,
            _(_("Enregistrer l'objet importé sous…")),
            str(pathlib.Path(html_path).parent / f"{name}.panel.json"),
            _(_("Bases d'objet ArtworkReport (*.panel.json);;Tous les fichiers (*)")),
        )
        if not target:
            return
        target = pathlib.Path(target)
        data_dir = QFileDialog.getExistingDirectory(
            self,
            _(_('Dossier des données extraites (photo, mesures, images)')),
            str(target.parent),
        )
        if not data_dir:
            return
        replace = False
        if target.exists():
            answer = QMessageBox.question(
                self, _(_('Objet existant')),
                _(_("Une base de cet objet existe déjà à cet emplacement. "
                     "La remplacer ? (l'ancienne version est conservée en .bak)")),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
            replace = True
        try:
            result = html_import.import_html_report(
                html_path, base_path=target, data_dir=data_dir,
                replace=replace,
            )
        except html_import.HtmlImportError as error:
            QMessageBox.critical(self, _(_('Import impossible')), str(error))
            return
        self._show_imported_panel(result)

    def _show_imported_panel(self, result) -> None:
        """Open the panel rebuilt from an HTML import: it is ADDED to the
        open objects (never silently replaces another one) and becomes the
        active one. An empty placeholder context is reused when present."""
        context = self._active
        if context is None or context.panel is not None:
            context = self._create_context(result.panel, result.panel_path.parent)
        else:
            context.panel = result.panel
            context.panel_dir = result.panel_path.parent
            self._sync_context_title(context)
        context.source_path = str(result.panel_path)
        file_integrity.clear_scan_cache()
        context.factory = self._build_factory(context.panel, context.panel_dir)
        self._register_families(context.factory)
        try:
            panel_service.refresh_measurement_profiles(context.panel, context.factory)
        except Exception:
            pass
        self._finish_context_load(context)
        self._activate(context)
        self.zone_panel.setup(context.panel, context.panel_dir, context.factory)
        self.measures_panel.setup(context.panel, context.panel_dir, context.factory)
        self.refresh_zone_tree()
        self._update_title()
        self.statusBar().showMessage(
            _(_("Objet importé depuis {name} — {nfiles} fichier(s) extrait(s)"
                ", {nmissing} à relocaliser")).format(
                name=result.panel_path.name,
                nfiles=result.extracted_files,
                nmissing=result.missing_files + result.mismatched_files,
            )
        )

    def _build_factory(self, panel, panel_dir) -> ReaderFactory:
        """Build the reader factory of one object, adding the profile
        definitions embedded in the panel (an imported object carries its
        own user profiles, written next to it as YAML files)."""
        definitions = profile_service.embedded_definitions(panel.read_profiles)
        directory = (
            profile_service.materialize_definitions(definitions, panel_dir)
            if definitions else None
        )
        return ReaderFactory(
            user_profile_dirs=[str(directory)] if directory else None
        )

    def add_photo(self) -> None:
        if self.panel is None:
            QMessageBox.information(self, _(_('Aucun panneau')), _(_("Créez ou ouvrez d'abord un panneau.")))
            return
        path, _filter = QFileDialog.getOpenFileName(
            self, _(_('Photographie du panneau')), str(pathlib.Path.home()),
            _(_('Images (*.png *.jpg *.jpeg *.tif *.tiff);;Tous les fichiers (*)')),
        )
        if not path:
            return
        context = self._active
        photo = panel_service.add_photo(context.panel, path, context.panel_dir)
        if context.panel.main_photo_id is None:
            panel_service.set_main_photo(context.panel, photo.id)
        context.current_photo_id = photo.id
        self._load_photo_display(context, photo)
        self.statusBar().showMessage(
            _(_("Photo référencée : {filename}")).format(
                filename=photo.file.filename
            )
        )

    # ---------- photo & drawing ----------

    def _load_photo_display(self, context: PanelContext, photo: Photo) -> None:
        path, state = file_integrity.resolve_ref(
            photo.file, context.panel_dir or ".",
            file_integrity.resolve_search_dirs(
                context.panel, context.panel_dir or "."
            ),
            context.panel.data_roots,
        )
        loaded = context.viewer.load_photo(path) if path is not None else False
        context.photo_loaded = True
        if loaded:
            self._refresh_overlays(context)
        else:
            self.statusBar().showMessage(
                _(_("Photo introuvable ({filename}) — utilisez Outils → Relocaliser")).format(
                    filename=photo.file.filename
                )
            )

    def start_drawing(self, shape: str) -> None:
        if self.panel is None or self.current_photo_id is None:
            QMessageBox.information(self, _(_('Photo requise')), _(_("Ajoutez d'abord une photographie.")))
            return
        self.viewer.set_drawing_mode(shape)
        if shape == "polygon":
            message = _(
                "Cliquez pour placer les sommets ; double-clic (ou Entrée) pour terminer."
            )
        elif shape == "rectangle":
            message = _(
                "Cliquez-glissez pour dessiner le rectangle ; relâchez pour terminer."
            )
        else:
            message = _("Cliquez pour placer le point.")
        self.statusBar().showMessage(message)

    def on_zone_drawn(self, shape: str, points) -> None:
        name, ok = QInputDialog.getText(self, _("Nouvelle zone"), _("Nom de la zone :"))
        if not ok or not name.strip():
            self.statusBar().showMessage(_("Zone annulée."))
            return
        zone = panel_service.add_zone(
            self.panel,
            name.strip(),
            shape=shape,
            coordinates={"x": [p.x() for p in points], "y": [p.y() for p in points]},
            photo_id=self.current_photo_id,
        )
        self.refresh_overlays()
        self.refresh_zone_tree()
        self.statusBar().showMessage(
            _(_("Zone « {name} » créée ({id})")).format(
                name=zone.name, id=zone.id
            )
        )

    # ---------- overlays (zones + measurement points) ----------

    def refresh_overlays(self) -> None:
        """Redraw zones and measurement localization points on the photo of
        the active object."""
        self._refresh_overlays()

    def _refresh_overlays(self, context: PanelContext | None = None) -> None:
        """Redraw zones and measurement localization points on the photo
        of one context (the active one by default)."""
        context = context if context is not None else self._active
        if context is None or context.panel is None or context.current_photo_id is None:
            return
        context.viewer.display_zones(context.panel.zones, context.current_photo_id)
        context.viewer.display_measurement_points(
            self._measurement_points(context), context.current_photo_id
        )

    def _measurement_points(self, context: PanelContext | None = None) -> list[dict]:
        context = context if context is not None else self._active
        if context is None or context.panel is None:
            return []
        points = []
        for measurement in context.panel.measurements:
            if measurement.point is None:
                continue
            zone = context.panel.zone(measurement.zone_id)
            points.append({
                "id": measurement.id,
                "name": measurement.name or measurement.type,
                "x": measurement.point["x"],
                "y": measurement.point["y"],
                "photo_id": zone.photo_id if zone is not None else "",
                "zone_id": measurement.zone_id,
                "visible": measurement.visible,
            })
        return points

    def start_point_placement(self, measurement_id: str | None) -> None:
        if not measurement_id:
            QMessageBox.information(
                self, _("Aucune mesure"),
                _("Sélectionnez d'abord une mesure dans la fenêtre Zone d'analyse."),
            )
            return
        if self.panel is None or self.current_photo_id is None:
            QMessageBox.information(self, _(_('Photo requise')), _(_("Ajoutez d'abord une photographie.")))
            return
        self.viewer.set_placing_mode(measurement_id)
        self.statusBar().showMessage(
            "Cliquez sur la photo pour placer/déplacer le point de la mesure ; "
            "Échap pour annuler."
        )

    def clear_selected_measurement_point(self) -> None:
        measurement_id = self.measures_panel.selected_measurement_id()
        if not measurement_id or self.panel is None:
            return
        panel_service.clear_measurement_point(self.panel, measurement_id)
        self.refresh_overlays()
        self.viewer.highlight_point(None)
        self.refresh_zone_tree()
        self.zone_panel.refresh_measurements()
        self.measures_panel.select_measurement(measurement_id)
        self.schedule_analysis_refresh()
        self.statusBar().showMessage(_("Point de la mesure retiré — pensez à enregistrer."))

    def on_measurement_point_placed(self, measurement_id: str, x: float, y: float) -> None:
        if self.panel is None:
            return
        self.viewer.set_placing_mode(None)
        panel_service.update_measurement(self.panel, measurement_id, x=x, y=y)
        self.refresh_overlays()
        self.refresh_zone_tree()
        self.zone_panel.refresh_measurements()
        self.zone_panel.select_measurement(measurement_id)
        self.measures_panel.select_measurement(measurement_id)
        self._highlight_measurement(measurement_id)
        self.schedule_analysis_refresh()
        self.statusBar().showMessage(
            _(_("Point de mesure placé ({x:.0f}, {y:.0f}) — pensez à enregistrer.")).format(x=x, y=y)
        )

    def on_measurement_point_clicked(self, measurement_id: str) -> None:
        if self.panel is None:
            return
        measurement = self.panel.measurement(measurement_id)
        if measurement is None:
            return
        self._select_zone(measurement.zone_id)
        self.zone_panel.select_measurement(measurement_id)
        self.measures_panel.select_measurement(measurement_id)
        self._highlight_measurement(measurement_id)
        self._highlight_tree_for_measurement(measurement_id)
        # The analysis windows are driven by the Panneau window only.

    def _highlight_measurement(self, measurement_id: str) -> None:
        """Highlight what the user selected on the photo: the localization
        point of the measurement when it exists, the zone otherwise."""
        if self.panel is None:
            return
        measurement = self.panel.measurement(measurement_id)
        if measurement is None:
            return
        if measurement.point is not None:
            self.viewer.highlight_zone(None)
            self.viewer.highlight_point(measurement_id)
        else:
            self.viewer.highlight_point(None)
            self.viewer.highlight_zone(measurement.zone_id)

    def _on_zone_panel_measurement_selected(self, measurement_id: str | None) -> None:
        """A measurement picked in « Zone d'analyse »: show it in « Mesure »
        and highlight its point (or its zone) on the photo."""
        self.measures_panel.select_measurement(measurement_id)
        if measurement_id:
            self._highlight_measurement(measurement_id)
            self._highlight_tree_for_measurement(measurement_id)

    def _confirm_unsaved_changes(self, event) -> bool:
        """Warn when closing with unsaved objects; True = close allowed.

        Save saves every unsaved object (asking a location for one never
        saved); Cancel aborts the close. Discard closes without saving."""
        dirty = [
            context for context in self.contexts
            if context.panel is not None and context.panel.dirty
        ]
        if not dirty:
            return True
        names = ", ".join(context.panel.name for context in dirty)
        answer = QMessageBox.question(
            self,
            _(_("Modifications non enregistrées")),
            _(_("{objets} : des modifications n'ont pas été enregistrées.\n"
                 "Enregistrer avant de quitter ?")).format(objets=names),
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if answer == QMessageBox.Cancel:
            event.ignore()
            return False
        if answer == QMessageBox.Save:
            for context in dirty:
                try:
                    self._save_context_panel(context)
                except Exception as error:
                    QMessageBox.critical(
                        self, _(_("Enregistrement impossible")), str(error)
                    )
                    event.ignore()
                    return False
        return True

    def _save_context_panel(self, context) -> None:
        """Save one object (directory asked for an object never saved)."""
        if context.panel_dir is None:
            directory = QFileDialog.getExistingDirectory(
                self, _(_("Dossier du projet"))
            )
            if not directory:
                raise ValueError(_(_("Enregistrement annulé.")))
            context.panel_dir = pathlib.Path(directory)
            self.zone_panel.setup(
                context.panel, context.panel_dir, context.factory
            )
            self.measures_panel.setup(
                context.panel, context.panel_dir, context.factory
            )
        panel_repository.save(
            context.panel,
            context.panel_dir / f"{context.panel.name}.panel.json",
        )

    # ---------- analysis windows (XRF / OAS / Raman) ----------

    def _toggle_analysis_window(self, analysis_key: str, checked: bool) -> None:
        """Show (creating if first use) or hide one analysis window."""
        window = self.analysis_windows.get(analysis_key)
        if checked:
            if window is None:
                window = self._create_analysis_window(analysis_key)
            window.show()
            window.raise_()
            window.activateWindow()
        elif window is not None:
            window.hide()

    def _create_analysis_window(self, analysis_key: str):
        window = AnalysisWindow(self._analysis_families[analysis_key], self)
        window.setObjectName(f"analysisDock{analysis_key}")
        window.setTitleBarWidget(DockTitleBar(window))
        window.setFloating(True)
        window.resize(880, 560)
        window.hide()
        window.status_message.connect(
            lambda text: self.statusBar().showMessage(text)
        )
        window.refresh_requested.connect(self._on_analysis_window_shown)
        window.curve_clicked.connect(self.on_curve_clicked)
        window.visibilityChanged.connect(
            lambda visible, k=analysis_key: self._sync_analysis_action(k, visible)
        )
        self.analysis_windows[analysis_key] = window
        return window

    def _add_analysis_action(self, family) -> None:
        action = QAction(_(_(family.label)), self)
        action.setCheckable(True)
        action.setChecked(False)
        action.toggled.connect(
            lambda checked, k=family.id: self._toggle_analysis_window(k, checked)
        )
        self._analysis_actions[family.id] = action
        end = getattr(self, "_analysis_menu_end", None)
        if end is not None:
            self.view_menu.insertAction(end, action)
        else:
            self.view_menu.addAction(action)

    def _sync_analysis_action(self, analysis_key: str, visible: bool) -> None:
        """Closing a window with its X (or docking it) keeps the menu in sync."""
        action = self._analysis_actions.get(analysis_key)
        if action is None or action.isChecked() == visible:
            return
        action.blockSignals(True)
        action.setChecked(visible)
        action.blockSignals(False)

    def _on_analysis_window_shown(self, analysis_key: str) -> None:
        """A window was just (re)shown: (re)build its payload, deferred."""
        self.schedule_analysis_refresh()

    def schedule_analysis_refresh(self) -> None:
        """Deferred refresh: never rebuild payloads inside a click handler
        (synchronous signal re-entrancy hangs Windows). The single-shot
        timer is owned by this window so it can never fire on a destroyed
        object (teardown safety)."""
        self._analysis_refresh_timer.start(0)

    def refresh_analysis_windows(self) -> None:
        """Push a fresh payload to each visible analysis window; hidden
        windows are refreshed when they are shown again. With no open
        object the windows are cleared."""
        has_data = any(context.panel is not None for context in self.contexts)
        for key, window in self.analysis_windows.items():
            if not window.isVisible():
                continue
            if not has_data:
                window.set_payload(
                    self._empty_payload(key, self._analysis_families.get(key))
                )
                continue
            try:
                payload = self._analysis_payload(key)
            except Exception as error:  # reading never breaks the windows
                window.status_message.emit(f"Erreur de lecture : {error}")
                continue
            window.set_payload(payload)

    @staticmethod
    def _empty_payload(analysis_key: str, family=None) -> dict:
        payload = {
            "format": PAYLOAD_FORMAT,
            "version": PAYLOAD_VERSION,
            "analysis": analysis_key,
            "series": [],
        }
        if family is not None and family.features.get("excitation"):
            payload["excitation_nm"] = DEFAULT_EXCITATION_NM
        return payload

    def _analysis_measurements(self, analysis_key: str) -> list:
        """Measurements displayed by one analysis window, gathered from
        EVERY open object (multi-object display).

        Simple rule (agreed with the user): a CHECKED zone in the tree shows
        ALL its measurements of the analysis type, except the ones attached
        to a UNCHECKED measurement point (checkbox on the point row).
        """
        result = []
        for context in self.contexts:
            if context.panel is None:
                continue
            result.extend(
                self._context_analysis_measurements(context, analysis_key)
            )
        return result

    def _context_analysis_measurements(
        self, context: PanelContext, analysis_key: str
    ) -> list:
        """Measurements of ONE object displayed by an analysis window."""
        wanted = analysis_types(context.factory).get(analysis_key, set())
        result = []
        for measurement in context.panel.measurements:
            if measurement.type not in wanted:
                continue
            zone = context.panel.zone(measurement.zone_id)
            if zone is None or not context.viewer.is_zone_visible(zone.id):
                continue
            if measurement.point is not None and not measurement.visible:
                continue  # the point is unchecked: keep it hidden
            result.append(measurement)
        return result

    def _analysis_payload(self, analysis_key: str) -> dict:
        """Combined payload of every open object contributing measurements
        to one analysis window; when several objects contribute, the curve
        labels are prefixed with the object name."""
        built = []
        for context in self.contexts:
            if context.panel is None:
                continue
            measurements = self._context_analysis_measurements(context, analysis_key)
            if not measurements:
                continue
            built.append(
                (
                    context,
                    build_analysis_payload(
                        context.panel,
                        measurements,
                        context.panel_dir or ".",
                        analysis_key,
                        context.factory,
                    ),
                )
            )
        multi = len(built) > 1
        series = []
        for context, payload in built:
            for entry in payload.get("series", []):
                if multi:
                    entry = dict(entry)
                    entry["label"] = _(_("{obj} — {label}")).format(
                        obj=context.panel.name, label=entry.get("label", "")
                    )
                series.append(entry)
        payload = {
            "format": PAYLOAD_FORMAT,
            "version": PAYLOAD_VERSION,
            "analysis": analysis_key,
            "series": series,
        }
        if analysis_key == "raman":
            payload["excitation_nm"] = DEFAULT_EXCITATION_NM
        return payload

    def open_measurement_viewer(self, measurement_id: str | None) -> None:
        if not measurement_id or self.panel is None:
            return
        if self.panel_dir is None:
            QMessageBox.information(
                self, _("Objet non enregistré"),
                _("Enregistrez le panneau avant de consulter les spectres."),
            )
            return
        from artworkreport.gui.spectrum_viewer import SpectrumViewerWindow

        window = SpectrumViewerWindow(
            self.panel, self.panel_dir, measurement_id, self.factory, self
        )
        window.destroyed.connect(
            lambda: self.spectrum_windows.remove(window)
        )
        self.spectrum_windows.append(window)
        window.show()

    def open_image_viewer(
        self, zone_id: str | None = None,
        measurement_id: str | None = None, image_id: str | None = None,
    ) -> None:
        """Open the standalone zoom/pan viewer of a zone's or a
        measurement's attached images (same conventions as the spectrum
        viewer: not modal, WA_DeleteOnClose, anti-GC window list)."""
        if self.panel is None:
            return
        if self.panel_dir is None:
            QMessageBox.information(
                self, _("Objet non enregistré"),
                _("Enregistrez le panneau avant de consulter les images."),
            )
            return
        if zone_id:
            owner = self.panel.zone(zone_id)
            if owner is None:
                return
            title = _(_("Images de la zone — {name}")).format(
                name=owner.name or zone_id
            )
        elif measurement_id:
            owner = self.panel.measurement(measurement_id)
            if owner is None:
                return
            title = _(_("Images de la mesure — {type} · {filename}")).format(
                type=owner.type, filename=owner.source_file.filename
            )
        else:
            return
        entries = self._image_entries(owner)
        if not entries:
            QMessageBox.information(
                self, _("Images attachées"), _("Aucune image attachée à consulter.")
            )
            return
        from artworkreport.gui.image_viewer import ImageViewerWindow

        start_index = next(
            (
                index for index, entry in enumerate(entries)
                if entry["id"] == image_id
            ),
            0,
        )
        window = ImageViewerWindow(title, entries, self, start_index)
        window.destroyed.connect(lambda: self.image_windows.remove(window))
        self.image_windows.append(window)
        window.show()

    def _image_entries(self, owner) -> list[dict]:
        """Resolve every ImageRef of a zone/measurement against the panel
        directory (SHA-256 checked) for the image viewer window."""
        if owner is None or self.panel is None or self.panel_dir is None:
            return []
        search_dirs = file_integrity.resolve_search_dirs(self.panel, self.panel_dir)
        entries = []
        for image in getattr(owner, "images", []) or []:
            path, state = file_integrity.resolve_ref(
                image.file, self.panel_dir, search_dirs, self.panel.data_roots
            )
            entries.append(
                {
                    "id": image.id,
                    "path": str(path) if path is not None else None,
                    "label": image.label,
                    "notes": image.notes,
                    "filename": image.file.filename,
                    "state": state,
                }
            )
        return entries

    # ---------- zone tree & properties ----------

    def refresh_zone_tree(self) -> None:
        self._updating_tree = True
        self._clear_tree_highlight()
        self.zone_tree.clear()
        contexts = [c for c in self.contexts if c.panel is not None]
        if not contexts:
            self._updating_tree = False
            return
        checkable = (
            Qt.ItemIsEnabled | Qt.ItemIsUserCheckable
        )
        # One root per open object: one checkbox to show/hide every zone of
        # that object (a branch per panel, as expected by the multi-object
        # management).
        for context in contexts:
            root = QTreeWidgetItem(
                [_(_("Objet : {name}")).format(name=context.panel.name)]
            )
            root.setData(0, Qt.UserRole, ("panel", context.panel.id))
            root.setFlags(Qt.ItemIsEnabled | checkable)
            root.setCheckState(0, Qt.Checked)
            self.zone_tree.addTopLevelItem(root)
            groups: dict[str, dict[str, list]] = {}
            for zone in context.panel.zones:
                groups.setdefault(
                    zone.color_group or _(_("(sans groupe)")), {}
                ).setdefault(
                    zone.color_subgroup or "", []
                ).append(zone)
            for group, subgroups in sorted(groups.items()):
                group_item = QTreeWidgetItem([group])
                group_item.setFlags(Qt.ItemIsEnabled | checkable)
                group_item.setCheckState(0, Qt.Checked)
                root.addChild(group_item)
                for subgroup, zones in sorted(subgroups.items()):
                    parent = group_item
                    if subgroup:
                        parent = QTreeWidgetItem([subgroup])
                        parent.setFlags(Qt.ItemIsEnabled | checkable)
                        parent.setCheckState(0, Qt.Checked)
                        group_item.addChild(parent)
                    for zone in sorted(zones, key=lambda z: z.name):
                        item = QTreeWidgetItem([zone.name])
                        item.setData(0, Qt.UserRole, zone.id)
                        item.setFlags(Qt.ItemIsEnabled | checkable)
                        item.setCheckState(
                            0,
                            Qt.Checked
                            if context.viewer.is_zone_visible(zone.id)
                            else Qt.Unchecked,
                        )
                        parent.addChild(item)
                        for measurement in self._zone_measurements(context, zone.id):
                            child = QTreeWidgetItem(
                                [self._measurement_point_label(measurement)]
                            )
                            child.setData(0, Qt.UserRole, ("measurement", measurement.id))
                            child.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                            child.setCheckState(
                                0, Qt.Checked if measurement.visible else Qt.Unchecked
                            )
                            item.addChild(child)
        self.zone_tree.expandAll()
        self.zone_tree.blockSignals(True)
        for index in range(self.zone_tree.topLevelItemCount()):
            self._sync_parent_state(self.zone_tree.topLevelItem(index))
        self.zone_tree.blockSignals(False)
        self._updating_tree = False

    def _zone_measurements(self, context: PanelContext, zone_id: str):
        """Only the measurement points created by the user (a localization
        point placed on the photo) appear in the zone tree."""
        if context.panel is None:
            return []
        return [
            m for m in context.panel.measurements
            if m.zone_id == zone_id and m.point is not None
        ]

    def _measurement_point_label(self, measurement) -> str:
        """Tree caption of a measurement point: the manually typed name when
        set, otherwise the instrumental family (OAS, Raman, XRF, …)."""
        if measurement.name:
            return measurement.name
        key = (measurement.type or "").casefold()
        for prefix, word in (
            ("xrf", "XRF"), ("raman", "Raman"),
            ("oas", "OAS"), ("optical", "OAS"),
        ):
            if key.startswith(prefix):
                return word
        return instrument_types.label_for_key(measurement.type)

    def _zone_items_below(self, item: QTreeWidgetItem):
        for index in range(item.childCount()):
            child = item.child(index)
            zone_id = child.data(0, Qt.UserRole)
            if isinstance(zone_id, str) and zone_id:
                yield child, zone_id
            yield from self._zone_items_below(child)

    def _sync_parent_state(self, item: QTreeWidgetItem) -> None:
        for index in range(item.childCount()):
            self._sync_parent_state(item.child(index))
        data = item.data(0, Qt.UserRole)
        # Leaves: zones (str) and measurement points (tuple "measurement", …).
        # Containers: group/subgroup (no data) and the panel root ("panel", …)
        # both reflect the aggregate of their children.
        is_panel_root = isinstance(data, tuple) and len(data) == 2 and data[0] == "panel"
        if (data is not None and not is_panel_root) or item.childCount() == 0:
            return
        states = [
            item.child(i).checkState(0) == Qt.Checked
            for i in range(item.childCount())
            if not (
                isinstance(item.child(i).data(0, Qt.UserRole), tuple)
                and item.child(i).data(0, Qt.UserRole)[0] == "measurement"
            )
        ]
        if not states:
            return
        if all(states):
            item.setCheckState(0, Qt.Checked)
        elif not any(states):
            item.setCheckState(0, Qt.Unchecked)
        else:
            item.setCheckState(0, Qt.PartiallyChecked)

    def _item_context(self, item: QTreeWidgetItem) -> PanelContext | None:
        """The object a tree item belongs to (climbs up to the root when the
        item itself carries no owner, e.g. a group/subgroup row)."""
        data = item.data(0, Qt.UserRole)
        if isinstance(data, tuple) and len(data) == 2:
            if data[0] == "panel":
                return self._context_for_panel(data[1])
            if data[0] == "measurement":
                return self._context_for_measurement(data[1])
        if isinstance(data, str) and data:
            return self._context_for_zone(data)
        parent = item.parent()
        while parent is not None:
            data = parent.data(0, Qt.UserRole)
            if isinstance(data, tuple) and len(data) == 2 and data[0] == "panel":
                return self._context_for_panel(data[1])
            parent = parent.parent()
        return None

    def on_tree_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._updating_tree:
            return
        context = self._item_context(item)
        if context is None or context.panel is None:
            return
        self._updating_tree = True
        try:
            visible = item.checkState(0) == Qt.Checked
            data = item.data(0, Qt.UserRole)
            if isinstance(data, tuple) and len(data) == 2 and data[0] == "measurement":
                panel_service.update_measurement(
                    context.panel, data[1], visible=visible
                )
                context.viewer.set_point_visible(data[1], visible)
                self.schedule_analysis_refresh()
                return
            zone_id = item.data(0, Qt.UserRole)
            if isinstance(zone_id, tuple) and len(zone_id) == 2 and zone_id[0] == "panel":
                # Panel root visibility: drives every zone of the panel. Points
                # follow their zone automatically (measurement.visible is not
                # modified, so re-checking restores the previous points state).
                for child, child_zone in self._zone_items_below(item):
                    child.setCheckState(0, item.checkState(0))
                    context.viewer.set_zone_visible(child_zone, visible)
            elif zone_id:
                context.viewer.set_zone_visible(zone_id, visible)
            else:
                for child, child_zone in self._zone_items_below(item):
                    child.setCheckState(0, item.checkState(0))
                    context.viewer.set_zone_visible(
                        child_zone, item.checkState(0) == Qt.Checked
                    )
            for index in range(self.zone_tree.topLevelItemCount()):
                self._sync_parent_state(self.zone_tree.topLevelItem(index))
            self.schedule_analysis_refresh()
        finally:
            self._updating_tree = False

    def on_tree_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        data = item.data(0, Qt.UserRole)
        if isinstance(data, tuple) and len(data) == 2 and data[0] == "measurement":
            context = self._context_for_measurement(data[1])
            if context is not None:
                self._activate(context)
            measurement = self.panel.measurement(data[1]) if self.panel else None
            if measurement is not None:
                self._select_zone(measurement.zone_id)
                self.zone_panel.select_measurement(data[1])
                self.measures_panel.select_measurement(data[1])
                self._highlight_measurement(data[1])
                self._highlight_tree_for_measurement(data[1])
            return
        if isinstance(data, tuple) and len(data) == 2 and data[0] == "panel":
            # Clicking an object root makes it the active object.
            context = self._context_for_panel(data[1])
            if context is not None:
                self._activate(context)
            return
        if isinstance(data, str) and data:
            # Group items (no data) and the panel root are not selectable zones.
            context = self._context_for_zone(data)
            if context is not None:
                self._activate(context)
            self._select_zone(data)

    def on_viewer_zone_clicked(self, zone_id: str) -> None:
        self._select_zone(zone_id)

    def on_curve_clicked(self, measurement_id: str, zone_id: str = "") -> None:
        """A Plotly curve was clicked in an analysis window: select the
        corresponding measurement and zone everywhere (Zone d'analyse,
        Mesures, photo, zone tree) and make its object the active one."""
        context = self._context_for_measurement(measurement_id)
        if context is None and zone_id:
            context = self._context_for_zone(zone_id)
        if context is None or context.panel is None:
            return
        self._activate(context)
        measurement = context.panel.measurement(measurement_id)
        if measurement is None:
            # Unknown/legacy id: fall back to the zone carried by the curve.
            if zone_id:
                self._select_zone(zone_id)
            return
        # Same propagation as a click on the point in the photo viewer.
        self.on_measurement_point_clicked(measurement_id)
        # Prefer the point entry when it exists (it is the leaf the user
        # sees in the tree); otherwise the zone stays highlighted.
        self._highlight_tree_for_measurement(measurement_id)

    def _tree_item_for_measurement(self, measurement_id: str, item=None):
        root_item = item or self.zone_tree.invisibleRootItem()
        data = root_item.data(0, Qt.UserRole)
        if isinstance(data, tuple) and len(data) == 2 and data[1] == measurement_id:
            return root_item
        for index in range(root_item.childCount()):
            found = self._tree_item_for_measurement(measurement_id, root_item.child(index))
            if found is not None:
                return found
        return None

    # Yellow highlight of the selected row in the object list (tree rows
    # are checkable, not natively selectable: the highlight is drawn by
    # hand so it stays visible even without keyboard focus).
    _TREE_HIGHLIGHT = QColor(255, 224, 138)

    def _highlight_tree_item(self, item: QTreeWidgetItem | None) -> None:
        """Highlight ONE row of the object list (clears the previous
        highlight); the row is also made current."""
        if item is None:
            return
        self._clear_tree_highlight()
        item.setBackground(0, self._TREE_HIGHLIGHT)
        font = item.font(0)
        font.setBold(True)
        item.setFont(0, font)
        self.zone_tree.setCurrentItem(item)
        self._highlighted_tree_item = item

    def _clear_tree_highlight(self) -> None:
        item = getattr(self, "_highlighted_tree_item", None)
        if item is None:
            return
        self._highlighted_tree_item = None
        try:
            # BackgroundRole = None restores the style default; passing an
            # invalid QColor would paint the row solid black.
            item.setData(0, Qt.BackgroundRole, None)
            font = item.font(0)
            font.setBold(False)
            item.setFont(0, font)
        except RuntimeError:
            pass  # the row was rebuilt (tree refresh) in the meantime

    def _highlight_tree_for_measurement(self, measurement_id: str) -> None:
        """Highlight the row matching a displayed measurement: the point
        entry when the measurement has a placed point, its zone otherwise."""
        point_item = self._tree_item_for_measurement(measurement_id)
        if point_item is not None:
            self._highlight_tree_item(point_item)
            return
        measurement = self.panel.measurement(measurement_id) if self.panel else None
        if measurement is not None:
            self._highlight_tree_item(self._tree_item_for_zone(measurement.zone_id))

    def _select_zone(self, zone_id: str) -> None:
        if self.panel is None:
            return
        zone = self.panel.zone(zone_id)
        self.zone_panel.set_zone(zone)
        self.measures_panel.set_zone(zone)
        self.viewer.highlight_point(None)
        self.viewer.highlight_zone(zone_id)
        self._highlight_tree_item(self._tree_item_for_zone(zone_id))

    def _tree_item_for_zone(self, zone_id: str, item=None):
        root_item = item or self.zone_tree.invisibleRootItem()
        if root_item.data(0, Qt.UserRole) == zone_id:
            return root_item
        for index in range(root_item.childCount()):
            found = self._tree_item_for_zone(zone_id, root_item.child(index))
            if found is not None:
                return found
        return None

    def on_zone_updated(self, zone_id: str) -> None:
        self.refresh_zone_tree()
        self.refresh_overlays()
        self.statusBar().showMessage(
            _(_("Zone mise à jour ({zone_id}) — pensez à enregistrer.")).format(zone_id=zone_id)
        )

    def on_zone_resized(self, zone_id: str, points) -> None:
        if self.panel is None:
            return
        zone = self.panel.zone(zone_id)
        if zone is None:
            return
        zone.coordinates = {"x": [p.x() for p in points], "y": [p.y() for p in points]}
        panel_service.record(
            self.panel, f"zone {zone.id} geometry updated ({len(points)} vertices)"
        )
        if not self.viewer.is_editing():
            # While the edit session is open, the live item already shows
            # the committed geometry: rebuilding the overlays would swap
            # the item (and its red outline) from under the drag session.
            self.refresh_overlays()
        self.viewer.highlight_zone(zone_id)
        self.statusBar().showMessage(
            _(_("Contour de « {name} » mis à jour — pensez à enregistrer.")).format(
                name=zone.name
            )
        )

    def resize_selected_zone(self) -> None:
        if self.panel is None or self.current_photo_id is None:
            QMessageBox.information(self, _(_('Photo requise')), _(_("Ajoutez d'abord une photographie.")))
            return
        item = self.zone_tree.currentItem()
        zone_id = item.data(0, Qt.UserRole) if item is not None else None
        if not isinstance(zone_id, str) or not zone_id:
            QMessageBox.information(
                self, _("Aucune zone"), _("Sélectionnez d'abord une zone dans l'arbre.")
            )
            return
        context = self._context_for_zone(zone_id)
        if context is None:
            return
        self._activate(context)
        zone = self.panel.zone(zone_id)
        if zone is None:
            return
        self.zone_panel.set_zone(zone)
        self.measures_panel.set_zone(zone)
        self.viewer.highlight_zone(zone_id)
        self.viewer.enter_edit_mode(zone_id)
        self.statusBar().showMessage(
            _("Déplacez les poignées pour ajuster le contour ; Échap pour sortir.")
        )

    def import_by_types_action(self) -> None:
        if self.panel is None:
            QMessageBox.information(self, _(_('Aucun panneau')), _(_("Créez ou ouvrez d'abord un panneau.")))
            return
        dialog = ImportTypesDialog(
            self.panel, self.panel_dir or ".", self.factory, self
        )
        if not dialog.exec():
            return
        type_dirs = dialog.collect()
        panel_dir = self.panel_dir or "."
        for key, directories in type_dirs.items():
            if not directories:
                continue
            known = {
                pathlib.Path(p)
                for p in panel_service.instrument_root_paths(
                    self.panel, key, panel_dir
                )
            }
            for directory in directories:
                if pathlib.Path(directory) in known:
                    continue
                try:
                    panel_service.register_instrument_root(
                        self.panel, key, directory, panel_dir
                    )
                except Exception as error:
                    QMessageBox.warning(
                        self,
                        _(_("Dossier invalide ({key})")).format(key=key),
                        str(error),
                    )
        report = batch_import.import_by_types(
            self.panel, self.panel_dir or ".", self.factory, type_dirs
        )
        summary = []
        for key, entry in report.items():
            if entry["skipped"]:
                # no directory filled for this type: not shown at all
                continue
            line = _(_("• {label} : {n} mesure(s) importée(s)")).format(
                label=_(entry['label']), n=len(entry['imported'])
            )
            if entry.get("images_imported"):
                line += _(_(", {n} image(s) attachée(s)")).format(
                    n=len(entry['images_imported'])
                )
            summary.append(line)
            if entry["needs_manual"]:
                summary.append(
                    _(_("      ⚠ {n} nom(s) en conflit :")).format(
                        n=len(entry['needs_manual'])
                    )
                )
                for item in entry["needs_manual"][:6]:
                    summary.append(f"      – {item['file']} ({item['reason']})")
                if len(entry["needs_manual"]) > 6:
                    summary.append(f"      – … et {len(entry['needs_manual']) - 6} autres")
            if entry["unrecognized"]:
                summary.append(
                    f"      ⚠ format non reconnu : "
                    f"{', '.join(entry['unrecognized'][:3])}"
                    + ("…" if len(entry["unrecognized"]) > 3 else "")
                )
        QMessageBox.information(
            self, _("Import par type de donnée"), "\n".join(summary) or _("Rien à faire.")
        )
        # Newly imported measurements must reach the analysis windows.
        self.refresh_zone_tree()
        self.schedule_analysis_refresh()
        self.zone_panel.refresh_measurements()
        self.zone_panel.images_block.refresh_images()
        self.measures_panel.images_block.refresh_images()
        self.statusBar().showMessage(_("Import par type terminé — pensez à enregistrer le panneau."))

    def on_measurement_added(self, measurement_id: str) -> None:
        self.refresh_zone_tree()
        self.zone_panel.refresh_measurements()
        self.schedule_analysis_refresh()
        self.statusBar().showMessage(
            _(_("Mesure ajoutée ({measurement_id})")).format(measurement_id=measurement_id)
        )

    def on_measurement_removed(self, measurement_id: str) -> None:
        self.viewer.highlight_point(None)
        self.refresh_zone_tree()
        self.zone_panel.refresh_measurements()
        self.schedule_analysis_refresh()
        self.statusBar().showMessage(
            _(_("Mesure supprimée ({measurement_id}). Pensez à enregistrer le panneau.")).format(
                measurement_id=measurement_id)
        )

    def on_measurement_changed(self, measurement_id: str) -> None:
        self.refresh_zone_tree()
        self.zone_panel.refresh_measurements()
        self.schedule_analysis_refresh()

    # ---------- tools & display ----------

    def _fix_docks(self) -> None:
        for dock in (
            self.panel_dock,
            self.viewer_dock,
            self.properties_dock,
            self.measures_dock,
        ):
            dock.setFloating(False)
            if not dock.toggleViewAction().isChecked():
                dock.toggleViewAction().setChecked(True)
            dock.show()
        self.statusBar().showMessage(_(_('Panneaux arrimés à la fenêtre.')))

    def delete_selected_zone(self) -> None:
        if self.panel is None:
            QMessageBox.information(self, _(_('Aucun panneau')), _(_("Créez ou ouvrez d'abord un panneau.")))
            return
        item = self.zone_tree.currentItem()
        zone_id = item.data(0, Qt.UserRole) if item is not None else None
        if not isinstance(zone_id, str) or not zone_id:
            QMessageBox.information(
                self, _("Aucune zone"), _("Sélectionnez d'abord une zone dans l'arbre.")
            )
            return
        context = self._context_for_zone(zone_id)
        if context is None:
            return
        self._activate(context)
        zone = self.panel.zone(zone_id)
        if zone is None:
            return
        count = sum(1 for m in self.panel.measurements if m.zone_id == zone_id)
        answer = QMessageBox.question(
            self, _(_("Supprimer la zone")),
            _("Supprimer « {name} » ({zone_id})\n"
              "et ses {count} mesure(s) associée(s) ?").format(
                name=zone.name, zone_id=zone_id, count=count
            ),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._do_delete_zone(zone_id)

    def _do_delete_zone(self, zone_id: str) -> None:
        removed = panel_service.remove_zone(self.panel, zone_id)
        if self.zone_panel.current_zone_id() == zone_id:
            self.zone_panel.set_zone(None)
        if self.measures_panel.current_zone_id() == zone_id:
            self.measures_panel.set_zone(None)
        self.refresh_zone_tree()
        self.refresh_overlays()
        self.viewer.highlight_zone(None)
        self.statusBar().showMessage(
            _(_("Zone supprimée ({zone_id}) avec ses mesures ({removed}).")).format(
                zone_id=zone_id, removed=removed)
            + _(_(" Pensez à enregistrer le panneau."))
        )

    def relocate_all(self) -> None:
        if self.panel is None:
            return
        search = [str(self.panel_dir)] if self.panel_dir else []
        extra = QFileDialog.getExistingDirectory(
            self, _(_('Dossier supplémentaire où chercher (optionnel)'))
        )
        if extra:
            search.append(extra)
        report = file_integrity.relocation_report(self.panel, self.panel_dir or ".", search)
        # Remember the aux directory the user pointed out: every future
        # file resolution (spectra, photos, images, data roots) searches
        # there too, at this session and in the next ones.
        if extra:
            panel_service.remember_search_dir(self.panel, extra)
        self.zone_panel.refresh_measurements()
        self.zone_panel.images_block.refresh_images()
        self.measures_panel.images_block.refresh_images()
        # Reload the photo/zones now that the files are found again: the
        # recovered panel is immediately usable (zones drawn, points,
        # analysis windows), not only listed.
        main_photo = next(
            (p for p in self.panel.photos if p.id == self.panel.main_photo_id),
            self.panel.photos[0] if self.panel.photos else None,
        )
        self.current_photo_id = main_photo.id if main_photo else None
        if main_photo:
            self._load_photo_display(self._active, main_photo)
        self.refresh_zone_tree()
        self.schedule_analysis_refresh()
        # Persist the recovered paths right away: without saving, the next
        # session would restart from the stale recorded locations and ask
        # for a relocation again.
        saved_note = ""
        if self.panel_dir is not None:
            try:
                panel_repository.save(
                    self.panel, self.panel_dir / f"{self.panel.name}.panel.json"
                )
                saved_note = _(
                    _("\n\nLes nouveaux emplacements ont été enregistrés.")
                )
            except Exception as error:
                saved_note = _(
                    "\n\n⚠ Enregistrement impossible : {error}\n"
                    "Faites Fichier → Enregistrer pour conserver "
                    "les nouveaux emplacements."
                ).format(error=error)
            self._update_title()
        QMessageBox.information(
            self, "Relocalisation", self._relocation_summary(report) + saved_note
        )
        self.statusBar().showMessage(
            _("Relocalisation : {resolved} fichiers résolus, "
              "{missing} introuvables, {changed} modifiés.").format(
                resolved=len(report['resolved']),
                missing=len(report['needs_relocation']),
                changed=len(report['changed']),
            )
        )

    _MAX_REPORT_ITEMS = 8

    @classmethod
    def _report_lines(cls, details) -> list[str]:
        """One explicit line per file, capped to keep the dialog readable."""
        lines = []
        for detail in details[: cls._MAX_REPORT_ITEMS]:
            line = f"— {detail.get('description') or detail['owner']}"
            if detail.get("path"):
                line += f"\n        → {detail['path']}"
            lines.append(line)
        if len(details) > cls._MAX_REPORT_ITEMS:
            lines.append(
                _(_("… et {n} autre(s)")).format(
                    n=len(details) - cls._MAX_REPORT_ITEMS
                )
            )
        return lines

    @classmethod
    def _relocation_summary(cls, report: dict) -> str:
        """Explicit per-file report: what was found, where, and what can
        still not be located."""
        details = report.get("details", [])
        moved = [d for d in details if d["state"] == "resolved" and d.get("relocated")]
        inplace = [d for d in details if d["state"] == "resolved" and not d.get("relocated")]
        missing = [d for d in details if d["state"] == "needs_relocation"]
        changed = [d for d in details if d["state"] == "changed"]
        parts = []
        if moved:
            parts.append(
                _(_("✔ Déplacés et retrouvés ({n}) :\n")).format(n=len(moved))
                + "\n".join(cls._report_lines(moved))
            )
        if inplace:
            parts.append(
                _(_("✔ Restés à leur place ({n}) :\n")).format(n=len(inplace))
                + "\n".join(cls._report_lines(inplace))
            )
        if changed:
            parts.append(
                _("⚠ Modifiés depuis l'enrôlement ({n}) — non "
                  "ré-attachés, le contenu ne correspond plus à l'empreinte "
                  "SHA-256 :\n").format(n=len(changed))
                + "\n".join(cls._report_lines(changed))
            )
        if missing:
            parts.append(
                _("✖ Introuvables ({n}) — relancez la relocalisation "
                  "en indiquant le dossier de destination du déplacement :\n"
                  ).format(n=len(missing))
                + "\n".join(cls._report_lines(missing))
            )
        if not parts:
            return _("Aucun fichier référencé dans ce panneau.")
        return "\n\n".join(parts)


def main() -> int:
    # Required by QtWebEngine (analysis windows): must be set before the
    # QApplication is created.
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)
    # QWebEngineView inside a dock window can end with a blank chart after
    # docking/undocking ("Compositor returned null texture") and blank
    # charts when redrawing after the "no data" mode. Full --disable-gpu
    # turned out to make it WORSE on some Windows GPU drivers: the
    # SwiftShader fallback then fails fatally at "create shared context
    # for virtualization". Disabling only GPU COMPOSITING removes the
    # flaky compositor path while keeping the rasterizer (negligible
    # cost for 2D spectra, big win on stability). Keep a user-provided
    # value intact.
    os.environ.setdefault(
        "QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu-compositing"
    )
    app = QApplication(sys.argv)
    app.setApplicationName("ArtworkReport")
    # Choose the language before the main window is built: the saved
    # choice wins, otherwise the OS locale decides (fr -> French,
    # anything else -> English).
    apply_startup_language()
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
