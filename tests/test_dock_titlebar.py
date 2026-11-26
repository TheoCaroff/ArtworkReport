"""Tests of the custom dock title bars (lock 🔒 and indocable ⚓ buttons)."""

from __future__ import annotations

import os

import pytest

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt  # noqa: E402
    from PySide6.QtWidgets import QDockWidget, QLabel, QMainWindow  # noqa: E402
except Exception as error:  # missing system libraries or gui extra
    pytest.skip(f"Qt indisponible : {error}", allow_module_level=True)

from artworkreport.gui.dock_titlebar import DockTitleBar  # noqa: E402


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])

F = QDockWidget.DockWidgetFeature


def _docked_window(qtbot=None):
    win = QMainWindow()
    dock = QDockWidget("Panneau de test", win)
    dock.setWidget(QLabel("contenu"))
    win.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
    win.setDockNestingEnabled(True)
    bar = DockTitleBar(dock)
    dock.setTitleBarWidget(bar)
    return win, dock, bar


def test_dock_titlebar_lock_freezes_features(app):
    win, dock, bar = _docked_window()

    assert bar.title_label.text() == "Panneau de test"
    features = dock.features()
    assert features & F.DockWidgetClosable
    assert features & F.DockWidgetMovable
    assert features & F.DockWidgetFloatable

    # Locked: cannot be dragged, cannot be re-docked — closable only.
    bar.lock_button.setChecked(True)
    assert bar.lock_button.text() == "🔒"
    features = dock.features()
    assert not (features & F.DockWidgetMovable)
    assert not (features & F.DockWidgetFloatable)
    assert features & F.DockWidgetClosable
    assert not bar.float_button.isEnabled()

    # Unlock restores the default behaviour.
    bar.lock_button.setChecked(False)
    assert bar.lock_button.text() == "🔓"
    features = dock.features()
    assert features & F.DockWidgetMovable
    assert features & F.DockWidgetFloatable
    assert features & F.DockWidgetClosable


def test_dock_titlebar_indocable_button(app):
    win, dock, bar = _docked_window()
    assert not dock.isFloating()

    bar.dockable_button.setChecked(True)
    # A docked window is detached first, then docking is forbidden: no dock
    # area of the main window accepts the window any more (the failed drop
    # keeps it floating, so DockWidgetFloatable must stay).
    assert dock.isFloating()
    features = dock.features()
    assert features & F.DockWidgetFloatable
    assert features & F.DockWidgetMovable  # still movable as a floating window
    assert features & F.DockWidgetClosable
    assert dock.allowedAreas() == Qt.DockWidgetArea.NoDockWidgetArea

    # Back to dockable: dragging it onto the main window works again.
    bar.dockable_button.setChecked(False)
    assert dock.features() & F.DockWidgetFloatable
    assert dock.allowedAreas() == Qt.DockWidgetArea.AllDockWidgetAreas


def test_dock_titlebar_float_and_close_buttons(app):
    win, dock, bar = _docked_window()
    win.show()
    dock.show()

    bar.float_button.click()
    assert dock.isFloating()
    bar.float_button.click()
    assert not dock.isFloating()

    bar.close_button.click()
    assert dock.isHidden()
    assert not dock.toggleViewAction().isChecked()

    # Re-showing works like the Affichage toggle does for the native complaint:
    # show() / hide() are the programmatic equivalents.
    dock.show()
    assert dock.isVisible()


def test_main_window_installs_titlebars(app):
    from artworkreport.gui.main_window import MainWindow

    window = MainWindow()
    for dock in (
        window.panel_dock,
        window.viewer_dock,
        window.properties_dock,
        window.measures_dock,
    ):
        assert isinstance(dock.titleBarWidget(), DockTitleBar)

    window._create_analysis_window("xrf")
    window._create_analysis_window("oas")
    for key, window_dock in window.analysis_windows.items():
        assert isinstance(window_dock.titleBarWidget(), DockTitleBar), key
