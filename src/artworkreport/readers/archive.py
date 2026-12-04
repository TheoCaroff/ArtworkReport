"""Archive reader: attach a data file WITHOUT parsing it.

User profiles declare ``data.reader: archive``: the file is enrolled
like any measurement (SHA-256, export, re-import) but its content is
never read — no axis, no values, so no analysis window ever plots it.
Intended for archiving formats the application cannot read (e.g. HDF5).

The recognition criteria (extensions, file name tokens, …) are entirely
up to the user's YAML: this reader imposes none.
"""

from __future__ import annotations

import pathlib
from typing import Any

from artworkreport.errors import ReaderError
from artworkreport.profile_service import Profile
from artworkreport.readers.generic import Dataset


def read(path: str | pathlib.Path, profile: Profile) -> Dataset:
    """Enrol ``path`` as an archive-only measurement (content not parsed)."""
    path = pathlib.Path(path)
    if not path.is_file():
        raise ReaderError(f"Archive file not found: {path}")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ReaderError(f"Cannot read archive {path}: {exc}") from exc
    metadata: dict[str, Any] = {"archived": True, "byte_size": size}
    return Dataset(
        x=[],
        y=[],
        quantities={},
        metadata=metadata,
        representation=str(profile.raw.get("representation", "file")),
        profile_key=profile.key,
        warnings=[],
    )
