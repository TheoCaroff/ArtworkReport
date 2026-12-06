# AGENTS.md — contexte de travail pour les sessions d'assistance

Ce fichier sert de base de redémarrage à toute session d'agent (humain ou IA)
travaillant sur ArtworkReport. Il résume la mission, les règles non
négociables, l'architecture, l'état courant et les conventions de travail.
**Le README.md reste la référence utilisateur** (simplifié en PR #32 :
les détails utilisateur retirés sont conservés ci-dessous, section
« Fonctionnalités détaillées retirées du README ») ; ce fichier est le mémo du
développeur/assistant. Version courante : **1.3.1** (v1.3.1 : durcissement sécurité export/import HTML — échappement des textes rendus, validation schéma à l'import, anti zip-slip — et empreinte SHA-256 copiable de l'export ; multi-objets v1.2 : ouvertures simultanées, fenêtre de vue par objet, session multi-objets, import HTML en objet supplémentaire ; v1.3 : PR #27, #28 et #30 fusionnées — import par profils, familles d'analyse déclaratives, XRD XRDML schéma v3, avertissement de fermeture, pont `fields:`, tooltips de barre de titre, lecteur `archive`, profil natif `archive_generic` (.arch), colonnes X/Y du lecteur générique, onglet « Profil » (réassignation), embarquement des profils utilisateur à l'enrôlement). Licence du projet :
**GNU GPL v3** (changement en v1.3, anciennement MIT ; les licences
des bibliothèques citées au README restent inchangées).

**Documentation bilingue (obligatoire)** : `README.md` est la version
anglaise (canonique, affichée par GitHub) et `README_fr.md` la version
française ; toute mise à jour du README doit être faite **dans les deux
fichiers**. Même règle pour le CHANGELOG : les entrées sont écrites en
anglais en première partie du fichier, puis en français à la suite
(seconde partie) ; chaque release doit exister dans les deux langues.

## Mission du projet

ArtworkReport documente, archive et publie en science ouverte les analyses
scientifiques d'œuvres d'art (XRF, Raman, absorption optique OAS,
composition chimique…). Il ne fait **aucun** traitement scientifique : il
centralise, organise, visualise et publie des mesures déjà acquises et
traitées ailleurs. Public visé : un chercheur en verre archéologique
(l'utilisateur principal travaille en français ; le code et les tests sont en
anglais, interface bilingue fr/en livrée en v1.1).

## Règles non négociables

1. **Ne jamais modifier, déplacer ni copier un fichier scientifique** (données
   brutes/traitées, photos, images). Tout est référencé, rien n'est dupliqué.
2. **Une base JSON par panneau** (`<nom>.panel.json`) : lisible par un humain,
   indépendante du logiciel, `schema_version` validée par
   `persistence/schemas/panel.schema.json` (v2), écriture atomique + `.bak`.
3. **Identifiants permanents** (`ids.py`, préfixes `z-`, `m-`, `i-`, …) : jamais
   réassignés, indépendants des noms affichés. Les noms (zones, points,
   groupes) sont libres et renommables.
4. **Références de fichiers résilientes** : chemin relatif à la base + fichier
   d'ancrage `.artworkreport-anchor-*` + SHA-256. Un fichier modifié est
   signalé, jamais réattaché en silence. La relocalisation est mémorisée dans
   le panneau (dossiers supplémentaires de recherche persistés).
5. **Python ≥ 3.10** (pas d'API plus récente ; `removesuffix` etc. ok).

## Architecture (organigramme détaillé)

```
src/artworkreport/
├── ids.py                      identifiants permanents (hash, jamais réassignés)
├── errors.py                   hiérarchie d'exceptions
├── i18n.py                     multilingue fr/en : _(), catalogue _TRANSLATIONS,
│                               détection OS, choix manuel persistant (settings.json)
├── window_session.py           session.json : dernier objet ouvert, disposition Qt,
│                               fenêtres d'analyse ouvertes (+ leur géométrie)
│                               (rouverture silencieuse au démarrage, réinitialisation
│                               via Affichage > Rétablir la disposition par défaut)
├── model/
│   ├── file_ref.py             référence résiliente (chemin relatif + anchor + SHA-256)
│   └── panel.py                panel, photos, zones, mesures, images, data_roots, journal
├── persistence/
│   ├── panel_repository.py     lecture/écriture atomique + .bak, validation
│   └── schemas/panel.schema.json   (version 2 : images des zones et mesures)
├── services/
│   ├── file_integrity.py       SHA-256, anchors .artworkreport-anchor-*, relocalisation
│   ├── association.py          matching zones ↔ fichiers, dérivations brut→traité
│   ├── batch_import.py         import par lot et par type : scan, validation, dérivation
│   ├── instrument_types.py     blocs de types instrumentaux (Raman brut, OAS brut…)
│   ├── spectrum_data.py        séries de mesures → données de tracé (spectres)
│   ├── html_export.py          export HTML autonome : page unique autoportante,
│   │                           manifeste ar-manifest + bloc ar-data, zips côté
│   │                           client, page bilingue (fr/en) ; embarque les
│   │                           définitions des profils non natifs du panneau
│   ├── html_import.py          réimport d'un export HTML : manifeste contrôlé,
│   │                           panneau validé au schéma AVANT extraction
│   │                           (échec ferme), fichiers embarqués extraits
│   │                           (SHA-256 vérifié, src borné au dossier du
│   │                           rapport) dans un dossier de données choisi,
│   │                           profils embarqués matérialisés, .panel.json
│   │                           reconstruit
│   └── panel_service.py        création panneau/zones/mesures, racines ancrées
├── profile_service.py          chargement/classification des profils YAML,
│                               blocs d'import (`import:`) et familles d'analyse
├── analyses/                   familles d'analyse embarquées (xrf, oas, raman,
│                               xrd) : affichage déclaratif des fenêtres d'analyse
├── readers/
│   ├── generic.py              lecteur générique piloté par profil
│   ├── xrdml.py                lecteur XRDML (XML PANalytical : Kα1, anode,
│   │                           scans répétés moyennés, grille 2θ reconstruite)
│   ├── archive.py              lecteur « archive » : rattache le fichier
│   │                           SANS le lire (aucune courbe ; la
│   │                           reconnaissance appartient au YAML)
│   ├── reader_factory.py       facade lecture (builtin + profils utilisateur,
│   │                           aiguillage vers les lecteurs spécialisés via
│   │                           data.reader:)
│   └── profiles/               profils embarqués : xrf_mca, xrf_processed
│                               (SHIFTED/RESAMPLED), raman_raw, raman_processed,
│                               optical_raw_tvis/tnir, optical_processed_joint,
│                               xrd_pan, archive_generic (.arch, sans lecture)
├── plots/                      socle d'affichage partagé (Plotly)
│   ├── payload.py              mesures → séries JSON pour le moteur JS
│   ├── resources.py            plotly.js local + cache de la page HTML
│   └── js/artworkreport_spectra.js   moteur d'affichage JS (partagé avec l'export)
└── gui/                        interface PySide6 (extra [gui])
    ├── main_window.py          fenêtre principale (menus Fichier, Zone, Outils, Affichage — sous-menu Langue)
    ├── photo_viewer.py         visionneuse zoom/pan, tracé et retouche de zones, points
    ├── panel_context.py         contexte d'un objet ouvert (panneau,
    │                           dossier, factory, visuel + dock) — un par objet ;
    ├── zone_panel.py           « Zone d'analyse » : propriétés, mesures, images de zone
    ├── measures_panel.py       « Mesure » : point, λ d'excitation (Raman),
    │                           λ du tube (XRD), images de mesure, onglet
    │                           « Profil » (réassignation de la mesure à un
    │                           autre profil : relecture du fichier,
    │                           panel_service.reassign_measurement_profile)
    ├── analysis_window.py      AnalysisWindow(family) générique, pilotée par les
    │                           familles d'analyse (Plotly embarqué)
    ├── spectrum_viewer.py      lecteur de spectre (fenêtre indépendante)
    ├── image_viewer.py         visionneuse d'images attachées (zoom, rotation)
    ├── image_block.py          bloc « images » réutilisable (zones et mesures)
    ├── import_types.py         assistant « Importer les données par type… »
    ├── export_html_dialog.py   options d'export HTML : mode des images
    │                           (embarqué/pieces/seules) + pièces jointes,
    │                           estimation de la taille du rapport
    └── dock_titlebar.py        barres de titre : verrouiller, indocable, détacher
```

Quand un profil de lecture change, les mesures existantes s'adaptent au profil
courant (relire avec le profil actif ; adaptation tracée dans le journal).
Convention `read_profiles` (base JSON) : profil **natif** → clé plate
(`id@version` = valeur) ; profil **utilisateur** → définition YAML
**embarquée avec sa racine `profile:`** (écrite à l'enrôlement par
`panel_service._register_read_profile`, rafraîchie à chaque mesure ;
`is_definition` exige cette racine — `definition_to_yaml` la normalise
toujours). Sans elle, la réouverture de l'objet perd le profil
(`Unknown profile`).

## Conventions GUI (points durs acquis à ne pas casser)

- **Fenêtres ancrables** : Liste objet (arbre), Visuel du panneau (photo),
  Zone d'analyse, Mesure, + fenêtres d'analyse (une par famille déclarative :
  XRF, OAS, Raman, XRD — flottantes par défaut, cachées au démarrage,
  débrayables du menu Affichage).
- **Multi-objets (v1.2)** : `MainWindow.contexts` (liste de `PanelContext`,
  un par objet ouvert, `gui/panel_context.py`) + `_active` (objet actif) ;
  les attributs historiques `self.panel` / `self.panel_dir` / `self.factory` /
  `self.viewer` / `self.current_photo_id` sont des **propriétés liées à
  l'objet actif** — les handlers écrits avant le multi-objets continuent de
  fonctionner sans modification. Chaque objet porte SA `ReaderFactory`
  (profils embarqués) et son `PhotoViewer` ; le premier objet ouvert
  revendique le dock de base `viewerDock` (retitré au nom de l'objet), les
  suivants ont leur dock `viewerDock<panel_id>` tabifié avec lui. L'objet
  actif est défini par la dernière interaction (arbre, visuel, courbe) ;
  les fenêtres Zone/Mesure, l'export et l'import HTML, les analyses suivent
  l'actif. Un handler déclenché par un viewer précis passe par son contexte
  (wrappers `_viewer_*`), jamais par `self.panel` directement.
- **Disposition par défaut** : 1/6 de la largeur pour la Liste objet, 4/6 pour la
  photo, 1/6 pour la colonne droite (Zone d'analyse + Mesure, 7:4 vertical).
  Attention : les `QLabel` de titres et les longs textes ne doivent **jamais**
  dicter une largeur minimale (`QSizePolicy.Ignored`, wordWrap) — c'était une
  source de bug de disposition.
- **Barres de titre personnalisées** (`dock_titlebar.py`) : verrou (figer),
  ancre (indocable), détacher, fermer.
- **Fenêtres d'analyse** : `QDockWidget` + `QWebEngineView` créé paresseusement
  au premier show (Chromium interdit dans les tests). Clic sur une courbe →
  `console.log("__AR_SELECT__<id mesure>|<id zone>")` décodé par une sous-classe
  de `QWebEnginePage` (`javaScriptConsoleMessage`) → signal `curve_clicked`.
  **Pas de navigation custom-scheme** (ça fait scintiller la page) et **pas de
  QWebChannel** (absent de PySide6-Essentials). Le hook
  `window.ArtworkReportHost.measurementSelected()` reste prioritaire : c'est
  ainsi que l'export HTML réagit aux clics sur les courbes.
- **Drapeau « sale » et fermeture** : `Panel.dirty` (jamais sérialisé) est
  posé par `panel_service.record` (toute mutation journalisée) et effacé par
  `panel_repository.save` — c'est lui qui déclenche le dialogue
  Enregistrer/Quitter/Annuler de `closeEvent` (`_confirm_unsaved_changes`).
  Un panneau neuf est sale par définition. Dans les tests, la fixture
  autouse `_answer_close_prompt` (conftest) répond « Ignorer » à
  `QMessageBox.question` : ne jamais retirer, sinon tout `close()` de
  fenêtre sale bloque la suite offscreen ; les tests du dialogue la
  remplacent localement.
- **Session (v1.1, multi-objets en v1.2)** : à la fermeture (`closeEvent`), `window_session` mémorise dans `session.json` TOUS les objets ouverts (`open_panels`, ordre d'ouverture), l'objet actif (`active_panel`, + `last_panel` conservé pour compatibilité), la disposition Qt (`saveState`), les fenêtres d'analyse visibles et leur placement par fenêtre (`floating`/`area`/`geometry`). Au démarrage : rouverture silencieuse du dernier objet (fenêtre vide sans erreur si introuvable), puis restauration de la disposition ; l'action « Rétablir la disposition par défaut » du menu Affichage remet la disposition d'usine.
- **Rouverture des fenêtres d'analyse au démarrage** (`window_session.py` :
  `analysis_window_info` / `remember_analysis_window_info` mémorisent par
  fenêtre `floating`, `area` et `geometry`). Ordre imposé dans
  `MainWindow.__init__` : recréer les fenêtres (cachées) AVANT
  `restoreState` — une fenêtre dockée ne retrouve sa place que si elle
  existe déjà avec son `objectName` (`analysisDock{key}`) quand l'état est
  restauré ; les flottantes sont montrées ensuite de façon **échelonnée**
  (`QTimer.singleShot`, 200 ms entre chaque) car chaque `show()` crée un
  contexte Chromium — un affichage groupé gèle l'interface au démarrage.
- **Ancrage/détachement Windows** : le re-parenting casse la fenêtre native de
  la vue WebEngine (chart noir « Compositor returned null texture ») → la vue
  est **reconstruite** à l'ancrage ; l'ancienne vue reste affichée jusqu'à ce
  que la nouvelle page soit chargée (`_pending_swap`, garde anti-double).
  Compromis accepté par l'utilisateur : bref blanc au premier dockage.
- **Surfaces et tailles indépendantes de la résolution (v1.2)** : les
  zones-points, les marqueurs de points de mesure, leurs étiquettes et les
  poignées d'édition portent `ItemIgnoresTransformations` (taille CONSTANTE
  à l'écran, en px device, quelles que soient la résolution de la photo et
  le zoom) ; ils sont ancrés au centre (`item.setPos(point)`, rect centré
  sur l'origine) et l'étiquette se décale par son propre
  `setTransform(QTransform.fromTranslate(...))` (offset en px device).
  Conséquence : le hit-test Qt natif (`scene.items`) ne les trouve plus de
  façon fiable → tester la distance explicitement avec
  `_screen_tolerance(px)` (px écran → px image). Les zones rectangulaires
  sont tracées à la souris (presser-glisser-relâcher, mode "rectangle" du
  viewer) puis émises comme zone polygonale à 4 sommets — aucun format ni
  export spécifique. L'export HTML ne dessine QUE les zones (jamais les
  points de mesure), les filtre par photo (`data-photo-id`) et calcule
  les rayons en pixels écran (`10 * scale` où
  scale = naturalWidth / clientWidth, redraw au resize).
- **Moteur JS partagé** : toutes les transformations d'affichage (unités,
  normalisation, double échelle, arc-en-ciel 350–850 nm) sont en JavaScript
  dans `artworkreport_spectra.js` — jamais en Python — pour que l'export HTML
  affiche exactement la même chose. Python pousse `payload` + `options` en JSON.

## Fonctionnalités détaillées retirées du README simplifié (référence)

Le README (PR #32) est volontairement court ; ces comportements restent
d'application et ne doivent pas être cassés :

- **Sélection au clic** : cliquer une zone (ou un point) sur la photo la
  sélectionne partout (arbre, propriétés, surlignage).
- **Suppressions** : Zone → « Supprimer la zone sélectionnée… » (confirmée,
  retire la zone et toutes ses mesures, journalisée) ; suppression d'une
  mesure depuis la fenêtre « Zone d'analyse ».
- **Édition en direct** : les champs de « Zone d'analyse » et « Mesure »
  (nom, groupe, sous-groupe, commentaire, nom du point, λ) s'appliquent
  immédiatement au modèle ; tout est capté par l'enregistrement JSON
  (Ctrl+S / Fichier > Enregistrer le panneau).
- **Matching automatique** : noms alternatifs prioritaires sur les noms de
  zones ; fichier `XXX-AY` (Y chiffre) rattaché à la zone `XXX-A` faute de
  zone dédiée (ex. Vert_C2 → Vert_C) — logique centrale dans
  `association.py`/`batch_import.py`, à ne pas dupliquer.
- **Modes de normalisation des fenêtres d'analyse** : aire totale, minimum
  soustrait, maximum = 1, minimum soustrait puis maximum = 1, avec bornes de
  normalisation sur l'axe X ; les unités indisponibles pour les données
  affichées sont grisées automatiquement (ex. cm⁻¹/eV sans axe nm,
  canal sans calibration) ; OAS : double échelle nm en haut du graphique ;
  Raman : bouton nm ; XRF : bouton Canal.
- **Visionneuse d'images** : zoom persistant au redimensionnement
  (Ctrl++ / Ctrl+− / Ctrl+0, « Ajuster la vue »), navigation ◀ ▶ entre
  images, rotation d'affichage par pas de 90° (le fichier n'est jamais
  modifié), « Ouvrir le fichier original ».
- **Import par type, images** : les images des dossiers déclarés sont
  attachées automatiquement à la zone dont un nom (ou nom alternatif) fait
  partie du nom du fichier (SHA-256, jamais deux fois) ; sans zone
  correspondante, à associer manuellement.

## Environnements de développement

- **Utilisateur (Windows)** : conda env `ArtworkReport`, Python 3.10, tout
  installé par pip (`pip install -e .[dev,gui]`). Ne PAS toucher à conda.
  Historique : les mélanges PySide6 6.9.2/6.12.0 cassaient Qt (DLL) —
  environnement reconstruit propre, PySide6-Essentials + WebEngine 6.12.0.
- **Sandbox agent** : Qt tourne en offscreen —
  `QT_QPA_PLATFORM=offscreen QTWEBENGINE_DISABLE_SANDBOX=1
  LD_LIBRARY_PATH=/tmp/qtlibs/extracted/usr/lib/x86_64-linux-gnu python3 -m pytest tests -q`
  (248 tests + 1 skip conditionnel à la date de ce fichier : la
   vérification `node --check` du bootstrap est sautée si Node.js
   est absent). Technique pour les bibliothèques
  système Qt (à refaire si `/tmp` a été vidé) :
  1. télécharger les `.deb` Debian (amd64, trixie) nécessaires — libgl1,
     libglib2.0-0t64, libxkbcommon0, libfontconfig1, libfreetype6,
     libpng16-16t64, libjpeg62-turbo, libdbus-1-3, libegl1, libgbm1,
     libdrm2, libglvnd0, libglx0, libice6, libsm6, libx11-6, libxcb1,
     libnss3, libnspr4, libasound2t64, libatk1.0-0t64,
     libatk-bridge2.0-0t64, libexpat1 — soit par
     `apt-get download <paquet>` (fonctionne sans root), soit en direct
     depuis `http://deb.debian.org/debian/pool/main/<1re lettre>/<paquet>/` ;
  2. les extraire : `for d in /tmp/qtlibs/*.deb; do
     dpkg-deb -x "$d" /tmp/qtlibs/extracted/; done` (pas besoin de root) ;
  3. lancer pytest avec le `LD_LIBRARY_PATH` ci-dessus. QtWebEngine y est
     disponible ; l'offscreen suffit pour les tests.
  Le crash/abort QtWebEngine en FIN de suite pytest (après le dernier
  test, « Fatal Python error: Aborted » / segfault) est un artefact connu
  de l'extinction Chromium en offscreen : vérifier les résultats fichier
  par fichier dans ce cas. Aucun test ne doit instancier
  `QWebEngineView`/`QWebEnginePage` directement (les vues sont créées
  paresseusement et les tests les simulent par `object()`/stubs).
- **Profil de lecture** : la lecture est pilotée par YAML ; les lecteurs
  complexes (MCA) peuvent rester codés en main. Chaque profil peut déclarer
  une section `import:` (`key`, `label`, `analysis`) : `import_blocks()`
  (profile_service) construit les lignes du dialogue d'import par type, et
  `analysis_types()` (plots/payload) étend dynamiquement la table
  `DEFAULT_ANALYSIS_TYPES` qui route les types vers les fenêtres d'analyse —
  ne jamais réintroduire de table statique dans les appelants
  (`main_window`, `html_export`).
- **XRD** : profil `xrd_pan` (XRDML, lecteur dédié `readers/xrdml.py`
  désigné par `data.reader:`) + famille `xrd` (2θ/d, feature
  `wavelength_groups`). λ du tube : champ `Measurement.wavelength_a`
  (Å, Kα1 lu dans le fichier, éditable dans « Mesure »), schéma v3.
  Le sélecteur de groupes de λ filtre les séries CÔTÉ JS
  (`options.wavelength_filter`, actif seulement en mode 2theta) —
  application et export partagent le même moteur. Les scans répétés
  d'un fichier sont MOYENNÉS (décision utilisateur, comptage conservé
  dans les métadonnées). Ne jamais deviner une λ : sans λ, pas d'axe d.
- **Familles d'analyse** (v2 du mécanisme) : chaque fenêtre d'analyse est
  une `AnalysisWindow(family)` générique pilotée par un YAML racine
  `analysis:` (`analyses/*.analysis.yaml` embarquées ; familles utilisateur
  dans les mêmes dossiers que les profils, chargés par ReaderFactory). Les
  modes x/y sont des choix parmi les conversions du moteur JS partagé
  (`_CONVERTIBLE_X` dans plots/payload.py est le miroir Python) ; les
  features (rainbow, excitation, channel_axis, wavelength_groups) gate les
  boutons ; les titres d'axes du moteur sont traduits par la carte
  `options.labels` (`ENGINE_LABEL_KEYS`/`engine_labels()` dans
  `plots/payload.py` : côté Qt via i18n, côté export via `AR_LABELS`) ;
  lecteur générique : `data.x_column`/`data.y_column` (numéros à partir
  de 1) sélectionnent les colonnes X/Y d'un tableau multi-colonnes ;
  contrôles. Une méthode sans nouvelle physique = YAML pur ; la conversion
  manquante exige du JS, jamais du Python. Les familles non natives sont
  embarquées dans l'export HTML (bloc `analyses`) et matérialisées à
  l'import à côté des profils.

## Tests

- `python -m pytest tests -q` — tout doit passer avant tout push.
- `conftest.py` force la langue `fr` pour toute la session (libellés testés en français) et le fixture autouse `_isolate_user_settings` redirige `settings.json` et `session.json` vers `tmp_path` : aucun test ne doit lire ni écrire les réglages réels de l'utilisateur.
- Les tests GUI utilisent `QT_QPA_PLATFORM=offscreen`, un module-scope
  `app`, et le fixture `dispose_qt_windows` (évite les segfaults PySide6 au
  teardown — ne pas le retirer).
- `tests/conftest.py` : à la fin de session, si Qt a été importé, le process
  sort explicitement dans `pytest_unconfigure` (la finalisation de
  l'interpréteur détruit des objets Qt/Chromium résiduels et segfault —
  « access violation » sur Windows). **Ne pas retirer ce contournement** et ne
  pas ajouter de nettoyage QApplication tardif dans les fixtures.

## CI / GitHub

- **CI actuellement en déclenchement manuel uniquement** (plus de crédits
  GitHub Actions) ; matrice réduite à ubuntu + Python 3.10 ; macOS et 3.12
  commentés dans `.github/workflows/ci.yml` — **ne réactiver que sur demande
  explicite**. `timeout-minutes: 2` sur le step de test a été édité par
  l'utilisateur sur GitHub : ne pas l'écraser.
- **L'utilisateur fusionne lui-même ses PRs.** Créer des PRs draft sur une
  branche `vibe/<slug>-<suffixe court>` à partir du main à jour (ex. `vibe/i18n-fr-en-096bbc`), ne jamais pousser sur
  main, ne jamais supprimer de branche. Un commit peut afficher
  `error: failed to write commit object` (signature) : vérifier avec
  `git log` — le commit passe quand même.
- Quand la CI est active : interroger `gh pr checks <n>` **toutes les 30 s**.
- Désactiver/reduire la CI uniquement à la demande de l'utilisateur.

## Conventions de nommage des données de l'utilisateur

- Zone : `NOMPANNEAU_COULEUR_LETTRE` (A, B, …), groupe = couleur
  (ex. « Bleu »), sous-groupe (ex. « Bleu clair »).
- Points de mesure : nom manuel (`OAS_1`, `Raman_2`), sinon famille
  instrumentale affichée dans l'arbre.
- Un dossier par type d'import (Raman brut, OAS brut TVIS+TNIR dans le même
  dossier, XRF…). OAS brut = deux fichiers par zone (TVIS + TNIR) ;
  traité = `_joint` (TVIS+TNIR fusionnés).
- λ d'excitation Raman : champ par mesure, 532 nm par défaut — défaut
  **déclaré dans les profils YAML** (`fields:` de `raman_raw` et
  `raman_processed`) ; la même section `fields:` relie des clés de
  métadonnées du fichier aux champs de mesure (`excitation_nm`,
  `wavelength_a`, `tube_anode`) : c'est le pont déclaratif qui remplit
  ces champs à l'import (`_apply_declared_fields` dans `panel_service.py`,
  clés candidates case-insensibles, défaut appliqué sinon, valeur
  invalide → avertissement de lecture et champ inchangé).

## Feuille de route (à la date de ce fichier)

0. **Import par type piloté par les profils, familles d'analyse déclaratives,
   XRD (XRDML) et avertissement de fermeture — fusionnés (PR #27, #28, #30)** : blocs d'import déclarés par la section
   `import:` des profils ; fenêtres d'analyse génériques pilotées par les
   familles `analyses/*.analysis.yaml` ; lecteur XRDML + fenêtre 2θ/d avec
   groupes de λ (schéma v3 : `wavelength_a`/`tube_anode`) ; drapeau
   `Panel.dirty` + dialogue Enregistrer/Quitter/Annuler à la fermeture ;
   pont déclaratif `fields:` (section facultative des profils : clés de
   métadonnées → champs de mesure, défaut Raman 532 nm déclaré dans les
   profils) ; lecteur `reader: archive` (profil utilisateur, aucune
   extension imposée : le YAML définit la reconnaissance ; le fichier
   est rattaché sans jamais être parsé — pas de courbe ; un profil sans
   aucun critère de reconnaissance ne classe rien) ; profil natif
   `archive_generic` (.arch) ; définition des profils utilisateur
   embarquée dans la base à l'enrôlement (réouverture fiable) ;
   onglet « Profil » de la fenêtre Mesure : réassignation de la mesure
   à un autre profil (relecture du fichier, type/grandeurs/statut
   suivent, point/nom/commentaire conservés) ; titres d'axes du moteur
   traduits via `options.labels` ; colonnes `data.x_column`/`data.y_column`.
1. **Export HTML interactif autonome — livré en v1.0** : page unique
   hors-ligne (photo + zones cliquables, spectres Plotly via le moteur
   partagé, tableaux, pièces jointes et photos en base64, zips par zone et
   par type côté client, sommaire), service `services/html_export.py`,
   menu Fichier → « Exporter le rapport HTML… ». **Réimport livré** :
   `services/html_import.py` + menu Fichier → « Importer un rapport HTML… »
   (fichiers extraits dans un dossier de données choisi, SHA-256 vérifiés,
   profils non natifs embarqués puis matérialisés à côté du panneau,
   conflit de base existante soumis à confirmation). **Dialogue des
   modes d'export livré** (`gui/export_html_dialog.py`) : mode des
   images (embarqué/séparé `pieces/`/références seules), pièces
   jointes, estimation de taille instantanée (page mesurée à vide +
   données×4/3, aucune donnée n'étant écrite deux fois). Les fichiers
   de mesures ont leurs propres modes (embarqués/séparés `pieces/`/
   références seules) ; en mode séparé ils partagent le dossier `pieces/`
   avec les images, le HTML ne porte que des liens relatifs et le
   réimport les lit aussi bien que les base64 (`_copy_to_pieces`,
   collisions de noms en `nom_2.ext`).
2. **Multi-panneau** : premier pas livré en v1.2 (objets ouverts
   simultanés, branche par objet dans l'arbre, fenêtre de vue par objet
   tabifiée par défaut, session multi-objets, import HTML en objet
   supplémentaire, analyses suivant l'objet actif). Reste : superposition
   de courbes d'œuvres différentes dans une même fenêtre d'analyse
   (application uniquement).
3. **Multilingue** (fr/en) : livré — langue source = français, catalogue
   anglais dans `src/artworkreport/i18n.py` (`_()` + `_TRANSLATIONS`),
   détection de la locale de l'OS au démarrage, choix manuel persistant dans
   Affichage → Langue. **Règle pour toute modification future : envelopper
   chaque nouvelle chaîne d'UI dans `_()` et ajouter sa traduction anglaise
   au catalogue ; ne jamais construire de texte d'UI par concaténation de
   fragments traduits (utiliser des templates `_("{x}").format(...)`).
   Pièges déjà rencontrés sur ce chantier (voir aussi « Savoir-faire
   acquis ») : la variable jetable `_` masque la fonction de traduction
   (test de garde dans `tests/test_i18n.py`), et le tuple
   `_JS_LABEL_KEYS` de `html_export.py` doit rester en littéraux
   français bruts — ce sont les clés de recherche du JavaScript ; seul
   le dictionnaire `window.AR_LABELS` (comprehension `{key: _(key)}`
   au rendu) porte les traductions.
4. **Composition chimique** : attendre le format de fichier de l'utilisateur.
5. Réactiver CI (macOS/3.12) sur demande.

## Savoir-faire acquis (pièges déjà rencontrés)

- setHtml() tronque au-delà de ~2 Mo → la page Plotly est chargée depuis un
  fichier cache local (`plots/resources.page_html_cache`).
- `plotly.js` est livré par le paquet pip `plotly` (licence MIT), jamais du
  réseau.
- Les dérivations brut→traité (SHIFTED/RESAMPLED, `_joint`, baseline Raman)
  sont posées par `association.py`/`batch_import.py` : ne pas dupliquer cette
  logique ailleurs.
- Windows + QtWebEngine : `--disable-gpu` règle les crashes GLES3 (l'utilisateur
  lance avec `set QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu`).
- L'arbre des zones n'affiche que les points **créés** par l'utilisateur ;
  masquer une zone masque ses points ; la case de la racine pilotée tout.
- **Export HTML — données en un seul exemplaire** : les payloads (photo,
  fichiers, images) ne sont écrits que dans le bloc `ar-data` ; les
  balises rendues portent des attributs (`data-photo-id`,
  `data-ar-image="<index>"`, `data-ar-download="<id mesure>"`) que le
  bootstrap remplit au chargement. L'estimation du dialogue
  (`estimate_export_sizes`) en tient compte : total = page (rendu à
  vide, sans I/O) + données×4/3 ; les séries des spectres n'y sont pas.
- **Réimport HTML** : la lecture est refaite depuis les fichiers extraits
  avec les profils courants — le bloc `spectra` de l'export n'est jamais
  réimporté. `MainWindow._refresh_factory()` reconstruit la factory à
  chaque ouverture en matérialisant les définitions embarquées dans
  `panel.read_profiles` (valeur = texte YAML avec racine `profile:`) ; une
  valeur égale à sa clé reste l'ancien registre clé→clé.
- **i18n — deux pièges costs que l'i18n a révélés** :
  1. `path, _ = QFileDialog...` dans une fonction qui appelle aussi la
     traduction `_()` : l'assignation fait de `_` une variable locale
     (UnboundLocalError à l'appel). Les variables jetables s'appellent
     `_filter`, jamais `_` (test AST de garde : `test_i18n.py`).
  2. Les clés de recherche JS (`_JS_LABEL_KEYS` dans `html_export.py`, et
     les appels `L("...")` du bootstrap) restent en **littéraux français
     bruts** : jamais enveloppés par `_()`, sinon `window.AR_LABELS` perd
     ses clés et les labels des axes/cases à cocher ne se traduisent plus.
  Vérifier un export après toute modification : générer le document dans
  les deux langues, `node --check` sur le script bootstrap, et contrôler
  les `<h2>` et le sommaire.
