"""Per-object context: everything the main window needs to handle one
open object (panel, directory, reader factory, photo viewer and its
dock window).

Several objects can be open at the same time; the main window keeps one
context per object and routes every user interaction to the ACTIVE
context. Each context owns its own reader factory because an imported
object may carry user profiles of its own.
"""

from __future__ import annotations

import pathlib
from dataclasses import dataclass

from artworkreport.gui.photo_viewer import PhotoViewer
from artworkreport.model.panel import Panel
from artworkreport.readers.reader_factory import ReaderFactory


@dataclass
class PanelContext:
    """State of one open object inside the main window."""

    panel: Panel
    panel_dir: pathlib.Path | None
    factory: ReaderFactory
    viewer: PhotoViewer | None = None
    viewer_dock: object | None = None
    current_photo_id: str | None = None
    source_path: str | None = None
    photo_loaded: bool = False
