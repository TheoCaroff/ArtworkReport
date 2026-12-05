"""GUI smoke tests (PySide6, offscreen). Skipped when Qt is unavailable."""

from __future__ import annotations

import hashlib
import os
import pathlib

import pytest

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QImage, QPainter  # noqa: E402
    from PySide6.QtWidgets import QApplication  # noqa: E402
except Exception as error:  # missing system libraries or gui extra
    pytest.skip(f"Qt indisponible : {error}", allow_module_level=True)

import pytest as _pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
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


def test_zone_comment_and_measure_fields_commit_live(app, sample_project):
    """Bug fix: a zone comment typed in "Zone d'analyse" was only copied
    to the model by the removed "Mettre à jour la zone" button, so it was
    lost when saving the JSON. Every edit now commits live: the comment
    and alternate names go through the debounce timer (flushed when the
    selection switches), the measurement comment through its own timer.
    The next JSON save captures all in-memory changes."""
    from artworkreport.persistence import panel_repository

    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Live")

    # typing a zone comment starts the debounce timer
    window.zone_panel.notes_edit.setPlainText("Verre cobalt, probablement xviie")
    assert window.zone_panel._text_edits_timer.isActive()
    # switching zone flushes the pending edit into the model
    window.zone_panel.set_zone(None)
    assert window.panel.zone(zone.id).notes == "Verre cobalt, probablement xviie"

    # alternate names follow the same live path
    window.zone_panel.set_zone(window.panel.zone(zone.id))
    window.zone_panel.alternate_edit.setPlainText("Live_A2\nbleu fonce")
    window.zone_panel._flush_pending_edits()
    assert window.panel.zone(zone.id).alternate_names == ["Live_A2", "bleu fonce"]

    # measurement comment commits live through its debounce timer
    window.measures_panel.select_measurement(measurement.id)
    window.measures_panel.measurement_notes_edit.setPlainText("Pic Fe a 6,4 keV")
    assert window.measures_panel._notes_timer.isActive()
    window.measures_panel.select_measurement(None)
    assert window.panel.measurement(measurement.id).notes == "Pic Fe a 6,4 keV"

    # and everything typed so far is captured by the JSON save (Ctrl+S)
    target = panel_dir / "panel.json"
    panel_repository.save(window.panel, target)
    loaded = panel_repository.load(target)
    assert loaded.zone(zone.id).notes == "Verre cobalt, probablement xviie"
    assert loaded.measurement(measurement.id).notes == "Pic Fe a 6,4 keV"
    window.close()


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


def test_zone_visibility_from_tree_checkboxes(app, sample_project):
    from PySide6.QtCore import Qt

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Vis")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    panel_service.add_zone(
        window.panel, "Vis_Bleu_A", "Bleu",
        coordinates={"x": [5, 30, 15], "y": [5, 25, 35]}, photo_id=photo_ref.id,
    )
    window.viewer.display_zones(window.panel.zones, photo_ref.id)
    window.refresh_zone_tree()
    assert window.zone_tree.topLevelItemCount() == 1

    root_item = window.zone_tree.topLevelItem(0)
    group_item = root_item.child(0)
    assert not group_item.data(0, Qt.UserRole)
    zone_item = group_item.child(0)
    assert zone_item.data(0, Qt.UserRole)

    zone_item.setCheckState(0, Qt.Unchecked)
    zone_id = zone_item.data(0, Qt.UserRole)
    assert window.viewer.is_zone_visible(zone_id) is False

    zone_item.setCheckState(0, Qt.Checked)
    assert window.viewer.is_zone_visible(zone_id) is True

    group_item.setCheckState(0, Qt.Unchecked)
    assert window.viewer.is_zone_visible(zone_id) is False
    assert group_item.child(0).checkState(0) == Qt.Unchecked


def test_panel_root_tree_cascades_visibility(app, sample_project):
    from PySide6.QtCore import Qt

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Multi")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.viewer.load_photo(photo)
    panel_service.add_zone(
        window.panel, "Multi_Bleu_A", "Bleu",
        coordinates={"x": [5, 30, 15], "y": [5, 25, 35]}, photo_id=photo_ref.id,
    )
    panel_service.add_zone(
        window.panel, "Multi_Rouge_B", "Rouge",
        coordinates={"x": [40, 80, 60], "y": [5, 25, 35]}, photo_id=photo_ref.id,
    )
    window.viewer.display_zones(window.panel.zones, photo_ref.id)
    window.refresh_zone_tree()

    # One panel root holding every zone of the panel.
    assert window.zone_tree.topLevelItemCount() == 1
    root = window.zone_tree.topLevelItem(0)
    data = root.data(0, Qt.UserRole)
    assert isinstance(data, tuple) and data[0] == "panel"
    assert root.text(0).startswith("Objet : Multi")
    assert root.childCount() == 2  # one branch per colour group
    assert root.checkState(0) == Qt.Checked

    bleu_zone = root.child(0).child(0).data(0, Qt.UserRole)
    rouge_zone = root.child(1).child(0).data(0, Qt.UserRole)

    # Unchecking the panel hides every zone of the panel.
    root.setCheckState(0, Qt.Unchecked)
    window.on_tree_item_changed(root, 0)
    assert window.viewer.is_zone_visible(bleu_zone) is False
    assert window.viewer.is_zone_visible(rouge_zone) is False
    assert root.child(0).checkState(0) == Qt.Unchecked
    assert root.child(0).child(0).checkState(0) == Qt.Unchecked

    # Rechecking restores the whole panel.
    root.setCheckState(0, Qt.Checked)
    window.on_tree_item_changed(root, 0)
    assert window.viewer.is_zone_visible(bleu_zone) is True
    assert window.viewer.is_zone_visible(rouge_zone) is True

    # Hiding a single zone leaves the panel and its group partially checked.
    zone_item = root.child(0).child(0)
    zone_item.setCheckState(0, Qt.Unchecked)
    window.on_tree_item_changed(zone_item, 0)
    assert root.child(0).checkState(0) == Qt.Unchecked
    assert root.checkState(0) == Qt.PartiallyChecked


def test_photo_viewer_is_a_dockable_window(app, sample_project):
    from PySide6.QtWidgets import QMainWindow

    panel_dir, photo = sample_project
    window = MainWindow()
    window.show()

    # The photo is no longer the central widget: it lives in its own dock
    # (default placement: centre, flanked by Panneau and the analysis docks).
    assert window.centralWidget() is None
    assert window.viewer_dock.windowTitle() == "Visuel du panneau"
    assert window.dockWidgetArea(window.viewer_dock) != 0
    toggles = [a.text() for a in window.view_menu.actions()]
    assert "Visuel du panneau" in toggles

    # Nesting enabled: dock windows can be arranged side by side, and docks
    # dropped on each other group as tabs (AllowTabbedDocks is a default option).
    assert window.isDockNestingEnabled() is True
    assert bool(window.dockOptions() & QMainWindow.DockOption.AllowTabbedDocks)

    # "Arrimer tous les panneaux" brings the photo dock back as well.
    window.viewer_dock.setFloating(True)
    window._fix_docks()
    assert not window.viewer_dock.isFloating()
    assert window.viewer_dock.toggleViewAction().isChecked()
    window.close()


def test_zone_resize_updates_coordinates(app, sample_project):
    from PySide6.QtCore import QPointF

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Res")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    panel_service.add_zone(
        window.panel, "Res_Bleu_A", "Bleu",
        coordinates={"x": [10, 50, 30], "y": [10, 20, 40]}, photo_id=photo_ref.id,
    )
    window.viewer.display_zones(window.panel.zones, photo_ref.id)
    zone_id = window.panel.zones[0].id

    assert window.viewer.enter_edit_mode(zone_id) is True
    assert window.viewer.is_editing() is True
    window.viewer._move_vertex(0, QPointF(60, 15))
    window.viewer.leave_edit_mode()

    assert window.panel.zones[0].coordinates["x"] == [10, 50, 30]
    window.viewer.zone_resized.emit(zone_id, [QPointF(60, 15), QPointF(50, 20), QPointF(30, 40)])
    assert window.panel.zones[0].coordinates["x"][0] == 60
    assert window.panel.zones[0].coordinates["y"][0] == 15


def test_zone_edit_click_removes_vertex_edge_inserts_escape_cancels(app, sample_project):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QKeyEvent

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Edit")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    panel_service.add_zone(
        window.panel, "Edit_Bleu_A", "Bleu",
        coordinates={"x": [10, 50, 50, 10], "y": [10, 10, 40, 40]},
        photo_id=photo_ref.id,
    )
    window.viewer.display_zones(window.panel.zones, photo_ref.id)
    zone_id = window.panel.zones[0].id
    viewer = window.viewer

    assert viewer.enter_edit_mode(zone_id) is True
    assert len(viewer._handles) == 4

    # click on the outline between two vertices inserts a new vertex there
    # (while the top edge (10,10)-(50,10) still exists)
    assert viewer._insert_vertex_on_edge(QPointF(30, 10)) is True
    polygon = viewer._edit_polygon()
    assert len(polygon) == 5
    assert any(abs(p.x() - 30) < 1e-6 and abs(p.y() - 10) < 1e-6 for p in polygon)
    assert len(viewer._handles) == 5

    # a click far from the outline inserts nothing
    assert viewer._insert_vertex_on_edge(QPointF(300, 300)) is False

    # a left drag completion emits the new geometry, a left press+release
    # without movement changes nothing (no signal, no journal entry)
    received = []
    viewer.zone_resized.connect(lambda *args: received.append(args))
    viewer._drag_index = 1
    viewer._drag_moved = False
    viewer._complete_drag(False)
    assert received == []
    assert viewer._drag_index is None
    viewer._drag_index = 1
    viewer._complete_drag(True)
    assert len(received) == 1
    assert viewer._delete_vertex(1) is True
    polygon = viewer._edit_polygon()
    assert len(polygon) == 4
    assert len(viewer._handles) == 4

    # Escape cancels the UNCOMMITTED retouch (the vertex deletion above
    # was never emitted) and leaves the edit mode: the display goes back
    # to the last COMMITTED geometry — the 5-vertex state the drag wrote
    # to the model — never to a state diverging from the model.
    event = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.KeyboardModifier.NoModifier)
    viewer.keyPressEvent(event)
    assert viewer.is_editing() is False
    assert viewer._handles == []
    restored = viewer._zone_items[zone_id].polygon()
    assert [(round(restored[0].x()), round(restored[0].y())),
            (round(restored[1].x()), round(restored[1].y())),
            (round(restored[2].x()), round(restored[2].y())),
            (round(restored[3].x()), round(restored[3].y())),
            (round(restored[4].x()), round(restored[4].y()))] == [
        (10, 10), (30, 10), (50, 10), (50, 40), (10, 40)
    ]
    coordinates = window.panel.zones[0].coordinates
    # display and model agree after the Escape
    assert coordinates["x"] == [10.0, 30.0, 50.0, 50.0, 10.0]
    assert coordinates["y"] == [10.0, 10.0, 10.0, 40.0, 40.0]
    window.close()


def test_measurement_notes_and_zone_alternate_names(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Notes")
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    window.measures_panel.setup(window.panel, panel_dir, window.factory)
    panel_service.add_photo(window.panel, photo, panel_dir)
    zone = panel_service.add_zone(window.panel, "Notes_Bleu_A", "Bleu")
    small = panel_dir / "science"
    small.mkdir()
    (small / "Notes_Bleu_A-xrf.mca").write_text(
        "# Notes_Bleu_A-xrf\r\n# MCA Channels: 4\r\n# Live time: 1,5\r\n#\r\n1\r\n2\r\n3\r\n4\r\n",
        encoding="utf-8",
    )
    xrf = panel_service.add_measurement(
        window.panel, small / "Notes_Bleu_A-xrf.mca", zone.id, window.factory, panel_dir
    )
    window.zone_panel.set_zone(zone)
    window.measures_panel.set_zone(zone)
    rows = [
        window.zone_panel.measurements_list.item(i)
        for i in range(window.zone_panel.measurements_list.count())
    ]
    window.zone_panel.measurements_list.setCurrentItem(rows[0])
    assert window.zone_panel.selected_measurement_id() == xrf.id
    assert window.measures_panel.selected_measurement_id() == xrf.id
    window.measures_panel.measurement_notes_edit.setPlainText("Interprétation à valider")
    window.measures_panel.apply_measurement_notes()
    assert window.panel.measurement(xrf.id).notes == "Interprétation à valider"

    window.zone_panel.alternate_edit.setPlainText("Vert_A2\nbarbe_grise")
    window.zone_panel.apply_changes()
    saved = window.panel.zone(zone.id)
    assert saved.alternate_names == ["Vert_A2", "barbe_grise"]

    from artworkreport.services.association import normalize
    from artworkreport.services import batch_import
    declared = batch_import._declared_matching_names(window.panel)
    assert saved in declared[normalize("Vert_A2")]
    assert saved in declared[normalize("barbe_grise")]


def test_measure_selection_wraps_instead_of_widening_window(app, sample_project):
    """A long file name must wrap on several lines, never widen the fixed
    size windows: the 'Mesure sélectionnée' title ignores the width it
    would like (word wrap) and the zone's list wraps its captions."""
    from PySide6.QtWidgets import QSizePolicy

    window = MainWindow()
    title = window.measures_panel.title
    assert title.wordWrap() is True
    # Ignored: the label never pushes the dock window wider, the text
    # flows over several lines according to the available width.
    assert title.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Ignored
    assert window.zone_panel.measurements_list.wordWrap() is True
    window.close()


def test_clicking_zone_in_image_selects_it(app, sample_project):
    from PySide6.QtCore import QPointF

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Clic")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    panel_service.add_zone(
        window.panel, "Clic_Bleu_A", "Bleu",
        coordinates={"x": [10, 60, 40], "y": [10, 20, 60]}, photo_id=photo_ref.id,
    )
    window.viewer.display_zones(window.panel.zones, photo_ref.id)
    window.refresh_zone_tree()
    zone_id = window.panel.zones[0].id

    assert window.viewer._zone_id_at(QPointF(40, 30)) == zone_id
    assert window.viewer._zone_id_at(QPointF(119, 89)) is None

    window.viewer.zone_clicked.emit(zone_id)
    assert window.zone_panel.current_zone_id() == zone_id
    current = window.zone_tree.currentItem()
    assert current is not None and current.data(0, Qt.UserRole) == zone_id


def test_import_types_dialog_single_oas_raw_row(app, sample_project):
    from artworkreport.gui.import_types import ImportTypesDialog

    panel_dir, photo = sample_project
    panel = panel_service.create_panel("Dlg")
    dialog = ImportTypesDialog(panel, panel_dir)
    oas_rows = [row for row in dialog.rows if row.key.startswith("oas_raw")]
    assert len(oas_rows) == 1
    row = oas_rows[0]
    assert row.keys == ["oas_raw"]

    shared = str(panel_dir / "donnees_oas")
    row.add_directory(shared)
    collected = dialog.collect()
    assert collected["oas_raw"] == [shared]

    row.clear_directories()
    assert dialog.collect()["oas_raw"] is None


def test_import_types_dialog_merges_legacy_oas_keys(app, sample_project, tmp_path):
    from artworkreport.gui.import_types import ImportTypesDialog

    panel_dir, photo = sample_project
    panel = panel_service.create_panel("Legacy")
    legacy_dir = tmp_path / "oas_legacy"
    legacy_dir.mkdir()
    chimie_dir = tmp_path / "chimie"
    chimie_dir.mkdir()
    panel_service.register_instrument_root(panel, "oas_raw_tvis", legacy_dir, panel_dir)
    panel_service.register_instrument_root(panel, "oas_raw_tnir", legacy_dir, panel_dir)
    panel_service.register_instrument_root(
        panel, "chemical_composition", chimie_dir, panel_dir
    )

    dialog = ImportTypesDialog(panel, panel_dir)
    oas_rows = [row for row in dialog.rows if row.key.startswith("oas_raw")]
    assert len(oas_rows) == 1
    row = oas_rows[0]
    assert row.keys == ["oas_raw", "oas_raw_tnir", "oas_raw_tvis"]
    assert [
        pathlib.Path(p).resolve() for p in row.directories()
    ] == [legacy_dir.resolve()]

    updated = str(tmp_path / "oas_nouveau")
    row.add_directory(updated)
    collected = dialog.collect()
    assert [
        pathlib.Path(p).resolve() for p in collected["oas_raw"]
    ] == [legacy_dir.resolve(), (tmp_path / "oas_nouveau").resolve()]
    assert collected["oas_raw_tvis"] == collected["oas_raw"]
    assert collected["oas_raw_tnir"] == collected["oas_raw"]

    composition = next(r for r in dialog.rows if r.key == "chemical_composition")
    assert composition.label == "Composition chimique"


def test_import_types_dialog_rows_come_from_profiles(app, sample_project, tmp_path):
    from artworkreport.gui.import_types import ImportTypesDialog
    from artworkreport.readers.reader_factory import ReaderFactory

    panel_dir, photo = sample_project
    panel = panel_service.create_panel("Profils")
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

    dialog = ImportTypesDialog(panel, panel_dir, factory)
    ir_rows = [row for row in dialog.rows if row.key == "ir_raw"]
    assert len(ir_rows) == 1
    assert ir_rows[0].label == "Infrarouge brut"
    assert ir_rows[0].keys == ["ir_raw"]
    assert any(row.key == "oas_raw" for row in dialog.rows)

    no_factory_dialog = ImportTypesDialog(panel, panel_dir)
    assert any(row.key == "ir_raw" for row in no_factory_dialog.rows) is False


def test_delete_measurement_from_zone_panel(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("DelMes")
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    window.measures_panel.setup(window.panel, panel_dir, window.factory)
    panel_service.add_photo(window.panel, photo, panel_dir)
    zone = panel_service.add_zone(window.panel, "DelMes_Bleu_A", "Bleu")
    small = panel_dir / "science"
    small.mkdir()
    (small / "DelMes_Bleu_A-xrf.mca").write_text(
        "# DelMes_Bleu_A-xrf\r\n# MCA Channels: 4\r\n#\r\n1\r\n2\r\n3\r\n4\r\n",
        encoding="utf-8",
    )
    first = panel_service.add_measurement(
        window.panel, small / "DelMes_Bleu_A-xrf.mca", zone.id, window.factory, panel_dir
    )
    second = panel_service.add_measurement(
        window.panel, small / "DelMes_Bleu_A-xrf.mca", zone.id, window.factory, panel_dir
    )
    window.zone_panel.set_zone(zone)
    window.measures_panel.set_zone(zone)

    # Delete button lives in the "Mesures de la zone" tab, under
    # "Ajouter une mesure…"; enabled only with a measurement selected.
    assert not window.zone_panel.delete_measurement_button.isEnabled()
    window.zone_panel.measurements_list.setCurrentRow(0)
    assert window.zone_panel.delete_measurement_button.isEnabled()

    window.measures_panel._do_delete_measurement(first.id)
    assert window.panel.measurement(first.id) is None
    assert window.panel.measurement(second.id) is second
    assert window.measures_panel.selected_measurement_id() is None
    assert not window.zone_panel.delete_measurement_button.isEnabled()
    assert window.measures_panel.current_zone_id() == zone.id
    assert any(
        "removed from zone" in entry["action"] for entry in window.panel.audit_log
    )


def test_tree_point_label_falls_back_to_instrument_family(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Lbl")
    panel_service.update_measurement(window.panel, measurement.id, x=10.0, y=10.0)
    window.refresh_zone_tree()

    zone_item = window.zone_tree.topLevelItem(0).child(0).child(0)
    assert zone_item.child(0).text(0) == "XRF"

    panel_service.update_measurement(window.panel, measurement.id, name="Raman_2")
    window.refresh_zone_tree()
    zone_item = window.zone_tree.topLevelItem(0).child(0).child(0)
    assert zone_item.child(0).text(0) == "Raman_2"


def test_raw_data_checkbox_filters_measurement_list(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("RawChk")
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    panel_service.add_photo(window.panel, photo, panel_dir)
    zone = panel_service.add_zone(window.panel, "RawChk_Bleu_A", "Bleu")
    small = panel_dir / "science"
    small.mkdir()
    (small / "RawChk_Bleu_A-xrf.mca").write_text(
        "# RawChk_Bleu_A-xrf\r\n# MCA Channels: 4\r\n#\r\n1\r\n2\r\n3\r\n4\r\n",
        encoding="utf-8",
    )
    panel_service.add_measurement(
        window.panel, small / "RawChk_Bleu_A-xrf.mca", zone.id, window.factory, panel_dir
    )
    processed = panel_service.add_measurement(
        window.panel, small / "RawChk_Bleu_A-xrf.mca", zone.id, window.factory, panel_dir
    )
    processed.status = "processed"
    window.zone_panel.set_zone(zone)

    assert window.zone_panel.show_raw_checkbox.isChecked()
    assert window.zone_panel.measurements_list.count() == 2

    window.zone_panel.show_raw_checkbox.setChecked(False)
    assert window.zone_panel.measurements_list.count() == 1
    item = window.zone_panel.measurements_list.item(0)
    assert item.data(Qt.UserRole) == processed.id

    window.zone_panel.show_raw_checkbox.setChecked(True)
    assert window.zone_panel.measurements_list.count() == 2


# zone deletion (zone + all its measurements) with confirmation
def test_delete_zone_removes_tree_and_measurements(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Del")
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    zone = panel_service.add_zone(
        window.panel, "Del_Vert_A", "Vert",
        coordinates={"x": [5, 30, 15], "y": [5, 25, 35]}, photo_id=photo_ref.id,
    )
    other = panel_service.add_zone(window.panel, "Del_Bleu_A", "Bleu", photo_id=photo_ref.id)
    window.zone_panel.set_zone(zone)
    window.refresh_zone_tree()

    window._do_delete_zone(zone.id)
    assert window.panel.zone(zone.id) is None
    assert window.zone_panel.current_zone_id() is None
    assert window.zone_tree.topLevelItemCount() == 1
    assert window.panel.audit_log[-1]["action"].endswith("measurements")

    window._do_delete_zone(other.id)
    # The panel root stays (one top-level item), but it has no zone branches left.
    assert window.zone_tree.topLevelItemCount() == 1
    assert window.zone_tree.topLevelItem(0).childCount() == 0


def test_file_menu_contains_save_with_ctrl_s(app):
    """The save action existed but was never added to the Fichier menu:
    Ctrl+S worked while the menu entry was missing. The menu must offer
    the save option (standard Ctrl+S shortcut kept)."""
    window = MainWindow()
    texts = [action.text() for action in window.file_menu.actions()]
    assert "Enregistrer l'objet" in texts
    from PySide6.QtGui import QKeySequence
    saves = [a for a in window.file_menu.actions()
             if a.text() == "Enregistrer l'objet"]
    assert saves[0].shortcut() == QKeySequence.StandardKey.Save  # Ctrl+S
    assert saves[0].isEnabled()
    window.close()


def test_display_menu_docks_and_fix_all(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.show()
    window.panel = panel_service.create_panel("Vue")
    window.panel_dir = panel_dir

    names = [action.text().replace("&", "") for action in window.menuBar().actions()]
    assert names[0] == "Fichier"
    assert names[1] == "Affichage"

    dock = window.panel_dock
    toggle = dock.toggleViewAction()
    # the photo viewer dock now opens the docks section of the Affichage menu
    assert window.view_menu.actions()[0] is window.viewer_dock.toggleViewAction()
    assert toggle is not None and toggle in window.view_menu.actions()

    toggle.setChecked(False)
    assert not toggle.isChecked()

    dock.setFloating(True)
    window._fix_docks()
    assert not dock.isFloating()
    assert toggle.isChecked()


# ---------- measurement localization points & spectrum viewer ----------

def _panel_with_zone_and_measurement(window, panel_dir, photo, tag):
    """Build a panel (photo + zone + one MCA measurement) inside ``window``."""
    window.panel = panel_service.create_panel(tag)
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    window.measures_panel.setup(window.panel, panel_dir, window.factory)
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    zone = panel_service.add_zone(
        window.panel, f"{tag}_Bleu_A", "Bleu",
        coordinates={"x": [5, 40, 25], "y": [5, 30, 50]}, photo_id=photo_ref.id,
    )
    data_dir = panel_dir / "science"
    data_dir.mkdir(exist_ok=True)
    (data_dir / f"{tag}_Bleu_A-xrf.mca").write_text(
        f"# {tag}_Bleu_A-xrf\r\n# MCA Channels: 4\r\n#\r\n1\r\n2\r\n3\r\n4\r\n",
        encoding="utf-8",
    )
    measurement = panel_service.add_measurement(
        window.panel, data_dir / f"{tag}_Bleu_A-xrf.mca", zone.id,
        window.factory, panel_dir,
    )
    window.zone_panel.set_zone(zone)
    window.measures_panel.set_zone(zone)
    return zone, measurement


def test_excitation_field_only_visible_for_raman(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Exc")
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    window.measures_panel.setup(window.panel, panel_dir, window.factory)
    panel_service.add_photo(window.panel, photo, panel_dir)
    zone = panel_service.add_zone(window.panel, "Exc_Bleu_A", "Bleu")
    sci = panel_dir / "science"
    sci.mkdir()
    (sci / "Exc_Bleu_A-xrf.mca").write_text(
        "# Exc_Bleu_A-xrf\r\n# MCA Channels: 4\r\n#\r\n1\r\n2\r\n3\r\n4\r\n",
        encoding="utf-8",
    )
    (sci / "Exc_Bleu_A_FE_300mW.txt").write_text(
        "\n".join(f"{100.0 + i * 0.25:.4f}\t{3000 - i * 5}" for i in range(20)) + "\n",
        encoding="utf-8", newline="",
    )
    xrf = panel_service.add_measurement(
        window.panel, sci / "Exc_Bleu_A-xrf.mca", zone.id,
        window.factory, panel_dir,
    )
    raman = panel_service.add_measurement(
        window.panel, sci / "Exc_Bleu_A_FE_300mW.txt", zone.id,
        window.factory, panel_dir,
    )
    window.measures_panel.set_zone(zone)

    window.measures_panel.select_measurement(raman.id)
    panel = window.measures_panel
    assert panel.excitation_edit.isVisibleTo(panel)
    assert panel.excitation_label.isVisibleTo(panel)
    assert panel.excitation_edit.isEnabled()
    assert float(panel.excitation_edit.text()) == 532.0

    window.measures_panel.select_measurement(xrf.id)
    assert not panel.excitation_edit.isVisibleTo(panel)
    assert not panel.excitation_label.isVisibleTo(panel)
    assert not panel.excitation_edit.isEnabled()

    window.measures_panel.select_measurement(None)
    assert not panel.excitation_edit.isVisibleTo(panel)
    window.close()


def test_zone_and_measure_panel_tabs_and_auto_activation(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Tab")
    zone_panel = window.zone_panel
    measures_panel = window.measures_panel

    assert zone_panel.tabs.count() == 2
    assert zone_panel.tabs.tabText(0) == "Mesures de la zone"
    assert zone_panel.tabs.tabText(1) == "Images de la zone"
    assert measures_panel.tabs.count() == 3
    assert measures_panel.tabs.tabText(0) == "Point d'analyse"
    assert measures_panel.tabs.tabText(1) == "Images de la mesure"
    assert measures_panel.tabs.tabText(2) == "Profil"
    # the comment section sits above the tabs; no save button: edits apply
    # live and are captured by the next JSON save
    assert window.measures_panel.layout().indexOf(window.measures_panel.measurement_notes_edit) < \
        window.measures_panel.layout().indexOf(window.measures_panel.tabs)
    assert not hasattr(window.measures_panel, "measurement_note_button")
    assert not hasattr(window.zone_panel, "apply_button")

    zone_panel.show_images_tab()
    assert zone_panel.tabs.currentIndex() == 1
    zone_panel.show_measurements_tab()
    assert zone_panel.tabs.currentIndex() == 0

    # auto-activation: selecting the measurement in the zone list brings
    # the "Point d'analyse" tab forward
    measures_panel.show_images_tab()
    assert measures_panel.tabs.currentIndex() == 1
    zone_panel.measurements_list.setCurrentRow(0)
    assert zone_panel.selected_measurement_id() == measurement.id
    assert measures_panel.tabs.currentIndex() == 0

    # the same happens after a manual detour via clearing the selection
    measures_panel.show_images_tab()
    zone_panel.measurements_list.clearSelection()
    zone_panel.measurements_list.setCurrentRow(0)
    assert measures_panel.tabs.currentIndex() == 0
    window.close()


def test_measurement_point_placement_and_tree(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Pt")

    window.zone_panel.measurements_list.setCurrentRow(0)
    assert window.zone_panel.selected_measurement_id() == measurement.id
    assert window.measures_panel.selected_measurement_id() == measurement.id
    window.measures_panel.measurement_name_edit.setText("Raman_2")
    window.measures_panel.place_point_button.click()
    assert window.viewer.is_placing()

    window.viewer.measurement_point_placed.emit(measurement.id, 20.0, 30.0)
    stored = window.panel.measurement(measurement.id)
    assert stored.point == {"x": 20.0, "y": 30.0}
    assert stored.name == "Raman_2"
    assert not window.viewer.is_placing()
    assert any(item for mid, item in window.viewer._point_items.items() if mid == measurement.id)
    window.refresh_overlays()
    assert any(
        mid.endswith("#label") is False
        for mid in window.viewer._point_items
    )

    zone_item = window.zone_tree.topLevelItem(0).child(0).child(0)
    assert zone_item.childCount() == 1
    measurement_item = zone_item.child(0)
    assert measurement_item.data(0, Qt.UserRole) == ("measurement", measurement.id)
    assert measurement_item.text(0) == "Raman_2"
    window.on_tree_clicked(measurement_item, 0)
    assert window.measures_panel.selected_measurement_id() == measurement.id
    assert window.zone_panel.current_zone_id() == zone.id


def test_point_clicked_in_image_selects_measurement(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Pick")
    panel_service.update_measurement(window.panel, measurement.id, x=60.0, y=45.0)
    window.refresh_overlays()
    window.viewer.measurement_point_clicked.emit(measurement.id)
    assert window.zone_panel.current_zone_id() == zone.id
    assert window.measures_panel.selected_measurement_id() == measurement.id


def test_remove_point_from_zone_panel(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Rmpt")
    panel_service.update_measurement(window.panel, measurement.id, x=8.0, y=9.0)
    window.viewer.display_measurement_points(
        window._measurement_points(), window.current_photo_id
    )
    window.measures_panel.select_measurement(measurement.id)
    assert window.measures_panel.remove_point_button.isEnabled()
    window.measures_panel.remove_point_button.click()
    assert window.panel.measurement(measurement.id).point is None
    assert not window.measures_panel.remove_point_button.isEnabled()


def test_double_click_measurement_opens_spectrum_viewer(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Spect")
    import shutil
    shutil.copy(
        panel_dir / "science" / "Spect_Bleu_A-xrf.mca",
        panel_dir / "Spect_Bleu_A-xrf.mca",
    )
    window.zone_panel.measurements_list.setCurrentRow(0)
    window.zone_panel.open_measurement.emit(measurement.id)
    assert window.spectrum_windows, "the spectrum window must be kept (anti-GC)"
    viewer_window = window.spectrum_windows[-1]
    assert viewer_window.windowTitle().startswith("Spectre")
    assert viewer_window.isVisible()


def test_click_point_selects_and_renames_it(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Ren")
    panel_service.update_measurement(window.panel, measurement.id, x=60.0, y=45.0)
    window.refresh_overlays()

    window.viewer.measurement_point_clicked.emit(measurement.id)
    assert window.zone_panel.selected_measurement_id() == measurement.id
    assert window.measures_panel.selected_measurement_id() == measurement.id
    assert window.zone_panel.current_zone_id() == zone.id

    window.measures_panel.measurement_name_edit.setText("Raman_9")
    window.measures_panel.apply_measurement_notes()
    assert window.panel.measurement(measurement.id).name == "Raman_9"
    window.zone_panel.select_measurement(measurement.id)
    assert "Raman_9" in window.zone_panel.measurements_list.item(0).text()


def test_move_measurement_point(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Mv")
    panel_service.update_measurement(window.panel, measurement.id, x=20.0, y=30.0)
    window.zone_panel.select_measurement(measurement.id)
    window.measures_panel.select_measurement(measurement.id)
    assert window.measures_panel.place_point_button.text().startswith("Déplacer")

    window.measures_panel.place_point_button.click()
    assert window.viewer.is_placing()
    window.viewer.measurement_point_placed.emit(measurement.id, 44.0, 33.0)
    stored = window.panel.measurement(measurement.id)
    assert stored.point == {"x": 44.0, "y": 33.0}
    assert not window.viewer.is_placing()


def test_point_visibility_checkbox_in_tree(app, sample_project):
    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Chk")
    panel_service.update_measurement(window.panel, measurement.id, x=50.0, y=40.0)
    window.refresh_zone_tree()
    window.refresh_overlays()
    zone_item = window.zone_tree.topLevelItem(0).child(0).child(0)
    point_item = zone_item.child(0)
    assert point_item.checkState(0) == Qt.Checked
    marker = window.viewer._point_items[measurement.id]
    assert marker.isVisible()

    point_item.setCheckState(0, Qt.Unchecked)
    window.on_tree_item_changed(point_item, 0)
    assert window.panel.measurement(measurement.id).visible is False
    assert not marker.isVisible()

    point_item.setCheckState(0, Qt.Checked)
    window.on_tree_item_changed(point_item, 0)
    assert window.panel.measurement(measurement.id).visible is True
    assert marker.isVisible()

    zone_item.setCheckState(0, Qt.Unchecked)
    window.on_tree_item_changed(zone_item, 0)
    assert not marker.isVisible()
    assert window.panel.measurement(measurement.id).visible is True


def test_hiding_zone_hides_its_measurement_points(app, sample_project):
    from PySide6.QtCore import QPointF

    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Hide")
    panel_service.update_measurement(window.panel, measurement.id, x=50.0, y=40.0)
    window.refresh_overlays()
    marker = window.viewer._point_items[measurement.id]
    assert marker.isVisible()

    window.viewer.set_zone_visible(zone.id, False)
    assert not marker.isVisible()
    assert not window.viewer._point_items[measurement.id + "#label"].isVisible()
    window.viewer.set_zone_visible(zone.id, True)
    assert marker.isVisible()

    window.viewer.set_points_visible(False)
    assert not marker.isVisible()
    window.viewer.set_points_visible(True)
    assert marker.isVisible()


def test_default_dock_proportions_sixths(app):
    """Au lancement : Panneau 1/6 de la largeur, Visuel 4/6, colonne
    droite (Zone d'analyse + Mesure) 1/6."""
    window = MainWindow()
    window.resize(1200, 700)
    window.show()
    QApplication.processEvents()
    QApplication.processEvents()
    width = window.width()
    sixth = width / 6
    assert abs(window.panel_dock.width() - sixth) <= 14
    assert abs(window.properties_dock.width() - sixth) <= 14
    viewer_width = window.viewer_dock.width()
    assert abs(viewer_width - 4 * sixth) <= 20
    # Vertical split of the right column keeps the historic 7:4 ratio
    prop_h = window.properties_dock.height()
    meas_h = window.measures_dock.height()
    assert prop_h / max(meas_h, 1) == pytest.approx(7 / 4, abs=0.35)
    window.close()


def test_default_layout_action_exists(app):
    """Menu Affichage : l'action de réinitialisation de la disposition."""
    window = MainWindow()
    texts = [action.text() for action in window.view_menu.actions()]
    assert "Rétablir la disposition par défaut" in texts
    window._restore_default_layout()
    assert not window._saved_state_applied
    window.close()


def test_last_panel_reopened_at_startup(app, tmp_path):
    """Le dernier objet ouvert est rouvert silencieusement au démarrage ;
    sans session (ou fichier disparu), la fenêtre démarre vide sans erreur."""
    from artworkreport import window_session
    from artworkreport.persistence import panel_repository
    from artworkreport.services import panel_service

    window = MainWindow()
    # rien en session -> démarrage vide, pas d'erreur
    window._open_last_panel()
    assert window.panel is None
    # un panneau sauvegardé -> rouvert
    panel = panel_service.create_panel("ObjetSession")
    panel_repository.save(panel, tmp_path / "ObjetSession.panel.json")
    window_session.remember_last_panel(tmp_path / "ObjetSession.panel.json")
    window._open_last_panel()
    assert window.panel is not None and window.panel.name == "ObjetSession"
    # fichier disparu depuis -> la fenêtre reste vide, sans erreur
    (tmp_path / "ObjetSession.panel.json").unlink()
    window_session.remember_last_panel(tmp_path / "disparu.panel.json")
    window.panel = None
    window._open_last_panel()
    assert window.panel is None
    window.close()


def test_close_event_saves_session(app, tmp_path, monkeypatch):
    """La fermeture mémorise le dernier objet et la disposition Qt."""
    from artworkreport import window_session
    from artworkreport.services import panel_service

    session = tmp_path / "session.json"
    monkeypatch.setattr(window_session, "session_file", lambda: session)
    window = MainWindow()
    window.panel = panel_service.create_panel("ObjetFermé")
    window.panel_dir = tmp_path
    window.close()
    data = window_session.last_panel_path()
    assert data and data.endswith("ObjetFermé.panel.json")
    assert window_session.window_state_b64()


def test_import_html_report_rebuilds_the_panel(app, tmp_path, monkeypatch):
    """Fichier > Importer un rapport HTML : le panneau exporté est reconstruit."""
    from PySide6.QtWidgets import QFileDialog

    from artworkreport.services import html_export

    panel_dir = tmp_path / "projet"
    panel_dir.mkdir()
    image = QImage(120, 90, QImage.Format_RGB32)
    image.fill(0)
    image.save(str(panel_dir / "photo.png"))

    window = MainWindow()
    window.panel = panel_service.create_panel("Ba25")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(
        window.panel, panel_dir / "photo.png", panel_dir
    )
    panel_service.set_main_photo(window.panel, photo_ref.id)
    export_path = tmp_path / "export" / "Ba25.html"
    html_export.write_html_export(window.panel, panel_dir, export_path)
    panel_id = window.panel.id
    window.panel = None
    window.panel_dir = None

    target = tmp_path / "import" / "Ba25.panel.json"
    data_dir = tmp_path / "import" / "donnees"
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

    assert window.panel is not None
    assert window.panel.id == panel_id
    assert target.exists()
    assert window.current_photo_id == photo_ref.id
    reloaded = panel_repository.load(target)
    assert reloaded.id == panel_id
    window.close()


def test_export_html_dialog_modes_and_estimate(app, tmp_path):
    from artworkreport.gui.export_html_dialog import ExportHtmlDialog

    panel_dir = tmp_path / "projet"
    panel_dir.mkdir()
    image = QImage(120, 90, QImage.Format_RGB32)
    image.fill(0)
    image.save(str(panel_dir / "photo.png"))

    window = MainWindow()
    window.panel = panel_service.create_panel("Ba25")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(window.panel, panel_dir / "photo.png", panel_dir)
    panel_service.set_main_photo(window.panel, photo_ref.id)

    dialog = ExportHtmlDialog(window.panel, panel_dir, window.factory)
    assert dialog.images_mode() == "embedded"
    assert dialog.include_attachments() is True
    assert "Taille totale estimée" in dialog.estimate_label.text()

    dialog.radio_separate.setChecked(True)
    assert dialog.images_mode() == "separate"
    assert "pieces/" in dialog.estimate_label.text()

    dialog.radio_none.setChecked(True)
    dialog.radio_att_none.setChecked(True)
    assert dialog.images_mode() == "none"
    assert dialog.include_attachments() is False
    assert dialog.options() == {
        "include_attachments": False,
        "attachments_mode": "none",
        "images_mode": "none",
    }
    window.close()


def test_gui_export_flow_applies_the_dialog_options(app, tmp_path, monkeypatch):
    """Export through the real GUI method with the dialog options."""
    from PySide6.QtWidgets import QDialog

    from artworkreport.gui.export_html_dialog import ExportHtmlDialog

    panel_dir = tmp_path / "projet"
    panel_dir.mkdir()
    image = QImage(120, 90, QImage.Format_RGB32)
    image.fill(0)
    image.save(str(panel_dir / "photo.png"))

    window = MainWindow()
    window.panel = panel_service.create_panel("Ba25")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(
        window.panel, panel_dir / "photo.png", panel_dir
    )
    panel_service.set_main_photo(window.panel, photo_ref.id)

    dialog = ExportHtmlDialog(window.panel, panel_dir, window.factory)
    dialog.radio_none.setChecked(True)
    dialog.radio_att_none.setChecked(True)
    # exec() opens a modal loop: simulate the user clicking OK.
    dialog.exec = lambda: QDialog.DialogCode.Accepted
    monkeypatch.setattr(
        "artworkreport.gui.main_window.ExportHtmlDialog",
        lambda *a, **k: dialog,
    )
    monkeypatch.setattr(
        "artworkreport.gui.main_window.QFileDialog.getSaveFileName",
        staticmethod(lambda *a, **k: (str(tmp_path / "out.html"), "")),
    )
    captured = {}

    class _StubHashDialog:
        def __init__(self, path, digest, parent=None):
            captured["path"] = path
            captured["digest"] = digest

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(
        "artworkreport.gui.main_window.ExportHashDialog", _StubHashDialog,
    )

    window.export_html_report()

    content = (tmp_path / "out.html").read_text(encoding="utf-8")
    assert '<img src="data:image/png;base64' not in content
    assert "data:application/octet-stream;base64" not in content
    assert captured["digest"] == hashlib.sha256(
        (tmp_path / "out.html").read_bytes()
    ).hexdigest()
    assert captured["path"] == pathlib.Path(tmp_path / "out.html")
    window.close()


def test_selected_zone_and_point_highlighted_in_tree(app, sample_project):
    """The row of the selected zone (or of the measurement point when one
    is placed) is highlighted in the object list as soon as the selection
    is displayed in « Zone d'analyse » / « Mesure »."""
    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Hlgt")
    panel_service.update_measurement(window.panel, measurement.id, x=10.0, y=12.0)
    window.refresh_zone_tree()

    # Zone selected: ITS row is the highlighted one.
    window._select_zone(zone.id)
    assert window._highlighted_tree_item.text(0) == zone.name
    assert window.viewer._highlighted_point is None

    # The measurement now has a placed point: clicking it (photo, curve or
    # tree) highlights the POINT row, not the zone row.
    zone_item = window._tree_item_for_zone(zone.id)
    window.on_measurement_point_clicked(measurement.id)
    assert window._highlighted_tree_item.text(0) == \
        window._measurement_point_label(measurement)
    assert window.viewer._highlighted_point == measurement.id
    # The zone row went back to the DEFAULT background (no solid black
    # leftover from an invalid-QColor reset).
    assert zone_item.background(0).style() == Qt.BrushStyle.NoBrush

    # Selecting the zone again clears the point highlight (both in the
    # tree and on the photo).
    window._select_zone(zone.id)
    assert window._highlighted_tree_item.text(0) == zone.name
    assert window.viewer._highlighted_point is None
    window.close()


def test_overlay_items_keep_constant_screen_size(app, sample_project):
    """Resolution-independent graphics: the point zones, the measurement
    markers, their labels and the editing handles ignore the view
    transform (constant size on screen whatever the photo resolution and
    the zoom), and the click tolerance follows the screen pixels."""

    panel_dir, photo = sample_project
    window = MainWindow()
    zone, measurement = _panel_with_zone_and_measurement(window, panel_dir, photo, "Scsz")
    panel_service.update_measurement(window.panel, measurement.id, x=60.0, y=40.0)
    point_zone = panel_service.add_zone(
        window.panel, "Scsz_Rouge_P", "Rouge", shape="point",
        coordinates={"x": [30], "y": [30]}, photo_id=window.current_photo_id,
    )
    window.refresh_zone_tree()
    window.refresh_overlays()

    # the flag is on the point-zone circle, markers, labels and handles
    from artworkreport.gui.photo_viewer import _IGNORE_TRANSFORMS
    zone_item = window.viewer._zone_items[point_zone.id]
    assert zone_item.flags() & _IGNORE_TRANSFORMS
    for key, item in window.viewer._point_items.items():
        assert item.flags() & _IGNORE_TRANSFORMS, key
    window.viewer.enter_edit_mode(zone.id)
    for handle in window.viewer._handles:
        assert handle.flags() & _IGNORE_TRANSFORMS
    window.viewer.leave_edit_mode()

    # the click tolerance is expressed in SCREEN pixels: zooming in x4
    # divides the image-pixel tolerance by 4
    window.viewer.fit_in_view()
    tol_before = window.viewer._screen_tolerance(10.0)
    window.viewer.zoom_by(4.0)
    tol_after = window.viewer._screen_tolerance(10.0)
    assert abs(tol_before / tol_after - 4.0) < 1e-6
    # a click on the marker center still finds the measurement
    scene_pos = window.viewer._point_items[measurement.id].pos()
    assert window.viewer._measurement_point_at(
        scene_pos + __import__("PySide6.QtCore", fromlist=["QPointF"]).QPointF(tol_after / 2, 0)
    ) == measurement.id
    window.close()


def test_rectangle_zone_drawing(app, sample_project, monkeypatch):
    """Zone > « Nouvelle zone (rectangle)… »: press-drag-release draws a
    rectangular zone emitted as a regular 4-corner polygon."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QInputDialog

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Rect")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    window.viewer.display_zones(window.panel.zones, photo_ref.id)

    # the zone-name dialog of on_zone_drawn is answered automatically
    monkeypatch.setattr(
        QInputDialog, "getText",
        staticmethod(lambda *a, **k: ("Rect_Bleu_A", True)),
    )
    emitted = []
    window.viewer.zone_drawn.connect(
        lambda shape, points: emitted.append((shape, points))
    )
    window.viewer.set_drawing_mode("rectangle")
    assert window.viewer._mode == "rectangle"

    viewport = window.viewer.viewport()
    def to_view(x, y):
        return window.viewer.mapFromScene(QPointF(x, y))

    QTest.mousePress(viewport, Qt.LeftButton, pos=to_view(20, 15))
    QTest.mouseMove(viewport, pos=to_view(80, 60))
    QTest.mouseRelease(viewport, Qt.LeftButton, pos=to_view(80, 60))

    assert len(emitted) == 1
    shape, points = emitted[0]
    # the rectangle becomes a regular polygon zone (edition, visibility,
    # export all apply unchanged)
    assert shape == "polygon"
    assert len(points) == 4
    xs = [p.x() for p in points]
    ys = [p.y() for p in points]
    # approx.: the viewport round-trip rounds to whole screen pixels
    assert abs(min(xs) - 20) < 0.5 and abs(max(xs) - 80) < 0.5
    assert abs(min(ys) - 15) < 0.5 and abs(max(ys) - 60) < 0.5

    # escape cancels an unfinished rectangle without emitting anything
    window.viewer.set_drawing_mode("rectangle")
    QTest.mousePress(viewport, Qt.LeftButton, pos=to_view(10, 10))
    QTest.keyClick(viewport, Qt.Key_Escape)
    QTest.mouseRelease(viewport, Qt.LeftButton, pos=to_view(50, 50))
    assert len(emitted) == 1
    window.close()


def test_zone_resize_then_escape_keeps_committed_geometry(app, sample_project):
    """Bug: after a handle drag (geometry committed to the model), Escape
    showed the PRE-EDIT contour again — the change seemed lost until
    another zone was resized. Escape must leave the display on the last
    COMMITTED geometry."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Esc")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    zone_a = panel_service.add_zone(
        window.panel, "Esc_Bleu_A", "Bleu",
        coordinates={"x": [50, 150, 100], "y": [50, 60, 150]},
        photo_id=photo_ref.id,
    )
    zone_b = panel_service.add_zone(
        window.panel, "Esc_Vert_B", "Vert",
        coordinates={"x": [200, 300, 250], "y": [50, 60, 150]},
        photo_id=photo_ref.id,
    )
    window.viewer.display_zones(window.panel.zones, photo_ref.id)
    window.refresh_zone_tree()

    window._select_zone(zone_a.id)
    window.resize_selected_zone()
    assert window.viewer.is_editing()

    viewport = window.viewer.viewport()
    target = window.viewer._handles[0].pos()
    QTest.mousePress(viewport, Qt.LeftButton, pos=window.viewer.mapFromScene(target))
    moved = QPointF(target.x() + 40, target.y() + 30)
    QTest.mouseMove(viewport, pos=window.viewer.mapFromScene(moved))
    QTest.mouseRelease(viewport, Qt.LeftButton, pos=window.viewer.mapFromScene(moved))

    committed = window.panel.zone(zone_a.id).coordinates
    assert committed["x"][0] != 50  # the drag was committed to the model

    # Escape leaves the edit session: the DISPLAY must match the committed
    # geometry (not the pre-edit backup).
    QTest.keyClick(viewport, Qt.Key_Escape)
    assert not window.viewer.is_editing()
    item = window.viewer._zone_items[zone_a.id]
    shown = [QPointF(p) for p in item.polygon()]
    assert [p.x() for p in shown] == committed["x"]
    assert [p.y() for p in shown] == committed["y"]

    # resizing another zone does not resurrect the old contour either
    window._select_zone(zone_b.id)
    window.resize_selected_zone()
    target_b = window.viewer._handles[0].pos()
    QTest.mousePress(viewport, Qt.LeftButton, pos=window.viewer.mapFromScene(target_b))
    moved_b = QPointF(target_b.x() + 20, target_b.y() + 20)
    QTest.mouseMove(viewport, pos=window.viewer.mapFromScene(moved_b))
    QTest.mouseRelease(viewport, Qt.LeftButton, pos=window.viewer.mapFromScene(moved_b))
    item_a = window.viewer._zone_items[zone_a.id]
    assert [QPointF(p).x() for p in item_a.polygon()] == committed["x"]
    window.close()


def test_vertex_delete_and_insert_survive_escape(app, sample_project):
    """Bug: right-click vertex deletion (committed to the model) came
    back on the screen when leaving the edit mode with Escape — the
    Escape backup was not refreshed on the deletion/insertion commits."""
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtTest import QTest

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Vdel")
    window.panel_dir = panel_dir
    photo_ref = panel_service.add_photo(window.panel, photo, panel_dir)
    window.current_photo_id = photo_ref.id
    window.viewer.load_photo(photo)
    zone = panel_service.add_zone(
        window.panel, "Vdel_Bleu_A", "Bleu",
        coordinates={"x": [10, 50, 50, 10], "y": [10, 10, 40, 40]},
        photo_id=photo_ref.id,
    )
    window.viewer.display_zones(window.panel.zones, photo_ref.id)
    window.refresh_zone_tree()
    viewer = window.viewer
    assert viewer.enter_edit_mode(zone.id) is True
    emitted = []
    viewer.zone_resized.connect(lambda *args: emitted.append(args))

    # right-click the handle of vertex 1 (50, 10): the vertex is deleted
    handle_pos = viewer._handles[1].pos()
    QTest.mouseClick(
        viewer.viewport(), Qt.RightButton,
        pos=viewer.mapFromScene(handle_pos),
    )
    assert len(viewer._edit_polygon()) == 3
    assert len(emitted) == 1

    # Escape leaves the edit mode: the deleted vertex must NOT come back
    event = viewer
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    viewer.keyPressEvent(QKeyEvent(
        QEvent.KeyPress, Qt.Key_Escape, Qt.KeyboardModifier.NoModifier
    ))
    assert viewer.is_editing() is False
    shown = viewer._zone_items[zone.id].polygon()
    assert shown.count() == 3
    coordinates = window.panel.zones[0].coordinates
    assert coordinates["x"] == [10.0, 50.0, 10.0]
    assert coordinates["y"] == [10.0, 40.0, 40.0]

    # same for an inserted vertex: re-enter edit mode, right-click the
    # (10,10)-(50,40) edge midpoint (the real path commits the insertion)
    assert viewer.enter_edit_mode(zone.id) is True
    QTest.mouseClick(
        viewer.viewport(), Qt.RightButton,
        pos=viewer.mapFromScene(QPointF(30, 25)),
    )
    assert len(viewer._edit_polygon()) == 4
    assert len(emitted) == 2
    viewer.keyPressEvent(QKeyEvent(
        QEvent.KeyPress, Qt.Key_Escape, Qt.KeyboardModifier.NoModifier
    ))
    assert viewer._zone_items[zone.id].polygon().count() == 4
    final_x = window.panel.zones[0].coordinates["x"]
    final_y = window.panel.zones[0].coordinates["y"]
    assert [round(v, 1) for v in final_x] == [10.0, 30.0, 50.0, 10.0]
    assert [round(v, 1) for v in final_y] == [10.0, 25.1, 40.0, 40.0]
    window.close()


def test_close_prompts_and_saves_unsaved_panel(app, sample_project, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("CloseSave")
    window.panel_dir = panel_dir
    panel_service.add_zone(window.panel, "CDV_Bleu_A")
    assert window.panel.dirty is True

    answers = []
    def fake_question(*args, **kwargs):
        answers.append(kwargs.get("buttons"))
        return QMessageBox.StandardButton.Save
    monkeypatch.setattr(QMessageBox, "question", staticmethod(fake_question))

    window.show()
    window.close()
    assert answers, "the unsaved-changes dialog must appear"
    assert (panel_dir / "CloseSave.panel.json").is_file()
    assert window.panel.dirty is False


def test_close_cancelled_keeps_window_open(app, sample_project, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("CloseCancel")
    window.panel_dir = panel_dir
    panel_service.add_zone(window.panel, "CDV_Bleu_A")
    window.show()

    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Cancel),
    )
    window.close()
    assert window.isVisible()


def test_close_without_changes_no_prompt(app, sample_project, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    panel_dir, photo = sample_project
    window = MainWindow()
    window.panel = panel_service.create_panel("Clean")
    window.panel_dir = panel_dir
    panel_repository.save(window.panel, panel_dir / "Clean.panel.json")
    assert window.panel.dirty is False

    def fail(*args, **kwargs):
        raise AssertionError("no dialog expected when nothing is unsaved")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(fail))
    window.show()
    window.close()
    assert not window.isVisible()


def test_measure_panel_profile_tab_reassignment(app, tmp_path, monkeypatch):
    """The "Profil" tab of the Mesure window: the selected measurement can
    be re-assigned to another reading profile (file re-read, type follows
    the new profile's import key)."""
    from PySide6.QtWidgets import QMessageBox

    panel_dir = tmp_path / "projet"
    panel_dir.mkdir()
    window = MainWindow()
    window.panel = panel_service.create_panel("Prof")
    window.panel_dir = panel_dir
    window.zone_panel.setup(window.panel, panel_dir, window.factory)
    window.measures_panel.setup(window.panel, panel_dir, window.factory)
    zone = panel_service.add_zone(window.panel, "Prof_Bleu_A", "Bleu")
    data_dir = panel_dir / "science"
    data_dir.mkdir()
    data_file = data_dir / "Prof_Bleu_A_300mW.txt"
    data_file.write_text(
        "Data from test\n"
        + "\n".join(f"{100.0 + i * 2.0}\t{1000 - i * 3}" for i in range(20))
        + "\n",
        encoding="utf-8", newline="",
    )
    measurement = panel_service.add_measurement(
        window.panel, data_file, zone.id, window.factory, panel_dir
    )
    window.zone_panel.set_zone(zone)
    window.measures_panel.set_zone(zone)

    mp = window.measures_panel
    mp.select_measurement(measurement.id)
    assert mp.profile_combo.isEnabled()
    assert mp.profile_combo.currentText() == "raman_raw@1.0"
    # same profile: the button stays off
    mp.profile_combo.setCurrentText("raman_raw@1.0")
    assert mp.reassign_button.isEnabled() is False
    # another profile: armed
    mp.profile_combo.setCurrentText("optical_raw_tvis@1.0")
    assert mp.reassign_button.isEnabled() is True

    messages = []
    mp.status_message.connect(messages.append)
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
    )
    mp.reassign_profile()
    assert measurement.profile == "optical_raw_tvis@1.0"
    assert measurement.type == "oas_raw"  # the new profile's import key
    assert any("réassignée" in message for message in messages)
    assert mp.profile_combo.currentText() == "optical_raw_tvis@1.0"
    assert mp.reassign_button.isEnabled() is False  # back in sync
    # declined: nothing changes
    mp.profile_combo.setCurrentText("raman_raw@1.0")
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
    )
    mp.reassign_profile()
    assert measurement.profile == "optical_raw_tvis@1.0"
    window.close()


def test_export_hash_dialog_shows_and_copies_the_digest(app, tmp_path):
    from artworkreport.gui.export_html_dialog import ExportHashDialog

    report = tmp_path / "Ba25.html"
    report.write_text("<html></html>", encoding="utf-8")
    digest = hashlib.sha256(report.read_bytes()).hexdigest()
    dialog = ExportHashDialog(report, digest)
    assert dialog.hash_edit.text() == digest
    dialog.copy_button.click()
    assert QApplication.clipboard().text() == digest
    dialog.accept()
