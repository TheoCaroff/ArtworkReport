"""Floating analysis windows (XRF / OAS / Raman) + selection rules."""

from __future__ import annotations

import os

import pytest

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QImage, QPainter  # noqa: E402
    from PySide6.QtWidgets import QApplication  # noqa: E402
except Exception as error:  # missing system libraries or gui extra
    pytest.skip(f"Qt indisponible : {error}", allow_module_level=True)

from artworkreport.gui.analysis_window import (
    OasAnalysisWindow,
    RamanAnalysisWindow,
    XrfAnalysisWindow,
)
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
    assert set(window.analysis_windows) == {"xrf", "oas", "raman"}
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
    # unchanged first section (docks)
    assert texts[0] == window.panel_dock.windowTitle()


# ---------------------------------------------------------------------------
# Common controls: raw toggle, normalisation, bounds
# ---------------------------------------------------------------------------


def test_raw_toggle_switches_option(app):
    window = OasAnalysisWindow()
    assert window.options()["show_raw"] is False
    window.raw_button.setChecked(True)
    assert window.options()["show_raw"] is True
    window.raw_button.setChecked(False)
    assert window.options()["show_raw"] is False


def test_normalization_combo_and_bounds(app):
    window = OasAnalysisWindow()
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


# ---------------------------------------------------------------------------
# Per-type mode buttons and capability gating
# ---------------------------------------------------------------------------


def test_oas_default_modes_and_buttons(app):
    window = OasAnalysisWindow()
    options = window.options()
    assert options["x_mode"] == "nm"
    assert options["y_mode"] == "absorbance"
    assert options["rainbow"] is False
    window.rainbow_checkbox.setChecked(True)
    assert window.options()["rainbow"] is True
    window._mode_buttons["x_mode"].buttons["cm^-1"].click()
    assert window.options()["x_mode"] == "cm^-1"
    window._mode_buttons["y_mode"].buttons["transmittance"].click()
    assert window.options()["y_mode"] == "transmittance"


def test_oas_buttons_disabled_when_capability_lost(app):
    window = OasAnalysisWindow()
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


def test_xrf_canal_only_with_calibration(app):
    window = XrfAnalysisWindow()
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
    window = RamanAnalysisWindow()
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


def test_selection_rules_pointless_measurements_of_visible_zones(
    app, sample_project, sample_dir, tmp_path
):
    window = MainWindow()
    zone, _data = _panel_with_photos_and_raman(
        window, sample_project, sample_dir, tmp_path
    )
    raw = window.panel.measurements[0]
    processed = window.panel.measurements[1]
    # both are pointless and the zone is visible -> both displayed
    shown = [m.id for m in window._analysis_measurements("raman")]
    assert set(shown) == {raw.id, processed.id}
    # a measurement with a point that is not selected is hidden
    panel_service.update_measurement(window.panel, processed.id, x=10, y=20)
    shown = [m.id for m in window._analysis_measurements("raman")]
    assert shown == [raw.id]
    # selecting the point brings it back; the raw measurement, pointless but
    # attached to the same visible zone, is still displayed (rule 2)
    window.analysis_selection = [processed.id]
    shown = [m.id for m in window._analysis_measurements("raman")]
    assert shown == [processed.id, raw.id]
    # xrf window: nothing to show
    assert window._analysis_measurements("xrf") == []


def test_selection_rules_zone_selection_shows_all_zone_measurements(
    app, sample_project, sample_dir, tmp_path
):
    """Selecting a ZONE in the Panneau tree displays ALL of its matching
    measurements, pointed or not; deselecting reverts to the fallback rule."""
    window = MainWindow()
    zone, _data = _panel_with_photos_and_raman(
        window, sample_project, sample_dir, tmp_path
    )
    raw = window.panel.measurements[0]
    processed = window.panel.measurements[1]
    panel_service.update_measurement(window.panel, processed.id, x=10, y=20)
    # zone selected -> even the pointed measurement is displayed
    window.analysis_zone_selection = [zone.id]
    shown = {m.id for m in window._analysis_measurements("raman")}
    assert shown == {raw.id, processed.id}
    # zone deselected -> pointed measurement hidden again (point not selected)
    window.analysis_zone_selection = []
    shown = [m.id for m in window._analysis_measurements("raman")]
    assert shown == [raw.id]
    # other analysis windows show nothing
    assert window._analysis_measurements("xrf") == []
    assert window._analysis_measurements("oas") == []


def test_photo_point_click_no_longer_drives_analysis_windows(
    app, sample_project, sample_dir, tmp_path
):
    """Clicking a point on the photo still selects the measurement in the
    panels but never changes what the analysis windows display."""
    window = MainWindow()
    _zone, _data = _panel_with_photos_and_raman(
        window, sample_project, sample_dir, tmp_path
    )
    raw = window.panel.measurements[0]
    processed = window.panel.measurements[1]
    panel_service.update_measurement(window.panel, processed.id, x=10, y=20)
    window.on_measurement_point_clicked(processed.id)
    shown = [m.id for m in window._analysis_measurements("raman")]
    assert window.analysis_selection == []
    assert shown == [raw.id]  # only the pointless fallback remains
    # the tree point row still drives the analysis selection
    window.analysis_selection = [processed.id]
    shown = {m.id for m in window._analysis_measurements("raman")}
    assert shown == {raw.id, processed.id}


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
