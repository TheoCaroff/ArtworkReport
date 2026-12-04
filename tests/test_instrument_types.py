"""Tests of the per-instrument-type automatic import."""

from __future__ import annotations

import pathlib
import shutil

import pytest

from artworkreport.persistence import panel_repository
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import (
    batch_import,
    instrument_types,
    panel_service,
)


@pytest.fixture()
def zones_panel(tmp_path):
    panel = panel_service.create_panel("233_Cluny")
    panel_service.add_zone(panel, "CDV_Bleu_A", "Bleu")
    panel_service.add_zone(panel, "CDV_Bleu_Z", "Bleu")
    panel_dir = tmp_path / "projet"
    panel_dir.mkdir()
    return panel, panel_dir


def _type_dir(base, name, from_dir):
    dest = base / name
    dest.mkdir(parents=True, exist_ok=True)
    for path in from_dir.iterdir():
        if path.is_file():
            shutil.copy(path, dest / path.name)
    return dest


def test_type_catalogue_contains_required_blocks():
    keys = [item.key for item in instrument_types.INSTRUMENT_TYPES]
    for expected in (
        "raman_raw", "raman_processed_glass", "raman_processed_alteration",
        "oas_raw_tvis", "oas_raw_tnir", "oas_processed_joint",
        "xrf_raw_50kev", "xrf_raw_20kev", "xrf_processed_50kev",
        "xrf_processed_20kev", "chemical_composition",
    ):
        assert expected in keys
    composition = instrument_types.instrument_type("chemical_composition")
    assert composition.available is False


def test_import_by_types_skips_types_without_directory(zones_panel, project):
    panel, panel_dir = zones_panel
    factory = ReaderFactory()
    xrf_dir = project / "science" / "XRF"
    report = batch_import.import_by_types(
        panel, panel_dir, factory,
        {"xrf_raw_20kev": xrf_dir, "raman_raw": None},
    )
    assert report["raman_raw"]["skipped"] is True
    assert report["raman_raw"]["imported"] == []
    assert report["xrf_raw_20kev"]["imported"] == ["CDV_Bleu_A-xrf.mca"]
    measurement = panel.measurements[0]
    assert measurement.type == "xrf_raw_20kev"
    assert measurement.zone_id == panel.zones[0].id


def test_import_by_types_ignores_file_when_no_zone_matches(zones_panel, tmp_path, project):
    # simplified report rule: a recognized file whose name matches no zone
    # is silently ignored (not a name conflict, nothing to fix manually)
    panel, panel_dir = zones_panel
    factory = ReaderFactory()
    xrf_dir = _type_dir(tmp_path, "XRF", project / "science" / "XRF")
    report = batch_import.import_by_types(
        panel, panel_dir, factory,
        {"xrf_raw_20kev": xrf_dir, "oas_raw_tvis": None},
    )
    (xrf_dir / "CDV_Bleu_A-xrf.mca").replace(xrf_dir / "CDV_Inconnu_A-xrf.mca")
    panel.measurements.clear()
    report = batch_import.import_by_types(panel, panel_dir, factory, {"xrf_raw_20kev": xrf_dir})
    entry = report["xrf_raw_20kev"]
    assert entry["imported"] == []
    assert entry["needs_manual"] == []
    assert entry["unmatched"] == ["CDV_Inconnu_A-xrf.mca"]


def test_import_by_types_uses_declared_matching_names(
    zones_panel, project, sample_dir, tmp_path,
):
    panel, panel_dir = zones_panel
    factory = ReaderFactory()
    zone_a = panel.zones[0]
    manual = panel_service.add_measurement(
        panel, sample_dir / "233-Cluny-Blanc_C-20-200-300s-He.mca",
        zone_a.id, factory, panel_dir,
    )
    manual.matching_names = ["Run_Special_42"]

    data_dir = tmp_path / "raman"
    data_dir.mkdir()
    rows = "\n".join(f"{100.0 + i * 0.5:.4f}\t{2000 - i * 5}" for i in range(20))
    (data_dir / "acquisition_run_special_42.txt").write_text(
        rows + "\n", encoding="utf-8", newline=""
    )

    report = batch_import.import_by_types(
        panel, panel_dir, factory,
        {"raman_raw": str(data_dir), "xrf_raw_20kev": None},
    )
    assert report["raman_raw"]["imported"] == ["acquisition_run_special_42.txt"]
    imported = next(
        m for m in panel.measurements
        if m.source_file.filename == "acquisition_run_special_42.txt"
    )
    assert imported.zone_id == zone_a.id
    assert imported.type == "raman_raw"
    assert manual.id in [
        m.id for m in panel.measurements if m.source_file.filename
        == "233-Cluny-Blanc_C-20-200-300s-He.mca"
    ]


def test_import_by_types_never_reimports_same_file(zones_panel, project):
    panel, panel_dir = zones_panel
    factory = ReaderFactory()
    type_dirs = {"xrf_raw_20kev": project / "science" / "XRF"}
    batch_import.import_by_types(panel, panel_dir, factory, type_dirs)
    report = batch_import.import_by_types(panel, panel_dir, factory, type_dirs)
    assert report["xrf_raw_20kev"]["already_imported"] == ["CDV_Bleu_A-xrf.mca"]
    assert report["xrf_raw_20kev"]["imported"] == []
    assert len(panel.measurements) == 1


def test_import_by_types_oas_block_types_by_profile(zones_panel, sample_dir, tmp_path):
    panel, panel_dir = zones_panel
    panel_service.add_zone(panel, "Blanc_A", "Blanc")
    factory = ReaderFactory()
    oas_keys = [
        item.key for item in instrument_types.INSTRUMENT_TYPES
        if item.key.startswith("oas_")
    ]
    tvis_key = next(k for k in oas_keys if k.endswith("tvis"))
    tnir_key = next(k for k in oas_keys if k.endswith("tnir"))
    joint_key = next(k for k in oas_keys if "processed" in k)
    data_dir = tmp_path / "oas"
    data_dir.mkdir()
    for source in (
        sample_dir / "Cluny_233_Blanc_A_TVIS__0__06.txt",
        sample_dir / "Cluny_233_Blanc_A_TNIR__0__06.txt",
        sample_dir / "242_VA_Blanc_A_TVIS__0__27_jointNIR.csv",
    ):
        shutil.copy(source, data_dir / source.name)

    report = batch_import.import_by_types(
        panel, panel_dir, factory, {tvis_key: str(data_dir)}
    )
    assert sorted(report[tvis_key]["imported"]) == [
        "242_VA_Blanc_A_TVIS__0__27_jointNIR.csv",
        "Cluny_233_Blanc_A_TNIR__0__06.txt",
        "Cluny_233_Blanc_A_TVIS__0__06.txt",
    ]
    types = {m.source_file.filename: m.type for m in panel.measurements}
    assert types["Cluny_233_Blanc_A_TVIS__0__06.txt"] == tvis_key
    assert types["Cluny_233_Blanc_A_TNIR__0__06.txt"] == tnir_key
    assert types["242_VA_Blanc_A_TVIS__0__27_jointNIR.csv"] == joint_key
    assert all(m.zone_id == panel.zones[-1].id for m in panel.measurements)


def test_import_by_types_accepts_several_directories_per_type(
    zones_panel, tmp_path, project,
):
    panel, panel_dir = zones_panel
    factory = ReaderFactory()
    dir1 = tmp_path / "raman_laser1"
    dir1.mkdir()
    (dir1 / "CDV_Bleu_A_FE_300mW.txt").write_text(
        "\n".join(f"{100.0 + i * 0.25:.4f}\t{3000 - i * 5}" for i in range(20)) + "\n",
        encoding="utf-8", newline=""
    )
    dir2 = tmp_path / "raman_laser2"
    dir2.mkdir()
    (dir2 / "CDV_Bleu_Z_FE_500mW.txt").write_text(
        "\n".join(f"{200.0 + i * 0.25:.4f}\t{5000 - i * 5}" for i in range(20)) + "\n",
        encoding="utf-8", newline=""
    )

    report = batch_import.import_by_types(
        panel, panel_dir, factory,
        {"raman_raw": [str(dir1), str(dir2)], "xrf_raw_20kev": None},
    )
    assert sorted(report["raman_raw"]["imported"]) == [
        "CDV_Bleu_A_FE_300mW.txt", "CDV_Bleu_Z_FE_500mW.txt"
    ]
    assert report["raman_raw"]["needs_manual"] == []
    assert len(panel.measurements) == 2
    assert report["xrf_raw_20kev"]["skipped"] is True


def test_instrument_roots_accumulate_several_directories(zones_panel, tmp_path, project):
    panel, panel_dir = zones_panel
    dir1 = tmp_path / "un"
    dir1.mkdir()
    dir2 = tmp_path / "deux"
    dir2.mkdir()
    panel_service.register_instrument_root(panel, "raman_raw", dir1, panel_dir)
    panel_service.register_instrument_root(panel, "raman_raw", dir2, panel_dir)
    panel_service.register_instrument_root(panel, "raman_raw", dir1, panel_dir)
    assert len(panel.instrument_roots["raman_raw"]) == 2
    paths = panel_service.instrument_root_paths(panel, "raman_raw", panel_dir)
    assert sorted(path.name for path in paths) == ["deux", "un"]
    assert panel_service.instrument_root_path(panel, "raman_raw", panel_dir).name == "un"


def test_instrument_root_saved_in_panel_json(zones_panel, project):
    panel, panel_dir = zones_panel
    panel_service.register_instrument_root(panel, "xrf_raw_20kev", project / "science" / "XRF", panel_dir)
    target = panel_dir / "233_Cluny.panel.json"
    panel_repository.save(panel, target)
    loaded = panel_repository.load(target)
    assert "xrf_raw_20kev" in loaded.instrument_roots
    path = panel_service.instrument_root_path(loaded, "xrf_raw_20kev", panel_dir)
    assert path is not None and path.is_dir()


def test_free_type_key_from_label():
    assert instrument_types.type_key_for_label("Raman brut") == "raman_raw"
    assert instrument_types.type_key_for_label("Épaisseur") == "epaisseur"
    assert instrument_types.label_for_key("epaisseur") == "epaisseur"


def test_import_blocks_from_builtin_profiles():
    from artworkreport.profile_service import import_blocks, load_builtin_profiles

    blocks = import_blocks(load_builtin_profiles())
    assert [(b.key, b.label, b.analysis) for b in blocks] == [
        ("archive_generic", "Archive (.arch)", ""),
        ("oas_processed_joint", "OAS traité (_joint)", "oas"),
        ("oas_raw", "OAS brut", "oas"),
        ("raman_processed_glass", "Raman traité verre", "raman"),
        ("raman_processed_alteration", "Raman traité altération", "raman"),
        ("raman_raw", "Raman brut", "raman"),
        ("xrd_pan", "XRD_pan", "xrd"),
        ("xrf_raw_20kev", "XRF brut 20 keV", "xrf"),
        ("xrf_raw_50kev", "XRF brut 50 keV", "xrf"),
        ("xrf_processed_20kev", "XRF traité 20 keV", "xrf"),
        ("xrf_processed_50kev", "XRF traité 50 keV", "xrf"),
    ]


def test_user_profile_declares_its_import_block(tmp_path):
    from artworkreport.profile_service import import_blocks

    (tmp_path / "ir_raw.profile.yaml").write_text(
        "profile:\n"
        "  id: ir_raw\n"
        "  version: \"1.0\"\n"
        "  recognition:\n"
        '    first_line_startswith: "Data from"\n'
        "  status: raw\n"
        "  import:\n"
        "    key: ir_raw\n"
        '    label: "Infrarouge brut"\n'
        "    analysis: raman\n",
        encoding="utf-8",
    )
    factory = ReaderFactory(user_profile_dirs=[tmp_path])
    blocks = import_blocks(factory.profiles)
    assert sum(b.key == "oas_raw" for b in blocks) == 1
    ir = next(b for b in blocks if b.key == "ir_raw")
    assert (ir.label, ir.analysis) == ("Infrarouge brut", "raman")
    from artworkreport.plots.payload import analysis_types

    assert "ir_raw" in analysis_types(factory)["raman"]


def test_user_profile_without_import_section_gets_own_block(tmp_path):
    from artworkreport.profile_service import import_blocks

    (tmp_path / "custom.profile.yaml").write_text(
        "profile:\n"
        "  id: custom_thing\n"
        "  version: \"1.0\"\n"
        "  status: processed\n",
        encoding="utf-8",
    )
    factory = ReaderFactory(user_profile_dirs=[tmp_path])
    block = next(b for b in import_blocks(factory.profiles) if b.key == "custom_thing")
    assert (block.label, block.analysis) == ("custom_thing", "")


def test_import_blocks_rejects_malformed_section():
    import pytest

    from artworkreport.errors import ProfileError
    from artworkreport.profile_service import Profile, import_blocks

    with pytest.raises(ProfileError):
        import_blocks({"bad@1.0": Profile("bad", "1.0", {"id": "bad", "import": "x"})})
    with pytest.raises(ProfileError):
        import_blocks({
            "bad@1.0": Profile(
                "bad", "1.0", {"id": "bad", "import": {"blocks": [{"label": "x"}]}}
            )
        })


def test_import_by_types_labels_from_profiles(zones_panel, tmp_path):
    from artworkreport.profile_service import import_blocks

    panel, panel_dir = zones_panel
    factory = ReaderFactory()
    data_dir = tmp_path / "ir"
    data_dir.mkdir()
    rows = "\n".join(f"{100.0 + i * 0.5:.4f}\t{2000 - i * 5}" for i in range(20))
    (data_dir / "CDV_Bleu_A_ir.txt").write_text(
        "Data from test\n" + rows + "\n", encoding="utf-8", newline=""
    )
    (tmp_path / "ir_raw.profile.yaml").write_text(
        "profile:\n"
        "  id: ir_raw\n"
        "  version: \"1.0\"\n"
        "  recognition:\n"
        '    first_line_startswith: "Data from"\n'
        "  status: raw\n"
        "  import:\n"
        "    key: ir_raw\n"
        '    label: "Infrarouge brut"\n',
        encoding="utf-8",
    )
    factory = ReaderFactory(user_profile_dirs=[tmp_path])
    report = batch_import.import_by_types(
        panel, panel_dir, factory, {"ir_raw": str(data_dir)}
    )
    assert report["ir_raw"]["label"] == "Infrarouge brut"
    assert report["ir_raw"]["imported"] == ["CDV_Bleu_A_ir.txt"]
    assert panel.measurements[0].type == "ir_raw"
    assert panel.measurements[0].status == "raw"
    assert any(b.key == "ir_raw" for b in import_blocks(factory.profiles))


def test_embedded_definitions_filters_plain_keys():
    from artworkreport.profile_service import embedded_definitions

    definition = (
        "profile:\n  id: ir_raw\n  version: \"1.0\"\n  status: raw\n"
    )
    read_profiles = {
        "raman_raw@1.0": "raman_raw@1.0",   # plain key (pre-embedding panel)
        "ir_raw@1.0": definition,           # embedded definition
        "empty@1.0": "",
    }
    assert embedded_definitions(read_profiles) == {"ir_raw@1.0": definition}
    assert embedded_definitions(None) == {}


def test_builtin_families_loaded():
    from artworkreport.profile_service import load_builtin_families

    families = load_builtin_families()
    assert set(families) == {"xrf", "oas", "raman", "xrd"}
    xrd = families["xrd"]
    assert xrd.x_modes == ("2theta", "d")
    assert xrd.features["wavelength_groups"] is True
    assert (xrd.default_x, xrd.default_y) == ("2theta", "native")
    oas = families["oas"]
    assert (oas.label, oas.section_label, oas.order) == (
        "Analyse OAS", "Spectres optiques (OAS)", 3
    )
    assert oas.x_modes == ("nm", "cm^-1", "eV")
    assert oas.y_modes == ("absorbance", "transmittance")
    assert (oas.default_x, oas.default_y) == ("nm", "absorbance")
    assert oas.features["rainbow"] is True
    assert families["raman"].features["excitation"] is True
    assert families["xrf"].features["channel_axis"] is True
    assert families["xrf"].order < families["raman"].order < families["oas"].order


def test_user_family_mixed_directory(tmp_path):
    """A user directory may hold profiles AND families; each loader picks
    its own kind and skips the other."""
    from artworkreport.profile_service import (
        load_user_families,
        load_user_profiles,
    )

    (tmp_path / "ir_raw.profile.yaml").write_text(
        "profile:\n  id: ir_raw\n  version: \"1.0\"\n  status: raw\n",
        encoding="utf-8",
    )
    (tmp_path / "ir.analysis.yaml").write_text(
        "analysis:\n"
        "  id: ir\n"
        '  label: "Analyse IR"\n'
        "  x_modes: [nm, cm^-1]\n"
        "  y_modes: [transmittance]\n"
        "  default: {x: nm, y: transmittance}\n"
        "  order: 9\n",
        encoding="utf-8",
    )
    profiles = load_user_profiles([tmp_path])
    families = load_user_families([tmp_path])
    assert [key.split("@")[0] for key in profiles] == ["ir_raw"]
    assert set(families) == {"ir"}
    assert families["ir"].default_x == "nm"
    assert families["ir"].features == {}


def test_malformed_family_file_rejected(tmp_path):
    import pytest

    from artworkreport.errors import ProfileError
    from artworkreport.profile_service import load_family_file

    bad = tmp_path / "bad.analysis.yaml"
    bad.write_text("analysis:\n  label: 'Sans id'\n", encoding="utf-8")
    with pytest.raises(ProfileError):
        load_family_file(bad)
    empty = tmp_path / "empty.analysis.yaml"
    empty.write_text("profile:\n  id: x\n", encoding="utf-8")
    with pytest.raises(ProfileError):
        load_family_file(empty)


def test_analysis_types_gains_user_family(tmp_path):
    from artworkreport.plots.payload import analysis_types
    from artworkreport.readers.reader_factory import ReaderFactory

    (tmp_path / "ir.analysis.yaml").write_text(
        "analysis:\n  id: ir\n  label: 'Analyse IR'\n", encoding="utf-8"
    )
    (tmp_path / "ir_raw.profile.yaml").write_text(
        "profile:\n"
        "  id: ir_raw\n"
        "  version: \"1.0\"\n"
        "  status: raw\n"
        "  import:\n"
        "    key: ir_raw\n"
        "    analysis: ir\n",
        encoding="utf-8",
    )
    table = analysis_types(ReaderFactory(user_profile_dirs=[tmp_path]))
    assert table["ir"] == {"ir_raw"}
    assert table["raman"]  # default families untouched


def test_x_axes_follow_conversion_graph():
    from artworkreport.plots.payload import _available_x_axes
    from artworkreport.profile_service import AnalysisFamily

    raman = AnalysisFamily(
        id="raman", label="Raman",
        x_modes=("cm^-1", "nm"), y_modes=("native",),
    )
    # raman-shift native: both axes (nm via the excitation)
    assert _available_x_axes(raman, "raman_shift", "cm^-1", False) == ["cm^-1", "nm"]
    # wavelength-native raman file: native axis first
    assert _available_x_axes(raman, "wavelength", "nm", False) == ["nm", "cm^-1"]
    # unrelated native axis: nothing convertible
    assert _available_x_axes(raman, "counts", "", False) == ["native"]
    # channel axis only reachable with a calibration
    xrf = AnalysisFamily(
        id="xrf", label="XRF",
        x_modes=("keV", "canal"), y_modes=("native",),
        features={"channel_axis": True},
    )
    assert _available_x_axes(xrf, "energy", "keV", False) == ["keV"]
    assert _available_x_axes(xrf, "energy", "keV", True) == ["keV", "canal"]


def test_export_sections_come_from_families(tmp_path):
    from artworkreport.services import html_export
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )

    panel = create_panel("XrdExp")
    zone = add_zone(panel, "CDV_Bleu_A")
    (tmp_path / "ir.analysis.yaml").write_text(
        "analysis:\n"
        "  id: ir\n"
        "  label: 'Analyse IR'\n"
        "  section_label: 'Spectres IR'\n"
        "  order: 9\n"
        "  x_modes: [nm, cm^-1]\n"
        "  y_modes: [native]\n"
        "  default: {x: nm, y: native}\n",
        encoding="utf-8",
    )
    (tmp_path / "ir_raw.profile.yaml").write_text(
        "profile:\n"
        "  id: ir_raw\n"
        "  version: \"1.0\"\n"
        "  status: raw\n"
        "  recognition:\n"
        '    first_line_startswith: "IRDATA"\n'
        '    filename_contains_any: ["IR"]\n'
        "  data:\n"
        "    header_mode: first_numeric\n"
        "    required_columns: 2\n"
        "    delimiter: auto\n"
        "    decimal: '.'\n"
        "  quantities:\n"
        "    x: {kind: wavelength, unit: nm}\n"
        "    y: {kind: intensity, unit: counts}\n"
        "  representation: spectrum\n"
        "  import:\n"
        "    key: ir_raw\n"
        "    analysis: ir\n",
        encoding="utf-8",
    )
    rows = "\n".join(f"{400.0 + i * 0.5:.4f}\t{2000 - i * 5}" for i in range(20))
    data_file = tmp_path / "CDV_Bleu_A_ir.txt"
    data_file.write_text("IRDATA test\n" + rows + "\n", encoding="utf-8", newline="")
    factory = ReaderFactory(user_profile_dirs=[tmp_path])
    add_measurement(
        panel, data_file, zone.id, factory, tmp_path, measure_type="ir_raw"
    )

    sections = html_export._analysis_sections(panel, factory)
    assert sections == [("ir", "Spectres IR")]
    embedded = html_export._embedded_families(factory)
    assert set(embedded) == {"ir"}
    assert "analysis:" in embedded["ir"] and "id: ir" in embedded["ir"]
    payload = html_export._spectra_payloads(panel, tmp_path, factory)
    assert set(payload) == {"ir"}
    assert payload["ir"]["series"][0]["options"]["axes"] == ["nm", "cm^-1"]


def _write_xrdml(path, scans, kalpha1="1.5405980", anode="Cu"):
    """Synthetic PANalytical XRDML file (XRDMeasurement 1.5 namespace)."""
    entries = []
    for start, end, values in scans:
        entries.append(
            "\t\t\t<scan>\n"
            "\t\t\t\t<dataPoints>\n"
            "\t\t\t\t\t<positions axis=\"2Theta\" unit=\"deg\">\n"
            f"\t\t\t\t\t\t<startPosition>{start}</startPosition>\n"
            f"\t\t\t\t\t\t<endPosition>{end}</endPosition>\n"
            "\t\t\t\t\t</positions>\n"
            "\t\t\t\t\t<commonCountingTime unit=\"seconds\">10.0</commonCountingTime>\n"
            f"\t\t\t\t\t<intensities unit=\"counts\">{' '.join(str(v) for v in values)}</intensities>\n"
            "\t\t\t\t</dataPoints>\n"
            "\t\t\t</scan>\n"
        )
    path.write_text(
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        "<xrdMeasurements xmlns=\"http://www.xrdml.com/XRDMeasurement/1.5\">\n"
        "\t<sample type=\"To be analyzed\">\n"
        "\t\t<id>SYN_Sample_1</id>\n\t\t<name>SYN_Sample_1</name>\n"
        "\t</sample>\n"
        "\t<xrdMeasurement measurementType=\"Repeated scan\" sampleMode=\"Reflection\">\n"
        "\t\t<usedWavelength intended=\"K-Alpha 1\">\n"
        f"\t\t\t<kAlpha1 unit=\"Angstrom\">{kalpha1}</kAlpha1>\n"
        "\t\t\t<kAlpha2 unit=\"Angstrom\">1.5444260</kAlpha2>\n"
        "\t\t</usedWavelength>\n"
        "\t\t<incidentBeamPath>\n"
        "\t\t\t<xRayTube id=\"1\" name=\"Empyrean Cu LFF HR\">\n"
        "\t\t\t\t<tension unit=\"kV\">45</tension>\n"
        "\t\t\t\t<anodeMaterial>Cu</anodeMaterial>\n"
        "\t\t\t</xRayTube>\n"
        "\t\t</incidentBeamPath>\n"
        + "".join(entries) +
        "\t</xrdMeasurement>\n"
        "</xrdMeasurements>\n",
        encoding="utf-8",
    )
    return path


def test_xrdml_reader_averages_repeated_scans(tmp_path):
    from artworkreport.profile_service import load_profile_file
    from artworkreport.readers import xrdml

    path = _write_xrdml(
        tmp_path / "SYN_Sample_1.xrdml",
        scans=[
            ("10.0", "12.0", [100, 200, 300, 400]),
            ("10.0", "12.0", [200, 300, 400, 500]),
        ],
    )
    profile = load_profile_file(
        pathlib.Path(__file__).parents[1]
        / "src" / "artworkreport" / "profiles" / "xrd_pan.profile.yaml"
    )
    dataset = xrdml.read(path, profile)
    assert dataset.quantities["x"]["kind"] == "two_theta"
    assert dataset.x == pytest.approx([10.0, 10.666666, 11.333333, 12.0])
    assert dataset.y == pytest.approx([150.0, 250.0, 350.0, 450.0])
    assert dataset.metadata["wavelength_a"] == pytest.approx(1.5405980)
    assert dataset.metadata["tube_anode"] == "Cu"
    assert dataset.metadata["sample"] == "SYN_Sample_1"
    assert dataset.metadata["scan_count"] == 2
    assert dataset.metadata["scans_averaged"] is True
    assert dataset.warnings == []


def test_xrdml_reader_reports_unknown_wavelength(tmp_path):
    from artworkreport.profile_service import load_profile_file
    from artworkreport.readers import xrdml

    path = _write_xrdml(
        tmp_path / "SYN_Sample_1.xrdml",
        scans=[("10.0", "12.0", [1, 2, 3, 4])],
        kalpha1="",
    )
    profile = load_profile_file(
        pathlib.Path(__file__).parents[1]
        / "src" / "artworkreport" / "profiles" / "xrd_pan.profile.yaml"
    )
    dataset = xrdml.read(path, profile)
    assert dataset.metadata.get("wavelength_a") is None
    assert any("wavelength" in warning for warning in dataset.warnings)


def test_xrd_profile_classifies_and_imports(zones_panel, tmp_path):
    panel, panel_dir = zones_panel
    factory = ReaderFactory()
    path = _write_xrdml(
        tmp_path / "CDV_Bleu_A.xrdml",
        scans=[("10.0", "12.0", [10, 20, 30, 40])],
    )
    profile = factory.classify(path)
    assert profile is not None and profile.id == "xrd_pan"
    report = batch_import.import_by_types(
        panel, panel_dir, factory, {"xrd_pan": tmp_path}
    )
    assert report["xrd_pan"]["imported"] == ["CDV_Bleu_A.xrdml"]
    measurement = panel.measurements[0]
    assert measurement.type == "xrd_pan"
    assert measurement.status == "raw"
    assert measurement.wavelength_a == pytest.approx(1.5405980)
    assert measurement.tube_anode == "Cu"

    from artworkreport.plots.payload import build_analysis_payload

    payload = build_analysis_payload(
        panel, [measurement], panel_dir, "xrd", factory
    )
    entry = payload["series"][0]
    assert entry["options"]["axes"] == ["2theta", "d"]
    assert entry["wavelength_a"] == pytest.approx(1.5405980)


def test_xrd_d_axis_hidden_without_wavelength(tmp_path):
    from artworkreport.plots.payload import build_analysis_payload
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )
    from artworkreport.persistence import panel_repository
    from artworkreport.model.panel import Panel

    path = _write_xrdml(tmp_path / "CDV_Bleu_A.xrdml", scans=[("10.0", "12.0", [1, 2, 3, 4])])
    panel = create_panel("Xrd")
    zone = add_zone(panel, "CDV_Bleu_A")
    (tmp_path / "xrd_pan.profile.yaml").write_text(
        (pathlib.Path(__file__).parents[1]
         / "src" / "artworkreport" / "profiles" / "xrd_pan.profile.yaml").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    factory = ReaderFactory(user_profile_dirs=[tmp_path])
    measurement = add_measurement(
        panel, tmp_path / "CDV_Bleu_A.xrdml", zone.id, factory, tmp_path,
        measure_type="xrd_pan",
    )
    measurement.wavelength_a = None
    payload = build_analysis_payload(
        panel, [measurement], tmp_path, "xrd", factory
    )
    assert payload["series"][0]["options"]["axes"] == ["2theta"]


def test_engine_js_covers_xrd_axes():
    from artworkreport.plots.resources import engine_js_source

    engine = engine_js_source()
    assert '"2theta"' in engine and '"d"' in engine
    assert "Math.sin" in engine
    assert "wavelength_filter" in engine


def test_direct_measurement_add_keeps_profile_import_key(tmp_path):
    """\"Ajouter une mesure\" passes no measure_type: the type comes from
    the profile's own import block key, so the measurement lands in its
    analysis family (bug reported: XRDML files showed as other/raw)."""
    from artworkreport.plots.payload import analysis_types
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )

    path = _write_xrdml(tmp_path / "CDV_Bleu_A.xrdml", scans=[("10.0", "12.0", [10, 20, 30, 40])])
    panel = create_panel("Direct")
    zone = add_zone(panel, "CDV_Bleu_A")
    measurement = add_measurement(panel, path, zone.id, ReaderFactory(), tmp_path)
    assert measurement.type == "xrd_pan"
    assert measurement.wavelength_a == pytest.approx(1.5405980)
    assert "xrd_pan" in analysis_types(ReaderFactory())["xrd"]

    tvis = tmp_path / "CDV_Bleu_A_TVIS__0__06.txt"
    rows = "\n".join(f"{400.0 + i * 0.5:.4f}\t{2000 - i * 5}" for i in range(20))
    tvis.write_text("Data from test\n" + rows + "\n", encoding="utf-8", newline="")
    tvis_measurement = add_measurement(
        panel, tvis, zone.id, ReaderFactory(), tmp_path
    )
    assert tvis_measurement.type == "oas_raw"
    assert "oas_raw" in analysis_types(ReaderFactory())["oas"]


def _raman_like_rows():
    return "\n".join(f"{100.0 + i * 2.0}\t{1000 - i * 3}" for i in range(20))


def _write_raman_lab_profile(tmp_path, fields_yaml, metadata_mode="none"):
    header = '    first_line_startswith: "Data from test"\n'
    metadata = f"  metadata:\n    mode: {metadata_mode}\n" if metadata_mode != "none" else "  metadata:\n    mode: none\n"
    (tmp_path / "raman_lab.profile.yaml").write_text(
        "profile:\n"
        "  id: raman_lab\n"
        '  version: "1.0"\n'
        "  recognition:\n"
        "    filename_contains_any: [LABRAMAN]\n"
        + header
        + metadata
        + "  data:\n"
        "    header_mode: first_numeric\n"
        "    required_columns: 2\n"
        "    delimiter: auto\n"
        '    decimal: "."\n'
        "  quantities:\n"
        "    x: {kind: raman_shift, unit: cm^-1}\n"
        "    y: {kind: intensity, unit: counts}\n"
        "  representation: spectrum\n"
        "  status: raw\n"
        "  import:\n"
        "    key: raman_lab\n"
        '    label: "Raman lab"\n'
        "    analysis: raman\n"
        + fields_yaml,
        encoding="utf-8",
    )


def test_declared_field_default_applied(tmp_path):
    """A profile-declared default fills the measurement field when the
    file header carries no matching key (Raman 532 nm style)."""
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )

    _write_raman_lab_profile(tmp_path, "  fields:\n    excitation_nm:\n      default: 785\n")
    path = tmp_path / "CDV_Bleu_A_LabRaman.txt"
    path.write_text("Data from test\n" + _raman_like_rows() + "\n", encoding="utf-8", newline="")
    panel = create_panel("Fields")
    zone = add_zone(panel, "CDV_Bleu_A")
    measurement = add_measurement(
        panel, path, zone.id, ReaderFactory(user_profile_dirs=[tmp_path]), tmp_path
    )
    assert measurement.excitation_nm == pytest.approx(785.0)
    assert "reader_warnings" not in measurement.metadata


def test_declared_field_reads_metadata_key(tmp_path):
    """When the header carries the key (any declared spelling, case
    insensitive), its value wins over the declared default."""
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )

    _write_raman_lab_profile(
        tmp_path,
        "  fields:\n"
        "    excitation_nm:\n"
        "      keys: [excitation, excitation_nm]\n"
        "      default: 785\n",
        metadata_mode="kv",
    )
    path = tmp_path / "CDV_Bleu_A_LabRaman.txt"
    path.write_text(
        "Data from test\nExcitation: 365\n" + _raman_like_rows() + "\n",
        encoding="utf-8", newline="",
    )
    panel = create_panel("Fields")
    zone = add_zone(panel, "CDV_Bleu_A")
    measurement = add_measurement(
        panel, path, zone.id, ReaderFactory(user_profile_dirs=[tmp_path]), tmp_path
    )
    assert measurement.excitation_nm == pytest.approx(365.0)


def test_unknown_declared_field_is_ignored(tmp_path):
    """A fields: entry that is not a model field is silently skipped."""
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )

    _write_raman_lab_profile(tmp_path, "  fields:\n    laser_color:\n      default: green\n")
    path = tmp_path / "CDV_Bleu_A_LabRaman.txt"
    path.write_text("Data from test\n" + _raman_like_rows() + "\n", encoding="utf-8", newline="")
    panel = create_panel("Fields")
    zone = add_zone(panel, "CDV_Bleu_A")
    measurement = add_measurement(
        panel, path, zone.id, ReaderFactory(user_profile_dirs=[tmp_path]), tmp_path
    )
    assert not hasattr(measurement, "laser_color")
    assert "reader_warnings" not in measurement.metadata


def test_invalid_declared_field_value_warns_and_keeps_field(tmp_path):
    """An unparsable declared value is reported in the reader warnings and
    the field keeps its model default (never guessed)."""
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )

    _write_raman_lab_profile(
        tmp_path,
        "  fields:\n    excitation_nm:\n      keys: [excitation]\n      default: 785\n",
        metadata_mode="kv",
    )
    path = tmp_path / "CDV_Bleu_A_LabRaman.txt"
    path.write_text(
        "Data from test\nExcitation: unknown\n" + _raman_like_rows() + "\n",
        encoding="utf-8", newline="",
    )
    panel = create_panel("Fields")
    zone = add_zone(panel, "CDV_Bleu_A")
    measurement = add_measurement(
        panel, path, zone.id, ReaderFactory(user_profile_dirs=[tmp_path]), tmp_path
    )
    assert measurement.excitation_nm == pytest.approx(532.0)
    warnings = measurement.metadata["reader_warnings"]
    assert any("excitation_nm" in warning for warning in warnings)


def test_declared_fields_match_keys_case_insensitively():
    """The key lookup is case-insensitive and short-hand forms are
    accepted (list = keys only, scalar = default only)."""
    from types import SimpleNamespace

    from artworkreport.ids import new_id
    from artworkreport.model.panel import Measurement
    from artworkreport.services.panel_service import _apply_declared_fields

    profile = SimpleNamespace(raw={
        "fields": {
            "wavelength_a": {"keys": ["KAlpha1_A"]},
            "tube_anode": ["TubeAnode"],
            "excitation_nm": 633,
        }
    })
    measurement = Measurement(
        id=new_id("m"), zone_id="z", type="x", status="raw",
        source_file=SimpleNamespace(filename="f"),
        metadata={"kalpha1_a": 1.54, "tubeanode": "Cu"},
    )
    _apply_declared_fields(measurement, profile)
    assert measurement.wavelength_a == pytest.approx(1.54)
    assert measurement.tube_anode == "Cu"
    assert measurement.excitation_nm == pytest.approx(633.0)


def test_builtin_raman_profiles_declare_default_excitation():
    for profile_id in ("raman_raw", "raman_processed"):
        raw = ReaderFactory().profiles[profile_id + "@1.0"].raw
        assert raw["fields"]["excitation_nm"]["default"] == 532


def _write_archive_profile(tmp_path, extra_recognition="    extension: [.h5]\n"):
    """User archive profile: recognition entirely up to the user (the
    default helper declares the .h5 extension; pass another criterion or
    an empty string to replace it — nothing is hard-coded)."""
    (tmp_path / "archive_h5.profile.yaml").write_text(
        "profile:\n"
        "  id: archive_h5\n"
        '  version: "1.0"\n'
        "  recognition:\n"
        + extra_recognition
        + "  metadata:\n"
        "    mode: none\n"
        "  data:\n"
        "    reader: archive\n"
        "  representation: file\n"
        "  status: raw\n"
        "  import:\n"
        "    key: archive_h5\n"
        '    label: "Archive HDF5"\n',
        encoding="utf-8",
    )


def test_archive_profile_enrols_without_reading(tmp_path):
    """data.reader: archive: the file is attached (sha256, export,
    re-import) but never parsed — no axis, no curve, no analysis family
    required. The recognition rules are the user's YAML business."""
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )

    _write_archive_profile(tmp_path)
    path = tmp_path / "CDV_Bleu_A_spectre.h5"
    payload = bytes(range(256)) * 4  # arbitrary binary content, never parsed
    path.write_bytes(payload)
    panel = create_panel("Archive")
    zone = add_zone(panel, "CDV_Bleu_A")
    factory = ReaderFactory(user_profile_dirs=[tmp_path])
    profile = factory.classify(path)
    assert profile is not None and profile.id == "archive_h5"
    measurement = add_measurement(panel, path, zone.id, factory, tmp_path)
    assert measurement.type == "archive_h5"
    assert measurement.status == "raw"
    assert measurement.quantities == {}
    assert measurement.metadata["archived"] is True
    assert measurement.metadata["byte_size"] == len(payload)

    # the archived file travels in the export like any other attachment
    from artworkreport.services.html_export import build_export_document
    import base64 as b64

    document = build_export_document(panel, tmp_path, factory=factory)
    assert b64.b64encode(payload).decode() in document


def test_archive_profile_without_extension_criterion(tmp_path):
    """No extension required: file-name tokens (or any other declared
    criterion) are enough — the reader imposes nothing."""
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )

    _write_archive_profile(
        tmp_path, extra_recognition="    filename_contains_any: [NEUTRON]\n"
    )
    path = tmp_path / "CDV_Bleu_A_NEUTRON_scan"  # no extension at all
    path.write_bytes(b"\x00\x01binary-ish")
    panel = create_panel("Archive")
    zone = add_zone(panel, "CDV_Bleu_A")
    factory = ReaderFactory(user_profile_dirs=[tmp_path])
    profile = factory.classify(path)
    assert profile is not None and profile.id == "archive_h5"
    measurement = add_measurement(panel, path, zone.id, factory, tmp_path)
    assert measurement.type == "archive_h5"


def test_profile_without_recognition_criterion_classifies_nothing(tmp_path):
    """Safety net: a profile with NO recognition criterion would match
    every file (and steal classifications by tie-break) — it classifies
    nothing; at least one criterion must be declared."""
    (tmp_path / "catchall.profile.yaml").write_text(
        "profile:\n"
        "  id: catchall\n"
        '  version: "1.0"\n'
        "  status: raw\n",
        encoding="utf-8",
    )
    path = tmp_path / "mystery.dat"
    path.write_bytes(b"\x00\x01\x02")
    factory = ReaderFactory(user_profile_dirs=[tmp_path])
    assert factory.classify(path) is None


def test_user_profile_definition_is_embedded_at_enrolment(tmp_path):
    """\"Ajouter une mesure…\" with a USER profile: the YAML definition is
    embedded in the panel base, so reopening the object rebuilds a
    factory that can still read the measurement (bug reproduced from the
    GUI flow: only the plain key was stored, reopening failed with
    \"Unknown profile\")."""
    from artworkreport.persistence import panel_repository
    from artworkreport.profile_service import embedded_definitions
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )

    _write_archive_profile(tmp_path)
    path = tmp_path / "CDV_Bleu_A_spectre.h5"
    path.write_bytes(b"\x00\x01\x02fake-h5")
    panel = create_panel("Embarque")
    zone = add_zone(panel, "CDV_Bleu_A")
    factory = ReaderFactory(user_profile_dirs=[tmp_path])
    measurement = add_measurement(panel, path, zone.id, factory, tmp_path)

    # the definition (not the plain key) travels in the base
    value = panel.read_profiles["archive_h5@1.0"]
    assert value != "archive_h5@1.0"
    assert "reader: archive" in value
    panel_repository.save(panel, tmp_path / "Test.panel.json")

    # reopen exactly like the GUI (_build_factory)
    reloaded = panel_repository.load(tmp_path / "Test.panel.json")
    definitions = embedded_definitions(reloaded.read_profiles)
    assert "archive_h5@1.0" in definitions
    from artworkreport.profile_service import materialize_definitions

    directory = materialize_definitions(definitions, tmp_path / "mat")
    factory2 = ReaderFactory(user_profile_dirs=[str(directory)])
    dataset = factory2.read(path, measurement.profile)
    assert dataset.metadata["archived"] is True


def test_reassign_measurement_profile_service(tmp_path):
    """panel_service.reassign_measurement_profile: the file is re-read
    with the new profile (quantities/status follow, declared fields are
    re-applied), the type follows the new profile's import key, the
    point/name/notes are kept and the change is journalized."""
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel, reassign_measurement_profile,
    )

    _write_archive_profile(tmp_path)
    raman = tmp_path / "CDV_Bleu_A_300mW.txt"
    raman.write_text(
        "Data from test\n300mW\n"
        + "\n".join(f"{100.0 + i * 2.0}\t{1000 - i * 3}" for i in range(20))
        + "\n",
        encoding="utf-8", newline="",
    )
    panel = create_panel("Reassign")
    zone = add_zone(panel, "CDV_Bleu_A")
    factory = ReaderFactory()
    m = add_measurement(panel, raman, zone.id, factory, tmp_path, notes="ne pas perdre")
    m.name = "Raman_2"
    m.point = {"x": 12.0, "y": 34.0}
    reassign_measurement_profile(
        panel, m.id, tmp_path, ReaderFactory(user_profile_dirs=[tmp_path]),
        "archive_h5@1.0",
    )
    assert m.profile == "archive_h5@1.0"
    assert m.type == "archive_h5"  # the new profile's import key
    assert m.status == "raw"
    assert m.quantities == {}
    assert m.metadata["archived"] is True
    assert m.name == "Raman_2" and m.point == {"x": 12.0, "y": 34.0}
    assert m.notes == "ne pas perdre"
    assert any("reassigned" in entry["action"] for entry in panel.audit_log)
    # the new profile definition is embedded for the next reopen
    assert "reader: archive" in panel.read_profiles["archive_h5@1.0"]
    with pytest.raises(ValueError):
        reassign_measurement_profile(panel, m.id, tmp_path, factory, "nope@9")


def test_builtin_archive_generic_profile(tmp_path):
    """Shipped archive_generic profile (.arch): classified without
    competition, enrolled without reading, listed in the import blocks
    (no analysis family: importable, never plotted)."""
    from artworkreport.profile_service import import_blocks
    from artworkreport.services.panel_service import (
        add_measurement, add_zone, create_panel,
    )

    factory = ReaderFactory()
    path = tmp_path / "CDV_Bleu_A_spectre.arch"
    payload = b"\x00\x01\x02archived-bytes"
    path.write_bytes(payload)
    profile = factory.classify(path)
    assert profile is not None and profile.id == "archive_generic"
    block = next(b for b in import_blocks(factory.profiles) if b.key == "archive_generic")
    assert block.label == "Archive (.arch)" and block.analysis == ""

    from artworkreport.services.panel_service import create_panel, add_zone
    panel = create_panel("ArchG")
    zone = add_zone(panel, "CDV_Bleu_A")
    measurement = add_measurement(panel, path, zone.id, factory, tmp_path)
    assert measurement.type == "archive_generic"
    assert measurement.quantities == {}
    assert measurement.metadata["archived"] is True
    # in the analysis payloads: absent (no family)
    from artworkreport.plots.payload import analysis_types
    table = analysis_types(factory)
    assert not any("archive_generic" in keys for keys in table.values())
