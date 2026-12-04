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
