# Changelog

Release notes double as the description of the corresponding GitHub release
(annotated tag + section below). The changelog is kept in English (below) and
in French (second part of this file).

---

## v1.3.1 — HTML export/import security hardening and report integrity hash

### Security

- **Hardened HTML report export**: every user-controlled text (building and
  location, zone and measurement names, picture labels and notes, source
  file names, analysis family ids) is now HTML-escaped where the exported
  page renders it; the zone tooltip no longer uses `innerHTML`; the
  embedded JSON blocks also neutralise `<!--` so the page structure cannot
  be swallowed by a crafted name.
- **Hardened HTML report import**: the panel data of an export are now
  validated against the JSON schema **before** any file is extracted, and
  the import fails when validation cannot run (missing `jsonschema`)
  instead of silently accepting the document; an embedded file referenced
  by a relative path outside the report folder is ignored; crafted `.`
  and `..` file names can no longer leave the extraction folder.

### HTML export

- **Integrity hash of the report**: at the end of the export, a dialog
  shows the SHA-256 of the exported `.html` file (the separate `pieces/`
  folder is not covered) in a read-only, copyable field — distribute it
  with the report to prove the file has not been altered between the
  export and the diffusion.

### Interface

- The temporary page cache of the analysis windows now lives in a private
  per-process folder (mode 0700) instead of a shared, predictable `/tmp`
  path.

## v1.3.0 — Profiles-driven import, declarative analysis windows, and XRD

### Data import

- **Import blocks declared by reading profiles**: each YAML profile's
  `import:` section (key, label, analysis family) builds the rows of the
  "Import data by type…" dialog; a new technique is added without touching
  the code.
- **"Archive" reader**: a profile declaring `data: {reader: archive}`
  attaches the file as a measurement without ever reading its content — no
  curve, no analysis window (meant for unreadable formats: HDF5,
  proprietary formats…). Recognition (extension, name pattern) is defined
  in the YAML; a built-in `archive_generic` profile is provided for the
  `.arch` extension.

### Analysis windows

- **Declarative analysis families**: every analysis window (XRF, OAS,
  Raman, XRD) is driven by a YAML file with an `analysis:` root (axes,
  modes, options, defaults); user families are declared in the profile
  directories, without a single line of code.
- **XRD (diffraction)**: PANalytical XRDML reader and the `XRD_pan`
  profile — tube wavelength (Kα, anode) read from the file and editable per
  measurement, repeated scans averaged (count kept), 2θ or d axis (Bragg),
  λ-group selector in 2θ; in d, all diffractograms are superimposable.
- **Translated axis titles**: the shared display engine translates its
  labels (fr/en bilingual interface) in both the application and the HTML
  export.

### Reading profiles

- **The `fields:` bridge**: links file metadata to measurement-specific
  fields (Raman excitation wavelength, XRD tube wavelength…); the Raman
  532 nm default is declared in the profiles.
- **X/Y columns of the generic reader** (`data.x_column` /
  `data.y_column`, 1-based numbers) for multi-column tables.
- **User profile definitions embedded in the object database** at enrolment
  (and refreshed at each measurement): reopening an object re-reads its
  measurements with no extra configuration.
- **"Profile" tab in the Measurement window**: reassign a measurement to
  another reading profile (the file is read again; the point, name and
  comment are kept; the original file is never modified).

### HTML export

- **"Separate measurement files" mode** in the `pieces/` folder shared
  with images; the re-import reads both embedded files and the `pieces/`
  folder (SHA-256 verified in both cases).

### Interface

- **Close warning**: quitting with unsaved changes offers Save / Quit
  without saving / Cancel.
- Docking/locking tooltips of title bars translated; missing translations
  added (alternate names, rectangular zone, file filter); guard test: any
  string passed to `_()` must exist in the English catalogue.

### Misc

- **Licence change**: ArtworkReport moves from MIT to the GNU GPL v3.
- 248 automated tests (1 conditional test, skipped when Node.js is absent).
- Development cost: **€17 + €5 of API credit** (all versions combined,
  GLM 5.3 Flash assistant via the Mistral AI platform).

## v1.2.0 — Multi-object and graphical comfort

### Multi-object

- Several objects open at the same time: one "Object: name" root per
  object in the Object list, with independent checkboxes.
- One **view window per object**, titled with the object's name, grouped
  by default in a tab with the already open view (can be floated later).
- **Active object**: the last interaction (tree, photo, curve) drives
  Analysis zones, Measurements, menus and HTML export/import.
- **Multi-object analysis windows**: they aggregate the measurements of
  all open objects with a checked matching zone (labels prefixed with the
  object name).
- **HTML import as an extra object**: "Import an HTML report…" adds the
  imported object to the already open objects.
- **Session**: all open objects (and the active one) are silently reopened
  at the next launch, window layout included.

### Graphical comfort

- **Selection highlighting** in the Object list: the row of the selected
  zone (or placed measurement point) is highlighted; the selected point is
  also highlighted on the photo.
- **Attached-image viewer**: zoom survives window resizing
  (+ / − / "Fit view" buttons, Ctrl++ / Ctrl− / Ctrl+0 shortcuts).
- **Resolution-independent sizes**: point zones, measurement points,
  labels and editing handles keep a constant screen size whatever the
  photo resolution and zoom level; the clickable area follows the same
  principle (~10 screen px).
- **New rectangular zone**: Zone → "New zone (rectangle)…" (click and
  drag, live preview, Esc cancels) — saved as a 4-vertex polygonal zone,
  editable like any other.

### HTML export

- Files ~33 % lighter: data (photo, files, images) embedded only once
  (`ar-data` block), tags filled in by the JavaScript at load time.
- **Only zones are drawn** on the photo (never measurement points);
  circles and strokes keep a constant apparent size whatever the photo
  resolution; zones filtered per photo.

### Fixes

- **Resizing**: leaving edit mode (Esc) no longer restores a geometry
  diverging from the database — each handle release applies the geometry,
  so display and database always agree; a vertex deleted or inserted with
  a right-click no longer comes back with Esc.

### Misc

- Development cost: **€17 + €5 of API credit** (all versions combined,
  GLM 5.3 Flash assistant via the Mistral AI platform).
- 197 automated tests. Python ≥ 3.10 — `pip install -e .[dev,gui]`.

---

# Journal des modifications (français)

Les notes de chaque release servent de description à la release GitHub
correspondante (tag annoté + section ci-dessous). Le journal est tenu en
anglais (première partie) et en français (cette seconde partie).

## v1.3.1 — Durcissement sécurité export/import HTML et empreinte d'intégrité du rapport

### Sécurité

- **Export HTML durci** : tout texte saisissable (bâtiment et localisation,
  noms de zones, de mesures, d'images, noms de fichiers sources, ids des
  familles d'analyse) est désormais échappé HTML là où la page exportée
  l'affiche ; l'infobulle de zone n'utilise plus `innerHTML` ; les blocs
  JSON embarqués neutralisent aussi `<!--` pour qu'un nom malveillant ne
  puisse pas avaler la structure de la page.
- **Import HTML durci** : les données de l'objet d'un export sont
  désormais validées contre le schéma JSON **avant** toute extraction de
  fichier, et l'import échoue lorsque la validation est impossible
  (`jsonschema` absent) au lieu d'accepter le document en silence ; un
  fichier embarqué référencé par un chemin relatif hors du dossier du
  rapport est ignoré ; des noms de fichiers piégés (`.`/`..`) ne peuvent
  plus sortir du dossier d'extraction.

### Export HTML

- **Empreinte d'intégrité du rapport** : à la fin de l'export, un dialogue
  affiche le SHA-256 du fichier `.html` exporté (le dossier `pieces/`
  séparé n'est pas couvert) dans un champ lecture seule copiable — à
  distribuer avec le rapport pour prouver que le fichier n'a pas été
  modifié entre l'export et la diffusion.

### Interface

- Le cache temporaire des pages des fenêtres d'analyse vit désormais dans
  un dossier privé par processus (mode 0700) au lieu d'un chemin `/tmp`
  partagé et prévisible.

## v1.3.0 — Import par profils, fenêtres d'analyse déclaratives et XRD

### Import des données

- **Blocs d'import déclarés par les profils de lecture** : la section
  `import:` de chaque profil YAML (clé, libellé, famille d'analyse) construit
  les lignes de « Importer les données par type… » ; une nouvelle technique
  s'ajoute sans modifier le code.
- **Lecteur « archive »** : un profil déclarant `data: {reader: archive}`
  rattache le fichier comme mesure sans jamais lire son contenu — aucune
  courbe, aucune fenêtre d'analyse (destiné aux formats non lisibles :
  HDF5, formats propriétaires…). La reconnaissance (extension, motif de nom)
  est définie dans le YAML ; un profil natif **`archive_generic`** est fourni
  pour l'extension `.arch`.

### Fenêtres d'analyse

- **Familles d'analyse déclaratives** : chaque fenêtre d'analyse (XRF, OAS,
  Raman, XRD) est pilotée par un YAML à racine `analysis:` (axes, modes,
  options, valeurs par défaut) ; les familles utilisateur se déclarent dans
  les dossiers de profils, sans une ligne de code.
- **XRD (diffraction)** : lecteur XRDML PANalytical et profil `XRD_pan` —
  λ du tube (Kα, anode) lue dans le fichier et éditable par mesure, scans
  répétés moyennés (compte conservé), axe 2θ ou d (Bragg), sélecteur de
  groupes de λ en 2θ ; en d, tous les diffractogrammes sont superposables.
- **Titres d'axes traduits** : le moteur d'affichage partagé traduit ses
  libellés (interface bilingue fr/en) côté application et export HTML.

### Profils de lecture

- **Pont `fields:`** : relie des métadonnées du fichier aux champs propres
  de la mesure (λ d'excitation Raman, λ du tube XRD…) ; défaut Raman
  532 nm déclaré dans les profils.
- **Colonnes X/Y du lecteur générique** (`data.x_column` / `data.y_column`,
  numéros à partir de 1) pour les tableaux multi-colonnes.
- **Définition des profils utilisateur embarquée dans la base de l'objet**
  à l'enrôlement (et rafraîchie à chaque mesure) : la réouverture d'un objet
  relit ses mesures sans configuration supplémentaire.
- **Onglet « Profil »** dans la fenêtre « Mesure » : réassignation de la
  mesure à un autre profil de lecture (relecture du fichier ; le point, le
  nom et le commentaire sont conservés, le fichier d'origine n'est jamais
  modifié).

### Export HTML

- **Mode « fichiers de mesures séparés »** dans le dossier `pieces/`
  partagé avec les images ; le réimport lit aussi bien les fichiers
  embarqués que le dossier `pieces/` (SHA-256 vérifiés dans les deux cas).

### Interface

- **Avertissement à la fermeture** : quitter avec des modifications non
  enregistrées propose Enregistrer / Quitter sans enregistrer / Annuler.
- Tooltips d'ancrage/verrouillage des barres de titre traduits ;
  traductions complétées (noms alternatifs, zone rectangulaire, filtre de
  fichiers) ; test de garde : toute chaîne passée à `_()` doit exister au
  catalogue anglais.

### Divers

- **Changement de licence** : ArtworkReport passe de MIT à **GNU GPL v3**.
- 248 tests automatisés (1 test conditionnel, sauté si Node.js est absent).
- Coût de développement : **17 € + 5 € de crédit API** (toutes versions
  confondues, assistant GLM 5.3 Flash via la plateforme Mistral AI).

## v1.2.0 — Multi-objet et confort graphique

### Multi-objet

- Plusieurs objets ouverts en même temps : une racine « Objet : nom » par
  objet dans la Liste objet, cases à cocher indépendantes.
- Une **fenêtre de vue par objet**, titrée du nom de l'objet, groupée en
  onglet par défaut avec la vue déjà ouverte (détachable ensuite).
- **Objet actif** : la dernière interaction (arbre, photo, courbe) pilote
  « Zone d'analyse », « Mesure », les menus et l'export/import HTML.
- **Fenêtres d'analyse multi-objets** : elles agrègent les mesures de tous
  les objets ouverts dont une zone adaptée est cochée (libellés préfixés
  par l'objet).
- **Import HTML en objet supplémentaire** : « Importer un rapport HTML… »
  ajoute l'objet importé aux objets déjà ouverts.
- **Session** : tous les objets ouverts (et l'objet actif) sont rouverts
  silencieusement au lancement suivant, disposition des fenêtres comprise.

### Confort graphique

- **Surbrillance de la sélection** dans la Liste objet : la ligne de la
  zone sélectionnée (ou du point de mesure placé) est mise en évidence ;
  le point sélectionné est aussi surligné sur la photo.
- **Visionneuse d'images attachées** : zoom persistant au redimensionnement
  (boutons « + », « − », « Ajuster la vue », raccourcis
  Ctrl++ / Ctrl− / Ctrl+0).
- **Tailles indépendantes de la résolution** : zones-points, points de
  mesure, étiquettes et poignées d'édition gardent une taille constante à
  l'écran, quelle que soit la résolution de la photographie et le niveau
  de zoom ; la zone cliquable suit le même principe (~10 px écran).
- **Nouvelle zone rectangulaire** : Zone → « Nouvelle zone (rectangle)… »
  (cliquer-glisser, aperçu en direct, Échap annule) — enregistrée comme
  zone polygonale à 4 sommets, éditable comme les autres.

### Export HTML

- Fichiers ~33 % plus légers : données (photo, fichiers, images)
  embarquées en un seul exemplaire (bloc `ar-data`), balises remplies par
  le JavaScript au chargement.
- **Seules les zones sont dessinées** sur la photo (jamais les points de
  mesure) ; cercles et traits gardent une taille apparente constante
  quelle que soit la résolution de la photo ; zones filtrées par photo.

### Corrections

- **Redimensionnement** : sortir du mode d'édition (Échap) ne restaure
  plus une géométrie divergente de la base — chaque relâchement de poignée
  applique la géométrie, l'affichage et la base restent toujours en
  accord ; un sommet supprimé ou inséré au clic droit ne revient plus avec
  Échap.

### Divers

- Coût de développement : **17 € + 5 € de crédit API** (toutes versions
  confondues, assistant GLM 5.3 Flash via la plateforme Mistral AI).
- 197 tests automatisés. Python ≥ 3.10 — `pip install -e .[dev,gui]`.
