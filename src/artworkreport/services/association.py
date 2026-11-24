"""Automatic association of measurement files to zones by file naming.

The matcher never guesses structure: it looks up the known zone names of the
panel and keeps the longest normalized zone name occurring either as a
prefix of the file name or as a separator-bounded component of it (case-,
accent- and separator-insensitive; '-' and '_' are equivalent). Thus zone
``Vert_C`` matches ``CDV_Vert_C_FI...`` even though the file carries the
panel prefix ``CDV_``, while ``Vert_C`` does not capture ``Vert_C2``.
Ambiguous files are reported, never attached silently.
"""

from __future__ import annotations

import pathlib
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


def match_zone(filename: str, zones):
    """Return ``(zone, candidates)`` for ``filename``.

    ``zone`` is ``None`` when nothing matches or when the best match is
    ambiguous; ``candidates`` lists equally ranked zones for manual review.
    """
    stem = pathlib.Path(filename).stem
    normalized = normalize(stem)
    matches = [
        zone for zone in zones
        if normalize(zone.name) and _zone_in_filename(normalized, normalize(zone.name))
    ]
    if not matches:
        return None, []
    best_length = max(len(normalize(z.name)) for z in matches)
    best = [z for z in matches if len(normalize(z.name)) == best_length]
    if len(best) > 1:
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
