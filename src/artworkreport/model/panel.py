"""Data model of a panel (v2, ``schema_version = 2``).

v2 adds attached images (``ImageRef``) to zones and measurements. v1
panels load unchanged: the images list simply defaults to an empty one
and is written back on the next save.

English keys are used everywhere in the stored JSON; free text (names,
comments) stays in the user's language. Identifiers are permanent,
names are editable at will.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from artworkreport.errors import RepositoryError
from artworkreport.ids import new_id
from artworkreport.model.file_ref import FileRef

SCHEMA_VERSION = 3


def _normalize_instrument_roots(raw: Any) -> dict[str, list[str]]:
    """Stored form maps a type key to a list of root ids; legacy panels
    carry a single id string."""
    roots: dict[str, list[str]] = {}
    for key, value in dict(raw).items():
        root_ids = value if isinstance(value, list) else [value]
        roots[str(key)] = [str(root_id) for root_id in root_ids]
    return roots


@dataclasses.dataclass
class Photo:
    id: str
    file: FileRef
    role: str = "main"  # "main" | "detail"
    scale_px_per_mm: float | None = None
    notes: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = new_id("ph")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file.to_dict(),
            "role": self.role,
            "scale_px_per_mm": self.scale_px_per_mm,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Photo":
        return cls(
            id=data["id"],
            file=FileRef.from_dict(data["file"]),
            role=data.get("role", "main"),
            scale_px_per_mm=data.get("scale_px_per_mm"),
            notes=data.get("notes", ""),
        )


@dataclasses.dataclass
class ImageRef:
    """Free picture attached to a zone or to a measurement (detail photo,
    micrograph, image captured by the instrument at measurement time...).

    The file is referenced in place -- never copied -- like any scientific
    file: the ``FileRef`` (relative path + anchor + SHA-256) carries the
    integrity and the relocation. ``label`` is a free short role/name
    ("MEB", "zoom x50", "IVC"...), ``notes`` a free text.
    """

    id: str
    file: FileRef
    label: str = ""
    notes: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = new_id("i")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file.to_dict(),
            "label": self.label,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ImageRef":
        data = dict(data or {})
        file_data = data.get("file")
        if not isinstance(file_data, dict) or not file_data:
            # hand-edited JSON without a usable file reference: keep the
            # ImageRef loadable (it will show as missing until relocated).
            file_data = {"relative": "", "filename": "", "sha256": ""}
        return cls(
            id=data.get("id", ""),
            file=FileRef.from_dict(file_data),
            label=str(data.get("label", "") or "").strip(),
            notes=str(data.get("notes", "") or "").strip(),
        )


def _normalize_images(raw: Any) -> list[ImageRef]:
    """Stored form is a list of image objects; anything else is ignored
    (v1 panels and legacy files simply carry no images)."""
    result: list[ImageRef] = []
    for item in raw or []:
        if isinstance(item, dict):
            result.append(ImageRef.from_dict(item))
    return result


@dataclasses.dataclass
class Zone:
    id: str
    name: str
    color_group: str = ""
    color_subgroup: str = ""
    shape: str = "polygon"  # "polygon" | "point"
    coordinates: dict[str, list[float]] = dataclasses.field(
        default_factory=lambda: {"x": [], "y": []}
    )
    photo_id: str = ""
    notes: str = ""
    alternate_names: list[str] = dataclasses.field(default_factory=list)
    # alternative names of the zone used by the automatic association
    custom_variables: dict[str, Any] = dataclasses.field(default_factory=dict)
    images: list[ImageRef] = dataclasses.field(default_factory=list)
    # attached pictures (details, micrographs...), referenced in place

    def __post_init__(self) -> None:
        if not self.id:
            self.id = new_id("z")

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Zone":
        known = {f.name for f in dataclasses.fields(cls)}
        zone = cls(**{k: v for k, v in data.items() if k in known})
        zone.alternate_names = [str(n).strip() for n in zone.alternate_names or [] if str(n).strip()]
        zone.images = _normalize_images(zone.images)
        return zone


@dataclasses.dataclass
class Measurement:
    id: str
    zone_id: str
    type: str
    status: str  # "raw" | "processed" | "interpreted"
    source_file: FileRef
    dataset_index: int = 0
    profile: str = ""  # "<profile_id>@<version>"
    quantities: dict[str, dict[str, str]] = dataclasses.field(default_factory=dict)
    metadata: dict[str, Any] = dataclasses.field(default_factory=dict)
    derived_from: dict[str, str] = dataclasses.field(default_factory=dict)
    notes: str = ""
    matching_names: list[str] = dataclasses.field(default_factory=list)
    # declared names used for automatic file association
    name: str = ""  # localization point name, e.g. "Raman_2"
    point: dict[str, float] | None = None  # {"x", "y"} in image pixels
    visible: bool = True  # individual display of the localization point
    excitation_nm: float = 532.0  # Raman laser wavelength (Raman measurements only)
    wavelength_a: float | None = None  # X-ray tube wavelength (Angstrom, XRD)
    tube_anode: str = ""  # X-ray tube anode material, e.g. "Cu" (XRD)
    images: list[ImageRef] = dataclasses.field(default_factory=list)
    # attached pictures, e.g. captured by the instrument at the measurement

    def __post_init__(self) -> None:
        if not self.id:
            self.id = new_id("m")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "zone_id": self.zone_id,
            "type": self.type,
            "status": self.status,
            "source": {"file": self.source_file.to_dict(), "dataset_index": self.dataset_index},
            "profile": self.profile,
            "quantities": self.quantities,
            "metadata": self.metadata,
            "derived_from": self.derived_from,
            "notes": self.notes,
            "matching_names": list(self.matching_names),
            "name": self.name,
            "point": dict(self.point) if self.point is not None else None,
            "visible": self.visible,
            "excitation_nm": float(self.excitation_nm),
            "wavelength_a": self.wavelength_a,
            "tube_anode": self.tube_anode,
            "images": [image.to_dict() for image in self.images],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Measurement":
        source = data.get("source", {})
        return cls(
            id=data["id"],
            zone_id=data.get("zone_id", ""),
            type=data["type"],
            status=data.get("status", "raw"),
            source_file=FileRef.from_dict(source.get("file", {})),
            dataset_index=source.get("dataset_index", 0),
            profile=data.get("profile", ""),
            quantities=data.get("quantities", {}),
            metadata=data.get("metadata", {}),
            derived_from=data.get("derived_from", {}),
            notes=data.get("notes", ""),
            matching_names=cls._normalize_matching_names(data),
            name=data.get("name", ""),
            point=cls._normalize_point(data.get("point")),
            visible=bool(data.get("visible", True)),
            excitation_nm=_normalize_excitation(data.get("excitation_nm")),
            wavelength_a=_normalize_wavelength_a(data.get("wavelength_a")),
            tube_anode=str(data.get("tube_anode") or ""),
            images=_normalize_images(data.get("images")),
        )

    @staticmethod
    def _normalize_point(raw: Any) -> dict[str, float] | None:
        if not isinstance(raw, dict):
            return None
        try:
            return {"x": float(raw["x"]), "y": float(raw["y"])}
        except (KeyError, TypeError, ValueError):
            return None

    @staticmethod
    def _normalize_matching_names(data: dict[str, Any]) -> list[str]:
        """Stored form is a list; legacy panels carry a single string."""
        raw = data.get("matching_names")
        if not raw:
            raw = data.get("matching_name")
        if raw is None:
            return []
        if isinstance(raw, str):
            raw = [raw]
        return [str(name).strip() for name in raw if str(name).strip()]


def _normalize_wavelength_a(raw: Any) -> float | None:
    """X-ray tube wavelength (Angstrom); None when absent or invalid."""
    if raw is None or raw == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _normalize_excitation(raw: Any) -> float:
    """Raman laser excitation wavelength (nm); default 532 nm."""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 532.0
    return value if value > 0 else 532.0


@dataclasses.dataclass
class DataRoot:
    """Declared root directory of scientific data, anchored on disk."""

    id: str
    file: FileRef  # reference to the anchor file itself
    anchor_filename: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = new_id("r")

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "file": self.file.to_dict(), "anchor_filename": self.anchor_filename}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DataRoot":
        return cls(
            id=data["id"],
            file=FileRef.from_dict(data.get("file", {})),
            anchor_filename=data.get("anchor_filename", ""),
        )


@dataclasses.dataclass
class Panel:
    id: str = ""
    name: str = ""
    building: str = ""
    location: str = ""
    notes: str = ""
    created: str = ""
    modified: str = ""
    main_photo_id: str | None = None
    photos: list[Photo] = dataclasses.field(default_factory=list)
    zones: list[Zone] = dataclasses.field(default_factory=list)
    measurements: list[Measurement] = dataclasses.field(default_factory=list)
    data_roots: list[DataRoot] = dataclasses.field(default_factory=list)
    instrument_roots: dict[str, list[str]] = dataclasses.field(default_factory=dict)
    read_profiles: dict[str, str] = dataclasses.field(default_factory=dict)
    search_dirs: list[str] = dataclasses.field(default_factory=list)
    # directories to remember for file resolution, filled by the
    # relocation tool ("search also here"): panel dir + these paths
    audit_log: list[dict[str, str]] = dataclasses.field(default_factory=list)
    # Runtime flag (never serialized): True when unsaved changes exist.
    # Set by every journalled mutation (panel_service.record), cleared by
    # panel_repository.save.
    dirty: bool = dataclasses.field(default=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.id:
            self.id = new_id("p")

    def zone(self, zone_id: str) -> Zone | None:
        return next((z for z in self.zones if z.id == zone_id), None)

    def measurement(self, measurement_id: str) -> Measurement | None:
        return next((m for m in self.measurements if m.id == measurement_id), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "panel": {
                "id": self.id,
                "name": self.name,
                "building": self.building,
                "location": self.location,
                "notes": self.notes,
                "created": self.created,
                "modified": self.modified,
                "main_photo_id": self.main_photo_id,
            },
            "photos": [p.to_dict() for p in self.photos],
            "zones": [z.to_dict() for z in self.zones],
            "measurements": [m.to_dict() for m in self.measurements],
            "data_roots": [r.to_dict() for r in self.data_roots],
            "instrument_roots": {
                key: list(root_ids) for key, root_ids in self.instrument_roots.items()
            },
            "read_profiles": dict(self.read_profiles),
            "search_dirs": list(self.search_dirs),
            "audit_log": list(self.audit_log),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Panel":
        version = data.get("schema_version")
        if version is not None and int(version) > SCHEMA_VERSION:
            raise RepositoryError(
                f"Unsupported schema version {version!r} "
                f"(supported: <= {SCHEMA_VERSION})"
            )
        meta = data.get("panel", {})
        return cls(
            id=meta.get("id", ""),
            name=meta.get("name", ""),
            building=meta.get("building", ""),
            location=meta.get("location", ""),
            notes=meta.get("notes", ""),
            created=meta.get("created", ""),
            modified=meta.get("modified", ""),
            main_photo_id=meta.get("main_photo_id"),
            photos=[Photo.from_dict(p) for p in data.get("photos", [])],
            zones=[Zone.from_dict(z) for z in data.get("zones", [])],
            measurements=[Measurement.from_dict(m) for m in data.get("measurements", [])],
            data_roots=[DataRoot.from_dict(r) for r in data.get("data_roots", [])],
            instrument_roots=_normalize_instrument_roots(
                data.get("instrument_roots", {})
            ),
            read_profiles=data.get("read_profiles", {}),
            search_dirs=[str(x) for x in data.get("search_dirs", [])],
            audit_log=list(data.get("audit_log", [])),
        )
