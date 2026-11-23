"""Resilient reference to an external scientific file.

A ``FileRef`` never carries a purposeful absolute path only. Resolution is
driven, in order, by:

1. ``relative``    path relative to the panel JSON,
2. ``root_id`` + ``subpath_from_root`` + ``filename``  (anchor of a data root),
3. a scan for anchor files, then filename + SHA-256,
4. a scan by ``filename`` alone when the SHA-256 matches.

The SHA-256 is the decisive criterion: a renamed or moved file whose content
is unchanged is reattached automatically, while a modified file raises a
warning instead of being silently reattached.
"""

from __future__ import annotations

import dataclasses
import pathlib
from typing import Any

RESOLVED = "resolved"
NEEDS_RELOCATION = "needs_relocation"
MISSING = "missing"
CHANGED = "changed"


@dataclasses.dataclass
class FileRef:
    RESOLVED = RESOLVED
    NEEDS_RELOCATION = NEEDS_RELOCATION
    MISSING = MISSING
    CHANGED = CHANGED

    relative: str
    filename: str
    sha256: str
    byte_size: int = 0
    mtime: str = ""
    root_id: str = ""
    subpath_from_root: str = ""
    resolve_state: str = RESOLVED
    last_resolved: str = ""

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FileRef":
        known = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})
