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
from artworkreport.profile_service import (
    AnalysisFamily,
    import_blocks,
    load_builtin_families,
    load_builtin_profiles,
)
from artworkreport.i18n import _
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
        "oas_raw",  # direct measurement additions keep the block key
    },
}

DEFAULT_EXCITATION_NM = 532.0

# French display literals used by the shared JS engine for the axis
# titles (artworkreport_spectra.js ``AXIS_TITLES``/``xTitle``/``yTitle``).
# Both callers (Qt windows, HTML export) pass them translated through
# ``options.labels``; the engine falls back to the literal itself.
ENGINE_LABEL_KEYS = (
    "Longueur d'onde (nm)",
    "Décalage Raman (cm⁻¹)",
    "Nombre d'onde (cm⁻¹)",
    "Énergie (eV)",
    "Énergie (keV)",
    "Canal",
    "Absorbance",
    "Transmittance (%)",
    "Intensité",
    "Intensité ({unit})",
)


def engine_labels() -> dict[str, str]:
    """``{french literal: translated}`` map for the JS engine titles."""
    return {key: _(key) for key in ENGINE_LABEL_KEYS}


def _family_table(factory=None) -> dict[str, AnalysisFamily]:
    families = (
        factory.families if factory is not None and getattr(factory, "families", None)
        else load_builtin_families()
    )
    return families


def analysis_types(factory=None) -> dict[str, set[str]]:
    """Live analysis table: default families, families declared by the
    loaded family files, and the blocks the profiles route to them."""
    table = {family: set(keys) for family, keys in DEFAULT_ANALYSIS_TYPES.items()}
    families = _family_table(factory)
    for family_id in families:
        table.setdefault(family_id, set())
    profiles = factory.profiles if factory is not None else load_builtin_profiles()
    for block in import_blocks(profiles):
        if block.analysis:
            table.setdefault(block.analysis, set()).add(block.key)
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
    families = _family_table(factory)
    family = families.get(analysis_type)
    if family is None:
        raise ValueError(f"Unknown analysis type {analysis_type!r}")
    wanted = analysis_types(factory).get(analysis_type)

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
                family,
            )
        )
    payload = {
        "format": PAYLOAD_FORMAT,
        "version": PAYLOAD_VERSION,
        "analysis": analysis_type,
        "series": series,
    }
    if family.features.get("excitation"):
        payload["excitation_nm"] = float(excitation_nm)
    return payload


def _series_entry(
    panel: Panel,
    measurement: Measurement,
    panel_dir,
    zone_name: str,
    factory,
    excitation_nm: float,
    family: AnalysisFamily,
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
        "wavelength_a": getattr(measurement, "wavelength_a", None),
    }
    result = spectrum_data.measurement_series(panel, measurement, panel_dir, factory)
    if not result.get("ok"):
        return {
            **base,
            "ok": False,
            "error": result.get("error", ""),
            "warnings": [],
            "options": _capabilities(measurement, result, family),
        }

    entry = {
        **base,
        "ok": True,
        "x": _series(result["x"]),
        "y": _series(result["y"]),
        "warnings": list(result.get("warnings") or []),
        "options": _capabilities(measurement, result, family),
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


def _capabilities(measurement: Measurement, result: dict, family: AnalysisFamily) -> dict:
    """Which display options JavaScript may offer for this series.

    The analysis family declares the modes it supports; what is actually
    proposed is their intersection with what the read data allow (the
    declared transforms stay greyed out otherwise). ``axes`` are the
    proposed x-axis modes, native one first, then declaration order.
    ``y_modes`` are the proposed ordinate modes, first item = default.
    ``channels`` describes the keV<->canal mapping when it can be
    reconstructed; the JS engine turns the calibration points into the
    channel axis.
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
    calibration = _calibration_points(metadata)
    channel_available = "channel" in warnings or bool(calibration)
    native_y = (
        "transmittance" if ("transmittance" in y_kind or "%" in y_unit)
        else "absorbance" if ("absorbance" in y_kind or "absorbance" in y_unit)
        else "other"
    )

    axes = _available_x_axes(
        family, x_kind, x_unit, channel_available,
        wavelength_known=bool(getattr(measurement, "wavelength_a", None)),
    )

    y_convertible = [
        mode for mode in family.y_modes
        if mode in ("absorbance", "transmittance")
        and wavelength_like and native_y in ("absorbance", "transmittance")
    ]
    y_modes = y_convertible or [y_unit or native_y]
    if family.features.get("channel_axis") and (channel_available or calibration):
        channels = {"fallback_index": not calibration, "points": calibration}

    return {
        "axes": axes,
        "y_modes": y_modes,
        "channels": channels,
        "channel_axis": channel_axis,
    }


# Undirected conversion pairs implemented by the shared JS engine. A
# family may only propose an axis the engine can reach from the native
# axis of the series. "canal" additionally requires the calibration to
# be available; nm<->cm^-1 uses the per-series excitation (Raman).
_CONVERTIBLE_X = {
    frozenset(("nm", "cm^-1")),
    frozenset(("nm", "eV")),
    frozenset(("keV", "canal")),
    frozenset(("2theta", "d")),
}


def _native_x_axis(x_kind: str, x_unit: str) -> str:
    if "wavelength" in x_kind or x_unit == "nm":
        return "nm"
    if "raman" in x_kind or x_unit.startswith("cm"):
        return "cm^-1"
    if x_unit == "kev" or "energy" in x_kind:
        return "keV"
    if "two_theta" in x_kind or x_unit in ("deg", "°", "degree"):
        return "2theta"
    return x_unit or "native"


def _available_x_axes(
    family: AnalysisFamily, x_kind: str, x_unit: str,
    channel_available: bool, wavelength_known: bool = True,
) -> list[str]:
    """Family-declared axes the JS engine can actually reach: the native
    axis first (default display), then declaration order."""
    native = _native_x_axis(x_kind, x_unit)
    declared = list(family.x_modes)
    reachable = {native} if native in declared else set()

    def reachable_mode(mode: str) -> bool:
        if mode == "canal":
            return channel_available
        if mode == "d":
            return wavelength_known  # Bragg conversion needs the tube lambda
        return True

    changed = True
    while changed:
        changed = False
        for pair in _CONVERTIBLE_X:
            first, second = tuple(pair)
            if first in reachable and second in declared and second not in reachable:
                if not reachable_mode(second):
                    continue
                reachable.add(second)
                changed = True
            elif second in reachable and first in declared and first not in reachable:
                if not reachable_mode(first):
                    continue
                reachable.add(first)
                changed = True
    axes = [mode for mode in declared if mode in reachable]
    if native in axes and axes[0] != native:
        axes.remove(native)
        axes.insert(0, native)
    return axes or [x_unit or "native"]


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
