"""Tests of the i18n module: detection, translation, persistence."""

import json

import pytest

from artworkreport.i18n import _
from artworkreport import i18n


def test_french_is_the_source_language():
    i18n.set_language("fr", persist=False)
    assert _("Panneau") == "Panneau"
    assert _("Mesure") == "Mesure"


def test_known_string_is_translated_in_english():
    i18n.set_language("en", persist=False)
    try:
        assert _("Panneau") == "Panel"
        assert _("Mesure") == "Measurement"
    finally:
        i18n.set_language("fr", persist=False)


def test_unknown_string_falls_back_to_itself():
    i18n.set_language("en", persist=False)
    try:
        assert _("xyzzy pas dans le catalogue") == "xyzzy pas dans le catalogue"
    finally:
        i18n.set_language("fr", persist=False)


def test_detect_language_reads_the_environment(monkeypatch):
    # neutralise la locale OS de la machine : le test doit uniquement
    # refléter les variables d'environnement
    monkeypatch.setattr(i18n.locale, "getdefaultlocale", lambda: (None, None))
    for var in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LANG", "fr_FR.UTF-8")
    assert i18n.detect_language() == "fr"
    monkeypatch.setenv("LANG", "en_GB.UTF-8")
    assert i18n.detect_language() == "en"
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    assert i18n.detect_language() == "en"


def test_saved_language_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(
        i18n, "settings_path", lambda: tmp_path / "settings.json"
    )
    assert i18n.load_saved_language() is None
    i18n.set_language("en")
    assert i18n.load_saved_language() == "en"
    i18n.set_language("fr")
    assert i18n.load_saved_language() == "fr"
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data["language"] == "fr"


def test_unknown_language_is_rejected():
    with pytest.raises(ValueError):
        i18n.set_language("de")
