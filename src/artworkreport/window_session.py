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


def open_panels() -> list[str]:
    """Paths of every panel open at the previous session (in opening
    order); empty when the session predates the multi-object management."""
    value = _read().get("open_panels")
    if not isinstance(value, list):
        return []
    return [v for v in value if isinstance(v, str) and v]


def remember_open_panels(paths) -> None:
    """Remember every panel open at closing (in opening order)."""
    data = _read()
    data["open_panels"] = [str(path) for path in paths]
    _write(data)


def active_panel_path() -> str | None:
    """Path of the ACTIVE panel at the previous session, when known."""
    value = _read().get("active_panel")
    return value if isinstance(value, str) and value else None


def remember_active_panel(path) -> None:
    """Remember (or forget with ``None``) the active panel path."""
    data = _read()
    if path:
        data["active_panel"] = str(path)
    else:
        data.pop("active_panel", None)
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


def analysis_window_info(key: str) -> dict:
    """Placement of one analysis window at the last closing: docked or
    floating, dock area, base64 geometry."""
    infos = _read().get("analysis_window_info")
    if not isinstance(infos, dict):
        return {}
    info = infos.get(key)
    return info if isinstance(info, dict) else {}


def remember_analysis_window_info(key: str, *, floating: bool, area: int,
                                  geometry: bytes) -> None:
    """Remember how one analysis window was placed at closing."""
    data = _read()
    infos = data.get("analysis_window_info")
    if not isinstance(infos, dict):
        infos = {}
    infos[key] = {
        "floating": bool(floating),
        "area": int(area),
        "geometry": base64.b64encode(bytes(geometry)).decode("ascii"),
    }
    data["analysis_window_info"] = infos
    _write(data)
