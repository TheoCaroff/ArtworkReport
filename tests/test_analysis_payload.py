"""Payload builder of the shared display engine (pure Python, no Qt)."""

from __future__ import annotations

import json
import pathlib

import pytest

from artworkreport.persistence import panel_repository
from artworkreport.plots import payload as payload_module
from artworkreport.plots import resources
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import panel_service


@pytest.fixture()
def raman_panel(tmp_path, sample_dir):
    """Panel with one raman raw file, later named as a localization point."""
    project = tmp_path / "raman-projet"
    project.mkdir()
    data = project / "raman"
    data.mkdir()
    for name in (
        "CDV_Bleu_A_FE_300mW.txt",
        "CDV_Bleu_A_alteration_FE_300mW_baseline_rubber_normalise_area.csv",
    ):
        (data / name).write_text((sample_dir / name).read_text(encoding="utf-8"), encoding="utf-8")
    panel = panel_service.create_panel("233_Cluny")
    zone = panel_service.add_zone(panel, "CDV_Bleu_A", "Bleu")
    factory = ReaderFactory()
    panel_service.add_measurement(
        panel, data / "CDV_Bleu_A_FE_300mW.txt", zone.id, factory, project
    )
    panel_service.add_measurement(
        panel,
        data / "CDV_Bleu_A_alteration_FE_300mW_baseline_rubber_normalise_area.csv",
        zone.id,
        factory,
        project,
    )
    return panel, project


@pytest.fixture()
def oas_panel(tmp_path, sample_dir):
    """Panel with raw TVIS (%T), raw TNIR (%T) and a processed joint."""
    project = tmp_path / "oas-projet"
    project.mkdir()
    data = project / "oas"
    data.mkdir()
    for name in (
        "Cluny_233_Blanc_A_TVIS__0__06.txt",
        "Cluny_233_Blanc_A_TNIR__0__06.txt",
        "242_VA_Blanc_A_TVIS__0__27_jointNIR.csv",
    ):
        (data / name).write_bytes((sample_dir / name).read_bytes())
    panel = panel_service.create_panel("233_Cluny")
    zone = panel_service.add_zone(panel, "Cluny_233_Blanc_A", "Blanc")
    factory = ReaderFactory()
    for name in (
        "Cluny_233_Blanc_A_TVIS__0__06.txt",
        "Cluny_233_Blanc_A_TNIR__0__06.txt",
        "242_VA_Blanc_A_TVIS__0__27_jointNIR.csv",
    ):
        panel_service.add_measurement(panel, data / name, zone.id, factory, project)
    return panel, project


def _by_status(panel, status):
    return [m for m in panel.measurements if m.status == status]


# ---------------------------------------------------------------------------
# Structure and serialization
# ---------------------------------------------------------------------------


def test_raman_payload_structure_and_serialization(raman_panel):
    panel, project = raman_panel
    data = payload_module.build_analysis_payload(
        panel, panel.measurements, project, "raman"
    )
    # must stay JSON-serializable: this is what the windows and the export
    # push to the shared JavaScript engine
    json.dumps(data)
    assert data["format"] == "artworkreport-spectra"
    assert data["version"] == 1
    assert data["analysis"] == "raman"
    assert data["excitation_nm"] == pytest.approx(532.0)
    assert len(data["series"]) == 2
    raw = next(s for s in data["series"] if s["status"] == "raw")
    assert raw["ok"] is True
    assert raw["x"]["unit"].startswith("cm")
    assert raw["ok"] and raw["point"] is None
    # default label: filename (no localization point name yet)
    assert raw["label"] == "CDV_Bleu_A_FE_300mW.txt"
    assert raw["zone_name"] == "CDV_Bleu_A"


def test_raman_payload_axes_and_point_label(raman_panel):
    panel, project = raman_panel
    processed = next(m for m in panel.measurements if m.status == "processed")
    panel_service.update_measurement(panel, processed.id, name="Raman_2", x=10, y=20)
    data = payload_module.build_analysis_payload(
        panel, panel.measurements, project, "raman"
    )
    raw = next(s for s in data["series"] if s["status"] == "raw")
    proc = next(s for s in data["series"] if s["status"] == "processed")
    assert raw["options"]["axes"] == ["cm^-1", "nm"]
    assert proc["options"]["axes"] == ["cm^-1", "nm"]
    assert proc["label"] == "Raman_2"
    assert proc["point"] == {"x": 10.0, "y": 20.0}
    assert proc["ok"]


# ---------------------------------------------------------------------------
# Capabilities per analysis type
# ---------------------------------------------------------------------------


def test_oas_capabilities_convertible_transmittance(oas_panel):
    panel, project = oas_panel
    data = payload_module.build_analysis_payload(panel, panel.measurements, project, "oas")
    by_file = {s["filename"]: s for s in data["series"]}
    joint = by_file["242_VA_Blanc_A_TVIS__0__27_jointNIR.csv"]
    assert joint["status"] == "processed"
    assert joint["options"]["axes"] == ["nm", "cm^-1", "eV"]
    # native %T: both ordinate modes must be offered to the JS engine
    assert joint["options"]["y_modes"] == ["absorbance", "transmittance"]


def test_oas_raw_transmittance_is_convertible(oas_panel):
    panel, project = oas_panel
    data = payload_module.build_analysis_payload(panel, panel.measurements, project, "oas")
    by_file = {s["filename"]: s for s in data["series"]}
    tvis = by_file["Cluny_233_Blanc_A_TVIS__0__06.txt"]
    assert tvis["status"] == "raw"
    # raw TVIS ordinates are %T like the TNIR ones: absorbance conversion
    # is meaningful and must be offered (user-confirmed file convention)
    assert tvis["y"]["unit"] == "%T"
    assert tvis["options"]["y_modes"] == ["absorbance", "transmittance"]


def test_xrf_calibration_exposes_channels(project):
    panel = panel_service.create_panel("CDV")
    zone = panel_service.add_zone(panel, "CDV_Bleu_A", "Bleu")
    measurement = panel_service.add_measurement(
        panel, project / "science" / "XRF" / "CDV_Bleu_A-xrf.mca",
        zone.id, ReaderFactory(), project,
    )
    data = payload_module.build_analysis_payload(panel, [measurement], project, "xrf")
    entry = data["series"][0]
    assert entry["ok"] is True
    assert entry["options"]["axes"] == ["keV", "canal"]
    points = entry["options"]["channels"]["points"]
    assert points[0] == [0.0, 0.0]
    assert [p[0] for p in points] == sorted(p[0] for p in points)
    assert [p[0] for p in points][:2] == [0.0, 8.0]


# ---------------------------------------------------------------------------
# Selection / filtering
# ---------------------------------------------------------------------------


def test_payload_only_keeps_matching_analysis_types(raman_panel, oas_panel):
    panel, project = raman_panel
    oas_panel2, oas_project = oas_panel
    everything = panel.measurements + oas_panel2.measurements
    data = payload_module.build_analysis_payload(
        panel, everything, project, "raman"
    )
    assert len(data["series"]) == 2
    # direct additions keep the profile's import block key when it
    # declares one ("raman_raw"), like the per-type import; multi-block
    # profiles keep the legacy generic type ("raman")
    assert all(
        s["type"] in payload_module.DEFAULT_ANALYSIS_TYPES["raman"]
        for s in data["series"]
    )


def test_unknown_analysis_type_raises(raman_panel):
    panel, project = raman_panel
    with pytest.raises(ValueError):
        payload_module.build_analysis_payload(panel, panel.measurements, project, "nmr")


# ---------------------------------------------------------------------------
# Robustness
# ---------------------------------------------------------------------------


def test_unresolved_file_yields_ok_false_entry(raman_panel):
    panel, project = raman_panel
    m = panel.measurements[0]
    m.source_file.relative = "does/not/exist.txt"
    m.source_file.sha256 = "0" * 64
    data = payload_module.build_analysis_payload(panel, [m], project, "raman")
    entry = data["series"][0]
    assert entry["ok"] is False
    assert entry["error"]
    assert entry["options"]["axes"] == []
    json.dumps(data)  # still serializable


def test_mixed_raw_and_processed_statuses_in_one_payload(raman_panel):
    panel, project = raman_panel
    data = payload_module.build_analysis_payload(panel, panel.measurements, project, "raman")
    statuses = sorted(s["status"] for s in data["series"])
    assert statuses == ["processed", "raw"]


# ---------------------------------------------------------------------------
# Shipped resources (JS engine + plotly.js availability)
# ---------------------------------------------------------------------------


def test_engine_js_shipped_and_namespaced():
    source = resources.engine_js_source()
    assert "ArtworkReportSpectra" in source
    assert "wavelengthToRgb" in source
    assert "Plotly.react" in source


def test_engine_js_covers_java_and_minmax_normalization_modes():
    """Keep the JS engine and the Python combo in sync: every mode name
    pushed by window options (analysis_window.NORMALIZE_MODES, not
    imported here so the test runs without Qt) must be implemented in
    the engine.
    """
    source = resources.engine_js_source()
    for mode in ("none", "min", "max", "area", "min_max"):
        assert f'"{mode}"' in source, f"mode {mode} absent du moteur JS"


def test_plotly_js_source_available():
    plotly = pytest.importorskip("plotly")
    source = resources.plotly_js_source()
    assert len(source) > 100_000
    assert "plotly" in source.lower()


def test_page_html_cache_is_content_addressed_and_cached():
    """setHtml() truncates beyond ~2 MB; the window loads a cached temp
    page file instead. Same content -> same path, written once atomically;
    different content -> a dedicated file."""
    html = "<html><body>probe-page</body></html>"
    first = pathlib.Path(resources.page_html_cache(html))
    try:
        assert first.is_file()
        assert first.suffix == ".html"
        assert "probe-page" in first.read_text(encoding="utf-8")
        # the file is written atomically: no temporary result left behind
        assert not list(first.parent.glob(f"{first.name}*.tmp"))
        # same content -> same path, immediately reusable
        assert resources.page_html_cache(html) == str(first)
        assert "probe-page" in first.read_text(encoding="utf-8")
        # different content -> its own file
        other = pathlib.Path(resources.page_html_cache("<html>other</html>"))
        assert other != first
        assert "other" in other.read_text(encoding="utf-8")
        other.unlink(missing_ok=True)
    finally:
        first.unlink(missing_ok=True)


def test_roundtrip_through_panel_repository(raman_panel, tmp_path):
    """A payload built from a saved/reloaded panel stays identical."""
    panel, project = raman_panel
    target = project / "233_Cluny.panel.json"
    panel_repository.save(panel, target)
    reloaded = panel_repository.load(target)
    before = payload_module.build_analysis_payload(panel, panel.measurements, project, "raman")
    after = payload_module.build_analysis_payload(
        reloaded, reloaded.measurements, project, "raman"
    )
    assert json.dumps(after, sort_keys=True) == json.dumps(before, sort_keys=True)


def test_analysis_types_cover_the_catalogue_keys():
    """The automatic import stores catalogue keys in Measurement.type; every
    available catalogue key must be reachable from exactly one analysis
    window (oas/XRF/Raman), plus the legacy generic names."""
    from artworkreport.profile_service import (
        import_blocks,
        load_builtin_profiles,
    )
    from artworkreport.services.instrument_types import INSTRUMENT_TYPES

    table = payload_module.analysis_types()
    covered = set().union(*table.values())
    for item in INSTRUMENT_TYPES:
        if item.available:
            assert item.key in covered, f"catalogue key orphan: {item.key}"
    assert {"oas_raw_tvis", "oas_raw_tnir", "oas_processed_joint"} <= table["oas"]
    assert {"raman_raw", "raman_processed_glass", "raman_processed_alteration"} <= table["raman"]
    assert {"xrf_raw_20kev", "xrf_processed_20kev"} <= table["xrf"]
    for block in import_blocks(load_builtin_profiles()):
        if block.key == "archive_generic":
            continue  # archive: volontairement sans analyse (jamais tracée)
        assert block.analysis, f"builtin block without analysis: {block.key}"
        assert block.key in table[block.analysis], (
            f"builtin block orphan: {block.key}"
    )


def test_engine_labels_follow_language():
    from artworkreport.i18n import set_language
    from artworkreport.plots.payload import ENGINE_LABEL_KEYS, engine_labels

    set_language("fr", persist=False)
    labels = engine_labels()
    assert labels["Intensité"] == "Intensité"
    set_language("en", persist=False)
    try:
        labels = engine_labels()
        assert labels["Décalage Raman (cm⁻¹)"] == "Raman shift (cm⁻¹)"
        assert labels["Intensité ({unit})"] == "Intensity ({unit})"
        assert labels["Longueur d'onde (nm)"] == "Wavelength (nm)"
        assert set(labels) == set(ENGINE_LABEL_KEYS)
    finally:
        set_language("fr", persist=False)


def test_engine_js_localizes_axis_titles():
    source = resources.engine_js_source()
    assert "function labelOf" in source
    assert "options.labels" in source
    # the hardcoded "Intensité (" concatenation is gone: the unit goes
    # through the translated "Intensité ({unit})" template
    assert '"Intensité ({unit})"' in source
