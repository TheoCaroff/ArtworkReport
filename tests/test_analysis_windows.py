"""Floating analysis windows (XRF / OAS / Raman) + selection rules."""

from __future__ import annotations

import os

import pytest

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter  # noqa: E402
    from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402
except Exception as error:  # missing system libraries or gui extra
    pytest.skip(f"Qt indisponible : {error}", allow_module_level=True)

from artworkreport.gui import analysis_window
from artworkreport.gui.analysis_window import AnalysisWindow, NORMALIZE_MODES
from artworkreport.profile_service import load_builtin_families

_BUILTIN_FAMILIES = load_builtin_families()


def _window(key: str, parent=None):
    """Generic analysis window built from one built-in family declaration."""
    return AnalysisWindow(_BUILTIN_FAMILIES[key], parent)
from artworkreport.gui.main_window import MainWindow  # noqa: E402
from artworkreport.persistence import panel_repository  # noqa: E402
from artworkreport.services import panel_service  # noqa: E402


@pytest.fixture(scope="module")
def app():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(autouse=True)
def dispose_qt_windows(app):
    """Dispose of every top-level widget after each test.

    Signal connections to lambdas/bound methods create reference cycles
    (window -> button -> lambda -> window), so the analysis windows are
    never collected by refcount and would instead be destroyed by the
    cyclic GC at interpreter exit - after Qt (and PySide6) have begun
    finalising - which segfaults the pytest process (observed on both
    ubuntu-latest and windows-latest, offscreen). Deleting them here,
    while Qt is fully alive, keeps the teardown deterministic.
    """
    yield
    for widget in list(app.topLevelWidgets()):
        widget.close()
        widget.deleteLater()
    # processEvents() twice: deleteLater posts a deferred-delete event, and
    # some deferred deletions enqueue other ones (child widgets...).
    app.processEvents()
    app.processEvents()


@pytest.fixture()
def sample_project(tmp_path):
    panel_dir = tmp_path / "projet"
    panel_dir.mkdir()
    image = QImage(120, 90, QImage.Format_RGB32)
    image.fill(0)
    painter = QPainter(image)
    painter.end()
    image.save(str(panel_dir / "photo.png"))
    return panel_dir, panel_dir / "photo.png"


# ---------------------------------------------------------------------------
# Windows creation, menu integration
# ---------------------------------------------------------------------------


def test_analysis_windows_created_hidden_and_floating(app):
    window = MainWindow()
    assert window.analysis_windows == {}  # created lazily, on first use
    for action in window._analysis_actions.values():
        assert not action.isChecked()
        action.setChecked(True)
    # each activation created its floating window, hidden on toggling off
    assert set(window.analysis_windows) == {"xrf", "oas", "raman", "xrd"}
    for analysis in window.analysis_windows.values():
        assert analysis.isFloating()
        action = next(
            a for a in window._analysis_actions.values()
            if a.text() == analysis.windowTitle()
        )
        action.setChecked(False)
        assert analysis.isHidden()


def test_display_menu_offers_the_three_analysis_windows(app):
    window = MainWindow()
    texts = [action.text() for action in window.view_menu.actions()]
    assert "Analyse XRF" in texts
    assert "Analyse OAS" in texts
    assert "Analyse Raman" in texts
    # first section (docks): the photo viewer dock now comes first, then the
    # side panels
    assert texts[0] == window.viewer_dock.windowTitle()
    assert window.panel_dock.windowTitle() in texts


# ---------------------------------------------------------------------------
# Common controls: raw toggle, normalisation, bounds
# ---------------------------------------------------------------------------


def test_dock_transition_nudges_the_web_view(app):
    """Floating <-> docked transitions: undocking re-shows the web view
    (nudge), while docking rebuilds the whole view - re-parenting breaks
    its native window on some Windows GPU drivers (black docked chart).
    """
    window = _window("oas")
    window._view = object()  # pretend the web view exists (guard)
    nudged, rebuilt = [], []
    window._nudge_view = lambda: nudged.append(True)  # noqa: SLF001 (probe)
    window._rebuild_view = lambda: rebuilt.append(True)  # noqa: SLF001
    window.topLevelChanged.emit(True)  # became floating: nudge
    window.topLevelChanged.emit(False)  # became docked: full rebuild
    window.dockLocationChanged.emit(1)  # docked elsewhere: full rebuild
    QApplication.processEvents()
    QApplication.processEvents()
    assert nudged == [True]
    assert len(rebuilt) == 2
    window.close()


def test_chart_widget_absorbs_extra_vertical_space(app):
    """The control rows keep their natural height; the chart widget gets
    all the leftover vertical space (stretch=1 in _insert_chart_widget),
    so no blank bands spread the controls apart when the window is
    taller than its sizeHint. A plain widget stands in for the web view.
    """
    window = _window("raman")
    # Chromium must never run in the test suite: claiming the web view slot
    # makes showEvent's deferred _ensure_view a no-op, and stubbing
    # _nudge_view keeps the dock transition handlers widget-free too.
    window._view = object()
    window._nudge_view = lambda: None
    probe = QLabel("chart")
    window._insert_chart_widget(probe)
    window.setFloating(True)
    window.resize(880, 560)
    window.show()
    QApplication.processEvents()
    layout = window.widget().layout()
    for i in range(layout.count() - 1):  # every row before the chart
        item = layout.itemAt(i)
        if item.layout() is not None:  # control rows (QHBoxLayout)
            extra = item.geometry().height() - item.sizeHint().height()
            assert extra <= 2, f"rangée {i} étirée de {extra}px"
    # The chart receives everything left beyond the natural rows sizes
    # (font metrics vary across platforms, so compare against the actual
    # layout budget rather than a fixed pixel threshold).
    margin = layout.contentsMargins()
    rows = sum(
        layout.itemAt(i).sizeHint().height() for i in range(layout.count() - 1)
    )
    expected = (layout.geometry().height() - margin.top() - margin.bottom()
                - rows - layout.spacing() * (layout.count() - 1))
    probe_h = probe.geometry().height()
    assert probe_h >= expected - 4, f"graphique {probe_h}px, attendu ~{expected}px"


def test_raw_toggle_switches_option(app):
    window = _window("oas")
    assert window.options()["show_raw"] is False
    window.raw_button.setChecked(True)
    assert window.options()["show_raw"] is True
    window.raw_button.setChecked(False)
    assert window.options()["show_raw"] is False


def test_normalization_combo_and_bounds(app):
    window = _window("oas")
    assert window.options()["normalize"] == "none"
    window.normalize_combo.setCurrentIndex(1)  # aire totale
    assert window.options()["normalize"] == "area"
    window.bounds_min_edit.setText("400")
    window.bounds_max_edit.setText("800,5")
    window._on_bounds_changed()
    assert window.options()["norm_bounds"] == [400.0, 800.5]
    window.bounds_min_edit.clear()
    window.bounds_max_edit.clear()
    window._on_bounds_changed()
    assert window.options()["norm_bounds"] == [None, None]
    window.bounds_min_edit.setText("abc")
    window._on_bounds_changed()
    assert window.options()["norm_bounds"] == [None, None]  # unchanged
    # combined mode: minimum subtracted then maximum scaled to 1
    modes = [mode for _text, mode in NORMALIZE_MODES]
    assert "min_max" in modes
    window.normalize_combo.setCurrentIndex(len(modes) - 1)
    assert window.options()["normalize"] == "min_max"


def test_no_forced_blank_space_when_webengine_available(app):
    """No empty placeholder label in the layout when WebEngine is present.

    An always-added QLabel showed up as a forced blank band between the
    controls and the chart; it must only exist as the WebEngine-missing
    message host.
    """
    if not analysis_window.WEBENGINE_AVAILABLE:
        pytest.skip("WebEngine indisponible : le placeholder d'erreur est attendu")
    window = _window("oas")
    layout = window.widget().layout()
    assert window._web_placeholder is None
    # No free widget between the controls and the chart host: an always
    # present empty QLabel was rendered as a forced blank band.
    assert layout.count() == window._webhost_index


# ---------------------------------------------------------------------------
# Per-type mode buttons and capability gating
# ---------------------------------------------------------------------------


def test_oas_default_modes_and_buttons(app):
    window = _window("oas")
    options = window.options()
    assert options["x_mode"] == "nm"
    assert options["y_mode"] == "absorbance"
    assert options["rainbow"] is True  # absorbed colours by default in OAS
    window.rainbow_checkbox.setChecked(False)
    assert window.options()["rainbow"] is False
    window._mode_buttons["x_mode"].buttons["cm^-1"].click()
    assert window.options()["x_mode"] == "cm^-1"
    window._mode_buttons["y_mode"].buttons["transmittance"].click()
    assert window.options()["y_mode"] == "transmittance"


def test_oas_buttons_disabled_when_capability_lost(app):
    window = _window("oas")
    cm_button = window._mode_buttons["x_mode"].buttons["cm^-1"]
    assert cm_button.isEnabled()  # chooseable before any payload
    window.set_payload({
        "series": [{
            "ok": True,
            "options": {"axes": ["nm"], "y_modes": ["counts"], "channels": None},
        }]
    })
    assert not cm_button.isEnabled()
    trans = window._mode_buttons["y_mode"].buttons["transmittance"]
    assert not trans.isEnabled()  # counts ordinates are not convertible
    # capabilities come back when a convertible series is pushed again
    window.set_payload({
        "series": [{
            "ok": True,
            "options": {
                "axes": ["nm", "cm^-1", "eV"],
                "y_modes": ["absorbance", "transmittance"],
                "channels": None,
            },
        }]
    })
    assert cm_button.isEnabled()
    assert trans.isEnabled()


def test_oas_y_toggle_survives_raw_counts_series(app):
    """Regression: a raw-counts OAS series in the payload must not grey
    out the absorbance/transmittance toggle (capabilities are the union
    of the loaded series, not their intersection)."""
    window = _window("oas")
    window.set_payload({
        "series": [
            {
                "ok": True,
                "options": {
                    "axes": ["nm", "cm^-1", "eV"],
                    "y_modes": ["absorbance", "transmittance"],
                    "channels": None,
                },
            },
            {
                "ok": True,
                "options": {"axes": ["nm"], "y_modes": ["counts"],
                            "channels": None},
            },
        ]
    })
    absorbance = window._mode_buttons["y_mode"].buttons["absorbance"]
    transmittance = window._mode_buttons["y_mode"].buttons["transmittance"]
    assert absorbance.isEnabled() and transmittance.isEnabled()


def test_xrf_canal_only_with_calibration(app):
    window = _window("xrf")
    canal = window._mode_buttons["x_mode"].buttons["canal"]
    assert window.options()["x_mode"] == "keV"
    window.set_payload({
        "series": [{
            "ok": True,
            "options": {"axes": ["keV"], "y_modes": ["counts"],
                        "channels": None},
        }]
    })
    assert not canal.isEnabled()
    window.set_payload({
        "series": [{
            "ok": True,
            "options": {
                "axes": ["keV", "canal"],
                "y_modes": ["counts"],
                "channels": {"fallback_index": False, "points": [[0.0, 0.0]]},
            },
        }]
    })
    assert canal.isEnabled()


def test_raman_window_defaults_and_modes(app):
    window = _window("raman")
    assert window.options()["x_mode"] == "cm^-1"
    assert window.options()["excitation_nm"] is None  # per-measurement values
    nm = window._mode_buttons["x_mode"].buttons["nm"]
    nm.click()
    assert window.options()["x_mode"] == "nm"
    window.set_payload({
        "series": [{
            "ok": True,
            "options": {"axes": ["cm^-1", "nm"], "y_modes": ["intensity"],
                        "channels": None},
        }]
    })
    assert nm.isEnabled()
    assert window._mode_buttons["x_mode"].buttons["cm^-1"].isEnabled()


# ---------------------------------------------------------------------------
# Selection rules and payload wiring in the main window
# ---------------------------------------------------------------------------


def _panel_with_photos_and_raman(window, sample_project, sample_dir, tmp_path):
    panel_dir, photo = sample_project
    window.panel = panel_service.create_panel("Cluny_233")
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    window.measures_panel.setup(window.panel, panel_dir, window.factory)
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    zone = panel_service.add_zone(
        window.panel, "CDV_Bleu_A", "Bleu", photo_id=photo_ref.id
    )
    data = tmp_path / "raman-data"
    data.mkdir()
    for name in (
        "CDV_Bleu_A_FE_300mW.txt",
        "CDV_Bleu_A_alteration_FE_300mW_baseline_rubber_normalise_area.csv",
    ):
        (data / name).write_text(
            (sample_dir / name).read_text(encoding="utf-8"), encoding="utf-8"
        )
    factory = window.factory
    panel_service.add_measurement(
        window.panel, data / "CDV_Bleu_A_FE_300mW.txt", zone.id, factory, panel_dir
    )
    panel_service.add_measurement(
        window.panel,
        data / "CDV_Bleu_A_alteration_FE_300mW_baseline_rubber_normalise_area.csv",
        zone.id, factory, panel_dir,
    )
    return zone, data


def test_checked_zone_shows_all_measurements(app, sample_project, sample_dir, tmp_path):
    """Simple rule: a checked zone displays ALL its matching measurements,
    except the ones attached to an unchecked measurement point."""
    window = MainWindow()
    zone, _data = _panel_with_photos_and_raman(
        window, sample_project, sample_dir, tmp_path
    )
    raw = window.panel.measurements[0]
    processed = window.panel.measurements[1]
    # checked zone: everything is displayed (points or not)
    shown = {m.id for m in window._analysis_measurements("raman")}
    assert shown == {raw.id, processed.id}
    # unchecking the point attached to one measurement hides only it
    panel_service.update_measurement(window.panel, processed.id, x=10, y=20)
    panel_service.update_measurement(window.panel, processed.id, visible=False)
    shown = {m.id for m in window._analysis_measurements("raman")}
    assert shown == {raw.id}
    # re-checking the point brings it back
    panel_service.update_measurement(window.panel, processed.id, visible=True)
    shown = {m.id for m in window._analysis_measurements("raman")}
    assert shown == {raw.id, processed.id}
    # other analysis windows: nothing to show
    assert window._analysis_measurements("xrf") == []
    assert window._analysis_measurements("oas") == []


def test_photo_point_click_does_not_change_analysis_display(
    app, sample_project, sample_dir, tmp_path
):
    """Clicking a point on the photo still selects the measurement in the
    panels; the analysis windows stay driven by the tree checkboxes only."""
    window = MainWindow()
    _zone, _data = _panel_with_photos_and_raman(
        window, sample_project, sample_dir, tmp_path
    )
    processed = window.panel.measurements[1]
    panel_service.update_measurement(window.panel, processed.id, x=10, y=20)
    before = [m.id for m in window._analysis_measurements("raman")]
    window.on_measurement_point_clicked(processed.id)
    after = [m.id for m in window._analysis_measurements("raman")]
    assert before == after




def test_selection_rules_hidden_zone_excludes_its_pointless_measurements(
    app, sample_project, sample_dir, tmp_path
):
    window = MainWindow()
    zone, _data = _panel_with_photos_and_raman(
        window, sample_project, sample_dir, tmp_path
    )
    window.viewer.set_zone_visible(zone.id, False)
    assert window._analysis_measurements("raman") == []
    window.viewer.set_zone_visible(zone.id, True)
    assert len(window._analysis_measurements("raman")) == 2


def test_payload_uses_per_measurement_excitation(
    app, sample_project, sample_dir, tmp_path
):
    from artworkreport.plots.payload import build_analysis_payload

    window = MainWindow()
    _zone, _data = _panel_with_photos_and_raman(
        window, sample_project, sample_dir, tmp_path
    )
    raw = window.panel.measurements[0]
    raw.excitation_nm = 633.0
    payload = build_analysis_payload(
        window.panel, window.panel.measurements, window.panel_dir, "raman"
    )
    excitations = {s["id"]: s["excitation_nm"] for s in payload["series"]}
    assert excitations[raw.id] == pytest.approx(633.0)
    # the other measurement keeps the 532 nm default
    other = window.panel.measurements[1]
    assert excitations[other.id] == pytest.approx(532.0)
    assert payload["excitation_nm"] == pytest.approx(532.0)


def test_panel_roundtrip_keeps_excitation(app, sample_project, sample_dir, tmp_path):
    window = MainWindow()
    _zone, _data = _panel_with_photos_and_raman(
        window, sample_project, sample_dir, tmp_path
    )
    measurement = window.panel.measurements[0]
    panel_service.update_measurement(
        window.panel, measurement.id, excitation_nm=632.8
    )
    target = window.panel_dir / "Cluny_233.panel.json"
    panel_repository.save(window.panel, target)
    reloaded = panel_repository.load(target)
    assert reloaded.measurements[0].excitation_nm == pytest.approx(632.8)


# ---------------------------------------------------------------------------
# Click on a Plotly curve -> measurement/zone selection everywhere
# ---------------------------------------------------------------------------


def test_engine_js_notifies_selection_on_curve_click(app):
    """The shared engine (also used by the future HTML export) turns a
    plotly_click into a host-agnostic notification."""
    from artworkreport.plots import resources

    js = resources.engine_js_source()
    assert '"plotly_click"' in js or "'plotly_click'" in js
    # console-based channel (no navigation -> no graph flicker on click)
    assert "__AR_SELECT__" in js
    assert "ArtworkReportHost" in js  # export may define the same hook
    # a navigation fallback would make the page flicker: none must remain
    assert "window.location" not in js


def test_selection_console_payload_parsing():
    """The Python side decodes the tagged console message (id | zone)."""
    from artworkreport.gui.analysis_window import (
        _parse_selection_payload,
        _SELECTION_TAG,
    )

    assert _parse_selection_payload(f"{_SELECTION_TAG}m-123|z-abc") == (
        "m-123",
        "z-abc",
    )
    assert _parse_selection_payload(f"{_SELECTION_TAG}m-123|") == (
        "m-123",
        "",
    )
    assert _parse_selection_payload(f"{_SELECTION_TAG}|z-abc") is None
    assert _parse_selection_payload("unrelated warning") is None


def _window_with_measurand(app, sample_project):
    """MainWindow with a photo, one zone and one XRF measurement."""
    panel_dir, photo_path = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Click")
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    window.measures_panel.setup(window.panel, panel_dir, window.factory)
    photo_ref = panel_service.add_photo(window.panel, photo_path, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo_path)
    zone = panel_service.add_zone(
        window.panel, "Click_Bleu_A", "Bleu",
        coordinates={"x": [5, 40, 25], "y": [5, 30, 50]},
        photo_id=photo_ref.id,
    )
    window.viewer.display_zones(window.panel.zones, photo_ref.id)
    data_dir = panel_dir / "science"
    data_dir.mkdir(exist_ok=True)
    mca = data_dir / "Click_Bleu_A-xrf.mca"
    mca.write_text(
        "# Click_Bleu_A-xrf\r\n# MCA Channels: 4\r\n#\r\n1\r\n2\r\n3\r\n4\r\n",
        encoding="utf-8",
    )
    measurement = panel_service.add_measurement(
        window.panel, mca, zone.id, window.factory, panel_dir
    )
    window.zone_panel.set_zone(zone)
    window.measures_panel.set_zone(zone)
    window.refresh_zone_tree()
    return window, zone, measurement


def test_curve_click_selects_measurement_everywhere(app, sample_project):
    from PySide6.QtCore import Qt

    window, zone, measurement = _window_with_measurand(app, sample_project)
    analysis = window._create_analysis_window("xrf")

    analysis.curve_clicked.emit(measurement.id, zone.id)

    # Zone d'analyse shows the zone and highlights the measurement
    assert window.zone_panel.current_zone_id() == zone.id
    assert window.zone_panel.selected_measurement_id() == measurement.id
    # Mesures shows the same measurement
    assert window.measures_panel.selected_measurement_id() == measurement.id
    # The photo viewer highlights the zone (same path as a photo click)
    zone_item = window.viewer._zone_items[zone.id]
    color = zone_item.pen().color()
    assert (color.red(), color.green(), color.blue()) == (255, 60, 60)
    # Zone entry selected in the tree (no point placed here)
    item = window.zone_tree.currentItem()
    assert item is not None
    assert item.data(0, Qt.UserRole) == zone.id


def test_curve_click_selects_point_item_when_placed(app, sample_project):
    from PySide6.QtCore import Qt

    window, zone, measurement = _window_with_measurand(app, sample_project)
    panel_service.update_measurement(window.panel, measurement.id, x=10, y=20)
    window.refresh_zone_tree()
    analysis = window._create_analysis_window("xrf")

    analysis.curve_clicked.emit(measurement.id, zone.id)

    item = window.zone_tree.currentItem()
    assert item is not None
    assert item.data(0, Qt.UserRole) == ("measurement", measurement.id)
    assert window.measures_panel.selected_measurement_id() == measurement.id


def test_curve_click_unknown_id_falls_back_to_zone(app, sample_project):
    window, zone, _measurement = _window_with_measurand(app, sample_project)
    analysis = window._create_analysis_window("xrf")

    analysis.curve_clicked.emit("inconnu", zone.id)

    assert window.zone_panel.current_zone_id() == zone.id


def test_rebuild_swap_keeps_old_view_until_fresh_page_loads(app):
    """Docking rebuild: the replaced view keeps its slot (last frame on
    screen) while a swap is under way; a second rebuild request for the
    same gesture is a no-op; _finish_view_swap retires the old view.
    No snapshot overlay on purpose: a QLabel carrying the last chart
    frame inflated the floating window's size hint -- at dock time the
    window visibly blew up to full screen before docking."""
    window = _window("oas")
    window.show()  # _rebuild_view refuses to run on a hidden window
    QApplication.processEvents()
    ensured = []
    window._ensure_view = lambda: ensured.append(True)  # noqa: SLF001
    old_view = QLabel("ancienne vue")  # fake view with a hide() method
    old_view.show()
    window._view = old_view

    window._rebuild_view()
    assert ensured == [True]
    assert window._pending_swap is old_view
    assert not old_view.isHidden()  # still displaying its last frame

    # A second rebuild request during the swap (dockLocationChanged right
    # after topLevelChanged) must not stack a second view.
    window._rebuild_view()
    assert ensured == [True]

    # Fresh view loaded: the swap retires the old view.
    fresh = QLabel()
    window._view = fresh
    window._finish_view_swap()
    assert window._pending_swap is None
    assert not fresh.isHidden()
    assert old_view.isHidden()
    window.close()


def test_analysis_windows_reopened_at_startup(app, sample_project):
    """Une fenêtre d'analyse ouverte à la fermeture est rouverte (avec sa
    géométrie flottante) au démarrage suivant ; une fenêtre fermée non."""
    from artworkreport import window_session
    from artworkreport.gui.main_window import MainWindow as MW

    window, _zone, _measurement = _window_with_measurand(app, sample_project)
    analysis = window._create_analysis_window("xrf")
    analysis._view = object()  # pas de Chromium hors écran
    analysis.show()
    assert analysis.isVisible()
    window.close()

    assert window_session.analysis_windows() == ["xrf"]
    assert window_session.analysis_window_info("xrf").get("floating") is True

    # stub : comme le vrai _create_analysis_window mais sans Chromium ;
    # lié à CHAQUE fenêtre (un stub partagé lié à window2 enregistrerait
    # les fenêtres de window2b/c dans le dict de window2)
    def stub_for(win):
        original = win._create_analysis_window

        def stub(key):
            created = original(key)
            created._view = object()  # pas de Chromium hors écran
            return created

        return stub

    # nouvelle session : la fenêtre XRF flottante est recréée dans
    # __init__ (cachée), puis montrée de façon échelonnée
    window2 = MW()
    window2._create_analysis_window = stub_for(window2)
    assert "xrf" in window2.analysis_windows
    assert not window2.analysis_windows["xrf"].isVisible()
    window2._show_reopened_analysis_windows(delay_ms=0)
    QApplication.processEvents()
    assert window2.analysis_windows["xrf"].isVisible()
    assert window2._analysis_actions["xrf"].isChecked()
    window2.close()

    # fenêtre d'analyse dockée : rouverte à sa place d'ancrage
    # (la fenêtre principale doit être visible : une fenêtre dockée dans
    # une fenêtre cachée n'est pas isVisible() et ne serait pas mémorisée)
    window2b = MW()
    window2b._create_analysis_window = stub_for(window2b)
    analysis = window2b._create_analysis_window("oas")
    window2b.addDockWidget(Qt.RightDockWidgetArea, analysis)
    analysis.setFloating(False)
    analysis.show()  # _create_analysis_window cache la fenêtre
    window2b.show()
    QApplication.processEvents()
    assert analysis.isVisible()
    window2b.close()
    assert window_session.analysis_window_info("oas").get("floating") is False
    window2c = MW()
    window2c._create_analysis_window = stub_for(window2c)
    assert "oas" in window2c.analysis_windows
    assert not window2c.analysis_windows["oas"].isFloating()
    window2c.close()

    # session suivante : la fenêtre d'analyse a été fermée par l'utilisateur
    # -> la session ne mémorise plus aucune fenêtre à rouvrir
    window_session.remember_analysis_windows([])
    window3 = MW()
    assert window3.analysis_windows == {}
    window3.close()


def test_user_family_registers_menu_and_window(app, sample_project, tmp_path):
    from artworkreport.readers.reader_factory import ReaderFactory

    panel_dir, photo = sample_project
    (tmp_path / "ir.analysis.yaml").write_text(
        "analysis:\n"
        "  id: ir\n"
        "  label: 'Analyse IR'\n"
        "  x_modes: [nm, cm^-1]\n"
        "  y_modes: [transmittance]\n"
        "  default: {x: nm, y: transmittance}\n",
        encoding="utf-8",
    )
    window = MainWindow()
    window._register_families(ReaderFactory(user_profile_dirs=[tmp_path]))
    assert "ir" in window._analysis_families
    texts = [action.text() for action in window.view_menu.actions()]
    assert "Analyse IR" in texts
    action = window._analysis_actions["ir"]
    action.setChecked(True)
    assert "ir" in window.analysis_windows
    ir_window = window.analysis_windows["ir"]
    assert ir_window.windowTitle() == "Analyse IR"
    assert ir_window.analysis_key == "ir"
    assert ir_window._options.get("x_mode") == "nm"
    assert ir_window._options.get("y_mode") == "transmittance"
    action.setChecked(False)
    assert ir_window.isHidden()


def test_window_options_carry_engine_labels():
    window = _window("oas")
    labels = window._options["labels"]
    assert "Longueur d'onde (nm)" in labels
    assert "Intensité ({unit})" in labels
    assert "Décalage Raman (cm⁻¹)" in labels
    window.close()
