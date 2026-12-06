"""Re-import of a self-contained HTML export into an ArtworkReport panel.

The reverse of :mod:`artworkreport.services.html_export`: the exported
page carries two JSON blocks (``ar-manifest`` identifies the export,
``ar-data`` holds the complete panel plus the embedded files). Importing

1. checks the manifest (format and version) before anything else,
2. extracts the embedded files (panel photo, measurement sources, zone
   and measurement pictures) into a data directory chosen at import
   time, each one verified against the SHA-256 recorded in the export,
3. rebuilds the panel from ``ar-data`` (permanent ids preserved) and
   rewrites every successfully extracted reference to the extracted
   file; non-embedded items keep their original reference and surface
   as files to relocate, never silently reattached,
4. writes the embedded user-profile definitions as YAML files so the
   reader factory reproduces the export's reading,
5. saves the result as a normal ``.panel.json`` (atomic + ``.bak``).
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import pathlib
import re

from artworkreport.errors import RepositoryError
from artworkreport.model.panel import Panel
from artworkreport.persistence import panel_repository
from artworkreport.profile_service import embedded_definitions, materialize_definitions
from artworkreport.services import file_integrity, panel_service
from artworkreport.services.html_export import EXPORT_FORMAT, EXPORT_VERSION

#: Sub-directory receiving the embedded user-profile definitions.
PROFILE_DIR_NAME = "profils-artworkreport"


class HtmlImportError(Exception):
    """The HTML file cannot be imported (not an export, bad version...)."""


@dataclasses.dataclass
class ImportResult:
    panel: Panel
    panel_path: pathlib.Path
    data_dir: pathlib.Path
    profiles_dir: pathlib.Path | None
    extracted_files: int
    missing_files: int
    mismatched_files: int


def read_manifest(html_path) -> dict:
    """Read and validate the ``ar-manifest`` block of an exported page."""
    return _parse_manifest(_read(html_path), html_path)


def _parse_manifest(html_text: str, origin) -> dict:
    manifest = _json_block(html_text, "ar-manifest")
    if not isinstance(manifest, dict) or manifest.get("format") != EXPORT_FORMAT:
        raise HtmlImportError(
            f"{origin}: not an ArtworkReport HTML export "
            f"(no '{EXPORT_FORMAT}' manifest)"
        )
    try:
        version = int(manifest.get("version"))
    except (TypeError, ValueError) as exc:
        raise HtmlImportError(f"{origin}: invalid export version") from exc
    if version > EXPORT_VERSION:
        raise HtmlImportError(
            f"{origin}: export version {version} is newer than the "
            f"supported version {EXPORT_VERSION}; please update ArtworkReport"
        )
    return manifest


def import_html_report(
    html_path, *, base_path, data_dir, replace: bool = False,
) -> ImportResult:
    """Import an exported HTML report.

    ``base_path`` is the ``.panel.json`` to write (its parent directory
    becomes the panel dir) and ``data_dir`` the folder receiving the
    extracted files. When ``base_path`` already exists the import only
    proceeds with ``replace=True`` (the previous file is kept as
    ``.bak`` by the repository, as for any save).
    """
    html_path = pathlib.Path(html_path)
    base_path = pathlib.Path(base_path)
    data_dir = pathlib.Path(data_dir)
    if base_path.exists() and not replace:
        raise HtmlImportError(
            f"{base_path} already exists; confirm the replacement to overwrite it"
        )
    html_text = _read(html_path)
    manifest = _parse_manifest(html_text, html_path)
    data = _json_block(html_text, "ar-data")
    panel_data = data.get("panel") if isinstance(data, dict) else None
    if not isinstance(panel_data, dict):
        raise HtmlImportError(f"{html_path}: no panel data in the export")
    panel = Panel.from_dict(panel_data)
    try:
        panel_repository.validate_document_strict(panel.to_dict())
    except RepositoryError as exc:
        raise HtmlImportError(f"{html_path}: invalid panel data ({exc})") from exc

    data_dir.mkdir(parents=True, exist_ok=True)
    panel_dir = base_path.parent
    panel_service.register_data_root(panel, data_dir, panel_dir)

    extracted = missing = mismatched = 0

    photos = {
        entry.get("id"): entry
        for entry in _dicts(data.get("photos")) if entry.get("id")
    }
    for photo in panel.photos:
        outcome = _extract_entry(
            photos.get(photo.id), data_dir / "photo", html_path,
        )
        if outcome.state == "written":
            _adopt(photo.file, outcome.path, panel, panel_dir)
            extracted += 1
        elif outcome.state == "mismatch":
            mismatched += 1
        else:
            missing += 1

    attachments = {
        entry.get("measurement_id"): entry
        for entry in _dicts(data.get("attachments"))
        if entry.get("measurement_id")
    }
    for measurement in panel.measurements:
        entry = attachments.get(measurement.id)
        folder = _safe_name((entry or {}).get("folder") or "donnees")
        outcome = _extract_entry(entry, data_dir / folder, html_path)
        if outcome.state == "written":
            _adopt(measurement.source_file, outcome.path, panel, panel_dir)
            extracted += 1
        elif outcome.state == "mismatch":
            mismatched += 1
        else:
            missing += 1

    image_extracted, image_missing = _extract_images(
        panel, data.get("images"), data_dir, html_path, panel_dir,
    )
    extracted += image_extracted
    missing += image_missing

    profiles_dir = _write_profiles(panel, data, data_dir)

    panel_service.record(
        panel, f"panel imported from {html_path.name}",
        {"format": EXPORT_FORMAT, "version": manifest.get("version")},
    )
    panel_repository.save(panel, base_path)
    return ImportResult(
        panel=panel,
        panel_path=base_path,
        data_dir=data_dir,
        profiles_dir=profiles_dir,
        extracted_files=extracted,
        missing_files=missing,
        mismatched_files=mismatched,
    )


# ---------- embedded blocks and profiles ----------


def _read(html_path) -> str:
    try:
        return pathlib.Path(html_path).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            return pathlib.Path(html_path).read_text(encoding="latin-1")
        except OSError as exc:
            raise HtmlImportError(f"Cannot read {html_path}: {exc}") from exc
    except OSError as exc:
        raise HtmlImportError(f"Cannot read {html_path}: {exc}") from exc


def _json_block(html_text: str, block_id: str):
    match = re.search(
        rf'<script id="{block_id}" type="application/json">(.*?)</script>',
        html_text, re.DOTALL,
    )
    if match is None:
        raise HtmlImportError(f"Missing '{block_id}' block: not an export")
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        raise HtmlImportError(f"Corrupted '{block_id}' block: {exc}") from exc


def _dicts(raw) -> list[dict]:
    return [item for item in (raw or []) if isinstance(item, dict)]


def _profile_definitions(data: dict, panel: Panel) -> dict[str, str]:
    """Embedded profile definitions of the export (``profiles`` block and
    definitions already carried by the panel itself)."""
    definitions: dict[str, str] = {}
    for source in (data.get("profiles"), panel.read_profiles):
        for key, value in embedded_definitions(source).items():
            definitions.setdefault(key, value)
    return definitions


def _write_profiles(panel: Panel, data: dict, data_dir: pathlib.Path):
    """Write the embedded user profiles next to the data and record them
    in the panel (the base stays self-contained for later exports). The
    embedded analysis families (non-builtin) are materialized in the same
    directory: the object's factory loads them from there."""
    definitions = _profile_definitions(data, panel)
    directory = data_dir / PROFILE_DIR_NAME
    if definitions:
        directory = materialize_definitions(definitions, directory)
        panel.read_profiles.update(definitions)
    families = data.get("analyses") or {}
    if families:
        materialize_definitions(families, directory)
    return directory if (definitions or families) else None


# ---------- file extraction ----------


@dataclasses.dataclass
class _Outcome:
    state: str  # "written" | "missing" | "mismatch"
    path: pathlib.Path | None = None


def _extract_entry(entry, dest_dir: pathlib.Path, html_path,
                   expected: str | None = None) -> _Outcome:
    """Extract one embedded entry (``data_uri`` or relative ``src``).

    The file is written under ``dest_dir`` and verified against the
    SHA-256 of the entry (or ``expected`` when given); a mismatching
    file is never attached.
    """
    if not isinstance(entry, dict):
        return _Outcome("missing")
    source = entry.get("data_uri") or entry.get("src")
    if not source or not isinstance(source, str):
        return _Outcome("missing")
    if expected is None:
        expected = str(entry.get("sha256") or "")
    filename = entry.get("filename") or "fichier"
    if source.startswith("data:"):
        try:
            payload = base64.b64decode(source.split(",", 1)[1])
        except (IndexError, ValueError):
            return _Outcome("missing")
        return _write_payload(payload, expected, dest_dir, filename)
    candidate = pathlib.Path(html_path).parent / source
    try:
        resolved = candidate.resolve()
        root = pathlib.Path(html_path).resolve().parent
        if resolved != root and root not in resolved.parents:
            return _Outcome("missing")
        payload = resolved.read_bytes()
    except OSError:
        return _Outcome("missing")
    return _write_payload(
        payload, expected, dest_dir, filename if filename != "fichier"
        else candidate.name,
    )


def _write_payload(payload: bytes, expected: str, dest_dir: pathlib.Path,
                   filename: str) -> _Outcome:
    digest = hashlib.sha256(payload).hexdigest()
    if expected and digest != expected:
        return _Outcome("mismatch")
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = _free_path(dest_dir / _safe_name(filename))
    path.write_bytes(payload)
    return _Outcome("written", path)


def _free_path(path: pathlib.Path) -> pathlib.Path:
    """Never overwrite an already extracted file: suffix _2, _3, ..."""
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    index = 2
    while path.with_name(f"{stem}_{index}{suffix}").exists():
        index += 1
    return path.with_name(f"{stem}_{index}{suffix}")


def _safe_name(name: str) -> str:
    safe = re.sub(r"[^\w.\- ]+", "_", str(name)).strip()
    return safe if safe not in ("", ".", "..") else "fichier"


def _adopt(ref, path, panel, panel_dir) -> None:
    """Point an existing FileRef at an extracted, SHA-verified file."""
    fresh = file_integrity.make_file_ref(path, panel_dir)
    ref.relative = fresh.relative
    ref.filename = fresh.filename
    ref.sha256 = fresh.sha256
    ref.byte_size = fresh.byte_size
    ref.mtime = fresh.mtime
    ref.root_id = ""
    ref.subpath_from_root = ""
    ref.resolve_state = file_integrity.FileRef.RESOLVED
    ref.last_resolved = fresh.last_resolved
    file_integrity.attach_to_root(ref, path, panel, panel_dir)


def _extract_images(panel: Panel, entries, data_dir: pathlib.Path,
                    html_path, panel_dir) -> tuple[int, int]:
    """Extract the zone/measurement pictures and re-point their references.

    Images without an embedded source keep their original reference (to
    relocate later). Matching is by owner id then filename, consumed in
    order so several images may share a file name. The integrity of each
    extracted picture is checked against the SHA-256 of its reference.
    Returns (extracted, missing_or_mismatched).
    """
    by_owner: dict[tuple, list[dict]] = {}
    for entry in _dicts(entries):
        key = (entry.get("owner_type"), entry.get("owner_id"))
        by_owner.setdefault(key, []).append(entry)

    extracted = missing = 0
    owners = [("zone", zone.id, zone.images) for zone in panel.zones]
    owners += [
        ("measurement", measurement.id, measurement.images)
        for measurement in panel.measurements
    ]
    for kind, owner_id, images in owners:
        remaining = list(by_owner.pop((kind, owner_id), []))
        for image in images:
            entry = next(
                (e for e in remaining
                 if e.get("filename") == image.file.filename
                 or not image.file.filename),
                None,
            )
            if entry is not None:
                remaining.remove(entry)
            outcome = _extract_entry(
                entry, data_dir / "images", html_path,
                expected=image.file.sha256 or None,
            )
            if outcome.state == "written":
                _adopt(image.file, outcome.path, panel, panel_dir)
                extracted += 1
            else:
                missing += 1
    return extracted, missing
