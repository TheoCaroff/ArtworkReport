import shutil

import pytest

from artworkreport.model.panel import Panel
from artworkreport.services import file_integrity
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import panel_service
from artworkreport.services.association import match_zone, normalize, suggest_derivation
from artworkreport.services.panel_service import (
    add_measurement,
    add_photo,
    add_zone,
    create_panel,
    register_data_root,
    rename_zone,
)


def test_normalize_equivalences():
    assert normalize("233-Cluny-Blanc_C") == normalize("233_cluny_blanc_c")
    assert normalize("Bleu clair") == normalize("Bleu_clair")
    assert normalize("Été_2") == "ete_2"


def test_longest_prefix_wins():
    panel = create_panel("Pan")
    add_zone(panel, "Bleu")
    zone_light = add_zone(panel, "Bleu clair")
    matched, candidates = match_zone("bleu_clair_03.txt", panel.zones)
    assert matched is zone_light
    assert len(candidates) == 1


def test_zone_id_stable_across_rename():
    panel = create_panel("Pan")
    zone = add_zone(panel, "Bleu_1")
    previous = zone.id
    rename_zone(panel, zone.id, "Bleu_1_renommee")
    assert zone.id == previous
    assert zone.name == "Bleu_1_renommee"


def _build_project_with_measurement(panel_dir):
    panel = create_panel("Cluny_233")
    photo = add_photo(panel, panel_dir / "photos" / "panneau.jpg", panel_dir)
    zone = add_zone(panel, "CDV_Bleu_A", "Bleu", "", photo_id=photo.id)
    register_data_root(panel, panel_dir / "science" / "XRF", panel_dir)
    factory = ReaderFactory()
    measurement = add_measurement(
        panel, panel_dir / "science" / "XRF" / "CDV_Bleu_A-xrf.mca", zone.id, factory, panel_dir
    )
    return panel, zone, measurement


def test_full_cycle_then_directory_renamed(project):
    panel, zone, measurement = _build_project_with_measurement(project)
    assert measurement.type == "xrf"
    assert measurement.metadata["live_time"] == 100.5
    assert measurement.source_file.root_id

    report = file_integrity.relocation_report(panel, project, [project])
    assert report["changed"] == []

    shutil.move(project / "science" / "XRF", project / "science" / "XRF_2026")
    file_integrity.relocation_report(panel, project, [project])
    assert measurement.source_file.resolve_state == "resolved"
    assert "XRF_2026" in measurement.source_file.relative


def test_relocation_report_details_are_explicit(project):
    """The report carries one explicit entry per file: description, state,
    path, and whether the file actually moved."""
    panel, zone, measurement = _build_project_with_measurement(project)

    # untouched file: resolved, still at its recorded location
    report = file_integrity.relocation_report(panel, project, [project])
    detail = next(
        d for d in report["details"] if d["owner"] == f"measurement:{measurement.id}"
    )
    assert detail["state"] == "resolved"
    assert detail["relocated"] is False
    assert detail["filename"] == measurement.source_file.filename
    assert "mesure" in detail["description"]
    assert "Bleu" in detail["description"]

    # after the anchored directory is renamed, the entry reports the move
    shutil.move(project / "science" / "XRF", project / "science" / "XRF_2026")
    report = file_integrity.relocation_report(panel, project, [project])
    detail = next(
        d for d in report["details"] if d["owner"] == f"measurement:{measurement.id}"
    )
    assert detail["relocated"] is True
    assert "XRF_2026" in detail["path"]

    # a tampered file is reported as changed, never silently re-attached
    target = project / "science" / "XRF_2026" / "CDV_Bleu_A-xrf.mca"
    target.write_text("# tampered\r\n1\r\n2\r\n3\r\n", encoding="utf-8")
    report = file_integrity.relocation_report(panel, project, [project])
    detail = next(
        d for d in report["details"] if d["owner"] == f"measurement:{measurement.id}"
    )
    assert detail["state"] == "changed"


def test_directory_moved_to_external_location(tmp_path, project):
    panel, zone, measurement = _build_project_with_measurement(project)
    external = tmp_path / "exterieur"
    external.mkdir()
    shutil.move(str(project / "science"), external / "science")
    path = panel_service.resolve_measurement(panel, measurement.id, project, [external])
    assert path is not None
    assert path.exists()
    assert measurement.source_file.resolve_state == "resolved"


def test_modified_file_not_silently_reattached(project):
    panel, zone, measurement = _build_project_with_measurement(project)
    target = project / "science" / "XRF" / "CDV_Bleu_A-xrf.mca"
    stored_sha = measurement.source_file.sha256
    target.write_text("# tampered\r\n1\r\n2\r\n3\r\n", encoding="utf-8")
    report = file_integrity.relocation_report(panel, project, [project])
    assert report["changed"]
    assert measurement.source_file.sha256 == stored_sha
    assert measurement.source_file.resolve_state != "resolved"


def test_association_matching_on_real_names():
    panel = create_panel("Cluny_233")
    add_zone(panel, "Cluny_233_Blanc_A", "Blanc")
    add_zone(panel, "233-Cluny-Blanc_C", "Blanc")
    add_zone(panel, "13e-StUrb-Bleu01", "Bleu")

    cases = {
        "Cluny_233_Blanc_A_TVIS__0__06.txt": "Cluny_233_Blanc_A",
        "233-Cluny-Blanc_C-20-200-300s-He.mca": "233-Cluny-Blanc_C",
        "13e-StUrb-Bleu01-50-80-120s-He0_spectrum_RESAMPLED_LINEAR.txt": "13e-StUrb-Bleu01",
    }
    for filename, expected in cases.items():
        matched, _ = match_zone(filename, panel.zones)
        assert matched is not None and matched.name == expected, filename

    matched, candidates = match_zone("inconnu_total.txt", panel.zones)
    assert matched is None and candidates == []


def test_suggest_derivation_xrf_original_file(tmp_path, sample_dir, project):
    panel = create_panel("Pan")
    zone = add_zone(panel, "13e-StUrb-Bleu01")
    factory = ReaderFactory()
    raw_name = "13e-StUrb-Bleu01-20-200-300s-He3_spectrum.mca"
    raw_path = project / raw_name
    raw_path.write_text(
        "# raw\r\n# MCA Channels: 4\r\n# Live time: 1,0\r\n"
        "# Calibration1: 0 0,0\r\n# Calibration2: 2 1,0\r\n# Calibration3: 3 2,0\r\n#\r\n"
        "1\r\n2\r\n3\r\n4\r\n",
        encoding="utf-8",
    )
    raw_m = add_measurement(panel, raw_path, zone.id, factory, project)
    processed = add_measurement(
        panel,
        sample_dir / "13e-StUrb-Bleu01-20-200-300s-He3_spectrum_SHIFTED_LINEAR.txt",
        zone.id,
        factory,
        project,
    )
    suggestions = suggest_derivation(processed, panel)
    assert raw_m.id in suggestions

    processed.derived_from = {"measurement_id": raw_m.id, "description": "integer shift"}
    assert panel.measurement(processed.derived_from["measurement_id"]) is raw_m


def test_remove_zone_drops_measurements_and_keeps_audit():
    import os
    import tempfile

    from artworkreport.readers.reader_factory import ReaderFactory
    from artworkreport.services import panel_service

    with tempfile.TemporaryDirectory() as base:
        panel = panel_service.create_panel("233")
        panel_dir = os.path.join(base, "projet")
        os.makedirs(panel_dir, exist_ok=True)
        zone_a = panel_service.add_zone(panel, "Vert_A", "Vert")
        zone_b = panel_service.add_zone(panel, "Bleu_A", "Bleu")
        small = os.path.join(base, "science")
        os.makedirs(small, exist_ok=True)
        path = os.path.join(small, "Vert_A-xrf.mca")
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(
                "# Vert_A-xrf\r\n# MCA Channels: 4\r\n# Live time: 1,0\r\n#\r\n1\r\n2\r\n3\r\n4\r\n"
            )
        factory = ReaderFactory()
        panel_service.add_measurement(panel, path, zone_a.id, factory, panel_dir)
        panel_service.add_measurement(panel, path, zone_a.id, factory, panel_dir)

        removed = panel_service.remove_zone(panel, zone_a.id)
        assert removed == 2
        assert panel.zone(zone_a.id) is None
        assert len(panel.measurements) == 0
        assert zone_b.id in [z.id for z in panel.zones]
        assert any("removed" in entry["action"] for entry in panel.audit_log)

        with pytest.raises(ValueError):
            panel_service.remove_zone(panel, zone_a.id)


def test_match_zone_accepts_panel_prefix_inside_filename():
    from artworkreport.services import association
    from artworkreport.model.panel import Zone

    def zone(name):
        return Zone(id=f"z-{name.lower().replace('_','')}", name=name)

    vert_c = zone("Vert_C")
    matched, _ = association.match_zone(
        "CDV_Vert_C_FI_300mW_baseline_rubber_normalise_area.csv", [vert_c]
    )
    assert matched is vert_c

    matched, _ = association.match_zone(
        "CDV_Vert_C2_FI_300mW_baseline_rubber_normalise_area.csv", [vert_c]
    )
    assert matched is vert_c

    both = [vert_c, zone("Vert_C2")]
    matched, _ = association.match_zone(
        "CDV_Vert_C2_FI_300mW_baseline_rubber_normalise_area.csv", both
    )
    assert matched is both[1]

    matched, _ = association.match_zone(
        "CDV_Jaune_A_FI_300mW_baseline_rubber_normalise_area.csv", [vert_c]
    )
    assert matched is None


def test_match_zone_numbered_points_only_without_dedicated_zone():
    from artworkreport.services import association
    from artworkreport.model.panel import Zone

    def zone(name):
        return Zone(id=f"z-{name.lower().replace('_', '')}", name=name)

    vert_a = zone("Vert_A")
    matched, _ = association.match_zone(
        "CDV_Vert_A2_FI_300mW_baseline_rubber_normalise_area.csv", [vert_a]
    )
    assert matched is vert_a

    matched, _ = association.match_zone(
        "CDV_Vert_A2_FI_300mW_baseline_rubber_normalise_area.csv",
        [vert_a, zone("Vert_A2")],
    )
    assert matched.name == "Vert_A2"


def test_match_zone_matching_names_declared_on_measurements():
    from artworkreport.services import association, batch_import
    from artworkreport.model.panel import Zone

    def zone(name):
        return Zone(id=f"z-{name.lower().replace('_', '')}", name=name)

    vert_c = zone("Vert_C")
    vert_a = zone("Vert_A")

    panel = create_panel("Decl")
    panel.zones = [vert_c, vert_a]
    declared = batch_import._declared_matching_names(panel)
    assert declared == {}

    measured = panel_service.Measurement(
        id="m-1", zone_id=vert_c.id, type="raman_processed_glass",
        status="processed", source_file=None,
        matching_names=["Spectre_X7", "Autre_Nom"],
    )
    panel.measurements.append(measured)
    declared = batch_import._declared_matching_names(panel)

    matched, _ = association.match_zone(
        "run2026_spectre_x7_results.csv", panel.zones, declared
    )
    assert matched is vert_c
    matched, _ = association.match_zone(
        "CDV_Autre_Nom_treatment.csv", panel.zones, declared
    )
    assert matched is vert_c

    declared_ambiguous = {
        association.normalize("Spectre_X7"): [vert_c, vert_a]
    }
    matched, candidates = association.match_zone(
        "run2026_spectre_x7_results.csv", panel.zones, declared_ambiguous
    )
    assert matched is None and len(candidates) == 2


def test_legacy_matching_name_and_string_roots_normalized():
    import os
    import tempfile

    from artworkreport.readers.reader_factory import ReaderFactory
    from artworkreport.services import panel_service
    from artworkreport.model.panel import Measurement
    panel = create_panel("Legacy")
    zone = add_zone(panel, "Vert_C", "Vert")
    with tempfile.TemporaryDirectory() as base:
        panel_dir = os.path.join(base, "projet")
        os.makedirs(panel_dir, exist_ok=True)
        path = os.path.join(base, "dat.mca")
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("# d\r\n# MCA Channels: 4\r\n#\r\n1\r\n2\r\n3\r\n4\r\n")
        measurement = panel_service.add_measurement(
            panel, path, zone.id, ReaderFactory(), panel_dir
        )
    legacy_measurement = Measurement.from_dict(
        measurement.to_dict() | {"matching_name": " Old_Name "}
    )
    assert legacy_measurement.matching_names == ["Old_Name"]

    legacy_panel = Panel.from_dict(
        panel.to_dict() | {"instrument_roots": {"raman_raw": "r-aaaaaaaaaaaa"}}
    )
    assert legacy_panel.instrument_roots == {"raman_raw": ["r-aaaaaaaaaaaa"]}


def test_remove_measurement_keeps_others_and_drops_derivation_links():
    import os
    import tempfile

    from artworkreport.readers.reader_factory import ReaderFactory
    from artworkreport.services import panel_service

    with tempfile.TemporaryDirectory() as base:
        panel = panel_service.create_panel("Del")
        panel_dir = os.path.join(base, "projet")
        os.makedirs(panel_dir, exist_ok=True)
        zone = panel_service.add_zone(panel, "Vert_C", "Vert")
        small = os.path.join(base, "science")
        os.makedirs(small, exist_ok=True)
        raw_path = os.path.join(small, "Vert_C_raw.mca")
        proc_path = os.path.join(small, "Vert_C_proc.mca")
        for path in (raw_path, proc_path):
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write("# Vert_C\r\n# MCA Channels: 4\r\n#\r\n1\r\n2\r\n3\r\n4\r\n")
        factory = ReaderFactory()
        raw = panel_service.add_measurement(panel, raw_path, zone.id, factory, panel_dir)
        processed = panel_service.add_measurement(
            panel, proc_path, zone.id, factory, panel_dir
        )
        processed.derived_from = {
            "measurement_id": raw.id, "description": "test"
        }

        panel_service.remove_measurement(panel, raw.id)
        assert panel.measurement(raw.id) is None
        assert panel.measurement(processed.id) is processed
        assert processed.derived_from == {}
        assert panel.zone(zone.id) is zone
        assert "removed from zone" in panel.audit_log[-1]["action"]

        with pytest.raises(ValueError):
            panel_service.remove_measurement(panel, raw.id)


def test_zone_alternate_names_drive_association():
    from artworkreport.model.panel import Zone
    from artworkreport.services import association, batch_import

    panel = create_panel("Alt")
    vert = Zone(id="z-vert", name="Vert_C")
    vert.alternate_names = ["Petit_Vert", "vert clair 2"]
    panel.zones = [vert]

    declared = batch_import._declared_matching_names(panel)
    matched, candidates = association.match_zone(
        "run7_petit_vert_exp.txt", panel.zones, declared
    )
    assert matched is vert
    assert candidates == [vert]
    matched, _ = association.match_zone(
        "scan_Vert_C2_joint.csv", panel.zones, declared
    )
    assert matched is vert
