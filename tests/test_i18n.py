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


def test_no_function_assigns_to_underscore_and_calls_it():
    """`_` est la fonction de traduction : une fonction qui lui assigne une
    valeur jetable (`path, _ = ...`) la masque localement et provoque un
    UnboundLocalError dès qu'elle appelle `_()` avant l'assignation."""
    import ast
    import glob

    conflicts = []
    for path in sorted(glob.glob("src/artworkreport/**/*.py", recursive=True)):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            assigns = [
                n for n in ast.walk(node)
                if isinstance(n, (ast.Assign, ast.AugAssign, ast.For,
                                  ast.With, ast.NamedExpr))
            ]
            hit = False
            for n in assigns:
                if isinstance(n, ast.Assign):
                    targets = n.targets
                elif isinstance(n, ast.AugAssign):
                    targets = [n.target]
                elif isinstance(n, ast.For):
                    targets = [n.target]
                elif isinstance(n, ast.With):
                    targets = [i.optional_vars for i in n.items
                               if i.optional_vars]
                else:
                    targets = [n.target]
                for t in targets:
                    if any(isinstance(s, ast.Name) and s.id == "_"
                           for s in ast.walk(t)):
                        hit = True
            calls = any(
                isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                and n.func.id == "_"
                for n in ast.walk(node)
            )
            if hit and calls:
                conflicts.append(f"{path}:{node.lineno} def {node.name}")
    assert not conflicts, (
        "Fonctions assignant à `_` tout en appelant la traduction `_()` "
        "(renommer la variable jetable) : " + ", ".join(conflicts)
    )


def test_every_translatable_literal_has_a_catalog_entry():
    """Toute chaîne littérale passée à `_()` doit avoir une entrée dans le
    catalogue anglais : sans elle, la chaîne s'affiche en français dans
    l'interface anglaise (bug classiquement introduit en ajoutant un
    texte sans compléter `_TRANSLATIONS`). Le balayage AST attrape les
    littéraux directs et les concaténations implicites adjacentes."""
    import ast
    import glob

    from artworkreport.i18n import _TRANSLATIONS

    missing = []
    for path in sorted(glob.glob("src/artworkreport/**/*.py", recursive=True)):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call)
                    and getattr(node.func, "id", None) == "_"):
                continue
            if not node.args:
                continue
            literal = node.args[0]
            if not (isinstance(literal, ast.Constant)
                    and isinstance(literal.value, str)):
                continue
            text = literal.value
            if text not in _TRANSLATIONS:
                missing.append(f"{path}:{node.lineno} {text[:70]!r}")
    assert not missing, (
        "Chaînes littérales sans entrée du catalogue anglais "
        "(ajouter \"français\": \"English\" à _TRANSLATIONS) : "
        + "; ".join(missing)
    )
