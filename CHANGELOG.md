# Changelog

Les notes de chaque release servent de description à la release GitHub
correspondante (tag annoté + section ci-dessous).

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
  mesure à un autre profil (relecture du fichier ; le point, le nom et le
  commentaire sont conservés, le fichier d'origine n'est jamais modifié).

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
- Coût de développement : **17 € de crédit API au total** (toutes versions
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
  (boutons « + » / « − » / « Ajuster la vue », raccourcis
  Ctrl++ / Ctrl+− / Ctrl+0).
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
  plus une géométrie divergente de la base — chaque relâchement de
  poignée applique la géométrie, l'affichage et la base restent toujours
  en accord ; un sommet supprimé ou inséré au clic droit ne revient plus
  avec Échap.

### Divers

- Coût de développement : **17 € de crédit API au total** (toutes
  versions confondues, assistant GLM 5.3 Flash via la plateforme
  Mistral AI).
- 197 tests automatisés. Python ≥ 3.10 —
  `pip install -e .[dev,gui]`.
