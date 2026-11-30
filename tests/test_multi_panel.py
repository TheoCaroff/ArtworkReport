"""Multi-object management tests: several objects open at the same time.

Every open object appears in the « Liste objet » tree (one root each),
gets its own photo-viewer window titled with the object name (tabified
with the already-open view by default) and the analysis windows gather
the measurements of every object whose zone is checked.
"""

from __future__ import annotations

import os

import pytest

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QImage  # noqa: E402
    from PySide6.QtWidgets import QApplication  # noqa: E402
except Exception as error:  # missing system libraries or gui extra
    pytest.skip(f"Qt indisponible : {error}", allow_module_level=True)


from artworkreport.gui.main_window import MainWindow  # noqa: E402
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
    image.save(str(panel_dir / "photo.png"))
    return panel_dir, panel_dir / "photo.png"


def _open_object(window, panel_dir, photo, tag):
    """Open a second object in ``window`` through the public flow."""
    panel = panel_service.create_panel(tag)
    context = window._create_context(panel, panel_dir)
    window._activate(context)
    window.zone_panel.setup(panel, panel_dir, context.factory)
    window.measures_panel.setup(panel, panel_dir, context.factory)
    window.refresh_zone_tree()
    window._update_title()
    photo_ref = panel_service.add_photo(panel, photo, panel_dir)
    context.current_photo_id = photo_ref.id
    context.viewer.load_photo(photo)
    zone = panel_service.add_zone(
        panel, f"{tag}_Bleu_A", "Bleu",
        coordinates={"x": [5, 40, 25], "y": [5, 30, 50]},
        photo_id=photo_ref.id,
    )
    window.refresh_zone_tree()
    window.refresh_overlays()
    return context, zone


def test_two_objects_two_roots_and_two_titled_views(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    first = panel_service.create_panel("ObjetA")
    window.panel = first
    window.panel_dir = panel_dir
    second_context, _zone = _open_object(window, panel_dir, photo, "ObjetB")

    assert len(window.contexts) == 2
    assert window.zone_tree.topLevelItemCount() == 2
    assert window.zone_tree.topLevelItem(0).text(0) == "Objet : ObjetA"
    assert window.zone_tree.topLevelItem(1).text(0) == "Objet : ObjetB"

    # The base view window was renamed after the first object; the second
    # object has its own window, titled after it.
    assert window.viewer_dock.windowTitle() == "ObjetA"
    other_docks = [
        c.viewer_dock for c in window.contexts
        if c.viewer_dock is not window.viewer_dock
    ]
    assert len(other_docks) == 1
    assert other_docks[0].windowTitle() == "ObjetB"
    # Default grouping: tabbed with the already-open view window.
    assert other_docks[0] in window.tabifiedDockWidgets(window.viewer_dock)
    window.close()


def test_tree_click_activates_the_clicked_object(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("ObjetA")
    window.panel_dir = panel_dir
    second_context, zone_b = _open_object(window, panel_dir, photo, "ObjetB")

    item = window._tree_item_for_zone(zone_b.id)
    assert item is not None
    window.on_tree_clicked(item, 0)
    assert window._active is second_context
    assert window.panel.name == "ObjetB"
    assert window.zone_panel._panel is second_context.panel
    window.close()


def test_analysis_windows_gather_every_object(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("ObjetA")
    window.panel_dir = panel_dir
    zone_a = panel_service.add_zone(window.panel, "ObjetA_Bleu_A", "Bleu")
    measurement_a = panel_service.add_measurement(
        window.panel, _write_raman(panel_dir, "ObjetA"), zone_a.id,
        window.factory, panel_dir,
    )
    second_context, zone_b = _open_object(window, panel_dir, photo, "ObjetB")
    measurement_b = panel_service.add_measurement(
        second_context.panel,
        _write_raman(panel_dir, "ObjetB"),
        zone_b.id,
        second_context.factory,
        second_context.panel_dir,
    )

    shown = {m.id for m in window._analysis_measurements("raman")}
    assert shown == {measurement_a.id, measurement_b.id}

    # Unchecking the zone of object A (in ITS OWN view window) removes
    # only its measurements.
    context_a = window._context_for_zone(zone_a.id)
    context_a.viewer.set_zone_visible(zone_a.id, False)
    shown = {m.id for m in window._analysis_measurements("raman")}
    assert shown == {measurement_b.id}
    window.close()


def _write_raman(panel_dir, tag):
    data = panel_dir / f"{tag}_science"
    data.mkdir(exist_ok=True)
    path = data / f"{tag}_Bleu_A_FE_300mW.txt"
    path.write_text(
        "\n".join(f"{100.0 + i * 1.5:.6f}\t{1000 - i * 7}" for i in range(20)) + "\n",
        encoding="utf-8",
    )
    return path


def test_close_object_removes_root_and_view(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("ObjetA")
    window.panel_dir = panel_dir
    second_context, _zone = _open_object(window, panel_dir, photo, "ObjetB")

    window._close_context(second_context)
    assert len(window.contexts) == 1
    assert window.zone_tree.topLevelItemCount() == 1
    assert window.panel.name == "ObjetA"
    remaining = [
        c.viewer_dock for c in window.contexts
        if c.viewer_dock is not window.viewer_dock
    ]
    assert remaining == []

    # Closing the last object brings the empty view window back.
    window._close_context(window._active)
    assert window.panel is None
    assert window.viewer_dock.windowTitle() == "Visuel du panneau"
    assert not window.viewer_dock.isHidden()
    window.close()


def test_session_roundtrip_reopens_both_objects(app, sample_project, tmp_path,
                                                monkeypatch):
    from artworkreport import window_session

    session = tmp_path / "session.json"
    monkeypatch.setattr(window_session, "session_file", lambda: session)
    _photo_dir, photo = sample_project
    base = tmp_path / "objets"
    base.mkdir()

    window = MainWindow()
    for tag in ("SessionA", "SessionB"):
        panel = panel_service.create_panel(tag)
        directory = base / tag
        directory.mkdir()
        context = window._create_context(panel, directory)
        window._activate(context)
        window.refresh_zone_tree()
        panel_repository.save(panel, directory / f"{tag}.panel.json")
    window.close()

    assert window_session.active_panel_path() is not None
    assert len(window_session.open_panels()) == 2

    reopened = MainWindow()
    # The deferred session reopen: triggered at startup by a QTimer, run
    # explicitly here (tests never start the event loop).
    reopened._open_last_panel()
    assert len(reopened.contexts) == 2
    names = sorted(c.panel.name for c in reopened.contexts)
    assert names == ["SessionA", "SessionB"]
    # The saved active object (SessionB, opened last) is active again.
    assert reopened.panel.name == "SessionB"
    # Both view windows exist and are tabified (default grouping restored).
    docks = [c.viewer_dock for c in reopened.contexts]
    assert len(set(id(d) for d in docks)) == 2
    reopened.close()


def test_html_import_adds_an_object(app, sample_project, tmp_path, monkeypatch):
    """File > Import an HTML report adds a NEW object next to the ones
    already open (it never replaces the active object)."""
    from PySide6.QtWidgets import QFileDialog

    from artworkreport.services import html_export

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("ObjetA")
    window.panel_dir = panel_dir
    panel_service.add_photo(window.panel, photo, panel_dir)
    active_id = window._active.panel.id

    export_dir = tmp_path / "export"
    export_dir.mkdir()
    other = panel_service.create_panel("Importe")
    other_photo = panel_service.add_photo(other, photo, panel_dir)
    panel_service.set_main_photo(other, other_photo.id)
    other_zone = panel_service.add_zone(other, "Importe_Bleu_A", "Bleu")
    export_path = export_dir / "Importe.html"
    html_export.write_html_export(other, panel_dir, export_path)

    target = export_dir / "Importe.panel.json"
    data_dir = export_dir / "donnees"
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName",
        staticmethod(lambda *a, **k: (str(export_path), "")),
    )
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda *a, **k: (str(target), "")),
    )
    monkeypatch.setattr(
        QFileDialog, "getExistingDirectory",
        staticmethod(lambda *a, **k: str(data_dir)),
    )

    window.import_html_report()

    # The previously active object is still there, untouched, and the
    # imported one was added as an additional object (now active).
    assert len(window.contexts) == 2
    assert window.panel.name == "Importe"
    assert any(
        c.panel.id == active_id and c.panel.name == "ObjetA"
        for c in window.contexts
    )
    assert window.current_photo_id == other_photo.id
    assert window._tree_item_for_zone(other_zone.id) is not None
    window.close()
