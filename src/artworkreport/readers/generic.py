"""Profile-driven generic readers.

All reading is read-only. Data are never modified, never silently dropped:
unparsable rows produce warnings in the dataset instead.
"""

from __future__ import annotations

import dataclasses
import pathlib
import re
from typing import Any

from artworkreport.errors import ReaderError
from artworkreport.profile_service import Profile

_DELIMITERS = [";", "\t", ","]


@dataclasses.dataclass
class Dataset:
    x: list[float]
    y: list[float]
    quantities: dict[str, dict[str, str]]
    metadata: dict[str, Any]
    representation: str
    profile_key: str
    warnings: list[str] = dataclasses.field(default_factory=list)


def _read_text(path: pathlib.Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ReaderError(f"Cannot decode {path}")


def _float(value: str, decimal: str) -> float:
    text = value.strip().strip('"').replace("\u00a0", "")
    if decimal and decimal != ".":
        text = text.replace(decimal, ".")
    return float(text)


def _is_number(value: str, decimal: str) -> bool:
    try:
        _float(value, decimal)
        return True
    except ValueError:
        return False


def _detect_delimiter(sample_rows: list[str]) -> str:
    best, best_count = "whitespace", -1
    for delimiter in _DELIMITERS:
        counts = {row.count(delimiter) for row in sample_rows}
        counts.discard(0)
        if counts and min(counts) > best_count:
            best, best_count = delimiter, min(counts)
    return best


def _split_row(line: str, delimiter: str) -> list[str]:
    if delimiter == "whitespace":
        return line.split()
    return [cell.strip() for cell in line.strip().split(delimiter)]


def _typed_value(key: str, value: str, decimal: str) -> dict:
    """Store a header value, coercing numeric forms in a forgiving way.

    "63,5" -> 63.5 ; "+41 (out[j] = ...)" -> 41 (+ '<key>_text') ;
    "147.044 eV" -> 147.044 (+ '<key>_unit') ; otherwise the raw string.
    """
    if not value or value in ("-",):
        return {key: value}
    clean = value.split("(")[0].strip()
    try:
        return {key: _float(clean, decimal)}
    except ValueError:
        pass
    parts = clean.split()
    if len(parts) == 2 and _is_number(parts[0], decimal) and re.fullmatch(
        r"[A-Za-zµΩ°%]+[0-9()]*", parts[1]
    ):
        result = {key: _float(parts[0], decimal)}
        if re.fullmatch(r"[A-Za-zµΩ°%]+", parts[1]):
            result[key + "_unit"] = parts[1]
        if parts[0] != value:
            result[key + "_text"] = value
        return result
    if len(parts) == 2 and _is_number(parts[1], decimal):
        return {key: value, key + "_pair": [_float(parts[0], decimal), _float(parts[1], decimal)]}
    return {key: value}


def _extract_header(lines: list[str], rule: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Return (header_lines, data_lines) according to the data.header_mode rule."""
    mode = rule.get("header_mode", "none")
    if mode == "none":
        return [], lines
    if mode == "hash":
        header, data = [], lines
        for index, line in enumerate(lines):
            if line.lstrip().startswith("#"):
                header.append(line)
            else:
                data = lines[index:]
                break
        else:
            data = []
        return header, data
    if mode == "lines":
        count = int(rule.get("value", 1))
        return lines[:count], lines[count:]
    if mode in ("first_numeric", "sentinel_or_numeric"):
        required = int(rule.get("required_columns", 2))
        decimal = rule.get("decimal", ".")
        start = None
        if mode == "sentinel_or_numeric" and rule.get("sentinel"):
            for index, line in enumerate(lines):
                if rule["sentinel"] in line:
                    start = index + 1
                    break
        if start is None:
            for index, line in enumerate(lines):
                cells = line.split()
                if len(cells) >= required and all(
                    _is_number(cell, decimal) for cell in cells[:required]
                ):
                    start = index
                    break
        if start is None:
            raise ReaderError("No numeric data rows found in file")
        return lines[:start], lines[start:]
    raise ReaderError(f"Unknown header mode {mode!r}")


def _extract_metadata(header_lines, lines, rule: dict[str, Any], path: pathlib.Path):
    metadata: dict[str, Any] = {}
    mode = rule.get("mode", "none")
    decimal = rule.get("decimal", ".")
    source = header_lines if mode != "none" else []
    for line in source:
        stripped = line.strip()
        if stripped.startswith("#"):
            stripped = stripped.lstrip("#").strip()
        if mode in ("hash_kv", "kv") and ":" in stripped:
            key, _, value = stripped.partition(":")
            key = re.sub(r"[\s\-]+", "_", key.strip()).lower().strip("_")
            value = value.strip()
            metadata.update(_typed_value(key, value, decimal))
    lower_names = {k.lower(): k for k in metadata}

    def grab(name: str):
        return metadata.get(name, metadata.get(lower_names.get(name.lower(), name)))

    for name, spec in (rule.get("from_filename") or {}).items():
        match = re.search(spec["regex"], path.name, flags=re.IGNORECASE)
        if match:
            metadata[name] = _float(match.group(1), ".") if spec.get("numeric") else match.group(1)

    tokens = rule.get("processing_kind_tokens") or {}
    name_upper = path.name.upper()
    for token, kind in tokens.items():
        if token.upper() in name_upper:
            metadata["processing_kind"] = kind

    for flag_name, spec in (rule.get("flags") or {}).items():
        haystack = "\n".join(source) + "\n" + path.name
        if spec.get("condition") == "header_line_contains" and spec.get("value") in haystack:
            metadata[flag_name] = spec.get("flag_value", True)

    if rule.get("capture_keys"):
        captured = {}
        for key in rule["capture_keys"]:
            value = grab(key)
            if value is not None:
                captured[key] = value
        metadata = {**metadata, "selected": captured}
    return metadata


def _units_from_header(header_lines: list[str]) -> dict[str, dict[str, str]]:
    joined = " ".join(header_lines)
    quantities: dict[str, dict[str, str]] = {}
    match_x = re.search(r"X\s+en\s+([^\s;,]+)", joined)
    if match_x:
        quantities["x"] = {"kind": "", "unit": match_x.group(1)}
    match_y = re.search(r"Y\s+en\s+([^\s;,]+)", joined) or re.search(
        r"Y[^()]*\(([^)]+)\)", joined
    )
    if match_y:
        quantities["y"] = {"kind": "", "unit": match_y.group(1).strip()}
    return quantities


def _energy_axis(metadata: dict[str, Any], n_rows: int) -> tuple[list[float], list[str]]:
    warnings = []
    points = []
    for key, value in list(metadata.items()):
        if not re.fullmatch(r"calibration\d*", str(key), flags=re.IGNORECASE):
            continue
        pair = metadata.get(key + "_pair")
        if pair is None and isinstance(value, str):
            cells = value.split()
            if len(cells) >= 2:
                try:
                    pair = [_float(cells[0], ","), _float(cells[1], ",")]
                except ValueError:
                    pair = None
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            points.append((float(pair[0]), float(pair[1])))
        else:
            warnings.append(f"Unparsable calibration point in {key!r}")
    if len(points) < 2:
        warnings.append("Fewer than two calibration points; falling back to channel numbers")
        return [float(i) for i in range(n_rows)], warnings
    points.sort()
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    axis = []
    for channel in range(n_rows):
        if channel <= xs[0]:
            slope = (
                (ys[1] - ys[0]) / (xs[1] - xs[0]) if len(points) > 1 and xs[1] != xs[0] else 0.0
            )
            axis.append(ys[0] + slope * (channel - xs[0]))
        elif channel >= xs[-1]:
            slope = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]) if xs[-1] != xs[-2] else 0.0
            axis.append(ys[-1] + slope * (channel - xs[-1]))
        else:
            for i in range(len(xs) - 1):
                if xs[i] <= channel <= xs[i + 1]:
                    t = (channel - xs[i]) / (xs[i + 1] - xs[i]) if xs[i + 1] != xs[i] else 0.0
                    axis.append(ys[i] + t * (ys[i + 1] - ys[i]))
                    break
    return axis, warnings


def _parse_data(
    data_lines: list[str], rule: dict[str, Any],
    x_column: int = 0, y_column: int | None = 1,
) -> tuple[list[list[float]], list[str]]:
    """Parse numeric rows; keep every cell up to the highest needed
    column (``x_column``/``y_column`` are 0-based indices — a table with
    a leading useless column just shifts the indices). ``y_column=None``
    means no second column is needed (single-column profiles keep their
    declared ``columns``)."""
    warnings: list[str] = []
    columns = int(rule.get("columns", 2))
    needed = max(x_column, (y_column if y_column is not None else x_column)) + 1
    columns = max(columns, needed)
    decimal = rule.get("decimal", ".")
    sample = [line for line in data_lines if line.strip()][:20]
    delimiter = rule.get("delimiter") or "auto"
    if delimiter == "auto":
        delimiter = _detect_delimiter(sample) if columns > 1 else "whitespace"

    rows: list[list[float]] = []
    blank = 0
    for number, line in enumerate(data_lines, start=1):
        if not line.strip():
            blank += 1
            continue
        cells = _split_row(line, delimiter) if columns > 1 else [line.strip()]
        if len(cells) < columns:
            continue
        try:
            rows.append([_float(cell, decimal) for cell in cells[:columns]])
        except ValueError:
            warnings.append(f"Row {number}: unparsable values {line.strip()!r}")
    if columns == 1:
        rows = [[row[0]] for row in rows if row]
    return rows, warnings


def read_with_profile(path: str | pathlib.Path, profile: Profile) -> Dataset:
    path = pathlib.Path(path)
    data_rule = profile.raw.get("data", {})
    meta_rule = profile.raw.get("metadata", {})
    text = _read_text(path)
    lines = text.replace("\r\n", "\n").splitlines()

    header_lines, data_lines = _extract_header(lines, data_rule)
    metadata = _extract_metadata(header_lines, lines, meta_rule, path)

    # User-declared column mapping (data.x_column / data.y_column,
    # 1-based column numbers: the first column of the file is 1). Absent
    # or null, the first column feeds X and the second feeds Y as before.
    try:
        x_column = int(data_rule.get("x_column") or 1) - 1
        y_column = int(data_rule.get("y_column") or 2) - 1
    except (TypeError, ValueError):
        raise ReaderError(
            f"Profile {profile.key}: data.x_column/data.y_column must be "
            "column numbers"
        )
    if min(x_column, y_column) < 0:
        raise ReaderError(
            f"Profile {profile.key}: data.x_column/data.y_column start at 1"
        )

    columns = int(data_rule.get("columns", 2))
    declared_columns = "x_column" in data_rule or "y_column" in data_rule
    rows, warnings = _parse_data(
        data_lines, data_rule, x_column,
        y_column if (declared_columns or columns > 1) else None,
    )
    if not rows:
        raise ReaderError(f"No data rows read from {path.name}")

    quantities = {k: dict(v) for k, v in profile.raw.get("quantities", {}).items()}

    if data_rule.get("units_from_header") and header_lines:
        parsed = _units_from_header(header_lines)
        for axis in ("x", "y"):
            if axis in parsed and parsed[axis].get("unit"):
                quantities.setdefault(axis, {})
                quantities[axis]["unit"] = parsed[axis]["unit"]

    expected = data_rule.get("expected_rows_from_metadata")
    if expected:
        wanted = int(metadata.get(expected, 0) or 0)
        if wanted and len(rows) != wanted:
            warnings.append(f"{len(rows)} data rows but metadata suggests {wanted}")

    if columns == 1:
        if x_column != 0 or y_column != 1:
            raise ReaderError(
                f"Profile {profile.key}: single-column data cannot use "
                "data.x_column/data.y_column"
            )
        if data_rule.get("channel_axis"):
            if data_rule.get("energy_calibration_from_metadata"):
                x, calibration_warnings = _energy_axis(metadata, len(rows))
                warnings.extend(calibration_warnings)
            else:
                x = [float(i) for i in range(len(rows))]
            y = [row[0] for row in rows]
        else:
            raise ReaderError(f"Single-column data without channel axis: {path.name}")
    else:
        needed = max(x_column, y_column)
        if any(len(row) <= needed for row in rows):
            raise ReaderError(
                f"{path.name}: data.x_column/data.y_column exceed the "
                "columns actually present"
            )
        x = [row[x_column] for row in rows]
        y = [row[y_column] for row in rows]

    return Dataset(
        x=x,
        y=y,
        quantities=quantities,
        metadata=metadata,
        representation=profile.raw.get("representation", "spectrum"),
        profile_key=profile.key,
        warnings=warnings,
    )
