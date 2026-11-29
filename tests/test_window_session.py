"""Tests of the session file: last panel path and window layout."""

import base64

from artworkreport import window_session


def test_empty_session_returns_none(tmp_path, monkeypatch):
    monkeypatch.setattr(
        window_session, "session_file", lambda: tmp_path / "session.json"
    )
    assert window_session.last_panel_path() is None
    assert window_session.window_state_b64() is None


def test_last_panel_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(
        window_session, "session_file", lambda: tmp_path / "session.json"
    )
    window_session.remember_last_panel(r"C:\oeuvres\Ba25.panel.json")
    assert window_session.last_panel_path() == r"C:\oeuvres\Ba25.panel.json"
    window_session.remember_last_panel(None)
    assert window_session.last_panel_path() is None


def test_window_state_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(
        window_session, "session_file", lambda: tmp_path / "session.json"
    )
    window_session.remember_window_state(b"\x00\x01binary state")
    encoded = window_session.window_state_b64()
    assert base64.b64decode(encoded) == b"\x00\x01binary state"


def test_corrupt_session_file_is_ignored(tmp_path, monkeypatch):
    session = tmp_path / "session.json"
    session.write_text("{ pas du json", encoding="utf-8")
    monkeypatch.setattr(window_session, "session_file", lambda: session)
    assert window_session.last_panel_path() is None
    assert window_session.window_state_b64() is None
