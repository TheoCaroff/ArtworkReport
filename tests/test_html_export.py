import hashlib
import json
import pathlib
import re

from artworkreport.model.file_ref import FileRef
from artworkreport.model.panel import Measurement, Panel, Photo, Zone
from artworkreport.services.file_integrity import make_file_ref
from artworkreport.services.html_export import (
    EXPORT_FORMAT,
    build_export_document,
    write_html_export,
)


def _make_panel(tmp_path: pathlib.Path) -> Panel:
    panel = Panel(name="Ba25", building="Cathédrale", location="Bayonne")
    zone = Zone(id="", name="Rouge A", color_group="Rouge")
    panel.zones.append(zone)
    source = tmp_path / "Ba25_A-xrf.mca"
    source.write_text("# fake\n" + "\n".join(str(i) for i in range(10)) + "\n",
                      encoding="utf-8")
    panel.measurements.append(
        Measurement(
            id="",
            zone_id=zone.id,
            type="xrf",
            status="raw",
            name="XRF_1",
            source_file=make_file_ref(source, tmp_path),
        )
    )
    photo_src = tmp_path / "photo.jpg"
    photo_src.write_bytes(b"\xff\xd8fake-jpeg-bytes")
    panel.photos.append(Photo(id="", file=make_file_ref(photo_src, tmp_path)))
    return panel


def test_manifest_describes_the_export(tmp_path):
    panel = _make_panel(tmp_path)
    document = build_export_document(panel, tmp_path)
    match = re.search(
        r'<script id="ar-manifest" type="application/json">(.*?)</script>',
        document, re.DOTALL,
    )
    assert match, "manifest block missing"
    manifest = json.loads(match.group(1))
    assert manifest["format"] == EXPORT_FORMAT
    assert manifest["panel_id"] == panel.id
    assert manifest["panel_name"] == "Ba25"


def test_panel_data_and_notes_are_embedded(tmp_path):
    panel = _make_panel(tmp_path)
    panel.notes = "Panneau de référence."
    document = build_export_document(panel, tmp_path)
    assert 'id="ar-data"' in document
    assert "Panneau de référence." in document
    assert "Ba25_A-xrf.mca" in document


def test_photo_is_embedded_as_data_uri(tmp_path):
    panel = _make_panel(tmp_path)
    document = build_export_document(panel, tmp_path)
    assert "data:image/jpeg;base64," in document


def test_attachment_carries_source_sha256(tmp_path):
    panel = _make_panel(tmp_path)
    document = build_export_document(panel, tmp_path)
    source = tmp_path / "Ba25_A-xrf.mca"
    expected = hashlib.sha256(source.read_bytes()).hexdigest()
    assert expected in document


def test_export_without_attachments_omits_data_uris(tmp_path):
    panel = _make_panel(tmp_path)
    document = build_export_document(panel, tmp_path, include_attachments=False)
    assert "data:application/octet-stream;base64," not in document
    assert "Ba25_A-xrf.mca" in document


def test_write_html_export_writes_a_complete_document(tmp_path):
    panel = _make_panel(tmp_path)
    target = tmp_path / "out" / "Ba25.html"
    result = write_html_export(panel, tmp_path, target)
    assert result == target
    content = target.read_text(encoding="utf-8")
    assert content.startswith("<!DOCTYPE html>")
    assert 'id="ar-data"' in content


def _make_xrf_panel(tmp_path: pathlib.Path) -> Panel:
    panel = Panel(name="i18n")
    zone = Zone(id="", name="Rouge A", color_group="Rouge")
    panel.zones.append(zone)
    source = tmp_path / "Ba25_A-xrf.mca"
    source.write_text("# fake\n" + "\n".join(str(i) for i in range(10)) + "\n",
                      encoding="utf-8")
    panel.measurements.append(
        Measurement(
            id="",
            zone_id=zone.id,
            type="xrf",
            status="raw",
            name="XRF_1",
            source_file=make_file_ref(source, tmp_path),
        )
    )
    return panel


def test_tab_titles_are_translated(tmp_path, monkeypatch):
    from artworkreport import i18n

    panel = _make_xrf_panel(tmp_path)
    monkeypatch.setattr(i18n, "settings_path", lambda: tmp_path / "settings.json")

    i18n.set_language("fr", persist=False)
    doc_fr = build_export_document(panel, tmp_path)
    assert "Spectres XRF" in doc_fr

    i18n.set_language("en", persist=False)
    doc_en = build_export_document(panel, tmp_path)
    assert "XRF spectra" in doc_en
    assert "Spectres XRF" not in doc_en


def test_status_group_titles_are_translated(tmp_path, monkeypatch):
    from artworkreport import i18n

    panel = _make_xrf_panel(tmp_path)
    monkeypatch.setattr(i18n, "settings_path", lambda: tmp_path / "settings.json")

    i18n.set_language("en", persist=False)
    doc_en = build_export_document(panel, tmp_path)
    assert "Raw measurements" in doc_en
    assert "Processed measurements" in doc_en

    i18n.set_language("fr", persist=False)
    doc_fr = build_export_document(panel, tmp_path)
    assert "Mesures brutes" in doc_fr
    assert "Mesures traitées" in doc_fr


def test_export_draws_measurement_points_and_filters_by_photo(tmp_path):
    """The HTML report draws the measurement localization points (clickable,
    highlighting their measurement row) and never draws a zone on a photo
    other than its own (each photo has its own resolution)."""
    panel = _make_panel(tmp_path)
    zone = panel.zones[0]
    zone.photo_id = panel.photos[0].id
    panel.measurements[0].point = {"x": 42.0, "y": 17.0}
    document = build_export_document(panel, tmp_path)

    # measurement rows carry their id (used by the point click highlight)
    assert 'data-measurement-id="m-' in document
    # the bootstrap draws the points and reacts to their click
    assert "data-measurement" in document
    assert "measureClick" in document
    # zones are filtered per photo; circle radii follow the displayed scale
    assert "zone.photo_id !== photoId" in document
    assert "10 * scale" in document
    assert "6 * scale" in document
    assert 'window.addEventListener("resize", draw)' in document
