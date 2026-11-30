"""Analysis payload builder: Python side of the shared display engine.

The payload is a plain, JSON-serializable dict. It contains the raw
series of the selected measurements plus the capabilities of each series
(which axis modes, which y modes are computable). Every *display*
transformation is performed in JavaScript by
``plots/js/artworkreport_spectra.js``: the engine file is shared by the
desktop Qt windows (QWebEngineView) and the future interactive HTML
export, so both show exactly the same curves.

Only data reconstruction that depends on the original files is done here
(e.g. the XRF channel/energy calibration table taken from the MCA
metadata); simple math conversions are deliberately left to JavaScript.
"""

from __future__ import annotations

import re

from artworkreport.model.panel import Measurement, Panel
from artworkreport.profile_service import import_blocks
from artworkreport.services import spectrum_data

PAYLOAD_FORMAT = "artworkreport-spectra"
PAYLOAD_VERSION = 1

# Default analysis window -> measurement.type keys that belong to it.
# The keys cover both the legacy generic names ("xrf", "raman",
# "optical_*") and the catalogue keys actually stored by the automatic
# import ("raman_raw", "oas_raw_tvis", "xrf_processed_20kev", ...).
# The live table is `analysis_types()`: these defaults extended with the
# blocks declared by the profiles currently loaded (``import.analysis``).
DEFAULT_ANALYSIS_TYPES: dict[str, set[str]] = {
    "xrf": {
        "xrf",
        "xrf_raw_20kev", "xrf_raw_50kev",
        "xrf_processed_20kev", "xrf_processed_50kev",
    },
    "raman": {
        "raman", "raman_raw",
        "raman_processed_glass", "raman_processed_alteration",
    },
    "oas": {
        "optical_uvvis", "optical_nir", "optical_combined",
        "oas_raw_tvis", "oas_raw_tnir", "oas_processed_joint",
        "oas_uvvis", "oas_nir",  # defensive aliases from _oas_profile_type
    },
}

DEFAULT_EXCITATION_NM = 532.0


def analysis_types(factory=None) -> dict[str, set[str]]:
    """Live analysis table: defaults plus the blocks declared by the
    profiles currently loaded (built-ins and user profiles alike)."""
    table = {family: set(keys) for family, keys in DEFAULT_ANALYSIS_TYPES.items()}
    profiles = factory.profiles if factory is not None else None
    if profiles is None:
        from artworkreport.profile_service import load_builtin_profiles
        profiles = load_builtin_profiles()
    for block in import_blocks(profiles):
        if block.analysis in table:
            table[block.analysis].add(block.key)
    return table


def build_analysis_payload(
    panel: Panel,
    measurements,
    panel_dir,
    analysis_type: str,
    factory=None,
    excitation_nm: float = DEFAULT_EXCITATION_NM,
) -> dict:
    """Build the shared data payload for one analysis window.

    ``measurements`` are the measurements the caller wants to display
    (selection semantics -- visible zones, selected points -- belong to
    the caller, so this module stays GUI-free). Series are ordered as
    given. The result is JSON-serializable and handed verbatim to
    ``ArtworkReportSpectra.render`` on the JavaScript side.
    """
    table = analysis_types(factory)
    wanted = table.get(analysis_type)
    if wanted is None:
        raise ValueError(f"Unknown analysis type {analysis_type!r}")

    zone_names = {zone.id: zone.name for zone in panel.zones}
    series = []
    for measurement in measurements:
        if wanted and measurement.type not in wanted:
            continue  # not this analysis window
        series.append(
            _series_entry(
                panel,
                measurement,
                panel_dir,
                zone_names.get(measurement.zone_id, ""),
                factory,
                excitation_nm,
                analysis_type,
            )
        )
    payload = {
        "format": PAYLOAD_FORMAT,
        "version": PAYLOAD_VERSION,
        "analysis": analysis_type,
        "series": series,
    }
    if analysis_type == "raman":
        payload["excitation_nm"] = float(excitation_nm)
    return payload


def _series_entry(
    panel: Panel,
    measurement: Measurement,
    panel_dir,
    zone_name: str,
    factory,
    excitation_nm: float,
    analysis_type: str,
) -> dict:
    # Raman: the laser excitation is editable per measurement (default 532 nm)
    series_excitation = getattr(measurement, "excitation_nm", None) or excitation_nm
    base = {
        "id": measurement.id,
        "zone_id": measurement.zone_id,
        "zone_name": zone_name,
        "label": _label(measurement),
        "status": measurement.status,
        "type": measurement.type,
        "profile": measurement.profile,
        "filename": measurement.source_file.filename,
        "point": dict(measurement.point) if measurement.point is not None else None,
        "excitation_nm": float(series_excitation),
    }
    result = spectrum_data.measurement_series(panel, measurement, panel_dir, factory)
    if not result.get("ok"):
        return {
            **base,
            "ok": False,
            "error": result.get("error", ""),
            "warnings": [],
            "options": _capabilities(measurement, result, analysis_type),
        }

    entry = {
        **base,
        "ok": True,
        "x": _series(result["x"]),
        "y": _series(result["y"]),
        "warnings": list(result.get("warnings") or []),
        "options": _capabilities(measurement, result, analysis_type),
    }
    if entry["options"]["channels"]:
        entry["options"]["channels"]["points"] = entry["options"]["channels"].get("points") or []
    return entry


def _series(quantity: dict) -> dict:
    values = quantity.get("values") or []
    return {
        "label": quantity.get("label", quantity.get("kind", "x")),
        "unit": quantity.get("unit", ""),
        "values": [float(v) for v in values],
    }


def _label(measurement: Measurement) -> str:
    if measurement.name:
        return measurement.name
    return measurement.source_file.filename


def _capabilities(measurement: Measurement, result: dict, analysis_type: str) -> dict:
    """Which display options JavaScript may offer for this series.

    ``axes`` are the proposed x-axis modes, first item = default.
    ``y_modes`` are the proposed ordinate modes, first item = default.
    ``channels`` describes the XRF keV<->canal mapping when it can be
    reconstructed; the JS engine turns the calibration points into the
    channel axis. The analysis family is the one that selected the
    measurement, so profile-declared types behave like built-ins.
    """
    if not result.get("ok"):
        return {"axes": [], "y_modes": [], "channels": None, "channel_axis": False}

    x_kind = (result["x"].get("label") or "").lower()
    x_unit = (result["x"].get("unit") or "").lower()
    y_kind = (result["y"].get("label") or "").lower()
    y_unit = (result["y"].get("unit") or "").lower()
    warnings = " ".join(str(w).lower() for w in result.get("warnings") or [])
    metadata = result.get("metadata") or {}

    axes: list[str] = []
    y_modes: list[str] = []
    channels: dict | None = None
    channel_axis = False

    wavelength_like = "wavelength" in x_kind or x_unit == "nm"
    if analysis_type == "oas":
        if wavelength_like:
            axes = ["nm", "cm^-1", "eV"]
        else:
            axes = [x_unit or "native"]
        native = "transmittance" if ("transmittance" in y_kind or "%" in y_unit) else (
            "absorbance" if ("absorbance" in y_kind or "absorbance" in y_unit) else "other"
        )
        if wavelength_like and native in ("absorbance", "transmittance"):
            y_modes = ["absorbance", "transmittance"]
        else:
            # y not convertible (e.g. raw counts): native ordinate only
            y_modes = [y_unit or native]
    elif analysis_type == "raman":
        if "raman" in x_kind or x_unit.startswith("cm"):
            axes = ["cm^-1", "nm"]
        elif x_unit == "nm":
            axes = ["nm", "cm^-1"]
        else:
            axes = [x_unit or "native"]
        y_modes = [y_unit or "intensity"]
    else:  # XRF and any energy-based type
        calibration = _calibration_points(metadata)
        channel_axis = "channel" in warnings or bool(calibration)
        if x_unit == "kev" or "energy" in x_kind:
            axes = ["keV", "canal"] if calibration or channel_axis else ["keV"]
        else:
            axes = [x_unit or "native"]
        y_modes = [y_unit or "counts"]
        if channel_axis or calibration:
            channels = {"fallback_index": not calibration, "points": calibration}

    return {
        "axes": axes,
        "y_modes": y_modes,
        "channels": channels,
        "channel_axis": channel_axis,
    }


_CALIBRATION_KEY = re.compile(r"calibration\d*", re.IGNORECASE)


def _calibration_points(metadata: dict) -> list[list[float]]:
    """Extract [[channel, keV], ...] from MCA metadata (sorted by channel).

    The reader stores each ``CalibrationN: ch keV`` header line as a
    lowercased key plus a ready-made ``calibrationN_pair`` float pair;
    the raw string is used as a fallback.
    """
    points = []
    for key, value in metadata.items():
        if not _CALIBRATION_KEY.fullmatch(str(key)):
            continue
        pair = metadata.get(f"{key}_pair")
        numbers, ok = _parse_two_numbers(pair)
        if not ok:
            numbers, ok = _parse_two_numbers(value)
        if not ok:
            cells = str(value).replace(",", ".").replace(";", " ").split()
            if len(cells) >= 2:
                try:
                    numbers, ok = [float(cells[0]), float(cells[1])], True
                except ValueError:
                    ok = False
        if ok:
            points.append(numbers)
    return sorted(points)


def _parse_two_numbers(raw) -> tuple[list[float], bool]:
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        try:
            return [float(raw[0]), float(raw[1])], True
        except (TypeError, ValueError):
            return [], False
    if not isinstance(raw, str):
        return [], False
    parts = re.findall(r"[-+]?\d+(?:[.,]\d+)?", str(raw))
    if len(parts) != 2:
        return [], False
    return [float(p.replace(",", ".")) for p in parts], True
