"""Tests of the HTML re-import (round trip with the export)."""

from __future__ import annotations

import hashlib
import json
import pathlib
import re

import pytest

from artworkreport.model.panel import ImageRef, Measurement, Panel, Photo, Zone
from artworkreport.persistence import panel_repository
from artworkreport.profile_service import Profile
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import file_integrity, html_import
from artworkreport.services.file_integrity import make_file_ref
from artworkreport.services.html_export import (
    build_export_document,
    write_html_export,
)


def _make_panel(tmp_path: pathlib.Path) -> Panel:
    panel = Panel(name="Ba25", building="Cathédrale", location="Bayonne")
    zone = Zone(id="", name="Rouge A", color_group="Rouge")
    panel.zones.append(zone)
    source = tmp_path / "Ba25_A-xrf.mca"
    source.write_text(
        "# fake\n" + "\n".join(str(i) for i in range(10)) + "\n",
        encoding="utf-8",
    )
    measurement = Measurement(
        id="",
        zone_id=zone.id,
        type="xrf",
        status="raw",
        name="XRF_1",
        source_file=make_file_ref(source, tmp_path),
    )
    panel.measurements.append(measurement)
    photo_src = tmp_path / "photo.jpg"
    photo_src.write_bytes(b"\xff\xd8fake-jpeg-bytes")
    panel.photos.append(Photo(id="", file=make_file_ref(photo_src, tmp_path)))

    zone_png = tmp_path / "zone_detail.png"
    zone_png.write_bytes(b"\x89PNG-fake-zone-image")
    zone.images.append(
        ImageRef(
            id="",
            file=make_file_ref(zone_png, tmp_path),
            label="MEB",
            notes="détail",
        )
    )
    measure_png = tmp_path / "mesure_capture.png"
    measure_png.write_bytes(b"\x89PNG-fake-measure-image")
    measurement.images.append(
        ImageRef(id="", file=make_file_ref(measure_png, tmp_path), label="IVC")
    )
    return panel


def _export(panel: Panel, panel_dir: pathlib.Path, target: pathlib.Path,
            **kwargs) -> pathlib.Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build_export_document(panel, panel_dir, **kwargs),
                      encoding="utf-8")
    return target


def _resolved(panel: Panel, panel_dir: pathlib.Path, ref) -> pathlib.Path | None:
    path, state = file_integrity.resolve_ref(
        ref, panel_dir,
        file_integrity.resolve_search_dirs(panel, panel_dir),
        panel.data_roots,
    )
    if state == file_integrity.FileRef.RESOLVED:
        return path
    return None


def test_round_trip_restores_panel_and_files(tmp_path):
    panel = _make_panel(tmp_path)
    export = _export(panel, tmp_path, tmp_path / "export" / "Ba25.html")
    out = tmp_path / "import"
    result = html_import.import_html_report(
        export, base_path=out / "Ba25.panel.json", data_dir=out / "donnees",
    )
    assert (out / "Ba25.panel.json").exists()
    reloaded = panel_repository.load(out / "Ba25.panel.json")
    assert reloaded.id == panel.id
    assert [z.id for z in reloaded.zones] == [z.id for z in panel.zones]
    assert [m.id for m in reloaded.measurements] == [
        m.id for m in panel.measurements
    ]
    photo = _resolved(reloaded, out, reloaded.photos[0].file)
    assert photo is not None
    assert photo.read_bytes() == b"\xff\xd8fake-jpeg-bytes"
    source = _resolved(reloaded, out, reloaded.measurements[0].source_file)
    assert source is not None
    assert source.read_bytes() == (tmp_path / "Ba25_A-xrf.mca").read_bytes()
    zone_image = _resolved(reloaded, out, reloaded.zones[0].images[0].file)
    assert zone_image is not None
    assert zone_image.read_bytes() == b"\x89PNG-fake-zone-image"
    assert reloaded.zones[0].images[0].label == "MEB"
    assert reloaded.zones[0].images[0].notes == "détail"
    measure_image = _resolved(
        reloaded, out, reloaded.measurements[0].images[0].file
    )
    assert measure_image is not None
    assert result.extracted_files == 4
    assert result.missing_files == 0
    assert result.mismatched_files == 0
    log = " ".join(entry["action"] for entry in reloaded.audit_log)
    assert "panel imported from Ba25.html" in log


def test_extracted_files_live_under_the_chosen_data_dir(tmp_path):
    panel = _make_panel(tmp_path)
    export = _export(panel, tmp_path, tmp_path / "Ba25.html")
    out = tmp_path / "import"
    result = html_import.import_html_report(
        export, base_path=out / "Ba25.panel.json", data_dir=out / "donnees",
    )
    assert result.data_dir == out / "donnees"
    photo = _resolved(result.panel, out, result.panel.photos[0].file)
    assert out / "donnees" in photo.parents
    source = _resolved(result.panel, out, result.panel.measurements[0].source_file)
    assert (out / "donnees") in source.parents
    assert source.parent.name == "XRF brut"
    assert (result.data_dir / ".artworkreport-anchor-").parent.exists()
    assert any(
        path.name.startswith(".artworkreport-anchor-")
        for path in (out / "donnees").iterdir()
    )


def test_import_without_replace_refuses_an_existing_base(tmp_path):
    panel = _make_panel(tmp_path)
    export = _export(panel, tmp_path, tmp_path / "Ba25.html")
    out = tmp_path / "import"
    kwargs = {"base_path": out / "Ba25.panel.json", "data_dir": out / "donnees"}
    html_import.import_html_report(export, **kwargs)
    with pytest.raises(html_import.HtmlImportError):
        html_import.import_html_report(export, **kwargs)
    result = html_import.import_html_report(export, replace=True, **kwargs)
    assert result.panel.id == panel.id
    assert (out / "Ba25.panel.json.bak").exists()


def test_export_without_attachments_imports_as_missing(tmp_path):
    panel = _make_panel(tmp_path)
    export = _export(
        panel, tmp_path, tmp_path / "Ba25.html", include_attachments=False,
    )
    out = tmp_path / "import"
    result = html_import.import_html_report(
        export, base_path=out / "Ba25.panel.json", data_dir=out / "donnees",
    )
    assert result.missing_files >= 2
    state = file_integrity.resolve_ref(
        result.panel.measurements[0].source_file, out,
        file_integrity.resolve_search_dirs(result.panel, out),
        result.panel.data_roots,
    )[1]
    assert state == file_integrity.FileRef.NEEDS_RELOCATION


def test_modified_embedded_file_is_never_attached(tmp_path):
    panel = _make_panel(tmp_path)
    export = _export(panel, tmp_path, tmp_path / "Ba25.html")
    tampered = export.read_text(encoding="utf-8").replace(
        "/9hmYWtlLWpwZWctYnl0ZXM=", "LzloTVlXdGxJUHdlY3RZcmNuMHFaUT09"
    )
    assert tampered != export.read_text(encoding="utf-8")
    export.write_text(tampered, encoding="utf-8")
    out = tmp_path / "import"
    result = html_import.import_html_report(
        export, base_path=out / "Ba25.panel.json", data_dir=out / "donnees",
    )
    assert result.mismatched_files == 1
    assert _resolved(result.panel, out, result.panel.photos[0].file) is None


def test_read_manifest_rejects_a_foreign_html(tmp_path):
    foreign = tmp_path / "page.html"
    foreign.write_text("<html><body>bonjour</body></html>", encoding="utf-8")
    with pytest.raises(html_import.HtmlImportError):
        html_import.read_manifest(foreign)


def test_read_manifest_rejects_a_newer_export_version(tmp_path):
    panel = _make_panel(tmp_path)
    export = _export(panel, tmp_path, tmp_path / "Ba25.html")
    future = export.read_text(encoding="utf-8").replace(
        '"version": 1', '"version": 99', 1
    )
    export.write_text(future, encoding="utf-8")
    with pytest.raises(html_import.HtmlImportError):
        html_import.read_manifest(export)


def test_embedded_profile_definition_travels_and_is_loadable(tmp_path):
    panel = _make_panel(tmp_path)
    definition = (
        "profile:\n"
        "  id: monprofil\n"
        "  version: '1'\n"
        "  recognition:\n"
        "    extension: .xyz\n"
        "  status: raw\n"
    )
    panel.read_profiles["monprofil@1"] = definition
    export = _export(panel, tmp_path, tmp_path / "Ba25.html")
    out = tmp_path / "import"
    result = html_import.import_html_report(
        export, base_path=out / "Ba25.panel.json", data_dir=out / "donnees",
    )
    profile_file = out / "donnees" / "profils-artworkreport" / "monprofil@1.yaml"
    assert profile_file.read_text(encoding="utf-8") == definition
    assert result.panel.read_profiles["monprofil@1"] == definition
    factory = ReaderFactory(user_profile_dirs=[str(result.profiles_dir)])
    assert "monprofil@1" in factory.profiles
    assert factory.profiles["monprofil@1"].raw["status"] == "raw"


def test_export_embeds_the_factory_profiles_of_the_panel(tmp_path):
    panel = _make_panel(tmp_path)
    profile = Profile(
        id="perso", version="2",
        raw={"profile": {"id": "perso", "version": "2", "status": "raw"}},
    )
    panel.read_profiles["perso@2"] = "perso@2"
    factory = ReaderFactory()
    factory.profiles["perso@2"] = profile
    export = _export(panel, tmp_path, tmp_path / "Ba25.html", factory=factory)
    out = tmp_path / "import"
    result = html_import.import_html_report(
        export, base_path=out / "Ba25.panel.json", data_dir=out / "donnees",
    )
    assert "perso@2" in result.panel.read_profiles
    assert result.panel.read_profiles["perso@2"] != "perso@2"
    factory_imported = ReaderFactory(user_profile_dirs=[str(result.profiles_dir)])
    assert "perso@2" in factory_imported.profiles


def test_builtin_profiles_are_not_embedded(tmp_path):
    panel = _make_panel(tmp_path)
    panel.measurements[0].profile = "xrf_mca@1.0"
    panel.read_profiles["xrf_mca@1.0"] = "xrf_mca@1.0"
    export = _export(
        panel, tmp_path, tmp_path / "Ba25.html", factory=ReaderFactory(),
    )
    match = re.search(
        r'<script id="ar-data" type="application/json">(.*?)</script>',
        export.read_text(encoding="utf-8"), re.DOTALL,
    )
    import json

    data = json.loads(match.group(1))
    assert data["profiles"] == {}


def test_estimate_export_sizes_matches_the_files(tmp_path):
    from artworkreport.services import html_export

    panel = _make_panel(tmp_path)
    sizes = html_export.estimate_export_sizes(panel, tmp_path)
    photo_size = (tmp_path / "photo.jpg").stat().st_size
    source_size = (tmp_path / "Ba25_A-xrf.mca").stat().st_size
    images_size = 20 + 23
    assert sizes["photo"] == photo_size
    assert sizes["attachments"] == source_size
    assert sizes["images"] == images_size
    assert sizes["fixed"] > 0
    assert sizes["page"] > 0
    assert sizes["total"] == sizes["page"] + (
        photo_size + source_size + images_size
    ) * 4 // 3


def test_estimate_matches_the_real_document_size(tmp_path):
    """Each embedded payload is written twice (ar-data JSON + rendered
    tag): the estimate must match the real file within a few kB."""
    from artworkreport.services import html_export

    panel = _make_panel(tmp_path)
    estimate = html_export.estimate_export_sizes(panel, tmp_path)["total"]
    actual = len(build_export_document(panel, tmp_path).encode("utf-8"))
    assert abs(actual - estimate) < 8192


def test_estimate_export_sizes_follows_the_options(tmp_path):
    from artworkreport.services import html_export

    panel = _make_panel(tmp_path)
    sizes = html_export.estimate_export_sizes(
        panel, tmp_path, include_attachments=False, images_mode="none",
    )
    assert sizes["attachments"] == 0
    assert sizes["images"] == 0
    assert sizes["photo"] == (tmp_path / "photo.jpg").stat().st_size
    assert sizes["total"] == (
        sizes["page"] + sizes["photo"] * 4 // 3
    )


def test_export_separate_mode_writes_pieces_and_reimports(tmp_path):
    project = tmp_path / "projet"
    project.mkdir()
    panel = _make_panel(project)
    export = write_html_export(panel, project, tmp_path / "export" / "Ba25.html",
                               images_mode="separate")
    pieces = tmp_path / "export" / "pieces"
    assert (pieces / "zone_detail.png").exists()
    assert (pieces / "mesure_capture.png").exists()
    assert not (tmp_path / "pieces").exists()
    content = export.read_text(encoding="utf-8")
    assert '<img src="data:image/png;base64' not in content
    assert "pieces/zone_detail.png" in content

    out = tmp_path / "import"
    result = html_import.import_html_report(
        export, base_path=out / "Ba25.panel.json", data_dir=out / "donnees",
    )
    zone_image = _resolved(result.panel, out, result.panel.zones[0].images[0].file)
    assert zone_image is not None
    assert zone_image.read_bytes() == b"\x89PNG-fake-zone-image"
    measure_image = _resolved(
        result.panel, out, result.panel.measurements[0].images[0].file
    )
    assert measure_image is not None
    assert measure_image.read_bytes() == b"\x89PNG-fake-measure-image"


def test_export_separate_mode_keeps_same_name_different_files(tmp_path):
    project = tmp_path / "projet"
    project.mkdir()
    panel = Panel(name="Ba25")
    zone = Zone(id="", name="Rouge A")
    panel.zones.append(zone)
    first = project / "image.png"
    first.write_bytes(b"first-image-content")
    second = project / "autre" / "image.png"
    second.parent.mkdir()
    second.write_bytes(b"different-image-content")
    zone.images.append(ImageRef(id="", file=make_file_ref(first, project)))
    zone.images.append(ImageRef(id="", file=make_file_ref(second, project)))

    export = write_html_export(
        panel, project, tmp_path / "export" / "Ba25.html",
        images_mode="separate",
    )
    pieces = tmp_path / "export" / "pieces"
    assert (pieces / "image.png").read_bytes() == b"first-image-content"
    assert (pieces / "image_2.png").read_bytes() == b"different-image-content"
    content = export.read_text(encoding="utf-8")
    assert "pieces/image.png" in content
    assert "pieces/image_2.png" in content

    out = tmp_path / "import"
    result = html_import.import_html_report(
        export, base_path=out / "Ba25.panel.json", data_dir=out / "donnees",
    )
    images = result.panel.zones[0].images
    assert sorted(
        _resolved(result.panel, out, image.file).read_bytes()
        for image in images
    ) == [b"different-image-content", b"first-image-content"]


def test_estimate_uses_the_stored_size_without_touching_the_tree(tmp_path):
    from artworkreport.services import html_export

    panel = _make_panel(tmp_path)
    source = tmp_path / "Ba25_A-xrf.mca"
    stored = source.stat().st_size
    source.unlink()  # déplacé ailleurs : l'estimation ne doit rien chercher
    sizes = html_export.estimate_export_sizes(panel, tmp_path)
    assert sizes["attachments"] == stored
    assert sizes["photo"] == (tmp_path / "photo.jpg").stat().st_size


def test_export_none_mode_lists_references_only(tmp_path):
    project = tmp_path / "projet"
    project.mkdir()
    panel = _make_panel(project)
    export = tmp_path / "Ba25.html"
    export.write_text(
        build_export_document(panel, project, images_mode="none"),
        encoding="utf-8",
    )
    content = export.read_text(encoding="utf-8")
    assert '<img src="data:image/png;base64' not in content
    assert "zone_detail.png" in content
    assert (tmp_path / "pieces").exists() is False


def test_write_html_export_forwards_the_dialog_options(tmp_path):
    """Regression: the GUI passes the dialog options to write_html_export."""
    project = tmp_path / "projet"
    project.mkdir()
    panel = _make_panel(project)
    export = tmp_path / "Ba25.html"
    result = write_html_export(
        panel, project, export,
        include_attachments=False, images_mode="none",
    )
    assert result == export
    content = export.read_text(encoding="utf-8")
    assert '<img src="data:image/png;base64' not in content
    assert "data:application/octet-stream;base64" not in content
    assert "zone_detail.png" in content



def test_payloads_appear_only_once_in_the_document(tmp_path):
    """The embedded payloads live only in the ar-data block: the rendered
    page (tags) refers to them and the bootstrap fills them at display."""
    import re

    panel = _make_panel(tmp_path)
    document = build_export_document(panel, tmp_path)
    photo_uri = re.search(
        r'data:image/jpeg;base64,[A-Za-z0-9+/=]+', document
    ).group(0)
    assert document.count(photo_uri) == 1
    without_data = re.sub(
        r'<script id="ar-data" type="application/json">.*?</script>',
        "", document, flags=re.DOTALL,
    )
    assert "data:image/jpeg" not in without_data
    assert 'data-ar-image="0"' in document
    assert 'data-ar-download="' in document
    assert '<img class="ar-photo" alt="' in document


def test_bootstrap_javascript_is_syntactically_valid(tmp_path):
    import shutil
    import subprocess

    if shutil.which("node") is None:
        pytest.skip("node indisponible")
    from artworkreport.services.html_export import _BOOTSTRAP_JS

    script = tmp_path / "bootstrap.js"
    script.write_text(_BOOTSTRAP_JS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--check", str(script)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


# ---------- security hardening regressions ----------


def test_import_rejects_a_panel_id_violating_the_schema(tmp_path):
    panel = _make_panel(tmp_path)
    export = _export(panel, tmp_path, tmp_path / "Ba25.html")
    text = export.read_text(encoding="utf-8")
    evil_id = "m-NOT-A-VALID-ID"
    assert evil_id not in text
    text = text.replace(panel.measurements[0].id, evil_id)
    export.write_text(text, encoding="utf-8")
    out = tmp_path / "import"
    with pytest.raises(html_import.HtmlImportError, match="invalid panel data"):
        html_import.import_html_report(
            export, base_path=out / "Ba25.panel.json", data_dir=out / "donnees",
        )
    assert not (out / "Ba25.panel.json").exists()
    assert not (out / "donnees").exists()


def test_import_never_reads_a_src_outside_the_html_folder(tmp_path):
    secret = tmp_path.parent / f"secret-{tmp_path.name}.txt"
    secret.write_text("confidential", encoding="utf-8")
    try:
        zone_id, measurement_id = "z-" + "a" * 12, "m-" + "a" * 12
        panel = {
            "schema_version": 3,
            "panel": {"id": "p-" + "b" * 12, "name": "Src"},
            "photos": [],
            "zones": [{"id": zone_id, "name": "Rouge A"}],
            "measurements": [{
                "id": measurement_id, "zone_id": zone_id,
                "type": "xrf", "status": "raw",
                "source": {"file": {
                    "relative": "x.mca", "filename": "x.mca",
                    "sha256": hashlib.sha256(
                        secret.read_bytes()
                    ).hexdigest(),
                }},
            }],
            "data_roots": [], "read_profiles": {}, "audit_log": [],
        }
        data = {
            "panel": panel, "photos": [], "images": [], "spectra": {},
            "profiles": {}, "analyses": {},
            "attachments": [{
                "measurement_id": measurement_id, "label": "x",
                "filename": "x.mca", "sha256": "", "data_uri": None,
                "zone": "Rouge A", "folder": "donnees",
                "src": f"../{secret.name}",
            }],
        }
        export = tmp_path / "Ba25.html"
        export.write_text(
            '<html><body>'
            '<script id="ar-manifest" type="application/json">'
            + json.dumps({"format": "artworkreport-html-export", "version": 1})
            + '</script><script id="ar-data" type="application/json">'
            + json.dumps(data).replace("</", "<\\/")
            + "</script></body></html>",
            encoding="utf-8",
        )
        out = tmp_path / "import"
        result = html_import.import_html_report(
            export, base_path=out / "Ba25.panel.json",
            data_dir=out / "donnees",
        )
        assert not (out / "donnees" / "x.mca").exists()
        assert not (out / "donnees" / secret.name).exists()
        assert result.missing_files >= 1
    finally:
        secret.unlink(missing_ok=True)


def test_safe_name_neutralises_dot_paths():
    assert html_import._safe_name("../etc/passwd") == ".._etc_passwd"
    assert html_import._safe_name("..") == "fichier"
    assert html_import._safe_name(".") == "fichier"
    assert html_import._safe_name("") == "fichier"
    assert html_import._safe_name("spectre XRF.mca") == "spectre XRF.mca"


def test_export_blocks_stay_valid_json_with_hostile_names(tmp_path):
    panel = _make_panel(tmp_path)
    panel.zones[0].name = "</script><!--<script>alert(1)</script>"
    export = _export(panel, tmp_path, tmp_path / "Ba25.html")
    document = export.read_text(encoding="utf-8")
    for block_id in ("ar-manifest", "ar-data"):
        match = re.search(
            rf'<script id="{block_id}" type="application/json">(.*?)</script>',
            document, re.DOTALL,
        )
        assert match is not None
        json.loads(match.group(1))
    assert "</script>alert(1)" not in document
