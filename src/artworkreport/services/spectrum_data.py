"""Spectrum data service: read, on demand, the series of one measurement.

Shared by the desktop spectrum viewer and the future interactive HTML
export, so that both display exactly the same data. Nothing is ever
written: reading never modifies the scientific files.
"""

from __future__ import annotations

import pathlib

from artworkreport.model.file_ref import FileRef
from artworkreport.model.panel import Measurement, Panel
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import file_integrity


def measurement_series(
    panel: Panel,
    measurement: Measurement,
    panel_dir,
    factory: ReaderFactory | None = None,
) -> dict:
    """Return a display-ready description of one measurement's series.

    The returned dict carries ``ok=True`` with the x/y series (labels,
    units, values), metadata, representation and warnings; or
    ``ok=False`` with a readable ``error`` when the file cannot be
    located or read.
    """
    base = {
        "title": measurement.name or measurement.source_file.filename,
        "profile": measurement.profile,
        "status": measurement.status,
        "type": measurement.type,
        "zone_id": measurement.zone_id,
        "filename": measurement.source_file.filename,
    }
    path, state = file_integrity.resolve_ref(
        measurement.source_file, panel_dir,
        file_integrity.resolve_search_dirs(panel, panel_dir), panel.data_roots,
    )
    if state != FileRef.RESOLVED or path is None:
        return {**base, "ok": False, "state": state, "error": _missing_message(state)}
    return _read_series(measurement, path, base, factory)


def _read_series(measurement: Measurement, path: pathlib.Path, base: dict, factory) -> dict:
    if factory is None:
        factory = ReaderFactory()
    try:
        dataset = factory.read(path, measurement.profile or None)
    except Exception as exc:  # reader or relocation failure stays non fatal
        return {**base, "ok": False, "state": FileRef.RESOLVED, "error": str(exc)}
    xq = dataset.quantities.get("x", {})
    yq = dataset.quantities.get("y", {})
    return {
        **base,
        "ok": True,
        "state": FileRef.RESOLVED,
        "x": {"label": xq.get("kind", "x"), "unit": xq.get("unit", ""), "values": dataset.x},
        "y": {"label": yq.get("kind", "y"), "unit": yq.get("unit", ""), "values": dataset.y},
        "metadata": dataset.metadata,
        "representation": dataset.representation,
        "warnings": dataset.warnings,
    }


def _missing_message(state: str) -> str:
    if state == FileRef.MISSING:
        return "Fichier introuvable : utilisez la relocalisation pour le retrouver."
    return f"Fichier non résolu (état : {state})."
