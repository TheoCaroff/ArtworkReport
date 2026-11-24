"""Automatic association of measurement files to zones by file naming.

The matcher never guesses structure: it looks up the known zone names of the
panel and keeps the longest normalized zone name occurring either as a
prefix of the file name or as a separator-bounded component of it (case-,
accent- and separator-insensitive; '-' and '_' are equivalent). Thus zone
``Vert_C`` matches ``CDV_Vert_C_FI...`` even though the file carries the
panel prefix ``CDV_``. Numbered points of a zone (``CDV_Vert_C2_...``) fall
back to the base zone ``Vert_C`` as long as no dedicated zone ``Vert_C2``
exists; a dedicated zone always wins. Explicit matching names declared on
measurements take precedence over everything. Ambiguous files are reported,
never attached silently.
"""

from __future__ import annotations

import pathlib
import re
import unicodedata


def normalize(name: str) -> str:
    """Comparable form of a name: accents removed, casefolded, and
    '-', '_' and spaces made equivalent (mapped to '_')."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold().replace("-", "_").replace(" ", "_")
    return "_".join(part for part in text.split("_") if part)


def _zone_in_filename(stem_norm: str, zone_norm: str) -> bool:
    """Zone name at the start of the stem, or delimited by '_' inside it."""
    if stem_norm.startswith(zone_norm):
        return True
    index = stem_norm.find(zone_norm, 1)
    while index != -1:
        end = index + len(zone_norm)
        if stem_norm[index - 1] == "_" and (
            end == len(stem_norm) or stem_norm[end] == "_"
        ):
            return True
        index = stem_norm.find(zone_norm, index + 1)
    return False


def _numbered_variant(stem_norm: str, zone_norm: str) -> str:
    """Stem with numbered points of the zone collapsed onto it
    (``vert_c2_fi`` looks like ``vert_c_fi``)."""
    return re.sub(
        rf"(^|_){re.escape(zone_norm)}\d+(?=_|$)",
        lambda match: f"{match.group(1)}{zone_norm}",
        stem_norm,
    )


def _match_rank(stem_norm: str, zone_norm: str) -> int | None:
    """0 = exact occurrence of the name, 1 = numbered point, None = absent."""
    if _zone_in_filename(stem_norm, zone_norm):
        return 0
    if _zone_in_filename(_numbered_variant(stem_norm, zone_norm), zone_norm):
        return 1
    return None


def match_zone(filename: str, zones, matching_names=None):
    """Return ``(zone, candidates)`` for ``filename``.

    ``matching_names`` maps normalized declared names to zones; names
    declared by the user (measurement matching names) outrank zone names.
    Within one source an exact occurrence wins over a numbered point
    (``Vert_C2`` matches ``Vert_C`` only when no zone ``Vert_C2`` exists),
    then the longest name wins; equality is ambiguous and returns
    ``(None, candidates)``. ``candidates`` lists the equally ranked zones
    for manual review.
    """
    stem = pathlib.Path(filename).stem
    normalized = normalize(stem)
    ranked: list[tuple[int, int, int, object]] = []
    for name, claimed in sorted((matching_names or {}).items()):
        if not name:
            continue
        rank = _match_rank(normalized, name)
        if rank is None:
            continue
        for zone in claimed:
            ranked.append((0, rank, len(name), zone))
    for zone in zones:
        zone_norm = normalize(zone.name)
        if not zone_norm:
            continue
        rank = _match_rank(normalized, zone_norm)
        if rank is not None:
            ranked.append((1, rank, len(zone_norm), zone))
    if not ranked:
        return None, []
    best_pack = min((entry[0], entry[1]) for entry in ranked)
    pool = [entry for entry in ranked if entry[:2] == best_pack]
    best_length = max(entry[2] for entry in pool)
    best = [entry[3] for entry in pool if entry[2] == best_length]
    if len({zone.id for zone in best}) > 1:
        return None, best
    return best[0], best


def suggest_derivation(measurement, panel):
    """Return raw measurement ids that could be the parent of ``measurement``.

    Rules, in order of confidence:
    1. the processed file names its original raw file in metadata
       (``original_file`` for XRF),
    2. same zone, same technique, raw status.
    """
    suggestions = []
    original = measurement.metadata.get("original_file") or measurement.metadata.get(
        "Original File"
    )
    if original:
        original = pathlib.Path(str(original)).name
        original_norm = normalize(original)
        for candidate in panel.measurements:
            if candidate.id == measurement.id or candidate.status != "raw":
                continue
            if normalize(candidate.source_file.filename) == original_norm:
                suggestions.append(candidate.id)
    if not suggestions and measurement.zone_id:
        for candidate in panel.measurements:
            if (
                candidate.id != measurement.id
                and candidate.status == "raw"
                and candidate.type == measurement.type
                and candidate.zone_id == measurement.zone_id
            ):
                suggestions.append(candidate.id)
    return suggestions
