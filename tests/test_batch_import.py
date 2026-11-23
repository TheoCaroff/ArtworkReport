import pathlib

from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import batch_import
from artworkreport.services.panel_service import add_zone, create_panel, register_data_root


def _make_lab(tmp_path: pathlib.Path) -> pathlib.Path:
    data = tmp_path / "labo"
    xrf = data / "XRF"
    opt = data / "Optique"
    xrf.mkdir(parents=True)
    opt.mkdir(parents=True)

    raw_counts = "\r\n".join(str(i * 2) for i in range(16))
    (xrf / "CDV_Bleu_A-xrf.mca").write_text(
        "# CDV_Bleu_A-xrf\r\n# MCA Channels: 16\r\n# Live time: 100,5\r\n"
        "# Calibration1: 0 0,0\r\n# Calibration2: 8 5,5\r\n# Calibration3: 15 10,0\r\n#\r\n"
        + raw_counts + "\r\n",
        encoding="utf-8",
    )
    (xrf / "CDV_Bleu_A-xrf_spectrum_SHIFTED_LINEAR.txt").write_text(
        "# CDV_Bleu_A-xrf_spectrum_SHIFTED_LINEAR\r\n# Original File: CDV_Bleu_A-xrf.mca\r\n"
        "# MCA Channels: 16\r\n# Calibration1: 0 0,0\r\n# Calibration2: 8 5,5\r\n#\r\n"
        + raw_counts + "\r\n",
        encoding="utf-8",
    )
    (opt / "Cluny_233_Blanc_A_TVIS__0__06.txt").write_text(
        "Data from node\r\n>>>>>Begin Spectral Data<<<<<\r\n"
        + "\r\n".join(f"{300 + i}\t{i}" for i in range(10)) + "\r\n",
        encoding="utf-8",
    )
    (opt / "Cluny_233_Blanc_A_TNIR__0__06.txt").write_text(
        "Data from node\r\n"
        + "\r\n".join(f"{900 + i}\t{45 + i}" for i in range(10)) + "\r\n",
        encoding="utf-8",
    )
    (opt / "Cluny_233_Blanc_A_TVIS_jointNIR.csv").write_text(
        "x;y\r\n X en nm; Y en %T\r\n"
        + "\r\n".join(f"{2500 - i * 10:.2f};{0.1 + i:.2f}" for i in range(10)) + "\r\n",
        encoding="utf-8",
    )
    (opt / "photo_panneau.jpg").write_bytes(b"\xff\xd8fake")
    (opt / "notes_de_labo.txt").write_text("texte non reconnu par aucun profil\n", encoding="utf-8")
    return data


def _panel_with_zones(data: pathlib.Path, panel_dir: pathlib.Path):
    panel = create_panel("Cluny_233")
    add_zone(panel, "CDV_Bleu_A", "Bleu")
    add_zone(panel, "Cluny_233_Blanc_A", "Blanc")
    register_data_root(panel, data / "XRF", panel_dir)
    register_data_root(panel, data / "Optique", panel_dir)
    return panel


def test_scan_proposes_zones_profiles_and_flags_unknown(tmp_path):
    data = _make_lab(tmp_path)
    panel_dir = tmp_path / "projet"
    panel_dir.mkdir()
    panel = _panel_with_zones(data, panel_dir)
    factory = ReaderFactory()

    proposals, unrecognized = batch_import.scan_files(panel, panel_dir, [data], factory)

    by_name = {p.filename: p for p in proposals}
    assert by_name["CDV_Bleu_A-xrf.mca"].zone.name == "CDV_Bleu_A"
    assert by_name["CDV_Bleu_A-xrf.mca"].profile_id == "xrf_mca"
    assert by_name["CDV_Bleu_A-xrf_spectrum_SHIFTED_LINEAR.txt"].status == "processed"
    assert by_name["Cluny_233_Blanc_A_TVIS__0__06.txt"].zone.name == "Cluny_233_Blanc_A"
    assert by_name["Cluny_233_Blanc_A_TVIS_jointNIR.csv"].profile_id == "optical_processed_joint"
    assert "photo_panneau.jpg" in unrecognized
    assert "notes_de_labo.txt" in unrecognized


def test_import_all_with_automatic_derivation(tmp_path):
    data = _make_lab(tmp_path)
    panel_dir = tmp_path / "projet"
    panel_dir.mkdir()
    panel = _panel_with_zones(data, panel_dir)

    report = batch_import.import_all(panel, panel_dir, [data], ReaderFactory())

    assert sorted(report["imported"]) == [
        "CDV_Bleu_A-xrf.mca",
        "CDV_Bleu_A-xrf_spectrum_SHIFTED_LINEAR.txt",
        "Cluny_233_Blanc_A_TNIR__0__06.txt",
        "Cluny_233_Blanc_A_TVIS__0__06.txt",
        "Cluny_233_Blanc_A_TVIS_jointNIR.csv",
    ]
    processed_xrf = next(
        m for m in panel.measurements if "SHIFTED" in m.source_file.filename
    )
    raw_xrf = next(
        m for m in panel.measurements if m.source_file.filename == "CDV_Bleu_A-xrf.mca"
    )
    assert processed_xrf.status == "processed"
    assert processed_xrf.derived_from["measurement_id"] == raw_xrf.id
    assert report["unrecognized"]


def test_manual_override_and_skip(tmp_path):
    data = _make_lab(tmp_path)
    panel_dir = tmp_path / "projet"
    panel_dir.mkdir()
    panel = _panel_with_zones(data, panel_dir)
    zone_manual = add_zone(panel, "CDV_Bleu_B", "Bleu")

    report = batch_import.import_all(
        panel, panel_dir, [data], ReaderFactory(),
        zone_overrides={"CDV_Bleu_A-xrf.mca": zone_manual.id},
        skip_filenames={"Cluny_233_Blanc_A_TNIR__0__06.txt"},
    )
    measurement = panel_service_measurement(panel, "CDV_Bleu_A-xrf.mca")
    assert measurement.zone_id == zone_manual.id
    assert "Cluny_233_Blanc_A_TNIR__0__06.txt" in report["skipped"]


def test_unknown_zone_goes_to_needs_manual(tmp_path):
    data = tmp_path / "labo2"
    (data / "Raman").mkdir(parents=True)
    (data / "Raman" / "PANNEAU_INCONNU_Rouge_A_300mW.txt").write_text(
        "\r\n".join(f"{100 + i}\t{i}" for i in range(10)) + "\r\n", encoding="utf-8"
    )
    panel_dir = tmp_path / "projet2"
    panel_dir.mkdir()
    panel = create_panel("Pan")
    add_zone(panel, "CDV_Bleu_A", "Bleu")

    report = batch_import.import_all(panel, panel_dir, [data], ReaderFactory())
    assert report["imported"] == []
    assert report["needs_manual"][0]["file"].endswith("300mW.txt")


def panel_service_measurement(panel, filename):
    return next(
        m for m in panel.measurements if m.source_file.filename == filename
    )
