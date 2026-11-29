"""Session persistence: last opened panel and saved window layout.

A small JSON file in the user configuration directory keeps the path of
the last opened panel (reopened silently at the next start) and the
Qt window state (dock arrangement) captured at closing. Everything is
best-effort: a missing or corrupt file simply means "start empty".
"""

from __future__ import annotations

import base64
import json
import os
import pathlib

_SESSION_FILE = "session.json"


def session_file() -> pathlib.Path:
    """Path of the session file (same directory as the i18n settings)."""
    base = os.environ.get("APPDATA")
    if base:
        return pathlib.Path(base) / "ArtworkReport" / _SESSION_FILE
    config = os.environ.get("XDG_CONFIG_HOME")
    if not config:
        config = str(pathlib.Path.home() / ".config")
    return pathlib.Path(config) / "ArtworkReport" / _SESSION_FILE


def _read() -> dict:
    try:
        return json.loads(session_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(data: dict) -> None:
    path = session_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def last_panel_path() -> str | None:
    """Path of the panel opened at the previous session, when known."""
    value = _read().get("last_panel")
    return value if isinstance(value, str) and value else None


def remember_last_panel(path) -> None:
    """Remember (or forget with ``None``) the last opened panel path."""
    data = _read()
    if path:
        data["last_panel"] = str(path)
    else:
        data.pop("last_panel", None)
    _write(data)


def window_state_b64() -> str | None:
    """Base64-encoded Qt window state saved at the previous closing."""
    value = _read().get("window_state")
    return value if isinstance(value, str) and value else None


def remember_window_state(state: bytes) -> None:
    """Remember the Qt window state (dock arrangement) of this session."""
    data = _read()
    data["window_state"] = base64.b64encode(bytes(state)).decode("ascii")
    _write(data)


def analysis_windows() -> list[str]:
    """Analysis windows (xrf / oas / raman) open at the last closing."""
    value = _read().get("analysis_windows")
    if not isinstance(value, list):
        return []
    return [key for key in value if isinstance(key, str) and key]


def remember_analysis_windows(keys) -> None:
    """Remember which analysis windows were open at closing."""
    data = _read()
    data["analysis_windows"] = sorted(
        {k for k in keys if isinstance(k, str) and k}
    )
    _write(data)


def analysis_window_geometry(key: str) -> str | None:
    """Base64 Qt geometry of one analysis window at the last closing."""
    geometry = _read().get("analysis_geometry")
    if not isinstance(geometry, dict):
        return None
    value = geometry.get(key)
    return value if isinstance(value, str) and value else None


def remember_analysis_geometry(key: str, geometry: bytes) -> None:
    """Remember the floating geometry of one analysis window."""
    data = _read()
    saved = data.get("analysis_geometry")
    if not isinstance(saved, dict):
        saved = {}
    saved[key] = base64.b64encode(bytes(geometry)).decode("ascii")
    data["analysis_geometry"] = saved
    _write(data)
