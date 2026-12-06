# ArtworkReport

Logiciel Python multiplateforme (Windows, Linux, macOS) de documentation,
archivage et publication en science ouverte des analyses scientifiques
réalisées sur des œuvres d'art. Il permet la création d'un export HTML contenant toutes les
analyses réalisées, les commentaires associés et des vues de détail si besoin.
Pour le moment, la visualisation des analyses ne concerne que certaines techniques
1D (XRF, Raman, absorption optique, XRD, etc.).
Les compositions chimiques ne sont pas encore prises en charge.

Le logiciel ne fait aucun traitement scientifique : il centralise, organise,
visualise et publie des mesures réalisées et traitées avec d'autres
logiciels.
- **Base JSON par objet** : chaque objet est matérialisé par un fichier JSON, lisible par un humain,
  indépendant du logiciel.

- **Fichiers intacts** : les fichiers scientifiques et les images restent dans leurs
  répertoires d'origine, jamais déplacés ni modifiés. Les fichiers sont liés par leur chemin
  relatif ; un fichier d'ancrage est placé dans les répertoires de mesure, permettant la
  relocalisation après renommage ou déplacement des dossiers (ou du fichier JSON).

- **Objets et zones** : intègre une photographie de l'objet avec zoom/déplacement,
  délimitation manuelle de zones (polygones, rectangles ou points) dans l'interface
  graphique, identifiants de zones permanents indépendants des noms, classification libre en
  groupes et sous-groupes, commentaires libres.

- **Mesures** : les mesures sont attachées à des zones.
  Une option existe pour associer automatiquement des mesures à une zone
  (correspondance noms de fichiers ↔ noms de zones et noms alternatifs de zones).
  Quand la mesure est de la forme XXX-AY où Y est un chiffre, elle est rattachée à la zone XXX-A (par exemple Vert_C2 est rattaché à la zone Vert_C).
  Il est aussi possible d'importer manuellement une mesure dans une zone ; la reconnaissance du
  type de mesure est effectuée via des profils YAML (voir plus bas).
  Pour chaque famille de mesure, deux statuts existent : brut et traité.

- **Profils de lecture** : actuellement les formats CSV, TXT, MCA, textuels et XRDML
  (diffractométrie PANalytical) sont pris en charge, interprétés via des profils YAML déclaratifs
  (encodages, séparateurs, décimales, métadonnées, grandeurs et unités),
  sans modifier le code Python. Cela permet d'adapter les profils de lecture à chaque fichier.

- **Export HTML interactif autonome** : un fichier
  `.html` unique autoportant (ou avec un dossier `pieces/` à côté) incluant la photo et les zones définies.
  Les mesures compatibles sont affichées avec Plotly via le même afficheur que celui du programme principal.
  Sont exportés les tableaux, photos des zones et mesures. Le HTML permet le téléchargement des
  fichiers de données d'origine — consultable dans un navigateur sans
  installation, sans serveur ni connexion Internet.
  Le réimport de ce fichier HTML est possible (voir plus bas).

## Installation, tests et lancement

Python ≥ 3.10 est requis.

```bash
# Installation avec l'interface graphique
pip install -e .[gui]

# Installation avec en plus les outils de développement (tests)
pip install -e .[dev,gui]

# Lancer la suite de tests
python -m pytest tests -q

# Lancer l'interface graphique
artworkreport-gui
# ou
python -m artworkreport.gui.main_window
```

## L'interface graphique en bref

L'écran est composé de **fenêtres ancrables** que l'on arrange librement :
Liste objet (arbre des zones), Visuel du panneau (photo), Zone d'analyse,
Mesure, et une fenêtre d'analyse par technique (XRF, OAS, Raman, XRD).
Chaque fenêtre peut être déplacée, dockée à la fenêtre principale, regroupée
en onglets ou détachée en fenêtre flottante. La disposition est mémorisée
d'une session à l'autre ; **Affichage → « Rétablir la disposition par
défaut »** remet l'agencement d'usine.

Chaque barre de titre porte des boutons dédiés :

- **🔒 Verrouiller** : fige la fenêtre dans sa position actuelle — impossible
  de la déplacer par erreur ; re-cliquer déverrouille.
- **⚓ Indocable** : détache la fenêtre si besoin et lui interdit tout
  re-ancrage à la fenêtre principale, pour la poser librement au-dessus
  d'elle ; aucune zone d'ancrage n'apparaît au glissement. Re-cliquer
  réautorise l'ancrage.
- **⧉ Détacher / ré-ancrer** et **✕ Fermer** (réaffichage via le menu
  Affichage).

L'interface est bilingue français / anglais : langue détectée au démarrage
(locale du système), choix manuel persistant dans **Affichage → Langue**.

## Utilisation de base

1. **Créer un objet et importer la photo** — Fichier → « Nouveau panneau… »
   choisit un dossier de travail ; la photographie de l'œuvre est référencée
   (jamais copiée ni modifiée) et affichée avec zoom et déplacement.
2. **Délimiter des zones d'analyse** — menu Zone : polygone sommet par
   sommet, rectangle au cliquer-glisser ou zone-point. Les contours se
   retouchent par poignées, la visibilité se pilote par les cases de l'arbre
   (Liste objet). Chaque zone porte un nom, un groupe (ex. la couleur), un
   sous-groupe, un commentaire et des **noms alternatifs**.
3. **Nommer intelligemment** — les noms alternatifs d'une zone permettent
   l'association automatique de tous les fichiers dont le nom mentionne
   l'un d'eux (prioritaires sur les noms de zones) : utile quand les
   fichiers proviennent de plusieurs instruments avec des conventions de
   nommage différentes, sans renommer ni les fichiers ni les zones.
4. **Importer les mesures par lot** — Outils → « Importer les données par
   type… » : on déclare un ou plusieurs dossiers par bloc instrumental
   (Raman brut, OAS brut — TVIS et TNIR dans le même dossier —, XRF, XRD,
   archives…). Seuls les fichiers dont le nom correspond à une zone déjà
   identifiée (ou à un de ses noms alternatifs) sont attachés ; le
   compte-rendu est court : imports, ambiguïtés, formats non reconnus. Un
   fichier déjà présent (même SHA-256) n'est jamais réimporté.
5. **Localiser les mesures sur la photo** — chaque mesure peut recevoir un
   point de localisation (nom + position en pixels) : le point apparaît sous
   sa zone dans l'arbre, se sélectionne au clic sur la photo et pilote
   l'affichage de la courbe.
6. **Inspecter** — double-clic sur une mesure : le **lecteur de spectre**
   (fenêtre indépendante) trace la courbe. Chaque zone et chaque mesure
   peuvent porter des **images libres** (MEB, détail, carte XRF…) avec
   libellé et visionneuse zoom/pan/rotation.
7. **Exporter le rapport HTML** — Fichier → « Exporter le rapport HTML… »
   produit le rapport autonome décrit plus bas. À la fin de l'export,
   l'**empreinte SHA-256 du fichier `.html`** est affichée dans un champ
   copiable : distribuez-la avec le rapport pour que le destinataire puisse
   vérifier que le fichier n'a pas été modifié entre l'export et la
   diffusion (le dossier `pieces/` séparé n'est pas couvert). Les
   modifications non enregistrées sont signalées à la fermeture de
   l'application.

## Plusieurs objets en parallèle et réimport du HTML

Plusieurs objets peuvent être ouverts en même temps, et un rapport HTML
exporté peut redevenir un objet de travail :

- **Liste objet** : chaque objet ouvert apparaît comme une racine
  « Objet : nom » portant ses groupes, zones et points ; les cases à cocher
  de chaque branche pilotent la visibilité de son seul objet.
- **Fenêtre de vue par objet** : la fenêtre où apparaît l'image d'un objet
  porte le nom de l'objet ; les vues sont groupées en onglets par défaut,
  détachables ensuite comme n'importe quelle fenêtre ancrable.
- **Objet actif** : la dernière interaction (arbre, photo, courbe) pilote
  « Zone d'analyse », « Mesure », les menus, l'export et l'import HTML, et
  les fenêtres d'analyse.
- **Fenêtres d'analyse multi-objets** : elles agrègent les mesures de tous
  les objets ouverts dont une zone adaptée est cochée (libellés préfixés
  par le nom de l'objet).
- **Session** : tous les objets ouverts (et l'objet actif) sont rouverts
  silencieusement au lancement suivant, disposition des fenêtres comprise.

### Importer un rapport HTML

Menu **Fichier → « Importer un rapport HTML… »** : un rapport exporté
devient à nouveau un objet de travail, **ajouté aux objets déjà ouverts**
(il devient l'objet actif). L'application vérifie le format et la version du
fichier, reconstruit l'objet complet (identifiants permanents, zones,
mesures, points, commentaires) et extrait les fichiers embarqués — photo,
fichiers de mesures, images — dans un dossier de données choisi à l'import,
chacun vérifié par son SHA-256. Les profils de lecture non natifs embarqués
sont matérialisés à côté des données et relisent les spectres exactement
comme à l'export. Les éléments non embarqués (export sans pièces jointes ou
sans images) restent à relocaliser, signalés explicitement, jamais rattachés
en silence. Si une base du même objet existe déjà à l'emplacement choisi, le
remplacement est demandé (l'ancienne version est conservée en `.bak`).

C'est aussi le moyen de transmettre un objet complet : celui qui reçoit le
fichier HTML (et son dossier `pieces/` le cas échéant) retrouve un objet de
travail sans aucune configuration.

## Les YAML : profils de lecture et fenêtres d'analyse

Deux familles de fichiers YAML déclaratifs étendent le logiciel sans
toucher au code : les **profils de lecture** (racine `profile:`) et les
**familles d'analyse** (racine `analysis:`). Ils se posent dans un dossier
de profils utilisateur ; toute définition utilisée est embarquée dans la
base de l'objet (et dans l'export HTML), si bien qu'un objet rouvert ou
importé ailleurs relit ses données sans aucune configuration.

### YAML de lecture des mesures

Un profil de lecture décrit comment interpréter un fichier de mesures :
règles de reconnaissance, encodage, séparateur, décimales, métadonnées,
grandeurs et unités, statut (brut / traité). Les profils embarqués couvrent
le XRF brut (MCA) et traité, le Raman brut et traité, l'OAS brut (TVIS et
TNIR) et traité, le XRDML PANalytical (XRD) et les archives génériques.
Pour un nouveau format, un YAML suffit :

```yaml
profile:
  id: mon_format_csv
  version: "1.0"
  recognition:
    extension: [".csv"]
    filename_contains_any: ["TVIS"]
  data:
    separator: ";"
    decimal: ","
    header_lines: 2
  quantities:
    x: {kind: wavelength, unit: nm}
    y: {kind: absorbance, unit: au}
  representation: spectrum
  status: raw
  import:
    key: oas_raw
    label: "OAS brut (mon format)"
    analysis: oas
```

La section facultative `import:` rattache le profil à un bloc de l'import
par type (`key`, `label`) et à une famille d'analyse (`analysis:`), donc à
une fenêtre d'analyse. La section facultative `fields:` relie des
métadonnées lues dans le fichier aux champs propres de la mesure
(λ d'excitation Raman, λ du tube XRD…) :

```yaml
profile:
  id: raman_raw
  # …
  fields:
    excitation_nm:
      keys: [excitation, excitation_nm]   # facultatif : auto-lecture d'en-tête
      default: 532
```

**Archiver sans lire : le lecteur « archive ».** Un profil déclarant
`data: {reader: archive}` rattache le fichier comme mesure (SHA-256,
export, réimport) **sans jamais lire son contenu** : aucune courbe, aucune
fenêtre d'analyse. C'est le moyen d'archiver des formats que le logiciel ne
sait pas lire (HDF5, formats propriétaires…) : le fichier est référencé,
exporté et téléchargeable depuis le rapport, mais son contenu reste hors de
portée du logiciel. La reconnaissance du fichier est définie dans le YAML
(extension, motif de nom de fichier…) ; un profil sans critère de
reconnaissance est ignoré, afin de ne jamais capter les fichiers d'un autre
profil. Un profil natif `archive_generic` est fourni pour l'extension
`.arch` ; pour un autre format, copiez et adaptez ce modèle :

```yaml
profile:
  id: archive_h5
  version: "1.0"
  recognition:
    extension: [.h5, .hdf5]        # ou filename_contains_any: [NEUTRON], etc.
  data:
    reader: archive
  representation: file
  status: raw
  import:
    key: archive_h5
    label: "Archive HDF5"
```

**Quand un profil change, les mesures suivent** : l'affichage relit
toujours les fichiers avec le profil courant (grandeurs, unités, statut
brut/traité…), même pour les mesures déjà enregistrées ; l'adaptation est
tracée dans le journal de l'objet. La fenêtre « Mesure » (onglet
« Profil ») permet aussi de réassigner une mesure à un autre profil :
le fichier est relu, le type, les grandeurs et le statut suivent le nouveau
profil, le point, le nom et le commentaire sont conservés, et le fichier
d'origine n'est jamais modifié.

### YAML des fenêtres d'analyse

Chaque fenêtre d'analyse (XRF, OAS, Raman, XRD) est pilotée par une
**famille d'analyse** déclarative, racine `analysis:` : identifiant,
libellés, modes d'axes disponibles, valeurs par défaut et options. Exemple
de la famille OAS embarquée :

```yaml
analysis:
  id: oas
  label: "Analyse OAS"
  section_label: "Spectres optiques (OAS)"
  order: 3
  x_modes: [nm, cm^-1, eV]
  y_modes: [absorbance, transmittance]
  default: {x: nm, y: absorbance}
  features:
    rainbow: true
```

**Conditions de création** : une fenêtre d'analyse apparaît au menu
Affichage dès qu'un objet utilise un profil de lecture rattaché à la
famille (`analysis: <id>` dans la section `import:` du profil). Il suffit
donc de déposer un YAML `analysis:` dans un dossier de profils et un profil
de lecture qui s'y réfère — aucune ligne de code pour une nouvelle technique
d'affichage classique.

**Limites** : les modes d'axes (`x_modes`, `y_modes`) sont choisis parmi
les conversions que le moteur d'affichage partagé sait déjà calculer
(nm, cm⁻¹, eV, canal, 2θ, d, absorbance, transmittance…) ; une conversion
physique nouvelle exige une évolution du code. De même les options
(`features`) — arc-en-ciel des couleurs absorbées, λ par mesure, axe canal,
groupes de λ — forment un catalogue figé : un YAML ne peut en inventer de
nouvelles, seulement activer celles qui existent. Les familles non natives
utilisées voyagent avec l'export HTML et sont matérialisées à l'import,
comme les profils.

## Export HTML autonome

Un **seul fichier `.html` autoportant**, à ouvrir dans n'importe quel
navigateur, sans installation, sans serveur ni connexion Internet (plotly.js
est embarqué). Il contient :

- un **sommaire** fixe en haut de page (Visualisation, Zones, Mesures,
  Photos des zones et mesures) ;
- la **visualisation** : photo de l'objet à gauche, spectres à droite
  (onglets XRF / OAS / Raman / XRD) avec les mêmes contrôles que les
  fenêtres d'analyse ; les **zones cliquables** sont dessinées sur leur
  seule photo, cercles et traits gardant une taille apparente constante
  quelle que soit la résolution de la photo ;
- l'**arbre des zones** : cocher ou décocher filtre les courbes affichées ;
  cliquer une zone sur la photo la met en évidence ;
- les **mesures** regroupées par statut (traitées avant brutes), chaque
  fichier source étant téléchargeable individuellement ou par lots :
  boutons « Télécharger par zone (zip) » et « Télécharger par type (zip) »
  (archives assemblées dans le navigateur, sans serveur) ;
- les photos des zones et des mesures et toutes les pièces jointes,
  référencées avec le SHA-256 du fichier d'origine.

Le **dialogue d'export** permet de choisir séparément le sort des images et
des fichiers de mesures : embarqués dans la page (base64), mis dans le
dossier `pieces/` à côté du fichier HTML, ou références seules. Un export
sans base64 divise environ par deux la taille du HTML, utile quand le
volume de mesures devient important (un export monolithique reste lisible
jusqu'à quelques centaines de spectres). Les données embarquées ne figurent
qu'une seule fois dans le fichier ; deux blocs JSON (`ar-manifest`,
`ar-data`) décrivent l'export et l'objet complet : le rapport reste une
source de données structurée, indépendante du logiciel, réimportable telle
quelle.


## Création du code

Le code de ce dépôt a été écrit avec l'assistance d'un modèle de langage,
**GLM 5.3 Flash** de Z.ai, servi via la plateforme Mistral AI (assistant de
code Vibe), à partir des besoins, des données d'exemple et des corrections
décrits par le propriétaire du dépôt.

- **Licence du modèle** : GLM 5.3 Flash est un modèle tiers dont les poids
  sont publiés sous licence **MIT** (Z.ai — Copyright (c) 2026 Z.ai). Il est
  servi sans modification par Mistral AI, dont l'utilisation relève des
  conditions de la plateforme (https://mistral.ai/terms).
- **Coût** : développement réalisé pour un coût API équivalent d'environ
  **17 € + 5 €** (toutes versions confondues).
- **Rôle du propriétaire du dépôt** : chaque fonctionnalité est spécifiée,
  testée et validée par le propriétaire sur ses propres données (essais de
  laboratoire réels) avant d'être fusionnée ; les jeux de tests automatisés
  (`tests/`) valident la logique du code à chaque évolution.
- Les fichiers scientifiques restent la propriété et la responsabilité de
  leurs auteurs : le logiciel et son assistant n'y touchent jamais (lecture
  seule, fichiers jamais déplacés ni modifiés).

## Licences

ArtworkReport est distribué sous licence **GNU GPL v3**
([LICENSE](LICENSE)).

Cette licence ne concerne que le logiciel. Les fichiers scientifiques
référencés par une base de données restent la propriété de leurs auteurs :
le logiciel ne fait que les lire (jamais les modifier), et l'export HTML
publié avec peut être placé par son auteur sous la licence de son choix.

L'application fait appel aux bibliothèques suivantes, citées conformément
aux conditions de redistribution :

- **Qt / PySide6** — interface graphique : licence **LGPL-3.0** (utilisée
  sous forme non modifiée, chargée dynamiquement ; remplaçable à volonté, cf.
  [qt.io/licensing](https://www.qt.io/licensing/)).
- **PyYAML** — lecture des profils YAML : licence MIT.
- **jsonschema** (et ses dépendances) — validation de la base JSON : licences
  MIT et apparentées.
- **plotly** (export HTML interactif) : licence MIT.
