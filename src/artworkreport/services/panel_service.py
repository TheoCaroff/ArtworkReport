"""Panel management service: creation of panels, zones, measurements and
data roots, with permanent identifiers and automatic anchor files."""

from __future__ import annotations

import pathlib

from artworkreport.services import file_integrity
from artworkreport.ids import new_id
from artworkreport.model.file_ref import FileRef
from artworkreport.model.panel import (
    DataRoot,
    ImageRef,
    Measurement,
    Panel,
    Photo,
    Zone,
)
from artworkreport.profile_service import (
    definition_to_yaml,
    load_builtin_profiles,
)
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services.file_integrity import now_iso


def create_panel(name: str, building: str = "", location: str = "", notes: str = "") -> Panel:
    panel = Panel(name=name, building=building, location=location, notes=notes)
    record(panel, f"panel created {name}")
    return panel


def set_main_photo(panel: Panel, photo_id: str) -> None:
    if not any(photo.id == photo_id for photo in panel.photos):
        raise ValueError(f"Unknown photo {photo_id!r}")
    panel.main_photo_id = photo_id
    record(panel, f"main photo set to {photo_id}")


def add_photo(panel: Panel, image_path, panel_dir, role: str = "main") -> Photo:
    photo = Photo(
        id=new_id("ph"),
        file=file_integrity.make_file_ref(image_path, panel_dir),
        role=role,
    )
    panel.photos.append(photo)
    if role == "main" and panel.main_photo_id is None:
        panel.main_photo_id = photo.id
    record(panel, f"photo added {photo.file.filename}")
    return photo


def add_zone(
    panel: Panel, name: str, color_group: str = "", color_subgroup: str = "",
    shape: str = "polygon", coordinates=None, photo_id: str = "", notes: str = "",
    alternate_names=None,
) -> Zone:
    zone = Zone(
        id=new_id("z"),
        name=name,
        color_group=color_group,
        color_subgroup=color_subgroup,
        shape=shape,
        coordinates=coordinates or {"x": [], "y": []},
        photo_id=photo_id,
        notes=notes,
        alternate_names=[str(n).strip() for n in (alternate_names or []) if str(n).strip()],
    )
    panel.zones.append(zone)
    record(panel, f"zone created {name} ({zone.id})")
    return zone


def rename_zone(panel: Panel, zone_id: str, new_name: str) -> None:
    zone = panel.zone(zone_id)
    if zone is None:
        raise ValueError(f"Unknown zone {zone_id!r}")
    old = zone.name
    zone.name = new_name
    record(panel, f"zone {zone_id} renamed {old!r} -> {new_name!r}")


def register_data_root(panel: Panel, directory, panel_dir) -> DataRoot:
    """Declare a scientific-data directory and drop an anchor file in it."""
    anchor = file_integrity.create_anchor(directory)
    resolved_dir = pathlib.Path(directory).resolve()
    panel_root = pathlib.Path(panel_dir).resolve()
    subpath = ""
    try:
        subpath = resolved_dir.relative_to(panel_root).as_posix()
    except ValueError:
        subpath = ""
    ref = file_integrity.make_file_ref(anchor, panel_dir)
    ref.subpath_from_root = subpath
    root = DataRoot(id=new_id("r"), file=ref)
    root.anchor_filename = anchor.name
    panel.data_roots.append(root)
    record(panel, f"data root declared {directory}")
    return root


def remove_zone(panel: Panel, zone_id: str) -> int:
    """Delete a zone and all its measurements. Returns the number of
    measurements removed. The zone id is never reused."""
    zone = panel.zone(zone_id)
    if zone is None:
        raise ValueError(f"Unknown zone {zone_id!r}")
    removed = sum(1 for m in panel.measurements if m.zone_id == zone_id)
    panel.zones = [z for z in panel.zones if z.id != zone_id]
    panel.measurements = [m for m in panel.measurements if m.zone_id != zone_id]
    record(
        panel,
        f"zone {zone_id} ({zone.name!r}) removed with {removed} measurements",
    )
    return removed


def remove_measurement(panel: Panel, measurement_id: str) -> None:
    """Delete one measurement (never the file on disk). Measurements derived
    from it lose the raw->processed link. The id is never reused."""
    measurement = panel.measurement(measurement_id)
    if measurement is None:
        raise ValueError(f"Unknown measurement {measurement_id!r}")
    panel.measurements = [m for m in panel.measurements if m.id != measurement_id]
    for other in panel.measurements:
        if other.derived_from.get("measurement_id") == measurement_id:
            other.derived_from = {}
    record(
        panel,
        f"measurement {measurement_id} ({measurement.source_file.filename}) "
        f"removed from zone {measurement.zone_id}",
    )


def register_instrument_root(
    panel: Panel, type_key: str, directory, panel_dir,
) -> DataRoot:
    """Declare one source directory of an instrumental data type.

    Several directories can be declared for the same type: each new
    directory becomes an anchored data root appended to
    ``panel.instrument_roots[type_key]`` (the list of root ids).
    Re-declaring a directory already mapped to the type returns its
    existing root instead of creating a duplicate.
    """
    directory = pathlib.Path(directory)
    for root_id in panel.instrument_roots.get(type_key) or []:
        root = next((r for r in panel.data_roots if r.id == root_id), None)
        if root is None:
            continue
        path, state = file_integrity.resolve_ref(
            root.file, panel_dir, file_integrity.resolve_search_dirs(panel, panel_dir),
            panel.data_roots,
        )
        if (
            state == FileRef.RESOLVED and path is not None
            and path.parent.resolve() == directory.resolve()
        ):
            return root
    root = register_data_root(panel, directory, panel_dir)
    root_ids = panel.instrument_roots.setdefault(type_key, [])
    if root.id not in root_ids:
        root_ids.append(root.id)
    record(panel, f"instrument root for {type_key!r} declared {directory}")
    return root


def instrument_root_paths(panel: Panel, type_key: str, panel_dir) -> list:
    """Current directories of a type's data roots (resolved only)."""
    paths = []
    for root_id in panel.instrument_roots.get(type_key) or []:
        root = next((r for r in panel.data_roots if r.id == root_id), None)
        if root is None:
            continue
        path, state = file_integrity.resolve_ref(
            root.file, panel_dir, file_integrity.resolve_search_dirs(panel, panel_dir),
            panel.data_roots,
        )
        if state == FileRef.RESOLVED and path is not None:
            paths.append(path.parent)
    return paths


def instrument_root_path(panel: Panel, type_key: str, panel_dir):
    """First resolved directory of a type's data roots, or None."""
    paths = instrument_root_paths(panel, type_key, panel_dir)
    return paths[0] if paths else None


def add_measurement(
    panel: Panel, file_path, zone_id: str, factory: ReaderFactory, panel_dir,
    measure_type: str | None = None, notes: str = "",
) -> Measurement:
    dataset = factory.read(file_path)
    profile = factory.profiles[dataset.profile_key]
    # Default type: the profile's own import block key when it declares
    # one (single-key profiles route themselves to their analysis family);
    # otherwise the legacy mapping, else "other".
    import_section = profile.raw.get("import")
    declared_key = (
        str(import_section.get("key"))
        if isinstance(import_section, dict) and import_section.get("key")
        else None
    )
    measurement = Measurement(
        id=new_id("m"),
        zone_id=zone_id,
        type=measure_type or declared_key or _default_type(profile.id),
        status=profile.raw.get("status", "raw"),
        source_file=file_integrity.make_file_ref(file_path, panel_dir),
        profile=dataset.profile_key,
        quantities=dataset.quantities,
        metadata=dataset.metadata,
        notes=notes,
    )
    if dataset.warnings:
        measurement.metadata["reader_warnings"] = dataset.warnings
    _apply_declared_fields(measurement, profile)
    file_integrity.attach_to_root(measurement.source_file, file_path, panel, panel_dir)
    _register_read_profile(panel, profile)
    panel.measurements.append(measurement)
    record(panel, f"measurement {measurement.source_file.filename} -> zone {zone_id}")
    return measurement


def refresh_measurement_profiles(panel: Panel, factory: ReaderFactory) -> int:
    """Re-apply the current profile declarations to stored measurements.

    Profile files may evolve (quantities, status, \u2026): the display always
    re-reads the scientific files with the current profile, so the stored
    snapshots (status, quantities) must follow too in order to keep the
    JSON base coherent (raw/processed filtering, exported metadata).
    Only the profile declarations are copied here: no file is ever read
    or written by this function. Unknown profile keys are skipped (the
    stored snapshot stays authoritative). Returns the number of
    measurements actually updated.
    """
    updated = 0
    for measurement in panel.measurements:
        profile = factory.profiles.get(measurement.profile)
        if profile is None:
            continue
        raw = profile.raw
        changed = False
        status = str(raw.get("status", measurement.status))
        if status != measurement.status:
            measurement.status = status
            changed = True
        quantities = {
            key: dict(value)
            for key, value in (raw.get("quantities") or {}).items()
        }
        if quantities and quantities != measurement.quantities:
            measurement.quantities = quantities
            changed = True
        if changed:
            updated += 1
    if updated:
        record(
            panel,
            f"{updated} measurement(s) adapted to the current profile declarations",
        )
    return updated


def reassign_measurement_profile(
    panel: Panel, measurement_id: str, panel_dir, factory: ReaderFactory,
    profile_key: str,
) -> Measurement:
    """Re-assign a measurement to another reading profile.

    The source file is re-read with the new profile: quantities,
    metadata and status follow the new declarations, and the profile's
    declared fields (``fields:``) are re-applied as at enrolment. The
    point, name, notes and attached pictures are kept; the file on disk
    is never touched. The type follows the new profile's own import key
    when it declares one (the analysis routing follows the profile),
    otherwise the current type is kept. The profile change is
    journalized.
    """
    measurement = panel.measurement(measurement_id)
    if measurement is None:
        raise ValueError(f"Unknown measurement {measurement_id!r}")
    profile = factory.profiles.get(profile_key)
    if profile is None:
        raise ValueError(f"Unknown profile {profile_key!r}")
    path, state = file_integrity.resolve_ref(
        measurement.source_file,
        panel_dir,
        file_integrity.resolve_search_dirs(panel, panel_dir),
        panel.data_roots,
    )
    if state != file_integrity.FileRef.RESOLVED or path is None:
        raise ValueError(
            f"Source file not found ({measurement.source_file.filename}): "
            "relocate it before changing the profile"
        )
    dataset = factory.read(path, profile.key)
    import_section = profile.raw.get("import")
    declared_key = (
        str(import_section.get("key"))
        if isinstance(import_section, dict) and import_section.get("key")
        else None
    )
    measurement.profile = dataset.profile_key
    measurement.status = profile.raw.get("status", measurement.status)
    measurement.quantities = dataset.quantities
    measurement.metadata = dict(dataset.metadata)
    if dataset.warnings:
        measurement.metadata["reader_warnings"] = list(dataset.warnings)
    measurement.type = declared_key or measurement.type
    _apply_declared_fields(measurement, profile)
    _register_read_profile(panel, profile)
    record(
        panel,
        f"measurement {measurement.source_file.filename} "
        f"reassigned to profile {profile.key}",
    )
    return measurement


def update_measurement(
    panel: Panel, measurement_id: str, name: str | None = None,
    x: float | None = None, y: float | None = None, notes: str | None = None,
    visible: bool | None = None, excitation_nm: float | None = None,
    wavelength_a: float | None = None, tube_anode: str | None = None,
) -> Measurement:
    """Edit the localization point (name and/or position in image pixels),
    or the notes, of a measurement. The source file is never touched."""
    measurement = panel.measurement(measurement_id)
    if measurement is None:
        raise ValueError(f"Unknown measurement {measurement_id!r}")
    if name is not None:
        measurement.name = name
    if x is not None and y is not None:
        measurement.point = {"x": float(x), "y": float(y)}
    if notes is not None:
        measurement.notes = notes
    if visible is not None:
        measurement.visible = bool(visible)
    if excitation_nm is not None:
        measurement.excitation_nm = float(excitation_nm)
    if wavelength_a is not None:
        measurement.wavelength_a = float(wavelength_a)
    if tube_anode is not None:
        measurement.tube_anode = str(tube_anode)
    record(panel, f"measurement {measurement_id} updated (name={measurement.name!r}, point set={measurement.point is not None})")
    return measurement


def clear_measurement_point(panel: Panel, measurement_id: str) -> None:
    """Remove the localization point of a measurement (the measurement
    and its file stay attached to the zone)."""
    measurement = panel.measurement(measurement_id)
    if measurement is None:
        raise ValueError(f"Unknown measurement {measurement_id!r}")
    measurement.point = None
    record(panel, f"measurement point removed {measurement_id}")


# ---------- attached images (v2) : zones and measurements ----------


def _make_image(panel: Panel, image_path, panel_dir, label: str, notes: str) -> ImageRef:
    """Build an ImageRef for a picture file (referenced in place, never
    copied: relative path + SHA-256 + anchor, like a data file)."""
    ref = file_integrity.make_file_ref(image_path, panel_dir)
    file_integrity.attach_to_root(ref, image_path, panel, panel_dir)
    return ImageRef(id=new_id("i"), file=ref, label=label.strip(), notes=notes.strip())


def add_zone_image(
    panel: Panel, zone_id: str, image_path, panel_dir,
    label: str = "", notes: str = "",
) -> ImageRef:
    """Attach a picture file to a zone (the file stays in place)."""
    zone = panel.zone(zone_id)
    if zone is None:
        raise ValueError(f"Unknown zone {zone_id!r}")
    image = _make_image(panel, image_path, panel_dir, label, notes)
    zone.images.append(image)
    record(panel, f"zone image added {image.file.filename}", {"zone_id": zone_id})
    return image


def add_measurement_image(
    panel: Panel, measurement_id: str, image_path, panel_dir,
    label: str = "", notes: str = "",
) -> ImageRef:
    """Attach a picture file to a measurement (e.g. the image captured
    by the instrument alongside the data file)."""
    measurement = panel.measurement(measurement_id)
    if measurement is None:
        raise ValueError(f"Unknown measurement {measurement_id!r}")
    image = _make_image(panel, image_path, panel_dir, label, notes)
    measurement.images.append(image)
    record(
        panel, f"measurement image added {image.file.filename}",
        {"measurement_id": measurement_id, "zone_id": measurement.zone_id},
    )
    return image


def update_zone_image(
    panel: Panel, zone_id: str, image_id: str,
    label: str | None = None, notes: str | None = None,
) -> None:
    """Edit a zone image's free label/role or notes."""
    zone = panel.zone(zone_id)
    if zone is None:
        raise ValueError(f"Unknown zone {zone_id!r}")
    image = next((i for i in zone.images if i.id == image_id), None)
    if image is None:
        raise ValueError(f"Unknown image {image_id!r}")
    if label is not None:
        image.label = label.strip()
    if notes is not None:
        image.notes = notes.strip()
    record(panel, "zone image updated", {"zone_id": zone_id, "image_id": image_id})


def update_measurement_image(
    panel: Panel, measurement_id: str, image_id: str,
    label: str | None = None, notes: str | None = None,
) -> None:
    measurement = panel.measurement(measurement_id)
    if measurement is None:
        raise ValueError(f"Unknown measurement {measurement_id!r}")
    image = next((i for i in measurement.images if i.id == image_id), None)
    if image is None:
        raise ValueError(f"Unknown image {image_id!r}")
    if label is not None:
        image.label = label.strip()
    if notes is not None:
        image.notes = notes.strip()
    record(
        panel, "measurement image updated",
        {"measurement_id": measurement_id, "image_id": image_id},
    )


def remove_zone_image(panel: Panel, zone_id: str, image_id: str) -> None:
    """Detach a picture from a zone (the file itself is never touched)."""
    zone = panel.zone(zone_id)
    if zone is None:
        raise ValueError(f"Unknown zone {zone_id!r}")
    before = len(zone.images)
    zone.images = [i for i in zone.images if i.id != image_id]
    if len(zone.images) == before:
        raise ValueError(f"Unknown image {image_id!r}")
    record(panel, "zone image removed", {"zone_id": zone_id, "image_id": image_id})


def remove_measurement_image(panel: Panel, measurement_id: str, image_id: str) -> None:
    """Detach a picture from a measurement (the file itself is never touched)."""
    measurement = panel.measurement(measurement_id)
    if measurement is None:
        raise ValueError(f"Unknown measurement {measurement_id!r}")
    before = len(measurement.images)
    measurement.images = [i for i in measurement.images if i.id != image_id]
    if len(measurement.images) == before:
        raise ValueError(f"Unknown image {image_id!r}")
    record(
        panel, "measurement image removed",
        {"measurement_id": measurement_id, "image_id": image_id},
    )


def resolve_measurement(panel: Panel, measurement_id: str, panel_dir, search_dirs):
    """Relocate one measurement's source file (anchors + SHA-256), then update."""
    measurement = panel.measurement(measurement_id)
    if measurement is None:
        raise ValueError(f"Unknown measurement {measurement_id!r}")
    path, state = file_integrity.resolve_ref(
        measurement.source_file, panel_dir, search_dirs, panel.data_roots
    )
    if state == FileRef.RESOLVED and path is not None:
        file_integrity.update_ref_from_path(measurement.source_file, path, panel_dir, panel)
        record(panel, f"resolved {measurement.source_file.filename}")
        return path
    measurement.source_file.resolve_state = state
    return None


def remember_search_dir(panel: Panel, directory) -> bool:
    """Remember a relocation search directory in the panel.

    After a move, every future file resolution (spectra, photos, images,
    data roots) also searches there, session after session, until the
    list is full (see file_integrity.MAX_REMEMBERED_DIRS). Returns True
    when the directory was newly remembered.
    """
    path = str(pathlib.Path(directory))
    if path in panel.search_dirs:
        return False
    panel.search_dirs.append(path)
    while len(panel.search_dirs) > file_integrity.MAX_REMEMBERED_DIRS:
        panel.search_dirs.pop(0)
    record(panel, f"file-search directory remembered: {path}")
    return True


def record(panel: Panel, action: str, extra=None) -> None:
    entry = {"date": now_iso(), "action": action}
    if extra:
        entry.update(extra)
    panel.audit_log.append(entry)
    panel.modified = now_iso()
    panel.dirty = True


# Per-measurement parameters a profile may initialize from its declared
# fields (model fields only: the YAML routes, it never invents a field).
_DECLARED_FIELD_TYPES = {
    "excitation_nm": float,
    "wavelength_a": float,
    "tube_anode": str,
}


def _apply_declared_fields(measurement: Measurement, profile) -> None:
    """Apply the profile's ``fields:`` section: metadata keys (first
    present wins, case-insensitive) then the declared default feed the
    measurement's own fields. Invalid or absent values leave the field
    unchanged and are reported in the reader warnings, never guessed."""
    fields = profile.raw.get("fields")
    if not isinstance(fields, dict) or not fields:
        return
    metadata = measurement.metadata or {}
    lowered = {str(key).lower(): value for key, value in metadata.items()}
    for name, spec in fields.items():
        name = str(name)
        coerce = _DECLARED_FIELD_TYPES.get(name)
        if coerce is None:
            continue  # not a model field: silently ignored
        if isinstance(spec, dict):
            candidates = list(spec.get("keys") or ())
            default = spec.get("default")
        elif isinstance(spec, (list, tuple)):
            candidates, default = list(spec), None
        else:
            candidates, default = [], spec
        value = None
        for key in (str(key) for key in candidates):
            if key in metadata:
                value = metadata[key]
                break
            if key.lower() in lowered:
                value = lowered[key.lower()]
                break
        if value is None and default is not None:
            value = default
        if value is None or value == "":
            continue
        try:
            setattr(measurement, name, coerce(value))
        except (TypeError, ValueError):
            warnings = measurement.metadata.setdefault("reader_warnings", [])
            warnings.append(
                f"profile field {name!r}: invalid value {value!r}, ignored"
            )


_BUILTIN_KEYS: frozenset[str] | None = None


def _builtin_profile_keys() -> frozenset[str]:
    """Keys (``id@version``) of the profiles shipped with the package
    (read once, then cached — the directory never changes at runtime)."""
    global _BUILTIN_KEYS
    if _BUILTIN_KEYS is None:
        _BUILTIN_KEYS = frozenset(load_builtin_profiles())
    return _BUILTIN_KEYS


def _register_read_profile(panel: Panel, profile) -> None:
    """Record in ``read_profiles`` the profile just used by a measurement.

    Builtin profiles ship with the package: the plain key is enough.
    A USER profile must be embedded as its YAML definition, otherwise the
    panel could not re-read its measurements after reopening (the GUI
    factory only carries the built-ins plus the embedded definitions).
    The definition is refreshed on every enrolment so the panel follows
    the current YAML (the source of truth).
    """
    if profile.key in _builtin_profile_keys():
        panel.read_profiles.setdefault(profile.key, profile.key)
    else:
        panel.read_profiles[profile.key] = definition_to_yaml(profile)


def _default_type(profile_id: str) -> str:
    mapping = {
        "xrf_mca": "xrf",
        "xrf_processed": "xrf",
        "raman_raw": "raman",
        "raman_processed": "raman",
        "optical_raw_tvis": "optical_uvvis",
        "optical_raw_tnir": "optical_nir",
        "optical_processed_joint": "optical_combined",
    }
    return mapping.get(profile_id, "other")
