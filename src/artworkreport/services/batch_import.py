"""Batch import: scan scientific data directories, classify files with the
reading profiles, propose zone associations and raw->processed derivations,
then apply confirmed proposals. Nothing is attached silently."""

from __future__ import annotations

import dataclasses
import pathlib

from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services.association import match_zone, normalize, suggest_derivation
from artworkreport.services.panel_service import add_measurement, add_zone_image

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp"}
SKIP_EXTENSIONS = {
    ".yaml", ".yml", ".json", ".bak", ".tmp", ".py", ".md", ".pdf", ".zip"
}
SKIP_PREFIXES = (".",)


@dataclasses.dataclass
class FileProposal:
    path: pathlib.Path
    profile_key: str
    profile_id: str
    status: str
    representation: str
    zone: object | None
    zone_candidates: list
    raw_candidates: list[str]

    @property
    def filename(self) -> str:
        return self.path.name


def _should_skip(path: pathlib.Path) -> bool:
    if not path.is_file():
        return True
    if path.name.startswith(SKIP_PREFIXES):
        return True
    if path.suffix.lower() in SKIP_EXTENSIONS:
        return True
    return False


def _declared_matching_names(panel) -> dict[str, list]:
    """Alternative names mapped to zones, normalized: first the zone-level
    alternate names, then (legacy support) matching names declared on
    measurements. All measurements of one zone share its alternate names."""
    declared: dict[str, list] = {}
    for zone in panel.zones:
        for name in zone.alternate_names:
            name = str(name).strip()
            if not name:
                continue
            zones = declared.setdefault(normalize(name), [])
            if zone not in zones:
                zones.append(zone)
    for measurement in panel.measurements:
        zone = panel.zone(measurement.zone_id)
        if zone is None:
            continue
        for name in measurement.matching_names:
            name = name.strip()
            if not name:
                continue
            zones = declared.setdefault(normalize(name), [])
            if zone not in zones:
                zones.append(zone)
    return declared


def scan_files(
    panel,
    panel_dir,
    search_dirs,
    factory: ReaderFactory,
) -> tuple[list[FileProposal], list[str]]:
    """Classify every data file under ``search_dirs`` and propose a zone.

    Returns ``(proposals, unrecognized)``. Files with no matching profile,
    images, anchors and profile/config files are reported as unrecognized,
    never attached.
    """
    proposals: list[FileProposal] = []
    unrecognized: list[str] = []
    declared = _declared_matching_names(panel)

    for root in search_dirs:
        root = pathlib.Path(root)
        if root.is_file():
            candidates = [root]
        else:
            candidates = sorted(
                p for p in root.rglob("*") if not _should_skip(p)
            )
        for path in candidates:
            if _should_skip(path):
                continue
            profile = factory.classify(path)
            if profile is None:
                unrecognized.append(path.name)
                continue
            zone, zone_candidates = match_zone(path.name, panel.zones, declared)
            proposals.append(
                FileProposal(
                    path=path,
                    profile_key=profile.key,
                    profile_id=profile.id,
                    status=profile.raw.get("status", "raw"),
                    representation=profile.raw.get("representation", "spectrum"),
                    zone=zone,
                    zone_candidates=list(zone_candidates),
                    raw_candidates=[],
                )
            )
    return proposals, unrecognized


def proposal_raw_candidates(panel, proposal: FileProposal) -> list[str]:
    """Raw measurement ids that could be the parent of a processed proposal,
    using the file naming (same zone, same technique family)."""
    if proposal.status != "processed":
        return []
    zone_id = proposal.zone.id if proposal.zone is not None else ""
    family = {"xrf_processed": "xrf", "xrf_mca": "xrf"}
    own = family.get(proposal.profile_id, proposal.profile_id.replace("_processed", ""))
    result = []
    for measurement in panel.measurements:
        if measurement.status != "raw" or measurement.type != own:
            continue
        if zone_id and measurement.zone_id and measurement.zone_id != zone_id:
            continue
        raw_norm = normalize(measurement.source_file.filename)
        processed_norm = normalize(proposal.path.name)
        if raw_norm and processed_norm.startswith(raw_norm):
            result.append(measurement.id)
    return result


def apply_proposal(
    panel,
    proposal: FileProposal,
    panel_dir,
    factory: ReaderFactory,
    zone_id: str | None = None,
    measure_type: str | None = None,
    derived_from_id: str | None = None,
    dataset_index: int = 0,
    notes: str = "",
):
    """Attach a proposal to a zone and create its measurement.

    ``zone_id`` defaults to the proposed zone (auto association); pass an
    explicit value (or ``""``) to correct it manually. Automatic derivation
    is applied only when unique and comes from the file metadata
    (``original_file`` for XRF) or the naming rule.
    """
    chosen = zone_id if zone_id is not None else (proposal.zone.id if proposal.zone else "")
    if chosen is None or chosen == "":
        raise ValueError(
            f"No zone for {proposal.filename}: confirm manually or correct the association"
        )
    measurement = add_measurement(
        panel, proposal.path, chosen, factory, panel_dir,
        measure_type=measure_type, notes=notes,
    )
    if dataset_index:
        measurement.dataset_index = dataset_index

    parents = [derived_from_id] if derived_from_id else suggest_derivation(measurement, panel)
    if len(parents) == 1:
        parent = panel.measurement(parents[0])
        if parent is not None and parent.id != measurement.id:
            measurement.derived_from = {
                "measurement_id": parent.id,
                "description": "automatic (source file declared in metadata)"
                if measurement.metadata.get("original_file")
                else "automatic (naming rule)",
            }
    return measurement


def import_all(
    panel,
    panel_dir,
    search_dirs,
    factory: ReaderFactory,
    zone_overrides: dict[str, str] | None = None,
    skip_filenames: set[str] | None = None,
) -> dict:
    """Scan, import every unambiguous proposal honoring manual overrides,
    and return a report.

    ``zone_overrides`` maps a file name to a zone id (manual corrections).
    ``skip_filenames`` excludes files from import this run.
    """
    overrides = zone_overrides or {}
    skips = skip_filenames or set()
    proposals, unrecognized = scan_files(panel, panel_dir, search_dirs, factory)
    imported, needs_manual, derivation_links, skipped = [], [], [], []

    for proposal in proposals:
        if proposal.filename in skips:
            skipped.append(proposal.filename)
            continue
        override = overrides.get(proposal.filename)
        try:
            measurement = apply_proposal(panel, proposal, panel_dir, factory, zone_id=override)
        except ValueError as error:
            needs_manual.append({"file": proposal.filename, "reason": str(error)})
            continue
        if measurement.derived_from:
            derivation_links.append(
                {
                    "measurement": measurement.id,
                    "file": proposal.filename,
                    "derived_from": measurement.derived_from["measurement_id"],
                }
            )
        imported.append(proposal.filename)

    return {
        "imported": imported,
        "needs_manual": needs_manual,
        "derivation_links": derivation_links,
        "skipped": skipped,
        "unrecognized": unrecognized,
    }


def _oas_profile_type(scan_key: str, profile_id: str) -> str:
    """Inside the shared "OAS brut" block, the measurement type follows the
    detected reading profile (TVIS, TNIR, processed joint) instead of the
    block key."""
    from artworkreport.services import instrument_types

    if not scan_key.startswith("oas_raw") or not profile_id.startswith("optical_"):
        return scan_key
    mapped = "oas_" + profile_id[len("optical_"):]
    keys = {item.key for item in instrument_types.INSTRUMENT_TYPES}
    return mapped if mapped in keys else scan_key


def import_by_types(
    panel,
    panel_dir,
    factory: ReaderFactory,
    type_dirs: dict[str, "str | pathlib.Path | list | None"],
    zone_overrides: dict[str, str] | None = None,
) -> dict:
    """Auto-import scientific files once zones are identified, instrumental
    type by instrumental type (Ramans bruts, OAS brut TVIS, ...).

    ``type_dirs`` maps a data-type key to its directory **or a list of
    directories** (several origins for one type); a type whose
    directories are ``None`` (or absent/empty) is skipped — the experiment is passed.
    Imported measurements get ``type`` set to the type key. Files whose
    SHA-256 is already in the panel are not re-imported.

    Picture files found in the declared directories are also attached:
    when a zone name or alternate name matches part of the image name, the
    image is attached to that zone (referenced in place, never copied).

    Returns a report::

        {type_key: {"imported": [...], "already_imported": [...],
                    "images_imported": [...],
                    "needs_manual": [{"file", "reason"}], "unrecognized": [...],
                    "dir": [str, ...]|None, "skipped": bool}}
    """
    from artworkreport.profile_service import import_blocks
    from artworkreport.services import file_integrity, instrument_types

    profile_labels = {
        block.key: block.label
        for block in import_blocks(getattr(factory, "profiles", {}) or {})
    }

    def _as_dir_list(value) -> list[pathlib.Path]:
        if value is None:
            return []
        if isinstance(value, (str, pathlib.Path)):
            values = [value]
        else:
            values = list(value)
        return [pathlib.Path(item) for item in values if item]

    overrides = zone_overrides or {}
    declared = _declared_matching_names(panel)
    known_sha = {m.source_file.sha256 for m in panel.measurements}
    known_image_sha = {
        image.file.sha256
        for zone in panel.zones
        for image in getattr(zone, "images", []) or []
    }
    report: dict[str, dict] = {}

    for key in sorted(type_dirs):
        roots = _as_dir_list(type_dirs[key])
        entry: dict = {
            "label": profile_labels.get(key) or instrument_types.label_for_key(key),
            "dir": [str(root) for root in roots] or None,
            "skipped": not roots,
            "imported": [],
            "already_imported": [],
            "images_imported": [],
            "needs_manual": [],
            "unmatched": [],
            "unrecognized": [],
        }
        if not roots:
            report[key] = entry
            continue
        catalogued = instrument_types.instrument_type(key)
        if catalogued is not None and not catalogued.available:
            entry["skipped"] = True
            entry["reason"] = "bloc non encore pris en charge"
            report[key] = entry
            continue
        paths = []
        for root in roots:
            paths.extend(
                [root] if root.is_file() else sorted(
                    p for p in root.rglob("*") if not _should_skip(p)
                )
            )

        for path in paths:
            if _should_skip(path):
                continue
            # Picture files: attach to the zone whose name (or one of its
            # alternate names) matches part of the image name.
            if path.suffix.lower() in IMAGE_EXTENSIONS:
                try:
                    digest = file_integrity.sha256_of(path)
                except OSError:  # pragma: no cover - unreadable file
                    digest = None
                if digest and digest in known_image_sha:
                    entry["already_imported"].append(path.name)
                    continue
                zone, candidates = match_zone(path.name, panel.zones, declared)
                if zone is None:
                    if candidates:
                        entry["needs_manual"].append(
                            {"file": path.name, "reason": "nom ambigu"}
                        )
                    else:
                        # no matching zone: silently ignored (not reported)
                        entry["unmatched"].append(path.name)
                    continue
                add_zone_image(panel, zone.id, path, panel_dir)
                if digest:
                    known_image_sha.add(digest)
                entry["images_imported"].append(path.name)
                continue
            profile = factory.classify(path)
            if profile is None:
                entry["unrecognized"].append(path.name)
                continue
            try:
                digest = file_integrity.sha256_of(path)
            except OSError:  # pragma: no cover - unreadable file
                digest = None
            if digest and digest in known_sha:
                entry["already_imported"].append(path.name)
                continue
            zone, candidates = match_zone(path.name, panel.zones, declared)
            if zone is None:
                # recognized format but no zone matches: ignored, and the
                # simplified report does not show it (only ambiguous names
                # are worth a manual look)
                if candidates:
                    entry["needs_manual"].append(
                        {"file": path.name, "reason": "nom ambigu"}
                    )
                else:
                    entry["unmatched"].append(path.name)
                continue
            proposal = FileProposal(
                path=path,
                profile_key=profile.key,
                profile_id=profile.id,
                status=profile.raw.get("status", "raw"),
                representation=profile.raw.get("representation", "spectrum"),
                zone=zone,
                zone_candidates=list(candidates),
                raw_candidates=[],
            )
            try:
                apply_proposal(
                    panel, proposal, panel_dir, factory,
                    zone_id=overrides.get(proposal.filename),
                    measure_type=_oas_profile_type(key, profile.id),
                )
            except ValueError as error:
                entry["needs_manual"].append({"file": path.name, "reason": str(error)})
                continue
            if digest:
                known_sha.add(digest)
            entry["imported"].append(path.name)
        report[key] = entry
    return report
