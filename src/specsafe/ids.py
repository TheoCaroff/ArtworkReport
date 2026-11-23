"""Permanent identifier generation.

Identifiers are short hashes, stable for the lifetime of the object and
completely independent of user-editable names. They are generated once,
from a fresh UUID plus the current UTC timestamp, and never reassigned.
"""

import datetime
import hashlib
import uuid

ID_LENGTH = 12


def new_id(prefix: str) -> str:
    """Return a new permanent identifier such as ``z-3f9a12c0b5d4``."""
    raw = (
        uuid.uuid4().hex
        + "|"
        + datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:ID_LENGTH]
    return f"{prefix}-{digest}"
