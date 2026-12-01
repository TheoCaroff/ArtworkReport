"""XRDML reader (PANalytical X'Pert, XML namespace XRDMeasurement 1.x).

Read-only, standard library only. A diffractogram file carries one or
more repeated scans on the same 2Theta grid: they are AVERAGED (the
repetition count is kept in the metadata). The 2Theta axis is
reconstructed from the start/end positions and the point count
(equidistant grid). The tube wavelength is read from
usedWavelength/kAlpha1 (Angstrom) and the anode material with it.
Unparsable or missing pieces produce warnings, never silent drops.
"""

from __future__ import annotations

import pathlib
import xml.etree.ElementTree as ET
from typing import Any

from artworkreport.errors import ReaderError
from artworkreport.readers.generic import Dataset


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _first(element: ET.Element, name: str) -> ET.Element | None:
    for child in element.iter():
        if _local(child.tag) == name:
            return child
    return None


def _text(element: ET.Element | None) -> str:
    return element.text.strip() if element is not None and element.text else ""


def _float_or_none(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _scans(root: ET.Element) -> list[ET.Element]:
    return [element for element in root.iter() if _local(element.tag) == "scan"]


def _read_scan(scan: ET.Element) -> tuple[dict[str, Any] | None, list[str]]:
    """One scan -> {start, end, unit, values}; warnings when skipped."""
    warnings: list[str] = []
    for element in scan.iter():
        if _local(element.tag) != "dataPoints":
            continue
        positions = [
            child for child in element if _local(child.tag) == "positions"
        ]
        axis = next(
            (child for child in positions
             if child.get("axis", "").lower() == "2theta"),
            positions[0] if positions else None,
        )
        if axis is None:
            warnings.append("scan without positions: skipped")
            return None, warnings
        start = _float_or_none(
            _text(next(
                (c for c in axis if _local(c.tag) == "startPosition"), None))
        )
        end = _float_or_none(
            _text(next(
                (c for c in axis if _local(c.tag) == "endPosition"), None))
        )
        intensities = next(
            (c for c in element if _local(c.tag) == "intensities"), None
        )
        values = [
            _float_or_none(cell)
            for cell in _text(intensities).replace(",", " ").split()
        ]
        values = [value for value in values if value is not None]
        if start is None or end is None or len(values) < 2:
            warnings.append("scan with unparsable axis or intensities: skipped")
            return None, warnings
        return {
            "start": start,
            "end": end,
            "unit": axis.get("unit", "deg"),
            "values": values,
        }, warnings
    warnings.append("scan without dataPoints: skipped")
    return None, warnings


def read(path: pathlib.Path, profile) -> Dataset:
    path = pathlib.Path(path)
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ReaderError(f"Cannot read XRDML file {path}: {exc}") from exc

    scans = _scans(root)
    if not scans:
        raise ReaderError(f"No <scan> in XRDML file {path.name}")

    read_scans, warnings = [], []
    for scan in scans:
        data, scan_warnings = _read_scan(scan)
        warnings.extend(scan_warnings)
        if data is not None:
            read_scans.append(data)
    if not read_scans:
        raise ReaderError(f"No parsable scan in XRDML file {path.name}")

    first = read_scans[0]
    count = len(first["values"])
    for data in read_scans[1:]:
        if len(data["values"]) != count:
            warnings.append(
                f"scan lengths differ ({len(data['values'])} != {count}): "
                "truncated to the shortest"
            )
            count = min(count, len(data["values"]))
    averaged = profile.raw.get("data", {}).get("average_scans", True)
    if averaged and len(read_scans) > 1:
        y = [
            sum(data["values"][i] for data in read_scans) / len(read_scans)
            for i in range(count)
        ]
    else:
        y = [data for data in read_scans[0]["values"]][:count]
        if len(read_scans) > 1:
            warnings.append(
                f"{len(read_scans)} scans present, first one used "
                "(averaging disabled by the profile)"
            )

    step = (first["end"] - first["start"]) / (count - 1) if count > 1 else 0.0
    x = [first["start"] + i * step for i in range(count)]
    if first["unit"].lower() not in ("deg", "°", "degree"):
        warnings.append(f"2Theta unit {first['unit']!r} is not degrees")

    metadata: dict[str, Any] = {}
    measurement = next(
        (element for element in root.iter()
         if _local(element.tag) == "xrdMeasurement"),
        root,
    )
    used = _first(measurement, "usedWavelength")
    if used is not None:
        kalpha1 = _first(used, "kAlpha1")
        wavelength = _float_or_none(_text(kalpha1))
        if wavelength is not None and wavelength > 0:
            metadata["wavelength_a"] = wavelength
            metadata["kalpha1_a"] = wavelength
        else:
            warnings.append("kAlpha1 missing or unparsable: tube wavelength unknown")
        for name in ("kAlpha2", "kBeta"):
            value = _float_or_none(_text(_first(used, name)))
            if value is not None:
                metadata[name.lower() + "_a"] = value
    else:
        warnings.append("no usedWavelength block: tube wavelength unknown")
    anode = _text(_first(measurement, "anodeMaterial"))
    if anode:
        metadata["tube_anode"] = anode
    tube = _first(measurement, "xRayTube")
    if tube is not None and tube.get("name"):
        metadata["tube"] = tube.get("name")
    sample = _first(root, "sample")
    if sample is not None:
        sample_name = _text(_first(sample, "name")) or _text(_first(sample, "id"))
        if sample_name:
            metadata["sample"] = sample_name
    counting = _first(measurement, "commonCountingTime")
    if counting is not None:
        metadata["counting_time_s"] = _text(counting)
    metadata["scan_count"] = len(read_scans)
    metadata["scans_averaged"] = bool(averaged and len(read_scans) > 1)

    quantities = {
        key: dict(value)
        for key, value in (profile.raw.get("quantities") or {}).items()
    }
    return Dataset(
        x=x,
        y=y,
        quantities=quantities,
        metadata=metadata,
        representation=profile.raw.get("representation", "spectrum"),
        profile_key=profile.key,
        warnings=warnings,
    )
