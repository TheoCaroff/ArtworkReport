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
    "Affic&hage": "&View",
    "&Outils": "&Tools",
    "Nouveau panneau…": "New panel…",
    "Ouvrir un panneau…": "Open panel…",
    "Enregistrer le panneau": "Save panel",
    "Exporter le rapport HTML…": "Export HTML report…",
    "Exporter le rapport HTML": "Export HTML report",
    "Images des zones et mesures": "Zone and measurement pictures",
    "Embarquées dans la page (base64)": "Embedded in the page (base64)",
    "Dossier séparé « pieces/ » à côté du fichier":
        "Separate pieces/ folder next to the file",
    "Références seules (images absentes de la page)":
        "References only (pictures absent from the page)",
    "Fichiers de mesures": "Measurement files",
    "Embarqués dans la page (base64)": "Embedded in the page (base64)",
    "Dossier séparé « pieces/ » (même dossier que les images)":
        "Separate pieces/ folder (same folder as the pictures)",
    "Références seules (fichiers absents de la page)":
        "References only (files absent from the page)",
    "Embarquer les fichiers de mesures (pièces jointes)":
        "Embed the measurement files (attachments)",
    "Photo du panneau : {size}": "Panel picture: {size}",
    "Pièces jointes (fichiers de mesures) : {size}":
        "Attachments (measurement files): {size}",
    "Dossier « pieces/ » (images) : {size}":
        "pieces/ folder (pictures): {size}",
    "Dossier « pieces/ » (images et fichiers de mesures) : {size}":
        "pieces/ folder (pictures and measurement files): {size}",
    "Images embarquées : {size}": "Embedded pictures: {size}",
    "Options d'export": "Export options",
    "Dialogue d'options indisponible ({error}) — export avec les options par défaut.":
        "Options dialog unavailable ({error}) — exporting with the default options.",
    "Hors données (moteur d'affichage) : {size}":
        "Fixed parts (display engine): {size}",
    "<b>Taille totale estimée : {size}</b>":
        "<b>Estimated total size: {size}</b>",
    "Importer un rapport HTML…": "Import an HTML report…",
    "Importer un rapport HTML": "Import an HTML report",
    "Données scientifiques (*.mca *.txt *.csv *.dat *.xrdml *.arch *.TXT *.CSV);;Tous les fichiers (*)":
        "Scientific data (*.mca *.txt *.csv *.dat *.xrdml *.arch *.TXT *.CSV);;All files (*)",
    "Import impossible": "Cannot import",
    "Enregistrer l'objet importé sous…": "Save the imported object as…",
    "Rapport HTML (*.html);;Tous les fichiers (*)":
        "HTML report (*.html);;All files (*)",
    "Dossier des données extraites (photo, mesures, images)":
        "Extracted data folder (photo, measurements, images)",
    "Objet existant": "Existing object",
    "Une base de cet objet existe déjà à cet emplacement. "
        "La remplacer ? (l'ancienne version est conservée en .bak)":
        "A database of this object already exists here. Replace it? "
        "(the previous version is kept as .bak)",
    "Objet importé depuis {name} — {nfiles} fichier(s) extrait(s), "
        "{nmissing} à relocaliser":
        "Object imported from {name} — {nfiles} file(s) extracted, "
        "{nmissing} to relocate",
    "Ajouter une photo du panneau…": "Add a panel picture…",
    "Nouvelle zone (polygone)…": "New zone (polygon)…",
    "Nouvelle zone (rectangle)…": "New zone (rectangle)…",
    "Nouvelle zone (point)…": "New zone (point)…",
    "Cliquez-glissez pour dessiner le rectangle ; relâchez pour terminer.":
        "Click and drag to draw the rectangle; release to finish.",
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
    "Objet": "Object",
    "Liste objet": "Object list",
    "Objet, zones  ☑ = visible": "Object, zones  ☑ = visible",
    "Visuel du panneau": "Panel view",
    "Zone d'analyse": "Analysis zone",
    "Mesure": "Measurement",
    "Analyse XRF": "XRF analysis",
    "Analyse OAS": "OAS analysis",
    "Analyse Raman": "Raman analysis",
    "Analyse XRD": "XRD analysis",
    "Toutes": "All",
    "Toutes les longueurs d'onde": "All tube wavelengths",
    "\u03bb du tube (\u00c5) :": "Tube wavelength (\u00c5):",
    "\u03bb du tube (\u00c5, XRD)": "Tube wavelength (\u00c5, XRD)",
    "\u03bb du tube invalide (nombre attendu, ex. 1.5406) : non enregistr\u00e9e.":
        "Invalid tube wavelength (number expected, e.g. 1.5406): not saved.",
    "Modifications non enregistr\u00e9es": "Unsaved changes",
    "{objets} : des modifications n'ont pas \u00e9t\u00e9 enregistr\u00e9es.\nEnregistrer avant de quitter ?":
        "{objets}: some changes have not been saved.\nSave before quitting?",
    "Enregistrement annul\u00e9.": "Saving cancelled.",
    "Transmittance": "Transmittance",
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
    "Arc-en-ciel": "Rainbow",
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
    "Objet enregistré : {target}":
        "Panel saved: {target}",
    "Rapport HTML exporté : {target}":
        "HTML report exported: {target}",
    "Rapport exporté : {target}":
        "Exported report: {target}",
    "Empreinte SHA-256 du rapport exporté":
        "SHA-256 hash of the exported report",
    "Distribuez cette empreinte avec le rapport : elle permet de "
        "vérifier que le fichier HTML n'a pas été modifié entre "
        "l'export et la diffusion (le dossier « pieces/ » n'est "
        "pas couvert).":
        "Distribute this hash with the report: it makes it possible to "
        "verify that the HTML file has not been altered between the "
        "export and the diffusion (the pieces/ folder is not covered).",
    "Copier": "Copy",
    "Copié dans le presse-papiers.": "Copied to the clipboard.",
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
    "Spectres XRF": "XRF spectra",
    "Spectres Raman": "Raman spectra",
    "Spectres optiques (OAS)": "Optical absorption spectra (OAS)",
    "Nouvel objet…": "New object…",
    "Ouvrir un objet…": "Open object…",
    "Enregistrer l'objet": "Save object",
    "Nouvel objet": "New object",
    "Nom de l'objet :": "Object name:",
    "Ouvrir un objet": "Open object",
    "Bases d'objet ArtworkReport (*.panel.json);;Tous les fichiers (*)":
        "ArtworkReport object bases (*.panel.json);;All files (*)",
    "Rétablir la disposition par défaut":
        "Restore the default layout",
    "Disposition par défaut rétablie.":
        "Default layout restored.",
    "Dernier objet rouvert : « {name} »":
        "Last object reopened: « {name} »",
    "Impossible de rouvrir le dernier objet : {error}":
        "Cannot reopen the last object: {error}",
    "{n} objets rouverts : {names}":
        "{n} objects reopened: {names}",
    "Fermer l'objet": "Close object",
    "Fermer l'objet « {name} » ?\n"
        "Les modifications non enregistrées seront perdues.":
        "Close object « {name} »?\nUnsaved changes will be lost.",
    "Objet fermé : {name}": "Object closed: {name}",
    "ArtworkReport — {name} (+{n})": "ArtworkReport — {name} (+{n})",
    "{obj} — {label}": "{obj} — {label}",
    "sans objet": "no object",
    'Objet « {name} » — {nzones} zones, {nmeasures} mesures': 'Object « {name} » — {nzones} zones, {nmeasures} measurements',
    'Photo introuvable ({filename}) — utilisez Outils → Relocaliser': 'Picture not found ({filename}) — use Tools → Relocate',
    'Images de la zone — {name}': 'Zone pictures — {name}',
    'Images de la mesure — {type} · {filename}': 'Measurement pictures — {type} · {filename}',
    'Objet : {name}': 'Object: {name}',
    'Dossier invalide ({key})': 'Invalid folder ({key})',
    '(sans groupe)': '(no group)',
    'Spectre — {title} ({zone})': 'Spectrum — {title} ({zone})',
    '<b>{title}</b> — zone {zone} · ': '<b>{title}</b> — zone {zone} · ',
    "Le fichier n'a pas pu être lu.\n\n": 'The file could not be read.\n\n',
    'Erreur : {error}\n': 'Error: {error}\n',
    'Fichier : {filename}': 'File: {filename}',
    'Représentation : {representation}': 'Representation: {representation}',
    'Axe X : {label} ({unit}) — {n} points': 'X axis: {label} ({unit}) — {n} points',
    'Axe Y : {label} ({unit})': 'Y axis: {label} ({unit})',
    'Ajuster la vue': 'Fit the view',
    'Zoom avant (molette, Ctrl++)': 'Zoom in (wheel, Ctrl++)',
    'Zoom arrière (molette, Ctrl+-)': 'Zoom out (wheel, Ctrl+-)',
    'Ajuster l\'image à la fenêtre (Ctrl+0)': 'Fit the picture to the window (Ctrl+0)',
    'Relocaliser les fichiers (rapport)': 'Relocate files (report)',
    'Importer les données par type…': 'Import data by type…',
    'Aucun fichier référencé dans ce panneau.': 'No file referenced in this panel.',
    'Aucune image attachée à consulter.': 'No attached picture to view.',
    'Images attachées': 'Attached pictures',
    'Enregistrez le panneau avant de consulter les spectres.': 'Save the panel before viewing the spectra.',
    'Enregistrez le panneau avant de consulter les images.': 'Save the panel before viewing the pictures.',
    'Import par type de donnée': 'Import by data type',
    'Rien à faire.': 'Nothing to do.',
    'Import par type terminé — pensez à enregistrer le panneau.': 'Type import finished — remember to save the panel.',
    'Objet créé — ajoutez une photo pour commencer.': 'Object created — add a picture to start.',
    'Objet non enregistré': 'Unsaved object',
    'Cliquez pour placer les sommets ; double-clic (ou Entrée) pour terminer.': 'Click to place the vertices; double-click (or Enter) to finish.',
    'Cliquez pour placer le point.': 'Click to place the point.',
    'Cliquez sur la photo pour placer/déplacer le point de la mesure ; Échap pour annuler.': 'Click on the picture to place/move the measurement point; Escape to cancel.',
    'Point de la mesure retiré — pensez à enregistrer.': 'Measurement point removed — remember to save.',
    'Déplacez les poignées pour ajuster le contour ; Échap pour sortir.': 'Move the handles to adjust the outline; Escape to exit.',
    "Sélectionnez d'abord une mesure dans la fenêtre Zone d'analyse.": 'Select a measurement in the Analysis zone window first.',
    "Sélectionnez d'abord une zone dans l'arbre.": 'Select a zone in the tree first.',
    'Zone annulée.': 'Zone cancelled.',
    'Nom de la zone :': 'Zone name:',
    'Nouvelle zone': 'New zone',
    'Dossier du projet': 'Project folder',
    'sans panneau': 'no panel',
    'Aucune mesure': 'No measurement',
    'Aucune zone': 'No zone',
    'Afficher aussi les mesures brutes ; décoché, seules les mesures traitées sont listées': 'Also show raw measurements; unchecked, only processed measurements are listed',
    "Noms alternatifs de la zone : tous les fichiers qui s'y rapportent\nsont captés par l'association automatique": 'Alternate names of the zone: every file referring to them\nis captured by the automatic association',
    'données brutes': 'raw data',
    'Zone mise à jour (nom, groupe, commentaire, noms alternatifs).': 'Zone updated (name, group, comment, alternate names).',
    '— aucune zone sélectionnée —': '— no zone selected —',
    'fichier trouvé': 'file found',
    'fichier déplacé — à relocaliser': 'file moved — relocation needed',
    'fichier manquant': 'missing file',
    "⚠ fichier modifié depuis l'enrôlement": '⚠ file changed since registration',
    'Supprimer la mesure sélectionnée…': 'Delete the selected measurement…',
    'Images à attacher à la zone': 'Pictures to attach to the zone',
    'Images à attacher à la mesure': 'Pictures to attach to the measurement',
    'Mesure sélectionnée': 'Selected measurement',
    '— aucune mesure sélectionnée —': '— no measurement selected —',
    'Commentaire de la mesure': 'Measurement comment',
    'Nom du point (localisation de la mesure)': 'Point name (measurement location)',
    "Point d'analyse": 'Analysis point',
    'Déplacer le point sur la photo…': 'Move the point on the picture…',
    'Mesure mise à jour (commentaire, nom du point, λ).': 'Measurement updated (comment, point name, λ).',
    'Point de la mesure retiré.': 'Measurement point removed.',
    "λ d'excitation invalide (nombre attendu, ex. 532) : non enregistrée.": 'Invalid excitation wavelength (number expected, e.g. 532): not saved.',
    'Données traitées': 'Processed data',
    'Données brutes': 'Raw data',
    'Légende': 'Legend',
    'Afficher/masquer la légende Plotly.': 'Show/hide the Plotly legend.',
    'Bornes de normalisation invalides : elles sont ignorées.': 'Invalid normalization bounds: they are ignored.',
    'Ordonnée :': 'Y axis:',
    'Axe X :': 'X axis:',
    'Couleurs absorbées (arc-en-ciel)': 'Absorbed colors (rainbow)',
    'Coché : données brutes ; décoché : données traitées ou interprétées.': 'Checked: raw data; unchecked: processed or interpreted data.',
    "λ d'excitation définie par mesure (fenêtre Mesure, 532 nm par défaut)": 'Excitation wavelength set per measurement (Measurement window, 532 nm by default)',
    'Verrouiller la fenêtre dans sa position actuelle (empêcher de la déplacer par erreur).': 'Lock the window in its current position (prevents moving it by mistake).',
    "Rendre indocable : la fenêtre ne peut plus être ancrée à la\nfenêtre principale (re-cliquer pour réautoriser l'ancrage).": 'Make the window undockable: it can no longer be docked to\nthe main window (click again to allow docking).',
    'Détacher la fenêtre / la ré-ancrer à sa dernière position.': 'Float the window / re-dock it at its last position.',
    'Fermer la fenêtre (réaffichable depuis le menu Affichage).': 'Close the window (reopen it from the View menu).',
    'Libellé (MEB, zoom, détail…)': 'Label (SEM, zoom, detail…)',
    'Appliquer le libellé': 'Apply the label',
    'Retirer': 'Remove',
    'Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif *.webp);;Tous les fichiers (*)': 'Pictures (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif *.webp);;All files (*)',
    'Ouvrir le fichier original': 'Open the original file',
    '◀ Précédente': '◀ Previous',
    'Suivante ▶': 'Next ▶',
    '⟲ Rotation gauche': '⟲ Rotate left',
    'Rotation droite ⟳': 'Rotate right ⟳',
    '\nFichier introuvable — Outils → Relocaliser': '\nFile not found — Tools → Relocate',
    "\nFichier modifié depuis l'import (SHA-256 différent).": '\nFile changed since import (different SHA-256).',
    '\nFichier à relocaliser — Outils → Relocaliser': '\nFile to relocate — Tools → Relocate',
    "\nFormat d'image non supporté par Qt.": '\nPicture format not supported by Qt.',
    'Aucune série lisible': 'No readable series',
    'Utilisez « Revérifier les fichiers » ou la relocalisation.': 'Use “Recheck files” or the relocation.',
    'Métadonnées :': 'Metadata:',
    'Ajouter un champ libre…': 'Add a free field…',
    'Dossiers (un par ligne, facultatif)': 'Folders (one per line, optional)',
    'Ajouter un dossier…': 'Add a folder…',
    'Vider': 'Clear',
    'Dossiers des données instrumentales': 'Instrumental data folders',
    # Import blocks declared by the built-in reading profiles
    'OAS brut': 'Raw OAS',
    'OAS traité (_joint)': 'Processed OAS (_joint)',
    'Raman brut': 'Raw Raman',
    'Raman traité verre': 'Processed Raman (glass)',
    'Raman traité altération': 'Processed Raman (alteration)',
    'XRF brut 20 keV': 'Raw XRF 20 keV',
    'XRF brut 50 keV': 'Raw XRF 50 keV',
    'XRF traité 20 keV': 'Processed XRF 20 keV',
    'XRF traité 50 keV': 'Processed XRF 50 keV',
    "Déclarez le ou les dossiers de chaque type de données ; seule la mesure dont le nom de fichier correspond à une zone est importée. Les images présentes dans les dossiers sont attachées à la zone dont le nom (ou un nom alternatif) fait partie du nom de l'image. Un type sans dossier est passé. La ligne « OAS brut » couvre TVIS et TNIR (même dossier).": 'Declare the folder(s) of each data type; only the measurement whose file name matches a zone is imported. Pictures found in the folders are attached to the zone whose name (or an alternate name) is part of the picture file name. A type without a folder is skipped. The « OAS brut » row covers TVIS and TNIR (same folder).',
    'Importer': 'Import',
    'Annuler': 'Cancel',
    'Champ libre': 'Free field',
    'Nom du type de données :': 'Data type name:',
    '<h3>Photos des zones et mesures</h3>': '<h3>Zone and measurement pictures</h3>',
    '<p>Image non résolue : ': '<p>Unresolved picture: ',
    ' (fichier introuvable).</p>': ' (file not found).</p>',
    '<p>Photo non résolue : ': '<p>Unresolved picture: ',
    ' (fichier introuvable — utilisez la relocalisation).</p>': ' (file not found — use the relocation tool).</p>',
    '">Télécharger</a>': '">Download</a>',
    'traité': 'processed',
    'interprété': 'interpreted',
    '(sans zone)': '(no zone)',
    'Zone': 'Zone',
    'image': 'picture',
    'Autres': 'Other',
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
    "Décalage Raman (cm⁻¹)": "Raman shift (cm⁻¹)",
    "Nombre d'onde (cm⁻¹)": "Wavenumber (cm⁻¹)",
    "Énergie (eV)": "Energy (eV)",
    "Énergie (keV)": "Energy (keV)",
    "Canal": "Channel",
    "Natif": "Native",
    "Absorbance": "Absorbance",
    "Transmittance (%)": "Transmittance (%)",
    "Intensité": "Intensity",
    "Intensité ({unit})": "Intensity ({unit})",
    # Profil de lecture (onglet de la fenêtre Mesure)
    "Profil": "Profile",
    "Profil de lecture": "Reading profile",
    "Réassigner au profil sélectionné": "Re-assign to the selected profile",
    "Changer le profil de lecture": "Change the reading profile",
    "Réassigner la mesure « {type} · {filename} » au profil « {profile} » ?\nLe fichier source sera relu avec ce profil : type, grandeurs et statut suivront le nouveau profil (λ et champs déclarés réappliqués). Le point, le nom et le commentaire sont conservés ; le fichier d'origine n'est pas modifié.":
        "Re-assign the measurement “{type} · {filename}” to the profile “{profile}”?\nThe source file will be re-read with this profile: type, quantities and status will follow the new profile (λ and declared fields re-applied). The point, name and comment are kept; the original file is not modified.",
    "Mesure réassignée au profil {profile}.": "Measurement re-assigned to the profile {profile}.",
    "Réassignation impossible": "Re-assignment failed",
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


apply_startup_language()
