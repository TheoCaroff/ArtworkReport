"""Images attachées (v2, ImageRef) : model, persistence, services,
relocation, and the GUI "images" blocks. Files are only ever referenced:
never copied, never modified."""

from __future__ import annotations

import json
import os

import pytest

from artworkreport.model.panel import ImageRef
from artworkreport.persistence import panel_repository
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import file_integrity, panel_service
from artworkreport.services.panel_service import (
    add_measurement,
    add_photo,
    add_zone,
    create_panel,
    register_data_root,
)


def _panel_with_zone_and_measurement(project):
    panel = create_panel("CDV", building="Abbatiale", location="Cluny")
    photo = add_photo(panel, project / "photos" / "panneau.jpg", project)
    zone = add_zone(panel, "CDV_Bleu_A", "Bleu", "Bleu clair", photo_id=photo.id)
    xrf_dir = project / "science" / "XRF"
    xrf_dir.mkdir(parents=True, exist_ok=True)
    (xrf_dir / "CDV_Bleu_A-xrf.mca").write_text(
        "# CDV_Bleu_A-xrf\r\n# MCA Channels: 16\r\n# Live time: 100,5\r\n"
        "# Calibration1: 0 0,0\r\n# Calibration2: 8 5,5\r\n# Calibration3: 15 10,0\r\n#\r\n"
        + "\r\n".join(str(i) for i in range(16)) + "\r\n",
        encoding="utf-8",
        newline="",
    )
    register_data_root(panel, xrf_dir, project)
    measurement = add_measurement(
        panel, xrf_dir / "CDV_Bleu_A-xrf.mca", zone.id, ReaderFactory(), project
    )
    return panel, zone, measurement


# ---------- model + persistence ----------


def test_image_roundtrip_zone_and_measurement(project, tmp_path):
    panel, zone, measurement = _panel_with_zone_and_measurement(project)
    images_dir = project / "images"
    images_dir.mkdir()
    (images_dir / "meb.png").write_bytes(b"fake-png-meb")
    (images_dir / "zoom.png").write_bytes(b"fake-png-zoom")
    (images_dir / "xrf-carte.png").write_bytes(b"fake-png-xrf")

    meb = panel_service.add_zone_image(
        panel, zone.id, images_dir / "meb.png", project, label="MEB", notes="backscatter"
    )
    zoom = panel_service.add_zone_image(
        panel, zone.id, images_dir / "zoom.png", project, label="zoom"
    )
    carte = panel_service.add_measurement_image(
        panel, measurement.id, images_dir / "xrf-carte.png", project, label="carte XRF"
    )

    assert meb.id.startswith("i-") and len(meb.id) == len("i-") + 12
    assert zoom.label == "zoom" and carte.label == "carte XRF"
    assert len({meb.id, zoom.id, carte.id}) == 3
    assert [i.label for i in zone.images] == ["MEB", "zoom"]
    assert [i.label for i in measurement.images] == ["carte XRF"]
    for image in [*zone.images, *measurement.images]:
        assert len(image.file.sha256) == 64

    target = tmp_path / "CDV.panel.json"
    panel_repository.save(panel, target)
    reloaded = panel_repository.load(target)
    assert [i.label for i in reloaded.zones[0].images] == ["MEB", "zoom"]
    assert [i.label for i in reloaded.measurements[0].images] == ["carte XRF"]
    assert reloaded.zones[0].images[0].file.sha256 == meb.file.sha256

    document = json.loads(target.read_text(encoding="utf-8"))
    assert document["zones"][0]["images"][0]["label"] == "MEB"
    assert document["measurements"][0]["images"][0]["id"].startswith("i-")


def test_v1_document_without_images_still_loads(project, tmp_path):
    panel, zone, measurement = _panel_with_zone_and_measurement(project)
    target = tmp_path / "CDV.panel.json"
    panel_repository.save(panel, target)

    document = json.loads(target.read_text(encoding="utf-8"))
    document["schema_version"] = 1
    document["zones"][0].pop("images", None)
    document["measurements"][0].pop("images", None)
    v1_target = tmp_path / "v1.panel.json"
    v1_target.write_text(json.dumps(document), encoding="utf-8")

    reloaded = panel_repository.load(v1_target)
    assert reloaded.zones[0].images == []
    assert reloaded.measurements[0].images == []


def test_image_files_never_copied_nor_modified(project):
    panel, zone, _measurement = _panel_with_zone_and_measurement(project)
    images_dir = project / "images"
    images_dir.mkdir()
    image_path = images_dir / "meb.png"
    content = b"original-bytes-that-must-stay-untouched"
    image_path.write_bytes(content)
    before = (image_path.stat().st_mtime_ns, image_path.stat().st_size)

    panel_service.add_zone_image(panel, zone.id, image_path, project, label="MEB")
    panel_service.add_zone_image(panel, zone.id, image_path, project, label="second")

    after = (image_path.stat().st_mtime_ns, image_path.stat().st_size)
    assert image_path.read_bytes() == content
    assert after == before
    # no copy appeared next to the panel database either
    assert not list(project.glob("meb.png"))


# ---------- services ----------


def test_update_and_remove_image_services(project):
    panel, zone, measurement = _panel_with_zone_and_measurement(project)
    images_dir = project / "images"
    images_dir.mkdir()
    image_path = images_dir / "meb.png"
    image_path.write_bytes(b"png")
    image = panel_service.add_zone_image(panel, zone.id, image_path, project, label="")

    panel_service.update_zone_image(panel, zone.id, image.id, label="MEB", notes="BSE")
    assert zone.images[0].label == "MEB"
    assert zone.images[0].notes == "BSE"

    panel_service.remove_zone_image(panel, zone.id, image.id)
    assert zone.images == []
    with pytest.raises(ValueError):
        panel_service.remove_zone_image(panel, zone.id, image.id)
    with pytest.raises(ValueError):
        panel_service.update_zone_image(panel, zone.id, image.id, label="x")
    with pytest.raises(ValueError):
        panel_service.remove_measurement_image(panel, measurement.id, image.id)

    actions = " | ".join(entry["action"] for entry in panel.audit_log)
    assert "zone image added meb.png" in actions
    assert "zone image updated" in actions
    assert "zone image removed" in actions


def test_measurement_image_crud(project):
    panel, zone, measurement = _panel_with_zone_and_measurement(project)
    images_dir = project / "images"
    images_dir.mkdir()
    image_path = images_dir / "xrf-carte.png"
    image_path.write_bytes(b"carte")
    image = panel_service.add_measurement_image(
        panel, measurement.id, image_path, project, label="carte capturée"
    )
    assert measurement.images[0] is image
    panel_service.update_measurement_image(
        panel, measurement.id, image.id, label="carte", notes="15 kV"
    )
    assert image.label == "carte" and image.notes == "15 kV"
    panel_service.remove_measurement_image(panel, measurement.id, image.id)
    assert measurement.images == []
    with pytest.raises(ValueError):
        panel_service.add_zone_image(panel, "z-inconnu", image_path, project)


# ---------- relocation ----------


def test_relocation_report_covers_image_refs(project, tmp_path):
    panel, zone, _measurement = _panel_with_zone_and_measurement(project)
    images_dir = project / "images"
    images_dir.mkdir()
    image_path = images_dir / "meb.png"
    image_path.write_bytes(b"png-to-relocate")
    panel_service.add_zone_image(panel, zone.id, image_path, project, label="MEB")

    # the picture is moved elsewhere on disk (user reorganization)
    elsewhere = tmp_path / "deplace"
    elsewhere.mkdir()
    os.replace(image_path, elsewhere / "meb.png")

    search = [str(project), str(elsewhere)]
    report = file_integrity.relocation_report(panel, project, search)
    owners = report["needs_relocation"]
    assert not any(owner.startswith("zone_image:") for owner in owners)
    assert not any(owner.startswith("measurement_image:") for owner in owners)
    assert f"zone_image:{panel.zones[0].images[0].id}" in report["resolved"]


def test_resolve_zone_image_after_moving(project, tmp_path):
    panel, zone, _measurement = _panel_with_zone_and_measurement(project)
    images_dir = project / "images"
    images_dir.mkdir()
    image_path = images_dir / "zoom.png"
    image_path.write_bytes(b"zoom-bytes")
    image = panel_service.add_zone_image(panel, zone.id, image_path, project)
    ref = image.file

    moved_dir = tmp_path / "nouveau_dossier"
    moved_dir.mkdir()
    os.replace(image_path, moved_dir / "zoom.png")

    path, state = file_integrity.resolve_ref(ref, project, [str(moved_dir)], [])
    assert state == file_integrity.FileRef.RESOLVED
    assert path == moved_dir / "zoom.png"


# ---------- image import by types ----------


def test_import_by_types_attaches_zone_images(project, tmp_path):
    from artworkreport.services.batch_import import import_by_types

    panel, zone, _measurement = _panel_with_zone_and_measurement(project)
    zone.alternate_names = ["BleuA2"]
    import_dir = tmp_path / "photos_terrain"
    import_dir.mkdir()
    (import_dir / "site_CDV_Bleu_A_meb.tif").write_bytes(b"meb-of-zone-A")
    (import_dir / "detail_bleua2.png").write_bytes(b"alternate-name-match")
    (import_dir / "inconnue.png").write_bytes(b"no-zone-match")

    report = import_by_types(
        panel, project, ReaderFactory(), {"imagerie": [str(import_dir)]}
    )
    entry = report["imagerie"]
    assert sorted(entry["images_imported"]) == [
        "detail_bleua2.png", "site_CDV_Bleu_A_meb.tif"
    ]
    manual = {item["file"]: item["reason"] for item in entry["needs_manual"]}
    assert manual == {}  # no matching zone: silently ignored (unmatched)
    assert entry["unmatched"] == ["inconnue.png"]
    labels = [i.file.filename for i in zone.images]
    assert "site_CDV_Bleu_A_meb.tif" in labels and "detail_bleua2.png" in labels
    # referenced in place, never copied
    assert (import_dir / "site_CDV_Bleu_A_meb.tif").exists()

    # a second run does not attach anything again (SHA-256 dedupe)
    report2 = import_by_types(
        panel, project, ReaderFactory(), {"imagerie": [str(import_dir)]}
    )
    assert sorted(report2["imagerie"]["already_imported"]) == [
        "detail_bleua2.png", "site_CDV_Bleu_A_meb.tif"
    ]
    assert report2["imagerie"]["images_imported"] == []
    assert len(zone.images) == 2


def test_import_by_types_keeps_data_files_unaffected(project, tmp_path):
    from artworkreport.services.batch_import import import_by_types

    panel, zone, _measurement = _panel_with_zone_and_measurement(project)
    import_dir = tmp_path / "melange"
    import_dir.mkdir()
    (import_dir / "CDV_Bleu_A_meb.png").write_bytes(b"png")
    report = import_by_types(
        panel, project, ReaderFactory(), {"imagerie": [str(import_dir)]}
    )
    # data measurements untouched, only the picture attached
    assert len(panel.measurements) == 1
    assert [i.file.filename for i in zone.images] == ["CDV_Bleu_A_meb.png"]
    assert report["imagerie"]["imported"] == []


# ---------- model unit ----------


def test_image_ref_normalization():
    ref = ImageRef.from_dict({"id": "i-0123456789ab", "file": {}, "label": "  MEB  "})
    assert ref.label == "MEB"
    ref2 = ImageRef.from_dict({"id": "i-0123456789ab", "file": {}, "label": None})
    assert ref2.label == ""


# ---------- GUI blocks (skipped when Qt is unavailable) ----------

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication  # noqa: E402
except Exception as error:  # missing system libraries or gui extra
    QApplication = None
    _qt_unavailable_reason = str(error)


@pytest.fixture(scope="module")
def app():
    if QApplication is None:
        pytest.skip(f"Qt indisponible : {_qt_unavailable_reason}")
    yield QApplication.instance() or QApplication([])


def test_attached_images_block_lists_and_signals(app, project):
    from artworkreport.gui.image_block import AttachedImagesBlock

    panel, zone, _measurement = _panel_with_zone_and_measurement(project)
    images_dir = project / "images"
    images_dir.mkdir()
    image_path = images_dir / "meb.png"
    image_path.write_bytes(b"png")
    panel_service.add_zone_image(panel, zone.id, image_path, project, label="MEB")

    block = AttachedImagesBlock("Images de la zone", "zone", "titre")
    block.configure(panel, project)
    block.set_owner(zone)
    assert block.images_list.count() == 1
    caption = block.images_list.item(0).text()
    assert "MEB" in caption and "meb.png" in caption

    received = []
    block.open_image.connect(received.append)
    block._on_double_clicked(block.images_list.item(0))
    assert received == [zone.images[0].id]

    block.label_edit.setText("Zoom électronique")
    block.apply_label()
    assert zone.images[0].label == "Zoom électronique"


def test_image_viewer_rotation_and_auto_fit(app, tmp_path):
    from PySide6.QtGui import QImage

    from artworkreport.gui.image_viewer import ImageViewerWindow

    image = QImage(120, 90, QImage.Format_RGB32)
    image.fill(0)
    image_path = tmp_path / "meb.png"
    image.save(str(image_path))
    window = ImageViewerWindow(
        "Test", [{"id": "i-000000000001", "path": str(image_path),
                  "label": "MEB", "notes": "", "filename": "meb.png",
                  "state": "resolved"}]
    )
    assert window._viewer.auto_fit is True
    assert not window._viewer.transform().isRotating()
    window._rotate(True)
    assert window._viewer.transform().isRotating()
    window._go(+1)  # single entry: wraps back, rotation reset upright
    assert not window._viewer.transform().isRotating()
    window.close()


def test_image_viewer_zoom_persists_and_controls(app, tmp_path):
    """Wheel/buttons zoom in the attached-image viewer survives a window
    resize (auto_fit only refits until the user zoomed manually); Ctrl+0
    (and the « Ajuster la vue » button) restore the fitted view."""
    from PySide6.QtGui import QImage, QKeySequence
    from PySide6.QtWidgets import QPushButton

    from artworkreport.gui.image_viewer import ImageViewerWindow

    image = QImage(200, 150, QImage.Format_RGB32)
    image.fill(0)
    image_path = tmp_path / "meb.png"
    image.save(str(image_path))
    window = ImageViewerWindow(
        "Test", [{"id": "i-000000000001", "path": str(image_path),
                  "label": "MEB", "notes": "", "filename": "meb.png",
                  "state": "resolved"}]
    )
    viewer = window._viewer
    viewer.fit_in_view()
    fitted = viewer.transform().m11()

    viewer.zoom_by(2.0)
    zoomed = viewer.transform().m11()
    assert zoomed > fitted
    # a window resize keeps the manual zoom
    window.resize(window.width() + 60, window.height() + 40)
    assert abs(viewer.transform().m11() - zoomed) < 1e-12

    # the +/- buttons zoom, "Ajuster la vue" refits
    buttons = window.findChildren(QPushButton)
    plus = next(b for b in buttons if b.text() == "+")
    minus = next(b for b in buttons if b.text() == "\u2212")
    fit_button = next(b for b in buttons if b.text() == "Ajuster la vue")
    plus.click()
    assert viewer.transform().m11() > zoomed
    minus.click()
    assert abs(viewer.transform().m11() - zoomed) < 1e-9
    fit_button.click()
    assert abs(viewer.transform().m11() - fitted) < 1e-9
    assert viewer._user_zoomed is False

    # keyboard shortcuts are registered (Ctrl++ / Ctrl+- / Ctrl+0)
    shortcuts = {
        sc.toString()
        for a in window.actions() for sc in a.shortcuts()
    }
    assert QKeySequence(QKeySequence.ZoomIn).toString() in shortcuts
    assert QKeySequence(QKeySequence.ZoomOut).toString() in shortcuts
    assert "Ctrl+0" in shortcuts
    window.close()


def test_zone_panel_block_wiring(app, project):
    from artworkreport.gui.zone_panel import ZonePanel

    panel, zone, _measurement = _panel_with_zone_and_measurement(project)
    images_dir = project / "images"
    images_dir.mkdir()
    (images_dir / "meb.png").write_bytes(b"png")
    panel_service.add_zone_image(panel, zone.id, images_dir / "meb.png", project, label="MEB")

    zone_widget = ZonePanel()
    zone_widget.setup(panel, project, ReaderFactory())
    zone_widget.set_zone(zone)
    assert zone_widget.images_block.images_list.count() == 1
    assert zone_widget.images_block.add_button.isEnabled()

    zone_widget.set_zone(None)
    assert zone_widget.images_block.images_list.count() == 0
    assert not zone_widget.images_block.add_button.isEnabled()
