"""Loading, validation and classification of reading profiles.

A profile is a declarative YAML document. Built-in profiles ship with the
package; user profiles (created from the future GUI) are simply additional
YAML files in a user directory.
"""

from __future__ import annotations

import dataclasses
import pathlib
import re
from typing import Any

import yaml

from artworkreport.errors import ProfileError

_EXTENSIONS = (".yaml", ".yml")


@dataclasses.dataclass
class Profile:
    id: str
    version: str
    raw: dict[str, Any]

    @property
    def key(self) -> str:
        return f"{self.id}@{self.version}"

    def to_dict(self) -> dict[str, Any]:
        return dict(self.raw)


@dataclasses.dataclass(frozen=True)
class ImportBlock:
    """One block of the per-type import dialog, declared by the
    ``import:`` section of one or more reading profiles."""

    key: str
    label: str
    analysis: str = ""   # xrf | oas | raman; empty = no analysis window


def _import_entries(profile: Profile, raw: Any) -> list[dict]:
    if not isinstance(raw, dict):
        raise ProfileError(
            f"Profile {profile.key}: 'import' must be a mapping"
        )
    entries = raw.get("blocks")
    if entries is None:
        key = str(raw.get("key", profile.id))
        return [{"key": key, "label": raw.get("label", key),
                 "analysis": raw.get("analysis", "")}]
    if not isinstance(entries, list) or not all(
        isinstance(entry, dict) and entry.get("key") for entry in entries
    ):
        raise ProfileError(
            f"Profile {profile.key}: 'import.blocks' must be a list of "
            "{key, label} mappings"
        )
    return entries


def import_blocks(profiles: dict[str, Profile]) -> list[ImportBlock]:
    """Import blocks declared by the ``import:`` section of the profiles.

    Profiles sharing the same block key share one dialog row; a profile
    without an ``import:`` section contributes its own block, keyed by its
    id. The first occurrence of a key wins for label and analysis; the
    order follows the profiles dict (built-ins first, then user profiles).
    """
    blocks: list[ImportBlock] = []
    seen: dict[str, ImportBlock] = {}
    for profile in profiles.values():
        raw = profile.raw.get("import")
        if raw is None:
            entries = [{"key": profile.id, "label": profile.id,
                        "analysis": ""}]
        else:
            entries = _import_entries(profile, raw)
        for entry in entries:
            key = str(entry["key"])
            block = ImportBlock(
                key,
                str(entry.get("label") or key),
                str(entry.get("analysis") or ""),
            )
            if key not in seen:
                seen[key] = block
                blocks.append(block)
    return blocks


def _require(profile: dict, field: str, source: pathlib.Path) -> Any:
    if field not in profile:
        raise ProfileError(f"Profile {source}: missing field 'profile.{field}'")
    return profile[field]


def load_profile_file(path: str | pathlib.Path) -> Profile:
    path = pathlib.Path(path)
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ProfileError(f"Cannot read profile {path}: {exc}") from exc
    if not isinstance(document, dict) or "profile" not in document:
        raise ProfileError(f"Profile {path}: no 'profile' root key")
    body = document["profile"]
    return Profile(
        id=_require(body, "id", path),
        version=str(_require(body, "version", path)),
        raw=body,
    )


def load_builtin_profiles() -> dict[str, Profile]:
    directory = pathlib.Path(__file__).parent / "profiles"
    profiles: dict[str, Profile] = {}
    for path in sorted(directory.glob("*")):
        if path.suffix in _EXTENSIONS:
            profile = load_profile_file(path)
            profiles[profile.key] = profile
    return profiles


def load_user_profiles(directories) -> dict[str, Profile]:
    """User profiles from the given directories.

    Tolerant by design: a user directory may hold reading profiles AND
    analysis families; files without a ``profile`` root are skipped."""
    profiles: dict[str, Profile] = {}
    for directory in directories or ():
        directory = pathlib.Path(directory)
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*")):
            if path.suffix not in _EXTENSIONS:
                continue
            try:
                document = yaml.safe_load(path.read_text(encoding="utf-8"))
            except (OSError, yaml.YAMLError):
                continue
            if isinstance(document, dict) and "profile" in document:
                profile = load_profile_file(path)
                profiles[profile.key] = profile
    return profiles


def _norm_tokens(value) -> list[str]:
    if value is None:
        return []
    return [str(token).upper() for token in value]


def recognition_score(path: pathlib.Path, profile: Profile) -> int | None:
    """Score how well ``profile`` recognises ``path``.

    Returns ``None`` when the profile cannot apply at all, an integer score
    otherwise (higher = more specific).
    """
    recognition = profile.raw.get("recognition", {})
    name_upper = path.name.upper()

    # Safety net: a profile without ANY recognition criterion would match
    # every file (score 10) and, tie-break being the load order, could
    # steal the classification of files meant for other profiles. Such a
    # profile is simply not classifiable — the user must declare at least
    # one criterion (extension, first line, name tokens, column probe).
    if not any(
        recognition.get(key) is not None
        for key in ("extension", "first_line_startswith",
                    "filename_contains_all", "filename_contains_any",
                    "required_columns")
    ):
        return None

    extension = recognition.get("extension")
    if extension:
        allowed = [extension] if isinstance(extension, str) else list(extension)
        if path.suffix.lower() not in [e.lower() for e in allowed]:
            return None

    first_line = recognition.get("first_line_startswith")
    if first_line is not None:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                head = fh.readline()
        except OSError:
            return None
        if not head.lstrip().startswith(str(first_line)):
            return None

    required = _norm_tokens(recognition.get("filename_contains_all"))
    for token in required:
        if token not in name_upper:
            return None

    forbidden = _norm_tokens(recognition.get("filename_contains_none"))
    for token in forbidden:
        if token in name_upper:
            return None

    positive = _norm_tokens(recognition.get("filename_contains_any"))
    score = 10
    if positive:
        matched = sum(1 for token in positive if token in name_upper)
        if matched == 0:
            return None
        score += matched

    required_columns = recognition.get("required_columns")
    if required_columns and not _has_column_count(
        path, int(required_columns), recognition.get("probe_decimal", ".")
    ):
        return None
    return score


def _has_column_count(path: pathlib.Path, required: int, decimal: str) -> bool:
    """Probe whether the file contains at least one numeric row with at
    least ``required`` numeric cells."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                cells = line.split()
                if len(cells) >= required and all(
                    _probe_number(cell, decimal) for cell in cells[:required]
                ):
                    return True
    except OSError:
        return False
    return False


def _probe_number(cell: str, decimal: str) -> bool:
    text = cell.strip().strip('"')
    if decimal and decimal != ".":
        text = text.replace(decimal, ".")
    try:
        float(text)
        return True
    except ValueError:
        return False


def classify(path: pathlib.Path, profiles: dict[str, Profile]) -> Profile | None:
    best: tuple[int, Profile] | None = None
    for profile in profiles.values():
        score = recognition_score(path, profile)
        if score is not None and (best is None or score > best[0]):
            best = (score, profile)
    return best[1] if best else None


def is_definition(text: object) -> bool:
    """Tell whether a ``read_profiles`` value is an embedded YAML definition.

    Panels written before profile embedding store plain keys (the value is
    the key itself); an embedded definition is a YAML document with a
    ``profile`` root carrying at least an ``id``.
    """
    if not isinstance(text, str) or not text.strip():
        return False
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError:
        return False
    return (
        isinstance(document, dict)
        and isinstance(document.get("profile"), dict)
        and "id" in document["profile"]
    )


def embedded_definitions(read_profiles: dict[str, str] | None) -> dict[str, str]:
    """Definitions (YAML with a profile root) carried by ``read_profiles``.

    Plain keys (value equal to its key, panels written before profile
    embedding) are excluded: a bare key parses as a plain string, never
    as a document with a ``profile`` root.
    """
    return {
        str(key): value
        for key, value in (read_profiles or {}).items()
        if value != key and is_definition(value)
    }


def definition_to_yaml(profile: Profile) -> str:
    """Serialise a profile as YAML text for embedding (export, panel).

    The document always carries the ``profile:`` root (``is_definition`
    requires it to recognise the definition back). ``Profile.raw`` is the
    body for profiles loaded from files, but may carry the root for
    profiles built in memory: normalise both."""
    raw = profile.raw if isinstance(profile.raw, dict) else {}
    body = raw.get("profile") if isinstance(raw.get("profile"), dict) else raw
    return yaml.safe_dump({"profile": body}, allow_unicode=True, sort_keys=False)


# ---------- analysis families (declarative display definitions) ----------


@dataclasses.dataclass(frozen=True)
class AnalysisFamily:
    """Declarative definition of one analysis window ("Analyse XXX").

    ``x_modes``/``y_modes`` select among the display transforms already
    implemented by the shared JS engine; ``features`` gate the optional
    controls (rainbow, per-measurement excitation, channel axis)."""

    id: str
    label: str
    x_modes: tuple[str, ...] = ("native",)
    y_modes: tuple[str, ...] = ("native",)
    default_x: str = ""
    default_y: str = ""
    features: dict[str, bool] = dataclasses.field(default_factory=dict)
    order: int = 100
    section_label: str = ""


def load_family_file(path: str | pathlib.Path) -> AnalysisFamily:
    path = pathlib.Path(path)
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ProfileError(f"Cannot read analysis family {path}: {exc}") from exc
    if not isinstance(document, dict) or "analysis" not in document:
        raise ProfileError(f"Analysis family {path}: no 'analysis' root key")
    body = document["analysis"]
    if not isinstance(body, dict) or "id" not in body or "label" not in body:
        raise ProfileError(f"Analysis family {path}: missing 'id' or 'label'")
    x_modes = tuple(str(mode) for mode in body.get("x_modes") or ("native",))
    y_modes = tuple(str(mode) for mode in body.get("y_modes") or ("native",))
    default = body.get("default") or {}
    default_x = str(default.get("x") or (x_modes[0] if x_modes else "native"))
    default_y = str(default.get("y") or (y_modes[0] if y_modes else "native"))
    features = {
        str(name): bool(value)
        for name, value in (body.get("features") or {}).items()
    }
    return AnalysisFamily(
        id=str(body["id"]),
        label=str(body["label"]),
        x_modes=x_modes,
        y_modes=y_modes,
        default_x=default_x,
        default_y=default_y,
        features=features,
        order=int(body.get("order", 100)),
        section_label=str(body.get("section_label") or ""),
    )


def _family_files(directory: pathlib.Path):
    return sorted(
        path for path in directory.glob("*") if path.suffix in _EXTENSIONS
    )


def load_builtin_families() -> dict[str, AnalysisFamily]:
    directory = pathlib.Path(__file__).parent / "analyses"
    families: dict[str, AnalysisFamily] = {}
    for path in _family_files(directory):
        family = load_family_file(path)
        families[family.id] = family
    return families


def load_user_families(directories) -> dict[str, AnalysisFamily]:
    """User analysis families from the given directories.

    Tolerant by design: files without an ``analysis`` root (reading
    profiles sharing the directory) are skipped."""
    families: dict[str, AnalysisFamily] = {}
    for directory in directories or ():
        directory = pathlib.Path(directory)
        if not directory.is_dir():
            continue
        for path in _family_files(directory):
            try:
                document = yaml.safe_load(path.read_text(encoding="utf-8"))
            except (OSError, yaml.YAMLError):
                continue
            if isinstance(document, dict) and "analysis" in document:
                family = load_family_file(path)
                families[family.id] = family
    return families


def materialize_definitions(definitions: dict[str, str], directory) -> pathlib.Path | None:
    """Write embedded profile definitions as YAML files in ``directory``
    (created if needed) so a ReaderFactory can load them as user profiles.
    Returns the directory, or None when there is nothing to write."""
    if not definitions:
        return None
    directory = pathlib.Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for key, text in definitions.items():
        safe = re.sub(r"[^\w.@-]+", "_", str(key))
        (directory / f"{safe}.yaml").write_text(text, encoding="utf-8")
    return directory
