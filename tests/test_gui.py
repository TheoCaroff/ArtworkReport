"""GUI smoke tests (PySide6, offscreen). Skipped when Qt is unavailable."""

from __future__ import annotations

import os

import pytest

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QImage, QPainter  # noqa: E402
    from PySide6.QtWidgets import QApplication  # noqa: E402
except Exception as error:  # missing system libraries or gui extra
    pytest.skip(f"Qt indisponible : {error}", allow_module_level=True)

import pytest as _pytest  # noqa: E402

from artworkreport.gui.main_window import MainWindow  # noqa: E402
from artworkreport.gui.photo_viewer import PhotoViewer  # noqa: E402
from artworkreport.persistence import panel_repository  # noqa: E402
from artworkreport.services import panel_service  # noqa: E402


@pytest.fixture(scope="module")
def app():
    app = QApplication.instance() or QApplication([])
    yield app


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


def test_viewer_loads_photo_and_zoom(app, sample_project):
    panel_dir, photo = sample_project
    viewer = PhotoViewer()
    assert viewer.load_photo(photo) is True
    before = viewer.transform().m11()
    viewer.zoom_by(2.0)
    after = viewer.transform().m11()
    assert after > before


def test_viewer_rejects_missing_photo(app, sample_project):
    panel_dir, _ = sample_project
    viewer = PhotoViewer()
    assert viewer.load_photo(panel_dir / "inexistante.png") is False


def test_mainwindow_photo_and_zone_roundtrip(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Cluny_233")
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    window.viewer.display_zones(window.panel.zones, photo_ref.id)

    zone = panel_service.add_zone(
        window.panel, "Cluny_233_Blanc_A", "Blanc",
        coordinates={"x": [10, 50, 30], "y": [10, 20, 40]},
        photo_id=photo_ref.id,
    )
    window.refresh_zone_tree()
    assert window.zone_tree.topLevelItemCount() == 1

    window.save_panel()
    target = panel_dir / "Cluny_233.panel.json"
    assert target.exists()
    reloaded = panel_repository.load(target)
    assert reloaded.zones[0].id == zone.id
    assert reloaded.zones[0].coordinates["x"] == [10, 50, 30]


def test_zone_panel_bound_fields(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Pan")
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    panel_photo = panel_service.add_photo(window.panel, photo, panel_dir)
    zone = panel_service.add_zone(
        window.panel, "Bleu_1", "Bleu", "Bleu clair", photo_id=panel_photo.id
    )

    window.zone_panel.set_zone(zone)
    assert window.zone_panel.id_label.text() == zone.id
    assert window.zone_panel.name_edit.text() == "Bleu_1"
    assert window.zone_panel.group_edit.text() == "Bleu"
    assert window.zone_panel.subgroup_edit.text() == "Bleu clair"
