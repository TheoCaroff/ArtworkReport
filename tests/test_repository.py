import json

import pytest

from artworkreport.model.file_ref import FileRef
from artworkreport.persistence import panel_repository
from artworkreport.services.panel_service import (
    add_measurement,
    add_photo,
    add_zone,
    create_panel,
    register_data_root,
)
from artworkreport.readers.reader_factory import ReaderFactory


def _build(project):
    panel = create_panel("CDV", building="Abbatiale", location="Cluny")
    photo = add_photo(panel, project / "photos" / "panneau.jpg", project)
    zone = add_zone(panel, "CDV_Bleu_A", "Bleu", "Bleu clair", photo_id=photo.id)
    register_data_root(panel, project / "science" / "XRF", project)
    measurement = add_measurement(
        panel,
        project / "science" / "XRF" / "CDV_Bleu_A-xrf.mca",
        zone.id,
        ReaderFactory(),
        project,
    )
    return panel, photo, zone, measurement


def test_roundtrip_preserves_ids_and_data(project, tmp_path):
    panel, photo, zone, measurement = _build(project)
    target = project / "CDV.panel.json"
    panel_repository.save(panel, target)

    reloaded = panel_repository.load(target)
    assert reloaded.id == panel.id
    assert reloaded.zones[0].id == zone.id
    assert reloaded.measurements[0].id == measurement.id
    assert reloaded.main_photo_id == photo.id
    assert reloaded.data_roots[0].anchor_filename.startswith(".artworkreport-anchor-")

    text = target.read_text(encoding="utf-8")
    assert '"schema_version": 3' in text
    json.loads(text)


def test_backup_created_on_second_save(project):
    panel, *_ = _build(project)
    target = project / "CDV.panel.json"
    panel_repository.save(panel, target)
    panel.name = "CDV v2"
    panel_repository.save(panel, target)
    backup = target.with_name(target.name + ".bak")
    assert backup.exists()
    assert json.loads(backup.read_text(encoding="utf-8"))["panel"]["name"] == "CDV"
    assert json.loads(target.read_text(encoding="utf-8"))["panel"]["name"] == "CDV v2"


def test_schemas_rejects_bad_zone_id(project):
    panel, *_ = _build(project)
    target = project / "bad.panel.json"
    document = panel.to_dict()
    document["zones"][0]["id"] = "not-a-valid-id"
    with pytest.raises(Exception):
        panel_repository.validate_document(document)


def test_photo_file_ref_pointing_inside_project(project):
    panel, photo, *_ = _build(project)
    assert photo.file.relative.startswith("photos/")
    assert photo.file.filename == "panneau.jpg"
    assert len(photo.file.sha256) == 64


def test_dirty_flag_tracks_unsaved_changes(project):
    panel = create_panel("233_Cluny")
    panel_dir = project
    # a brand-new panel is unsaved by definition (nothing on disk yet)
    assert panel.dirty is True
    panel_repository.save(panel, panel_dir / "233_Cluny.panel.json")
    assert panel.dirty is False
    add_zone(panel, "CDV_Nouvelle_A")
    assert panel.dirty is True

    target = panel_dir / "233_Cluny.panel.json"
    panel_repository.save(panel, target)
    assert panel.dirty is False

    loaded = panel_repository.load(target)
    assert loaded.dirty is False
    document = panel_repository.validate_document(panel.to_dict()) or panel.to_dict()
    assert "dirty" not in document

    add_zone(panel, "CDV_Nouvelle_B")
    assert panel.dirty is True
