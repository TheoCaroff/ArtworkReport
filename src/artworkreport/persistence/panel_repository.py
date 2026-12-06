"""Load and save a panel database (``<panel>.panel.json``).

Writes are atomic (temporary file + rename); the previous version is kept
as a single ``.panel.json.bak``. The document is validated against
``schemas/panel.schema.json`` on both load and save.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
from typing import Any

from artworkreport.errors import RepositoryError
from artworkreport.model.panel import Panel

_SCHEMA_PATH = pathlib.Path(__file__).parent / "schemas" / "panel.schema.json"
BACKUP_SUFFIX = ".bak"


def validate_document(document: dict[str, Any]) -> None:
    try:
        import jsonschema
    except ImportError:  # pragma: no cover - dependency is declared, but stay soft
        return
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.validate(instance=document, schema=schema)


def validate_document_strict(document: dict[str, Any]) -> None:
    """Validate the document and fail when jsonschema is unavailable.

    Used by the HTML import path: an unvalidated document must never be
    accepted there, the schema being the only guard on the permanent ids
    and on the numeric types the whole chain relies on."""
    try:
        import jsonschema
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise RepositoryError(
            "The 'jsonschema' package is required to validate this document"
        ) from exc
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(instance=document, schema=schema)
    except jsonschema.exceptions.SchemaError as exc:
        raise RepositoryError(f"Invalid panel schema: {exc}") from exc
    except jsonschema.ValidationError as exc:
        raise RepositoryError(f"Panel document is invalid: {exc.message}") from exc


def save(panel: Panel, path: str | os.PathLike[str]) -> None:
    target = pathlib.Path(path)
    document = panel.to_dict()
    validate_document(document)

    payload = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if target.exists():
        shutil.copy2(target, target.with_name(target.name + BACKUP_SUFFIX))
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, target)
    panel.dirty = False


def load(path: str | os.PathLike[str]) -> Panel:
    target = pathlib.Path(path)
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RepositoryError(f"Cannot read panel database {target}: {exc}") from exc
    validate_document(document)
    return Panel.from_dict(document)
