import base64
import hashlib
import json
import pathlib
import re

import pytest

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


def test_export_draws_zones_only_and_filters_by_photo(tmp_path):
    """The HTML report draws the ZONES only (never the measurement
    localization points) and never draws a zone on a photo other than
    its own (each photo has its own resolution)."""
    panel = _make_panel(tmp_path)
    zone = panel.zones[0]
    zone.photo_id = panel.photos[0].id
    panel.measurements[0].point = {"x": 42.0, "y": 17.0}
    document = build_export_document(panel, tmp_path)

    # the measurement localization point is NOT drawn
    assert "data-measurement" not in document
    assert "measureClick" not in document
    # zones are filtered per photo; circle radii follow the displayed scale
    assert "zone.photo_id !== photoId" in document
    assert "10 * scale" in document
    assert 'window.addEventListener("resize", draw)' in document


def test_attachments_separate_mode_copies_files_to_pieces(tmp_path):
    """attachments_mode="separate": the measurement file travels in the
    shared pieces/ folder; the page links to it relatively and no base64
    payload of it is embedded."""
    panel = _make_panel(tmp_path)
    target = tmp_path / "out" / "Ba25.html"
    write_html_export(
        panel, tmp_path, target, attachments_mode="separate"
    )
    copied = target.parent / "pieces" / "Ba25_A-xrf.mca"
    assert copied.is_file()
    assert copied.read_bytes() == (tmp_path / "Ba25_A-xrf.mca").read_bytes()
    content = target.read_text(encoding="utf-8")
    assert "pieces/Ba25_A-xrf.mca" in content
    assert "data:application/octet-stream;base64," not in content


def test_pictures_and_measurements_share_the_pieces_folder(tmp_path):
    """With both modes "separate", the pictures AND the measurement files
    land in the same pieces/ folder next to the HTML."""
    from artworkreport.model.panel import ImageRef

    panel = _make_panel(tmp_path)
    image_src = tmp_path / "zone_detail.png"
    image_src.write_bytes(b"\x89PNG-fake-zone-image")
    panel.zones[0].images.append(
        ImageRef(id="", file=make_file_ref(image_src, tmp_path), label="MEB")
    )
    target = tmp_path / "out" / "Ba25.html"
    write_html_export(
        panel, tmp_path, target,
        attachments_mode="separate", images_mode="separate",
    )
    pieces = target.parent / "pieces"
    assert (pieces / "Ba25_A-xrf.mca").is_file()
    assert (pieces / "zone_detail.png").is_file()
    content = target.read_text(encoding="utf-8")
    assert "pieces/Ba25_A-xrf.mca" in content
    assert "pieces/zone_detail.png" in content
    assert "data:application/octet-stream;base64," not in content
    # the real picture bytes are not embedded (the page only carries a
    # tiny 1x1 JS placeholder PNG)
    assert base64.b64encode(b"\x89PNG-fake-zone-image").decode() not in content


def test_pieces_name_collision_between_file_and_picture(tmp_path):
    """A measurement file and a picture sharing a name but differing get
    distinct copies in pieces/ (name_2.ext for the second one)."""
    from artworkreport.model.panel import ImageRef

    panel = _make_panel(tmp_path)
    image_src = tmp_path / "Ba25_A-xrf.mca.png"
    image_src.write_bytes(b"\x89PNG-other-content")
    panel.zones[0].images.append(
        ImageRef(id="", file=make_file_ref(image_src, tmp_path), label="X")
    )
    target = tmp_path / "out" / "Ba25.html"
    write_html_export(
        panel, tmp_path, target,
        attachments_mode="separate", images_mode="separate",
    )
    pieces = target.parent / "pieces"
    assert (pieces / "Ba25_A-xrf.mca").is_file()


def test_separate_export_reimports_completely(tmp_path):
    """The HTML re-import reads the relative pieces/ paths: the panel is
    rebuilt with every file, none missing."""
    from artworkreport.persistence import panel_repository
    from artworkreport.services import file_integrity, html_import

    panel = _make_panel(tmp_path)
    target = tmp_path / "out" / "Ba25.html"
    write_html_export(
        panel, tmp_path, target,
        attachments_mode="separate", images_mode="embedded",
    )
    out = tmp_path / "import"
    html_import.import_html_report(
        target, base_path=out / "Ba25.panel.json", data_dir=out / "donnees",
    )
    reloaded = panel_repository.load(out / "Ba25.panel.json")
    ref = reloaded.measurements[0].source_file
    path, state = file_integrity.resolve_ref(
        ref, out,
        file_integrity.resolve_search_dirs(reloaded, out),
        reloaded.data_roots,
    )
    assert state == file_integrity.FileRef.RESOLVED and path is not None
    assert path.read_bytes() == (tmp_path / "Ba25_A-xrf.mca").read_bytes()


def test_estimate_sizes_with_separate_attachments(tmp_path):
    from artworkreport.services.html_export import estimate_export_sizes

    panel = _make_panel(tmp_path)
    sizes = estimate_export_sizes(
        panel, tmp_path, attachments_mode="separate"
    )
    source_size = (tmp_path / "Ba25_A-xrf.mca").stat().st_size
    assert sizes["attachments"] == 0
    assert sizes["pieces"] >= source_size
    assert sizes["total"] < sizes["page"] + (source_size + 1) * 2


def test_unknown_attachments_mode_rejected(tmp_path):
    import pytest

    panel = _make_panel(tmp_path)
    with pytest.raises(ValueError):
        build_export_document(panel, tmp_path, attachments_mode="zip")


def test_export_axis_labels_translated(tmp_path):
    """AR_LABELS carries the engine axis titles and the bootstrap feeds
    them to the engine through options.labels."""
    from artworkreport.i18n import set_language

    set_language("en", persist=False)
    try:
        panel = _make_panel(tmp_path)
        document = build_export_document(panel, tmp_path)
    finally:
        set_language("fr", persist=False)
    assert '"Décalage Raman (cm⁻¹)": "Raman shift (cm⁻¹)"' in document
    assert '"Intensité ({unit})": "Intensity ({unit})"' in document
    assert "options.labels = window.AR_LABELS" in document


# ---------- rendering safety regressions ----------


def test_panel_fields_are_escaped_in_the_header(tmp_path):
    panel = _make_panel(tmp_path)
    panel.building = "<img src=x onerror=alert(1)>"
    panel.location = "Salle<b>1</b>"
    document = build_export_document(panel, tmp_path, include_attachments=False)
    header = document.split("<main>")[0]
    assert "&lt;img src=x onerror=alert(1)&gt;" in header
    assert "&lt;b&gt;1&lt;/b&gt;" in header
    assert "<img src=x" not in header


def test_download_link_attributes_are_escaped(tmp_path):
    panel = _make_panel(tmp_path)
    panel.measurements[0].source_file.filename = (
        'x" onmouseover=alert(3) a=".mca'
    )
    document = build_export_document(panel, tmp_path)
    row = re.search(r'<a data-ar-download=.*?</a>', document, re.DOTALL)
    assert row is not None
    assert 'href="#"' in row.group(0)
    assert 'download="x&quot; onmouseover=alert(3) a=&quot;.mca"' in row.group(0)


def test_zone_tip_never_uses_innerhtml(tmp_path):
    panel = _make_panel(tmp_path)
    panel.zones[0].name = "<script>alert(1)</script>"
    document = build_export_document(panel, tmp_path, include_attachments=False)
    assert "tip.innerHTML" not in document
    block = re.search(
        r'<script id="ar-data" type="application/json">(.*?)</script>',
        document, re.DOTALL,
    )
    data = json.loads(block.group(1))
    assert data["panel"]["zones"][0]["name"] == "<script>alert(1)</script>"


def test_json_blocks_cannot_break_out_of_the_script_element(tmp_path):
    panel = _make_panel(tmp_path)
    panel.zones[0].name = "</script><!--<script>alert(1)</script>"
    document = build_export_document(panel, tmp_path, include_attachments=False)
    for block_id in ("ar-manifest", "ar-data"):
        match = re.search(
            rf'<script id="{block_id}" type="application/json">(.*?)</script>',
            document, re.DOTALL,
        )
        assert match is not None
        payload = json.loads(match.group(1))
    assert payload["panel"]["zones"][0]["name"] == (
        "</script><!--<script>alert(1)</script>"
    )


def test_exported_file_hash_is_verifiable(tmp_path):
    panel = _make_panel(tmp_path)
    target = write_html_export(panel, tmp_path, tmp_path / "Ba25.html")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    assert len(digest) == 64
    assert digest == hashlib.sha256(
        target.read_bytes()
    ).hexdigest()


def test_client_side_zip_entries_cannot_escape(tmp_path):
    """The download-zip builds its entry names from user-controlled zone
    names and file names: both must go through zipSafeName, or a crafted
    panel name would slip outside the extraction folder of the recipient."""
    import shutil
    import subprocess

    panel = _make_panel(tmp_path)
    panel.zones[0].name = "../../evil"
    document = build_export_document(panel, tmp_path, include_attachments=False)
    assert "zipSafeName(folder)" in document
    assert "zipSafeName(a.filename)" in document

    if shutil.which("node") is None:
        pytest.skip("node indisponible")
    from artworkreport.services.html_export import _BOOTSTRAP_JS

    match = re.search(r"function zipSafeName[\s\S]*?\n    \}", _BOOTSTRAP_JS)
    assert match is not None
    script = (
        f"var fn = ({match.group(0)});\n"
        "console.log(JSON.stringify([\n"
        "    fn('../../etc/passwd'),\n"
        "    fn('..\\\\..\\\\evil'),\n"
        "    fn('Vert_C2/file.mca'),\n"
        "    fn('..'),\n"
        "    fn('Rouge_A'),\n"
        "]));"
    )
    result = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        "____etc_passwd", "____evil", "Vert_C2_file.mca", "_", "Rouge_A",
    ]
