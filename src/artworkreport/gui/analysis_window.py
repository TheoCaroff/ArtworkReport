"""Floating analysis windows (XRF, OAS, Raman), one per analysis type.

Each window is a dockable, floating-by-default QDockWidget, hidden at
startup and toggled from the "Affichage" menu. Its center is a
QWebEngineView rendering the shared Plotly engine
(``plots/js/artworkreport_spectra.js``) with the payload built by
``plots/payload.py`` -- the exact same couple (payload, engine) that the
future self-contained HTML export will use.

Python owns the data and the options state (the buttons of this window);
JavaScript performs every display computation. A refresh therefore never
rebuilds widgets: new payload/options dicts are pushed as JSON.
The QWebEngineView is created lazily (first show) so the windows can be
instantiated offscreen (CI) without a Chromium context.
"""

from __future__ import annotations

import importlib.util
import json
import time

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from artworkreport.plots import resources
from artworkreport.plots.payload import engine_labels
from artworkreport.plots.payload import engine_labels
from artworkreport.i18n import _

# QtWebEngine ships in PySide6-WebEngine (part of the gui extra; it left
# PySide6-Addons when PySide6 6.12 was released). Its
# module is only imported lazily, when a web view is actually created:
# importing it eagerly spawns Chromium machinery that can crash teardown
# in headless/offscreen runs and slows down every process start.
try:
    WEBENGINE_AVAILABLE = importlib.util.find_spec(
        "PySide6.QtWebEngineWidgets"
    ) is not None
except (ImportError, ModuleNotFoundError):  # pragma: no cover
    WEBENGINE_AVAILABLE = False

NORMALIZE_MODES = [
    (_(_('Aucune')), "none"),
    (_(_('Aire totale')), "area"),
    (_(_('Soustraire le minimum')), "min"),
    (_(_('Maximum = 1')), "max"),
    ("Min soustrait, max = 1", "min_max"),
]


# Built lazily (needs the QtWebEngineCore module, imported like the view
# itself: Chromium machinery must stay out of offscreen test runs).
_SELECTION_PAGE_CLASS: type | None = None

# Prefix of the console-based JS -> Python selection channel: the shared
# Plotly engine logs "__AR_SELECT__<measurement id>|<zone id>" when the
# user clicks a curve. Unlike a navigation to a custom scheme, a console
# message does NOT touch the page's navigation state: no repaint, no
# flicker on the graph at each click.
_SELECTION_TAG = "__AR_SELECT__"


def _parse_selection_payload(message: str) -> tuple[str, str] | None:
    """Decode a console selection message into (measurement id, zone id)."""
    if not message.startswith(_SELECTION_TAG):
        return None
    measurement_id, _, zone_id = message[len(_SELECTION_TAG):].partition("|")
    if not measurement_id:
        return None
    return measurement_id, zone_id


def _selection_page_class() -> type:
    """Build (once) a QWebEnginePage subclass decoding the selection channel.

    This gives the embedded page a JS -> Python channel without QWebChannel
    (not shipped in PySide6-Essentials): the shared Plotly engine turns a
    click on a curve into ``console.log("__AR_SELECT__...")`` which the
    custom page decodes. Because the mechanism lives in the page's own
    JavaScript, it survives every view rebuild triggered by the dock
    transitions.
    """
    global _SELECTION_PAGE_CLASS
    if _SELECTION_PAGE_CLASS is not None:
        return _SELECTION_PAGE_CLASS
    from PySide6.QtWebEngineCore import QWebEnginePage

    class _SelectionPage(QWebEnginePage):
        # (measurement id, zone id) of the curve the user clicked.
        selection_requested = Signal(str, str)

        def javaScriptConsoleMessage(self, level, message, line_number, source_id):  # noqa: N802
            payload = _parse_selection_payload(message)
            if payload is not None:
                self.selection_requested.emit(payload[0], payload[1])

    _SELECTION_PAGE_CLASS = _SelectionPage
    return _SELECTION_PAGE_CLASS


def _page_html() -> str:
    """Self-contained page: plotly.js + the shared engine, all embedded."""
    plotly = resources.plotly_js_source() if WEBENGINE_AVAILABLE else ""
    engine = resources.engine_js_source()
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<style>"
        "html,body{margin:0;padding:0;height:100%;background:#fff;}"
        "#chart{width:100%;height:100%;}"
        ".ar-empty{margin:2em;font-family:sans-serif;color:#666;}"
        "</style>"
        f"<script>{plotly}</script>"
        f"<script>{engine}</script>"
        "</head><body><div id='chart'></div></body></html>"
    )


class _ModeButtonGroup:
    """A small set of exclusive checkable buttons (x axis, y mode, ...)."""

    def __init__(self, buttons: dict[str, QPushButton]):
        self.buttons = buttons  # mode key -> button
        for button in self.buttons.values():
            button.setCheckable(True)

    def set_checked(self, mode: str) -> None:
        for key, button in self.buttons.items():
            button.setChecked(key == mode)


class AnalysisWindowBase(QDockWidget):
    """Common behaviour of the three analysis windows."""

    status_message = Signal(str)
    # emitted when the window becomes visible again (deferred refresh)
    refresh_requested = Signal(str)  # analysis key
    # (measurement id, zone id): the user clicked a curve in the Plotly
    # graph (plotly_click -> tagged console message decoded by the page).
    curve_clicked = Signal(str, str)

    DEFAULT_OPTIONS: dict = {"x_mode": "native"}

    def __init__(self, title: str, parent=None, options: dict | None = None):
        super().__init__(title, parent)
        self.analysis_key = "generic"
        self._payload: dict | None = None
        self._page_loaded = False
        self._page_retries = 0
        self._last_render_reload = 0.0
        self._view = None
        # Dock swap: the view being replaced, kept visible (last frame)
        # until the fresh page has loaded.
        self._pending_swap = None
        self._options = dict(options if options is not None else self.DEFAULT_OPTIONS)
        # Axis titles of the shared JS engine, in the current language
        # (the language is applied at the next startup, so building the
        # map once here is enough).
        self._options.setdefault("labels", engine_labels())
        # Axis titles of the shared JS engine, in the current language
        # (the language is applied at the next startup, so building the
        # map once here is enough).
        self._options.setdefault("labels", engine_labels())
        self._mode_buttons: dict[str, _ModeButtonGroup] = {}
        self._usable_axes: list[str] = []
        self._usable_y_modes: list[str] = []
        # Docking/undocking reparents the dock widget and can leave the
        # embedded web view with a blank buffer ("Compositor returned null
        # texture"): nudge the view (hide/show/repaint) after any dock
        # geometry change.
        self.topLevelChanged.connect(self._on_dock_geometry_changed)
        self.dockLocationChanged.connect(self._on_dock_location_changed)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        # Raw / processed toggle (common to every analysis window).
        self.raw_button = QPushButton(_("Données traitées"))
        self.raw_button.setCheckable(True)
        self.raw_button.setToolTip(
            _("Coché : données brutes ; décoché : données traitées ou interprétées.")
        )
        self.raw_button.toggled.connect(self._on_raw_toggled)
        layout.addWidget(self.raw_button)

        # Window-specific controls (unit buttons, rainbow toggle, ...).
        self._build_specific_controls(layout)

        # Normalisation (common): mode + optional bounds on the x axis.
        norm_row = QHBoxLayout()
        norm_row.addWidget(QLabel(_(_('Normalisation :'))))
        self.normalize_combo = QComboBox()
        for text, _mode in NORMALIZE_MODES:
            self.normalize_combo.addItem(text)
        self.normalize_combo.currentIndexChanged.connect(self._on_normalize_changed)
        norm_row.addWidget(self.normalize_combo)
        # Legend visibility, common to every analysis window.
        self.legend_checkbox = QCheckBox(_(_('Légende')))
        self.legend_checkbox.setChecked(True)
        self.legend_checkbox.setToolTip(_("Afficher/masquer la légende Plotly."))
        self.legend_checkbox.toggled.connect(
            lambda checked: self.set_options(legend=bool(checked))
        )
        norm_row.addWidget(self.legend_checkbox)
        norm_row.addStretch(1)
        norm_row.addWidget(QLabel("Bornes pour la normalisation :"))
        self.bounds_min_edit = QLineEdit()
        self.bounds_min_edit.setPlaceholderText("min")
        self.bounds_min_edit.setMaximumWidth(90)
        self.bounds_max_edit = QLineEdit()
        self.bounds_max_edit.setPlaceholderText("max")
        self.bounds_max_edit.setMaximumWidth(90)
        for edit in (self.bounds_min_edit, self.bounds_max_edit):
            norm_row.addWidget(edit)
            edit.editingFinished.connect(self._on_bounds_changed)
        layout.addLayout(norm_row)

        # Placement of the web view. No placeholder when WebEngine is
        # available: an empty QLabel left in the layout shows up as a
        # forced blank band between the controls and the chart.
        self._webhost_index = layout.count()
        self._web_placeholder = None
        if not WEBENGINE_AVAILABLE:
            self._web_placeholder = QLabel(
                "Moteur d'affichage indisponible : installez PySide6-WebEngine\n"
                "(pip install -e \".[gui]\")."
            )
            layout.addWidget(self._web_placeholder)
        self.setWidget(content)

    # ---------- subclass hooks ----------

    def _build_specific_controls(self, layout) -> None:
        return None

    def _add_mode_buttons(self, group: str,
                          buttons: dict[str, QPushButton]) -> None:
        """Register an exclusive button group and align it on options."""
        group_widget = _ModeButtonGroup(buttons)
        self._mode_buttons[group] = group_widget
        group_widget.set_checked(self._options.get(group, next(iter(buttons))))

    # ---------- option handling ----------

    def options(self) -> dict:
        return dict(self._options)

    def set_options(self, **changes) -> None:
        self._options.update(changes)
        self._push_options()

    def _choose_mode(self, group: str, mode: str) -> None:
        """Update the option and realign the button states."""
        self._mode_buttons[group].set_checked(mode)
        self.set_options(**{group: mode})

    def _on_x_mode_chosen(self, mode: str) -> None:
        if mode not in self._usable_axes and self._usable_axes:
            # stale button (capability lost after a payload refresh)
            self._mode_buttons["x_mode"].set_checked(self._options.get("x_mode") or "")
            return
        self._choose_mode("x_mode", mode)

    def _on_y_mode_chosen(self, mode: str) -> None:
        if mode not in self._usable_y_modes and self._usable_y_modes:
            self._mode_buttons["y_mode"].set_checked(self._options.get("y_mode") or "")
            return
        self._choose_mode("y_mode", mode)

    def _on_raw_toggled(self, checked: bool) -> None:
        self.raw_button.setText(_("Données brutes") if checked else _("Données traitées"))
        self.set_options(show_raw=bool(checked))
        # Rebuild the payload too: the mode switch must reflect every
        # measurement attached since the window was fed, in both senses
        # (raw data added -> raw mode shows it, and back).
        self.refresh_requested.emit(self.analysis_key)

    def _on_rainbow_toggled(self, checked: bool) -> None:
        self.set_options(rainbow=bool(checked))

    def _wavelength_groups(self) -> list[float]:
        groups: list[float] = []
        for series in (self._payload or {}).get("series", []):
            value = series.get("wavelength_a")
            if value is not None and value not in groups:
                groups.append(float(value))
        return sorted(groups)

    def _sync_wavelength_combo(self) -> None:
        combo = getattr(self, "wavelength_combo", None)
        if combo is None:
            return
        selected = self._options.get("wavelength_filter")
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(_(_("Toutes")), None)
        for value in self._wavelength_groups():
            anodes = {
                series.get("tube_anode") or ""
                for series in (self._payload or {}).get("series", [])
                if series.get("wavelength_a") == value
            }
            label = f"{value:.4f} \u00c5"
            if anodes and anodes != {""}:
                label += f" ({'/'.join(sorted(anodes))})"
            combo.addItem(label, value)
        if selected is not None:
            index = combo.findData(float(selected))
            if index >= 0:
                combo.setCurrentIndex(index)
        combo.setEnabled(combo.count() > 1)
        combo.blockSignals(False)

    def _on_wavelength_group_changed(self, index: int) -> None:
        combo = self.wavelength_combo
        value = combo.itemData(index)
        self.set_options(
            wavelength_filter=None if value is None else float(value)
        )


    def _on_normalize_changed(self, index: int) -> None:
        mode = NORMALIZE_MODES[index][1] if 0 <= index < len(NORMALIZE_MODES) else "none"
        self.set_options(normalize=mode)

    def _on_bounds_changed(self) -> None:
        try:
            bounds = [
                self._parse_bound(self.bounds_min_edit.text()),
                self._parse_bound(self.bounds_max_edit.text()),
            ]
        except ValueError:
            self.status_message.emit(
                _("Bornes de normalisation invalides : elles sont ignorées.")
            )
            return
        self.set_options(norm_bounds=bounds)

    def _parse_bound(self, text: str):
        text = text.strip()
        if not text:
            return None
        value = float(text.replace(",", "."))
        if value != value:  # NaN guard
            raise ValueError("borne invalide")
        return value

    # ---------- payload ----------

    def set_payload(self, payload: dict) -> None:
        """Give the engine a new payload (data re-read) and keep options."""
        self._payload = payload or {"series": []}
        self._sync_wavelength_combo()
        self.refresh_capabilities()
        if self._view is not None and self._page_loaded:
            self._render_payload()

    def _has_data_payload(self) -> bool:
        return bool((self._payload or {}).get("series"))

    def refresh_capabilities(self) -> None:
        """Enable the mode buttons offered by the series actually loaded.

        Modes are the UNION of what the loaded series offer (payload
        order, deduplicated): one raw-counts series must not grey out a
        conversion the other loaded series support — the JS engine simply
        falls back to the native ordinate for the series that cannot
        convert. The union also keeps the buttons stable across the
        raw/processed toggle, which only changes what JS displays.
        """
        axes: list[str] = []
        y_modes: list[str] = []
        for series in (self._payload or {}).get("series", []):
            if not series.get("ok"):
                continue
            opts = series.get("options", {})
            for mode in opts.get("axes") or []:
                if mode not in axes:
                    axes.append(mode)
            for mode in opts.get("y_modes") or []:
                if mode not in y_modes:
                    y_modes.append(mode)
        self._usable_axes = axes
        self._usable_y_modes = y_modes
        # Fall back to the first offered axis when the current one is gone.
        current = self._options.get("x_mode")
        if self._usable_axes and current not in self._usable_axes:
            fallback = self._usable_axes[0]
            self._options["x_mode"] = fallback
            if "x_mode" in self._mode_buttons:
                self._mode_buttons["x_mode"].set_checked(fallback)
        current_y = self._options.get("y_mode", "native")
        if self._usable_y_modes and current_y != "native" and current_y not in self._usable_y_modes:
            self._options["y_mode"] = "native"
            if "y_mode" in self._mode_buttons:
                self._mode_buttons["y_mode"].set_checked(self._usable_y_modes[0])
        self._apply_enabled_states()

    def _apply_enabled_states(self) -> None:
        for group, usable in (
            ("x_mode", self._usable_axes),
            ("y_mode", self._usable_y_modes),
        ):
            buttons = self._mode_buttons.get(group)
            if buttons is None:
                continue
            for mode, button in buttons.buttons.items():
                button.setEnabled(mode in usable)

    # ---------- web view ----------

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        if WEBENGINE_AVAILABLE and self._view is None:
            # The Chromium context is heavy: create the view after the
            # window is actually shown.
            QTimer.singleShot(0, self._ensure_view)
        # Always re-request a payload when the window becomes visible:
        # measurements may have been attached, imported or removed while
        # the window was hidden (a stale payload would show nothing in
        # the mode whose data arrived later).
        self.refresh_requested.emit(self.analysis_key)

    def _ensure_view(self) -> None:
        if not WEBENGINE_AVAILABLE or self._view is not None:
            return
        if not self.isVisible():
            # A deferred singleShot() from a previous show could still be
            # pending while the window is hidden again: creating a Chromium
            # context for a hidden window is useless (and unsafe in tests).
            return
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except ImportError as exc:  # graceful fallback: the app stays usable
            globals()["WEBENGINE_AVAILABLE"] = False
            self._show_unavailable_notice(
                f"Moteur d'affichage indisponible : installez PySide6-WebEngine\n"
                f"(pip install -e \".[gui]\"). ({exc})"
            )
            return
        if QWebEngineView is None:  # pragma: no cover
            self._show_unavailable_notice(
                "Moteur d'affichage indisponible : installez PySide6-WebEngine\n"
                "(pip install -e \".[gui]\")."
            )
            return
        self._view = QWebEngineView(self)
        # Custom page: decodes the tagged console message emitted by the
        # Plotly engine when the user clicks a curve (curve_clicked),
        # without QWebChannel and without any navigation (no flicker).
        page = _selection_page_class()(self._view)
        self._view.setPage(page)
        page.selection_requested.connect(self.curve_clicked)
        self._view.page().loadFinished.connect(self._on_page_loaded)
        if self._pending_swap is not None:
            # Dock transition: keep the previous view (its last frame) on
            # screen until this fresh page has loaded -> no white flash.
            self._view.hide()
        # setHtml() truncates beyond ~2 MB (data URL conversion) while the
        # embedded plotly.js alone is ~3.5 MB: load from a cached local
        # file instead (no limit, no Internet needed either).
        self._view.load(QUrl.fromLocalFile(resources.page_html_cache(_page_html())))
        self._insert_chart_widget(self._view)

    def _insert_chart_widget(self, widget) -> None:
        """Insert the chart host at the reserved position, stretch = 1.

        The stretch is essential: without it Qt splits the leftover
        vertical space EQUALLY between the control rows and the chart
        (rows with Preferred-size labels are stretchable), spreading the
        controls apart with tall blank bands and leaving only a small
        chart. With the stretch the chart widget absorbs everything.
        Factored out so tests can exercise the layout with a plain widget
        (never with a live QWebEngineView: Chromium must not run in the
        test suite, it segfaults the process at teardown).
        """
        self.widget().layout().insertWidget(self._webhost_index, widget, 1)

    # ---------- dock lifetime (web view repaint) ----------

    def _on_dock_geometry_changed(self, floating: bool) -> None:
        if floating:
            self._schedule_view_nudge()
        else:
            # Docked: the simple hide/show nudge proved insufficient on
            # Windows (chart stays black although the page and renderer
            # are alive) - the native window of the view does not survive
            # the re-parenting. Rebuild the whole view in the new place.
            QTimer.singleShot(0, self._rebuild_view)

    def _on_dock_location_changed(self, area) -> None:
        QTimer.singleShot(0, self._rebuild_view)

    def _schedule_view_nudge(self) -> None:
        if self._view is None:
            return
        # Deferred: the dock layout has not settled at signal time. A
        # second, delayed pass gives the compositor another chance once
        # the docking animation/layout has really finished: a single
        # immediate nudge still left a blank chart when docking, while
        # undocking (which nudges again on its own events) restored it.
        QTimer.singleShot(0, self._nudge_view)
        QTimer.singleShot(150, self._nudge_view)

    def _rebuild_view(self) -> None:
        """Rebuild the web view from scratch (dock transitions).

        Re-parenting a QWebEngineView between a floating dock and a docked
        area breaks its native window on some Windows GPU/driver setups:
        the chart stays black even though the Chromium renderer itself is
        healthy (the page answers probes, undocking restores the chart).
        Nudging and reloading do not fix the presentation layer, so replace
        the widget entirely: a fresh view, page reloaded from the local
        cache, payload and options re-rendered on load (deterministic,
        no reliance on Chromium's re-parenting behaviour).

        The replacement keeps the old view DISPLAYING its last frame while
        the fresh page loads in a second, still hidden view (_ensure_view
        hides it when a swap is pending). The widgets are exchanged only
        in _on_page_loaded, once the new page is ready. No snapshot
        overlay here on purpose: a QLabel carrying the last chart frame
        inflates the floating window's size hint -- at dock time the
        window visibly blew up to full screen before docking.
        """
        if self._view is None or not self.isVisible():
            return
        if self._pending_swap is not None:
            # A swap is already under way: its loadFinished will finish
            # it (topLevelChanged and dockLocationChanged can both fire
            # for one docking gesture).
            return
        old_view = self._view
        self._view = None
        self._page_loaded = False
        self._pending_swap = old_view
        self._ensure_view()

    def _finish_view_swap(self) -> None:
        """Exchange the old view with the freshly loaded one (dock swap)."""
        old_view, self._pending_swap = self._pending_swap, None
        if self._view is None:
            return
        self._view.show()
        if old_view is None:
            return
        old_view.hide()
        old_view.setParent(None)  # detach from the layout immediately
        old_view.deleteLater()

    def _nudge_view(self) -> None:
        """Force the embedded page to rebuild its rendering buffer.

        After a dock -> floating (or floating -> dock) transition the web
        view keeps a stale (sometimes null) texture. Hiding and re-showing
        the view -- then repainting -- re-creates that buffer.
        """
        if self._view is None or not self.isVisible():
            return
        self._view.hide()
        QApplication.processEvents()
        self._view.show()
        self._view.update()
        # Verify the page still shows its graph: docking has been seen
        # killing the Chromium renderer (fatal "create shared context"+
        # blank chart, up until the window is undocked). A reload restarts
        # the renderer; _on_page_loaded then re-renders the payload.
        # A DEAD renderer never answers the probe: a QTimer watchdog
        # reloads anyway when the probe stays unanswered.
        self._probe_answered = False
        self._view.page().runJavaScript(
            "var el = document.getElementById('chart');"
            "el ? el.childElementCount : null",
            self._check_render_integrity,
        )
        QTimer.singleShot(600, self._reload_if_probe_unanswered)

    def _check_render_integrity(self, count) -> None:
        """Reload the engine page when its graph content was lost.

        A dead renderer answers None; an empty #chart (graph vanished but
        the page lives) answers 0. Both mean the user stares at a blank
        chart: reload once per second at most (throttled), everything is
        pushed again by _on_page_loaded -> _render_payload.
        """
        self._probe_answered = True
        if self._view is None or not self.isVisible():
            return
        if isinstance(count, int) and count > 0:
            return  # healthy: the graph (or the empty-mode notice) is there
        now = time.monotonic()
        if now - self._last_render_reload < 1.0:
            return  # throttle: never reload in a loop
        self._last_render_reload = now
        self._view.reload()

    def _reload_if_probe_unanswered(self) -> None:
        """Reload when the render probe never came back (dead renderer).

        runJavaScript() silently never calls its callback once the Chromium
        renderer is gone, so "content lost" must also be detected from the
        Python side: unanswered probe after 600 ms -> reload (throttled).
        """
        if self._probe_answered:
            return
        if self._view is None or not self.isVisible():
            return
        now = time.monotonic()
        if now - self._last_render_reload < 1.0:
            return
        self._last_render_reload = now
        self._view.reload()

    def _show_unavailable_notice(self, text: str) -> None:
        """Display the WebEngine-missing message, with a host if needed.

        When WebEngine is unavailable at import time no placeholder is
        created (it would show up as a forced blank band): create one
        lazily so the error message still has somewhere to live.
        """
        layout = self.widget().layout()
        if self._web_placeholder is None:
            self._web_placeholder = QLabel()
            layout.addWidget(self._web_placeholder)
        self._web_placeholder.setText(text)

    def _on_page_loaded(self, ok: bool) -> None:
        if ok:
            self._page_loaded = True
            self._page_retries = 0
            if self._pending_swap is not None:
                # Dock transition: the fresh page is ready, exchange the
                # widgets NOW (the old view kept its last frame visible
                # until here -- no white flash while docking).
                self._finish_view_swap()
            if self._payload is not None:
                self._render_payload()
            return
        # The engine page failed to load (e.g. the cached HTML file was
        # wiped from the temp directory between two window opens, or the
        # Chromium renderer could not start). Silently ignoring it leaves
        # the window permanently blank with no explanation. Rebuild the
        # page from scratch and retry once, then say so in plain text.
        if self._view is not None and self._page_retries < 1:
            self._page_retries += 1
            self._view.load(QUrl.fromLocalFile(resources.page_html_cache(_page_html())))
            return
        # Final failure: retire the old view as well (a pending swap must
        # never leave a stale widget connected to the layout).
        self._finish_view_swap()
        self._show_unavailable_notice(
            "Chargement du moteur d'affichage impossible (page interne) : "
            "relancez l'application."
        )

    def _render_payload(self) -> None:
        if not self._page_loaded:
            return
        payload = json.dumps(self._payload or {})
        options = json.dumps(self._options)
        script = (
            f"window.__payload = {payload}; window.__opts = Object.assign("
            f"window.__opts || {{}}, {options});"
            "ArtworkReportSpectra.render("
            "document.getElementById('chart'), window.__payload, window.__opts);"
        )
        self._view.page().runJavaScript(script)

    def _push_options(self) -> None:
        if self._view is None or not self._page_loaded:
            return  # options kept locally; applied at next payload/render
        options = json.dumps(self._options)
        script = (
            f"window.__opts = Object.assign(window.__opts || {{}}, {options});"
            "ArtworkReportSpectra.update("
            "document.getElementById('chart'), window.__opts);"
        )
        self._view.page().runJavaScript(script)




_X_BUTTON_TEXT = {
    "nm": "nm",
    "cm^-1": "cm\u207b\u00b9",
    "eV": "eV",
    "keV": "keV",
    "canal": None,  # translated at build time (Canal)
}

class AnalysisWindow(AnalysisWindowBase):
    """Analysis window driven by a declarative AnalysisFamily.

    The unit buttons (x axis, ordinate) are generated from the family
    declaration; the optional controls (absorbed-colours rainbow,
    per-measurement excitation note) follow the family features. No
    analysis method is hard-coded anywhere anymore.
    """

    def __init__(self, family, parent=None):
        self.family = family
        super().__init__(
            _(_(family.label)), parent, self._options_from_family(family)
        )
        self.analysis_key = family.id

    @staticmethod
    def _options_from_family(family) -> dict:
        options = {
            "x_mode": family.default_x,
            "y_mode": family.default_y,
            "show_raw": False,
            "legend": True,
            "normalize": "none",
            "norm_bounds": None,
            "rainbow": bool(family.features.get("rainbow")),
        }
        if family.features.get("excitation"):
            options["excitation_nm"] = None  # None = each series keeps its own
        return options

    def _mode_label(self, mode: str) -> str:
        if mode == "canal":
            return _("Canal")
        if mode == "absorbance":
            return _("Absorbance")
        if mode == "transmittance":
            return _("Transmittance")
        return _X_BUTTON_TEXT.get(mode, mode)

    def _build_specific_controls(self, layout) -> None:
        family = self.family
        y_modes = [mode for mode in family.y_modes if mode != "native"]
        if y_modes:
            y_row = QHBoxLayout()
            y_row.addWidget(QLabel(_("Ordonn\u00e9e :")))
            y_buttons = {}
            for mode in y_modes:
                button = QPushButton(self._mode_label(mode))
                y_row.addWidget(button)
                y_buttons[mode] = button
            y_row.addStretch(1)
            layout.addLayout(y_row)
            for mode, button in y_buttons.items():
                button.clicked.connect(
                    lambda _checked=False, m=mode: self._on_y_mode_chosen(m)
                )
            self._add_mode_buttons("y_mode", y_buttons)

        x_row = QHBoxLayout()
        x_row.addWidget(QLabel(_("Axe X :")))
        x_buttons = {}
        for mode in family.x_modes:
            if mode == "native":
                continue
            button = QPushButton(self._mode_label(mode))
            x_row.addWidget(button)
            x_buttons[mode] = button
        x_row.addStretch(1)
        if family.features.get("rainbow"):
            # Rainbow of absorbed colours, next to the x-axis units.
            self.rainbow_checkbox = QCheckBox(_("Couleurs absorb\u00e9es (arc-en-ciel)"))
            self.rainbow_checkbox.setChecked(
                bool(self._options.get("rainbow", False))
            )
            self.rainbow_checkbox.toggled.connect(self._on_rainbow_toggled)
            x_row.addWidget(self.rainbow_checkbox)
        if family.features.get("excitation"):
            x_row.addWidget(QLabel(
                _("\u03bb d'excitation d\u00e9finie par mesure (fen\u00eatre Mesure, 532 nm par d\u00e9faut)")
            ))
        if family.features.get("wavelength_groups"):
            # Tube-wavelength groups (read from the files): in 2theta the
            # window only shows the diffractograms of the chosen group
            # (mixing tubes on one 2theta axis is meaningless); in d all
            # wavelengths compare and the selector stays on "Toutes".
            x_row.addWidget(QLabel(_("\u03bb du tube (\u00c5) :")))
            self.wavelength_combo = QComboBox()
            self.wavelength_combo.addItem(_(_("Toutes")), None)
            self.wavelength_combo.setEnabled(False)
            self.wavelength_combo.currentIndexChanged.connect(
                self._on_wavelength_group_changed
            )
            x_row.addWidget(self.wavelength_combo)
        layout.addLayout(x_row)
        for mode, button in x_buttons.items():
            button.clicked.connect(
                lambda _checked=False, m=mode: self._on_x_mode_chosen(m)
            )
        self._add_mode_buttons("x_mode", x_buttons)
