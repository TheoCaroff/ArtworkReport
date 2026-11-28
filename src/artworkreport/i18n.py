"""Minimal internationalisation support (French / English).

The source language of the whole application is French: every string
literal in the code is French and ``_()`` returns it unchanged when the
active language is French. For English, the module looks the string up
in the ``_TRANSLATIONS`` catalogue; an entry that is missing falls back
to the French source string, so the application stays usable while the
catalogue grows.

The active language is persisted in a small JSON settings file
(``settings.json`` in the user configuration directory) so the choice
survives restarts. At first launch the language is detected from the
operating system: French when the OS locale is French, English
otherwise.
"""

from __future__ import annotations

import json
import locale
import os
import pathlib

AVAILABLE_LANGUAGES = ("fr", "en")

_SETTINGS_FILE = "settings.json"

#: French source strings -> English translations. A string that is not
#: in this catalogue is returned unchanged by ``_()``.
_TRANSLATIONS: dict[str, str] = {
    # GUI: menus and dialogs of the main window
    "&Fichier": "&File",
    "&Affichage": "&View",
    "&Outils": "&Tools",
    "Nouveau panneau…": "New panel…",
    "Ouvrir un panneau…": "Open panel…",
    "Enregistrer le panneau": "Save panel",
    "Exporter le rapport HTML…": "Export HTML report…",
    "Ajouter une photo du panneau…": "Add a panel picture…",
    "Nouvelle zone (polygone)…": "New zone (polygon)…",
    "Nouvelle zone (point)…": "New zone (point)…",
    "Redimensionner la zone sélectionnée…": "Resize the selected zone…",
    "Supprimer la zone sélectionnée…": "Delete the selected zone…",
    "Placer le point de la mesure sélectionnée…":
        "Place the selected measurement point…",
    "Déplacer le point de la mesure sélectionnée…":
        "Move the selected measurement point…",
    "Retirer le point de la mesure sélectionnée":
        "Remove the selected measurement point",
    "Ouvrir la mesure sélectionnée (lecteur de spectre)":
        "Open the selected measurement (spectrum viewer)",
    "Arrimer tous les panneaux à la fenêtre":
        "Dock all panels to the window",
    "Panneaux arrimés à la fenêtre.":
        "Panels docked to the window.",
    "Nouveau panneau": "New panel",
    "Nom du panneau :": "Panel name:",
    "Dossier du projet (contiendra le .panel.json)":
        "Project folder (will contain the .panel.json)",
    "Ouvrir un panneau": "Open panel",
    "Bases de panneau ArtworkReport (*.panel.json);;Tous les fichiers (*)":
        "ArtworkReport panel bases (*.panel.json);;All files (*)",
    "Rapport HTML (*.html)": "HTML report (*.html)",
    "Ouverture impossible": "Cannot open",
    "Enregistrement impossible": "Cannot save",
    "Aucun panneau": "No panel",
    "Créez ou ouvrez d'abord un panneau.":
        "Create or open a panel first.",
    "Photo requise": "Picture required",
    "Ajoutez d'abord une photographie.": "Add a photograph first.",
    "Photographie du panneau": "Panel photograph",
    "Images (*.png *.jpg *.jpeg *.tif *.tiff);;Tous les fichiers (*)":
        "Pictures (*.png *.jpg *.jpeg *.tif *.tiff);;All files (*)",
    "Panneau": "Panel",
    "Panneau, zones  ☑ = visible": "Panel, zones  ☑ = visible",
    "Visuel du panneau": "Panel view",
    "Zone d'analyse": "Analysis zone",
    "Mesure": "Measurement",
    "Analyse XRF": "XRF analysis",
    "Analyse OAS": "OAS analysis",
    "Analyse Raman": "Raman analysis",
    "Identifiant": "ID",
    "Nom": "Name",
    "Groupe": "Group",
    "Sous-groupe": "Subgroup",
    "Commentaire": "Comment",
    "Noms alternatifs (association automatique, une chaîne par ligne)":
        "Alternate names (automatic association, one per line)",
    "Mesures de la zone": "Zone measurements",
    "Images de la zone": "Zone pictures",
    "Images de la mesure": "Measurement pictures",
    "Images à attacher à la zone":
        "Pictures to attach to the zone",
    "Images à attacher à la mesure":
        "Pictures to attach to the measurement",
    "Ajouter une mesure…": "Add a measurement…",
    "Supprimer la mesure sélectionnée…":
        "Delete the selected measurement…",
    "Placer le point sur la photo…":
        "Place the point on the picture…",
    "Retirer le point": "Remove the point",
    "Libellé (MEB, zoom, détail…)": "Label (SEM, zoom, detail…)",
    "Appliquer le libellé": "Apply the label",
    "Ajouter des images…": "Add pictures…",
    "Ajouter un dossier…": "Add a folder…",
    "Vider": "Clear",
    "Importer": "Import",
    "Annuler": "Cancel",
    "Champ libre": "Free field",
    "Nom du type de données :": "Data type name:",
    "Dossiers (un par ligne, facultatif)":
        "Folders (one per line, optional)",
    "Dossiers des données instrumentales":
        "Instrumental data folders",
    "Aucune": "None",
    "Aire totale": "Total area",
    "Soustraire le minimum": "Subtract the minimum",
    "Maximum = 1": "Maximum = 1",
    "Normalisation :": "Normalization:",
    "Légende": "Legend",
    "Métadonnées :": "Metadata:",
    "Fichier : {filename}": "File: {filename}",
    "Axe X : {xlabel} ({xunit}) Axe Y : {ylabel} ({yunit})":
        "X axis: {xlabel} ({xunit}) Y axis: {ylabel} ({yunit})",
    "Mesure introuvable.": "Measurement not found.",
    "Lecture impossible": "Cannot read",
    "Le fichier n'a pas pu être lu.\n\nErreur : {error}\nFichier : {filename}":
        "The file could not be read.\n\nError: {error}\nFile: {filename}",
    "Utilisez « Revérifier les fichiers » ou la relocalisation.":
        "Use “Recheck files” or the relocation.",
    "Aucune série lisible": "No readable series",
    "Aucune image attachée.": "No attached picture.",
    "Retirer l'image": "Remove the picture",
    "Image impossible à attacher": "Cannot attach the picture",
    "Enregistrez le panneau avant d'y attacher des images.":
        "Save the panel before attaching pictures.",
    "Image détachée du panneau (fichier conservé sur place).":
        "Picture detached from the panel (file kept in place).",
    "Libellé de l'image enregistré.": "Picture label saved.",
    "Retirer l'image": "Remove the picture",
    "Dossier supplémentaire où chercher (optionnel)":
        "Additional folder to search (optional)",
    "Fichier de mesure": "Measurement file",
    "Données scientifiques (*.mca *.txt *.csv *.dat *.TXT *.CSV);;Tous les fichiers (*)":
        "Scientific data (*.mca *.txt *.csv *.dat *.TXT *.CSV);;All files (*)",
    "Zone mise à jour ({zone_id}) — pensez à enregistrer.":
        "Zone updated ({zone_id}) — remember to save.",
    "Zone « {name} » créée ({id})":
        "Zone « {name} » created ({id})",
    "Panneau enregistré : {target}":
        "Panel saved: {target}",
    "Rapport HTML exporté : {target}":
        "HTML report exported: {target}",
    "Photo référencée : {filename}":
        "Picture referenced: {filename}",
    "Adaptation aux profils impossible : {error}":
        "Cannot adapt to profiles: {error}",
    "Point de mesure placé ({x:.0f}, {y:.0f}) — pensez à enregistrer.":
        "Measurement point placed ({x:.0f}, {y:.0f}) — remember to save.",
    "Mesure ajoutée ({measurement_id})":
        "Measurement added ({measurement_id})",
    "Mesure supprimée ({measurement_id}). Pensez à enregistrer le panneau.":
        "Measurement deleted ({measurement_id}). Remember to save the panel.",
    " Pensez à enregistrer le panneau.":
        " Remember to save the panel.",
    'Zone supprimée ({zone_id}) avec ses mesures ({removed}).': 'Zone deleted ({zone_id}) along with its measurements ({removed}).',
    '✔ Déplacés et retrouvés ({n}):\n': '✔ Moved and found again ({n}):\n',
    '✔ Restés à leur place ({n}):\n': '✔ Still in place ({n}):\n',
    "⚠ Modifiés depuis l'enrôlement ({n}) — non ré-attachés, le contenu ne correspond plus à l'empreinte SHA-256 :\n": '⚠ Changed since registration ({n}) — not re-attached, the content no longer matches the SHA-256 fingerprint:\n',
    '✖ Introuvables ({n}) — relancez la relocalisation en indiquant le dossier de destination du déplacement :\n': '✖ Not found ({n}) — run the relocation again, pointing to the destination folder of the move:\n',
    '<p>Aucune série à afficher.</p>': '<p>No series to display.</p>',
    '<h2>Mesures</h2>': '<h2>Measurements</h2>',
    'Télécharger par zone (zip)</button> ': 'Download by zone (zip)</button> ',
    'Télécharger par type (zip)</button>': 'Download by type (zip)</button>',
    'Type': 'Type',
    'Fichier source': 'Source file',
    "Zone supprimée ({zone_id}) avec ses mesures ({removed}).":
        "Zone deleted ({zone_id}) along with its measurements ({removed}).",
    "✔ Déplacés et retrouvés ({n}):\n":
        "✔ Moved and found again ({n}):\n",
    "✔ Restés à leur place ({n}):\n":
        "✔ Still in place ({n}):\n",
    "⚠ Modifiés depuis l'enrôlement ({n}) — non ré-attachés, le contenu ne correspond plus à l'empreinte SHA-256 :\n":
        "⚠ Changed since registration ({n}) — not re-attached, the content no longer matches the SHA-256 fingerprint:\n",
    "✖ Introuvables ({n}) — relancez la relocalisation en indiquant le dossier de destination du déplacement :\n":
        "✖ Not found ({n}) — run the relocation again, pointing to the destination folder of the move:\n",
    "<p>Aucune série à afficher.</p>": "<p>No series to display.</p>",
    "<h2>Mesures</h2>": "<h2>Measurements</h2>",
    "Télécharger par zone (zip)</button> ": "Download by zone (zip)</button> ",
    "Télécharger par type (zip)</button>": "Download by type (zip)</button>",
    "Type": "Type",
    "Fichier source": "Source file",
    '… et {n} autre(s)': '… and {n} more',
    ' — {n} mesure(s) adaptée(s) aux profils récents': ' — {n} measurement(s) adapted to recent profiles',
    '✔ Déplacés et retrouvés ({n}) :\n': '✔ Moved and found again ({n}):\n',
    '✔ Restés à leur place ({n}) :\n': '✔ Still in place ({n}):\n',
    "Supprimer la mesure « {type} · {filename} » ?\nLe fichier d'origine n'est pas supprimé du disque.": 'Delete measurement « {type} · {filename} » ?\nThe original file is not deleted from the disk.',
    'point : {name}': 'point: {name}',
    '<p>Aucune mesure.</p>': '<p>No measurement.</p>',
    '<table><tr><th>{}</th><th>{}</th><th>{}</th><th>{}</th><th>{}</th></tr>\n': '<table><tr><th>{}</th><th>{}</th><th>{}</th><th>{}</th><th>{}</th></tr>\n',
    '\n\nLes nouveaux emplacements ont été enregistrés.': '\n\nThe new locations have been saved.',
    '\n\n⚠ Enregistrement impossible : {error}\nFaites Fichier → Enregistrer pour conserver les nouveaux emplacements.': '\n\n⚠ Cannot save: {error}\nUse File → Save to keep the new locations.',
    '      ⚠ {n} nom(s) en conflit :': '      ⚠ {n} conflicting name(s):',
    ' (non placé)': ' (not placed)',
    ' (placé)': ' (placed)',
    'Contour de « {name} » mis à jour — pensez à enregistrer.': 'Outline of « {name} » updated — remember to save.',
    'Sommet {n}': 'Vertex {n}',
    'Supprimer la mesure': 'Delete measurement',
    'Supprimer la zone': 'Delete zone',
    'Supprimer « {name} » ({zone_id})\net ses {count} mesure(s) associée(s) ?': 'Delete « {name} » ({zone_id})\nand its {count} associated measurement(s)?',
    "Détacher « {filename} » de {owner} ?\nLe fichier d'origine n'est jamais supprimé du disque.": 'Detach « {filename} » from {owner} ?\nThe original file is never deleted from the disk.',
    'Relocalisation : {resolved} fichiers résolus, {missing} introuvables, {changed} modifiés.': 'Relocation: {resolved} files resolved, {missing} not found, {changed} changed.',
    '{label} — (à venir, ignoré)': '{label} — (to come, ignored)',
    '{label} — profil {profile}': '{label} — {profile} profile',
    '{n} image(s) attachée(s) (fichier(s) conservé(s) sur place).': '{n} attached picture(s) (files kept in place).',
    ', {n} image(s) attachée(s)': ', {n} attached picture(s)',
    '• {label} : {n} mesure(s) importée(s)': '• {label}: {n} measurement(s) imported',
    "\nFichier modifié depuis l'import (SHA-256 différent).": '\nFile changed since import (different SHA-256).',
    '\nFichier à relocaliser — Outils → Relocaliser': '\nFile to relocate — Tools → Relocate',
    "\nFormat d'image non supporté par Qt.": '\nPicture format not supported by Qt.',
    "Français": "French",
    "English": "English",
    "Langue": "Language",
    "La nouvelle langue sera appliquée au prochain démarrage.":
        "The new language will be applied when the application starts again.",
    # Export HTML
    "Longueur d'onde (nm)": "Wavelength (nm)",
    "Nombre d'onde (cm⁻¹)": "Wavenumber (cm⁻¹)",
    "Énergie (eV)": "Energy (eV)",
    "Énergie (keV)": "Energy (keV)",
    "Canal": "Channel",
    "Natif": "Native",
    "Absorbance": "Absorbance",
    "Transmittance (%)": "Transmittance (%)",
    "Données brutes": "Raw data",
    "Erreur d'affichage : ": "Display error: ",
    "Erreur JS : ": "JS error: ",
    "(sans groupe)": "(no group)",
    "(sans zone)": "(no zone)",
    "Visualisation": "Charts",
    "Zones": "Zones",
    "Mesures": "Measurements",
    "Photos des zones et mesures": "Zone and measurement pictures",
    "Mesures traitées": "Processed measurements",
    "Mesures brutes": "Raw measurements",
    "Télécharger par zone (zip)": "Download by zone (zip)",
    "Télécharger par type (zip)": "Download by type (zip)",
    "Télécharger": "Download",
    "Aucune série à afficher.": "No series to display.",
    "Aucune mesure.": "No measurement.",
    "Image non résolue : ": "Unresolved picture: ",
    "Photo non résolue : ": "Unresolved picture: ",
    "(fichier introuvable).": "(file not found).",
    "(fichier introuvable — utilisez la relocalisation).":
        "(file not found — use the relocation tool).",
    "brut": "raw",
    "traité": "processed",
    "interprété": "interpreted",
    "Autres": "Other",
}

_CURRENT = "fr"


def settings_path() -> pathlib.Path:
    """Path of the user settings file storing the language choice."""
    base = os.environ.get("APPDATA")
    if base:
        return pathlib.Path(base) / "ArtworkReport" / _SETTINGS_FILE
    config = os.environ.get("XDG_CONFIG_HOME")
    if not config:
        config = str(pathlib.Path.home() / ".config")
    return pathlib.Path(config) / "ArtworkReport" / _SETTINGS_FILE


def detect_language() -> str:
    """Detect the language from the OS locale: French or English."""
    for variable in ("LC_ALL", "LC_MESSAGES", "LANG"):
        code = (os.environ.get(variable) or "")[:2].lower()
        if code == "fr":
            return "fr"
        if code == "en":
            return "en"
    try:
        name = (locale.getdefaultlocale()[0] or "").lower()
    except (ValueError, TypeError):
        name = ""
    return "fr" if name.startswith("fr") else "en"


def current_language() -> str:
    """Return the active language code (``fr`` or ``en``)."""
    return _CURRENT


def set_language(lang: str, *, persist: bool = True) -> None:
    """Set the active language and optionally remember the choice."""
    global _CURRENT
    if lang not in AVAILABLE_LANGUAGES:
        raise ValueError(f"Langue inconnue : {lang!r}")
    _CURRENT = lang
    if persist:
        path = settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        data["language"] = lang
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8"
        )


def _(text: str) -> str:
    """Translate a French source string into the active language."""
    if _CURRENT == "fr":
        return text
    return _TRANSLATIONS.get(text, text)


def load_saved_language() -> str | None:
    """Return the language saved by a previous session, when valid."""
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    lang = data.get("language")
    return lang if lang in AVAILABLE_LANGUAGES else None


def apply_startup_language() -> None:
    """Apply the saved language choice, or detect it at first launch."""
    saved = load_saved_language()
    set_language(saved if saved else detect_language(), persist=False)


if load_saved_language() is None and detect_language() != "fr":
    _CURRENT = "en"
