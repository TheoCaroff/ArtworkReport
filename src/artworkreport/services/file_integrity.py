"""File integrity service: SHA-256 fingerprints, anchor files, resolution,
relocation.

Anchor files (``.artworkreport-anchor-<id>``) are dropped inside measurement
directories and travel with them when the directory is renamed or moved.
The anchor filename contains a unique identifier, so the new location of a
moved data root is recovered by filename match, then files inside it are
resolved by their subpath and finally confirmed by SHA-256.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import pathlib
import uuid

from artworkreport.model.file_ref import FileRef

ANCHOR_PREFIX = ".artworkreport-anchor-"
ROOT_PREFIX = ".artworkreport-root-"
_CHUNK = 1024 * 1024


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def sha256_of(path: str | os.PathLike[str]) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def fingerprint(path: str | os.PathLike[str]) -> dict:
    stat = os.stat(path)
    return {
        "sha256": sha256_of(path),
        "byte_size": stat.st_size,
        "mtime": datetime.datetime.fromtimestamp(
            stat.st_mtime, datetime.timezone.utc
        ).isoformat(timespec="seconds"),
    }


def create_anchor(directory: str | os.PathLike[str], kind: str = "anchor") -> pathlib.Path:
    """Create an anchor file in ``directory`` (idempotent) and return its path."""
    directory = pathlib.Path(directory)
    prefix = ROOT_PREFIX if kind == "root" else ANCHOR_PREFIX
    existing = sorted(directory.glob(prefix + "*"))
    if existing:
        return existing[0]
    anchor = directory / f"{prefix}{uuid.uuid4().hex[:12]}"
    anchor.write_text(
        json.dumps({"id": anchor.name, "created": now_iso()}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return anchor


_SCAN_CACHE: dict[str, dict[str, list[pathlib.Path]]] = {}


def clear_scan_cache() -> None:
    """Forget the per-session filename indexes (relocation start, panel
    open). Without this, a tree walked once stays cached even if its
    content changes during the session."""
    _SCAN_CACHE.clear()


def _filename_index(root: pathlib.Path) -> dict[str, list[pathlib.Path]]:
    """filename -> paths index of one directory tree, built at most ONCE
    per directory per session.

    Resolution of many files (relocation, panel load, payload refresh)
    must not walk the same big tree again and again: one walk per
    directory, then all lookups are O(1) dict reads.
    """
    try:
        key = str(root.resolve())
    except OSError:
        key = str(root)
    index = _SCAN_CACHE.get(key)
    if index is None:
        index = {}
        for path in root.rglob("*"):
            if path.is_file():
                index.setdefault(path.name, []).append(path)
        _SCAN_CACHE[key] = index
    return index


def scan_anchors(search_dirs, prefix: str = ANCHOR_PREFIX):
    """Find anchor files under the given roots (cached index).

    Returns a list of ``(anchor_path, anchor_filename, directory)``.
    """
    found = []
    for root in search_dirs:
        root = pathlib.Path(root)
        if not root.exists():
            continue
        for name, paths in _filename_index(root).items():
            if name.startswith(prefix):
                for anchor in paths:
                    found.append((anchor, anchor.name, anchor.parent))
    return found


def make_file_ref(path: str | os.PathLike[str], panel_dir: str | os.PathLike[str]) -> FileRef:
    path = pathlib.Path(path)
    panel_dir = pathlib.Path(panel_dir).resolve()
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(panel_dir).as_posix()
    except ValueError:
        relative = os.path.relpath(resolved, panel_dir).replace(os.sep, "/")
    info = fingerprint(resolved)
    return FileRef(
        relative=relative,
        filename=path.name,
        sha256=info["sha256"],
        byte_size=info["byte_size"],
        mtime=info["mtime"],
        resolve_state=FileRef.RESOLVED,
        last_resolved=now_iso(),
    )


def attach_to_root(ref: FileRef, path, panel, panel_dir) -> None:
    """Link ``ref`` to the declared data root containing ``path``, if any."""
    resolved = pathlib.Path(path).resolve()
    for root in panel.data_roots:
        root_dir = (pathlib.Path(panel_dir) / root.file.relative).parent.resolve()
        try:
            sub = resolved.relative_to(root_dir)
        except ValueError:
            continue
        ref.root_id = root.id
        ref.subpath_from_root = sub.parent.as_posix() if sub.parent != pathlib.Path(".") else ""
        return


MAX_REMEMBERED_DIRS = 8


def resolve_search_dirs(panel, panel_dir) -> list[str]:
    """Search directories for file resolution.

    The panel dir always comes first, then the extra directories the user
    pointed out during past relocations (``panel.search_dirs``): after a
    move of the JSON or of the data, every reader (spectra, photos,
    images) keeps searching in the same places the relocation tool did,
    with no help needed from the user again.
    """
    dirs = [str(pathlib.Path(panel_dir))]
    for extra in getattr(panel, "search_dirs", ()) or ():
        if str(extra) not in dirs:
            dirs.append(str(extra))
    return dirs


def _matches(path: pathlib.Path, sha: str) -> bool:
    try:
        return sha256_of(path) == sha
    except OSError:
        return False


def resolve_ref(
    ref: FileRef,
    panel_dir: str | os.PathLike[str],
    search_dirs=(),
    data_roots=(),
) -> tuple[pathlib.Path | None, str]:
    """Locate the file described by ``ref``.

    Resolution order:
    1. path relative to the panel (SHA-256 must match),
    2. declared data root relocated via its anchor filename,
    3. filename search inside every anchored directory (SHA-256 must match),
    4. filename search across all ``search_dirs`` (SHA-256 must match).

    Returns ``(path|None, state)``; state is ``resolved``, ``needs_relocation``
    or ``changed`` (name matched but content differs).
    """
    panel_dir = pathlib.Path(panel_dir)

    candidate = panel_dir / ref.relative
    if candidate.is_file():
        if _matches(candidate, ref.sha256):
            return candidate, FileRef.RESOLVED
        return None, "changed"

    if ref.root_id:
        root = next((r for r in data_roots if r.id == ref.root_id), None)
        if root is not None and root.anchor_filename:
            for anchor_path, name, directory in scan_anchors(search_dirs):
                if name == root.anchor_filename:
                    candidate = directory / ref.subpath_from_root / ref.filename
                    if candidate.is_file() and _matches(candidate, ref.sha256):
                        return candidate, FileRef.RESOLVED

    for _, _, directory in scan_anchors(search_dirs):
        for candidate in _filename_index(directory).get(ref.filename, ()):
            if candidate.is_file() and _matches(candidate, ref.sha256):
                return candidate, FileRef.RESOLVED

    for root_dir in search_dirs:
        root_dir = pathlib.Path(root_dir)
        if root_dir.is_dir():
            for candidate in _filename_index(root_dir).get(ref.filename, ()):
                if candidate.is_file() and _matches(candidate, ref.sha256):
                    return candidate, FileRef.RESOLVED

    return None, FileRef.NEEDS_RELOCATION


def update_ref_from_path(ref: FileRef, path, panel_dir, panel=None) -> None:
    """Refresh a ref after the file has been found at ``path``."""
    fresh = make_file_ref(path, panel_dir)
    ref.relative = fresh.relative
    ref.filename = fresh.filename
    ref.byte_size = fresh.byte_size
    ref.mtime = fresh.mtime
    ref.resolve_state = FileRef.RESOLVED
    ref.last_resolved = fresh.last_resolved
    if panel is not None:
        attach_to_root(ref, path, panel, panel_dir)


class _HashOnly(FileRef):
    def __init__(self, sha: str):
        self.sha256 = sha


def find_by_sha(sha256: str, search_dirs) -> pathlib.Path | None:
    """Find a file by its SHA-256 anywhere under ``search_dirs``."""
    for root in search_dirs:
        root = pathlib.Path(root)
        if not root.exists():
            continue
        for candidate in root.rglob("*"):
            if candidate.is_file() and _matches(candidate, sha256):
                return candidate
    return None


def _iter_panel_refs(panel):
    for photo in panel.photos:
        yield photo.file, f"photo:{photo.id}"
    for zone in getattr(panel, "zones", []) or []:
        for image in getattr(zone, "images", []) or []:
            yield image.file, f"zone_image:{image.id}"
    for measurement in panel.measurements:
        yield measurement.source_file, f"measurement:{measurement.id}"
        for image in getattr(measurement, "images", []) or []:
            yield image.file, f"measurement_image:{image.id}"
    for root in panel.data_roots:
        yield root.file, f"data_root:{root.id}"


def relocation_report(panel, panel_dir, search_dirs) -> dict:
    """Resolve every file reference of the panel and return a summary.

    Returns ``{"resolved": [...], "needs_relocation": [...], "changed": [...],
    "details": [...]}``; ``changed`` lists references whose file matched by
    name but whose SHA-256 differs (content modified since enrolment) and
    are left untouched. ``details`` carries one explicit entry per file:
    ``{"owner", "description", "filename", "state", "path", "relocated"}``
    where ``relocated`` means the file was found somewhere else than its
    recorded location (a move actually happened).
    """
    clear_scan_cache()  # one fresh walk per directory starts the run
    report = {"resolved": [], "needs_relocation": [], "changed": [], "details": []}
    for ref, owner_id in _iter_panel_refs(panel):
        expected = pathlib.Path(panel_dir) / ref.relative
        path, state = resolve_ref(ref, panel_dir, search_dirs, panel.data_roots)
        detail = {
            "owner": owner_id,
            "description": describe_owner(panel, owner_id),
            "filename": ref.filename,
            "state": state,
            "path": str(path) if path is not None else None,
            "relocated": bool(path is not None and not expected.is_file()),
        }
        report["details"].append(detail)
        if state == FileRef.RESOLVED and path is not None:
            update_ref_from_path(ref, path, panel_dir, panel)
            report["resolved"].append(owner_id)
        elif state == "changed":
            ref.resolve_state = FileRef.CHANGED
            report["changed"].append(owner_id)
        else:
            ref.resolve_state = FileRef.NEEDS_RELOCATION
            report["needs_relocation"].append(owner_id)
    return report


def describe_owner(panel, owner_id: str) -> str:
    """Human-readable description of a file reference owner.

    This is what the relocation report shows, e.g.
    ``mesure « Bleu_A-xrf.mca » de la zone « Bleu_A »``. Description
    strings arrive from the panel model ids only: nothing here reads or
    touches any file.
    """
    kind, _, ident = owner_id.partition(":")
    if kind == "photo":
        photo = next((p for p in panel.photos if p.id == ident), None)
        if photo is not None:
            return f"photo du panneau « {photo.file.filename} »"
    elif kind == "zone_image":
        for zone in getattr(panel, "zones", []) or []:
            for image in zone.images:
                if image.id == ident:
                    label = f"« {image.label} » " if image.label else ""
                    return (
                        f"image de zone {label}(zone « {zone.name} », "
                        f"{ref_shown(image)})"
                    )
    elif kind == "measurement":
        for measurement in panel.measurements:
            if measurement.id == ident:
                zone = panel.zone(measurement.zone_id)
                zone_part = f" de la zone « {zone.name} »" if zone else ""
                return f"mesure « {ref_shown(measurement)} »{zone_part}"
    elif kind == "measurement_image":
        for measurement in panel.measurements:
            for image in measurement.images:
                if image.id == ident:
                    zone = panel.zone(measurement.zone_id)
                    zone_part = f" (zone « {zone.name} »)" if zone else ""
                    label = f"« {image.label} » " if image.label else ""
                    return f"image de mesure {label}de la mesure « {ref_shown(measurement)} »{zone_part}"
    elif kind == "data_root":
        root = next((r for r in panel.data_roots if r.id == ident), None)
        if root is not None:
            return f"racine de données ancrée « {root.file.filename} »"
    return owner_id


def ref_shown(owner) -> str:
    """Filename of the file reference carried by the owner object."""
    ref = getattr(owner, "file", None) or getattr(owner, "source_file", None)
    return getattr(ref, "filename", "?") or "?"
