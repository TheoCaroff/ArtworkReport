# ArtworkReport

Logiciel Python multiplateforme (Windows, Linux, macOS) de documentation,
archivage et publication en science ouverte des analyses scientifiques
réalisées sur des œuvres d'art (XRF, Raman, absorption optique, composition
chimique, etc.).

Le logiciel ne fait aucun traitement scientifique : il centralise,
organise, visualise et publie des mesures réalisées et traitées
avec d'autres logiciels.

- **Panneaux et zones** : photographies avec zoom/déplacement, délimitation
  manuelle de zones (polygones, rectangles ou points) dans l'interface
  graphique, identifiants permanents indépendants des noms, groupes et
  sous-groupes, commentaires libres.
- **Mesures** : association automatique (correspondance noms de fichiers ↔
  noms de zones et noms alternatifs de zones, points numérotés comme
  `Vert_C2` rattachés à la zone `Vert_C` faute de zone dédiée) avec
  correction manuelle, import par lot (par type d'instrument), métadonnées,
  statut (brut / traité / interprété) et relations brut → traité.
- **Fichiers intacts** : les fichiers scientifiques restent dans leurs
  répertoires d'origine, jamais déplacés ni modifiés ; référencement
  résilient (chemin relatif + fichier d'ancrage + SHA-256) et
  relocalisation après renommage ou déplacement des dossiers.
- **Profils de lecture** : formats CSV, TXT, MCA, textuels et XRDML
  (diffractométrie PANalytical) interprétés via des profils YAML déclaratifs
  (encodages, séparateurs, décimales, métadonnées, grandeurs et unités),
  sans modifier le code Python.
- **Base JSON par panneau** : lisible par un humain, indépendante du
  logiciel, sauvegarde atomique.
- **Export HTML interactif autonome** (finalité principale, livré en v1.0) :
  un fichier `.html` unique autoportant — photo + zones cliquables, spectres
  Plotly intégrés, tableaux, photos des zones et mesures, téléchargement des
  fichiers de données d'origine (fichiers isolés ou archives zip) —
  consultable dans un navigateur sans installation, sans serveur ni connexion
  Internet.

## Installation

Python ≥ 3.10 requis.

```bash
pip install -e .[dev,gui]
python -m pytest tests -q
```

## Garanties

- les fichiers scientifiques sont toujours ouverts en lecture seule, jamais
  déplacés, copiés ni modifiés pendant l'utilisation ;
- toute référence de fichier est confirmée par SHA-256 ; un fichier modifié
  est signalé (`resolve_state: "changed"`) et jamais réattaché en silence ;
- les dossiers de mesures renommés ou déplacés sont retrouvés via les
  fichiers anchor qui voyagent avec eux ;
- la base JSON est lisible par un humain, versionnée (`schema_version`),
  validée par schéma, écrite de façon atomique avec une sauvegarde `.bak`.

## Interface graphique

L'application se lance par la commande `artworkreport-gui` (ou
`python -m artworkreport.gui.main_window`).


Coquille graphique : création/ouverture/enregistrement d'un panneau,
visionneuse photo avec zoom/pan, tracé de zones (polygone ou point,
coordonnées en pixels d'image), arbre des groupes (avec racine « Objet »
et coche globale), propriétés et mesures par zone, assistant de
relocalisation, champ commentaire par mesure, retouche des contours
(poignées), masquage des zones et des points, suppression d'une zone
(menu Zone, confirmée, avec ses mesures) et menu Affichage pour afficher/
masquer les fenêtres ancrables (Liste objet, Visuel du panneau, Zone d'analyse,
Mesure) et les arrimer toutes à la fenêtre. Cliquer une zone directement
sur la photo la sélectionne (arbre + propriétés + surlignage). Chaque
mesure peut recevoir **un point de localisation** (nom + position en
pixels d'image) affiché en vert sur la photo et listé sous sa zone dans
l'arbre ; un double-clic sur une mesure ouvre le **lecteur de spectre**
(fenêtre indépendante, tracé effectué avec le même service de lecture que
l'export HTML). Au lancement, la disposition par défaut donne
1/6 de la largeur à la Liste objet, 4/6 à la photo et 1/6 à la colonne droite
(Zone d'analyse + Mesure).

Dans l'interface : Outils → « Importer les données par type… » pour déclarer un ou plusieurs dossiers par bloc (Raman brut, OAS brut, …)
et importer d'un coup les fichiers des zones déjà identifiées. La ligne
« OAS brut » couvre à elle seule TVIS et TNIR (même dossier obligatoire).

Menu **Fichier → « Exporter le rapport HTML… »** : génère le rapport
autonome décrit dans la section suivante. Menu **Fichier → « Importer
un rapport HTML… »** : reconstruit un objet exploitable depuis un
rapport exporté (voir « Réimport du rapport HTML ») ; l'objet importé
**s'ajoute aux objets déjà ouverts** et devient l'objet actif.

## Objets multiples (v1.2)

Plusieurs objets peuvent être ouverts en même temps :

- **Liste objet** : chaque objet ouvert apparaît comme une racine
  « Objet : nom » portant ses groupes, zones et points ; les cases à
  cocher de chaque branche pilotent la visibilité de son seul objet.
- **Fenêtre de vue par objet** : la fenêtre où apparaît l'image d'un
  objet porte **le nom de l'objet** ; à l'ouverture d'un nouvel objet,
  sa vue est **groupée en onglet** avec la fenêtre de vue déjà ouverte
  (détachable ensuite comme n'importe quelle fenêtre ancrable).
- **Objet actif** : l'objet sélectionné dans la liste (ou dont une
  zone/mesure est sélectionnée, ou dont une courbe est cliquée) est
  l'objet actif ; les fenêtres « Zone d'analyse » et « Mesure », les
  menus Zone/Outils, l'export HTML et les fenêtres d'analyse
  s'appliquent à lui. **L'import HTML concerne l'objet actif.**
- **Session** : tous les objets ouverts sont rouverts au lancement
  suivant, l'objet actif retrouvant sa place.

C'est le premier pas de la gestion multi-panneau : la superposition de
courbes venant d'objets différents dans une même fenêtre d'analyse est
prévue ensuite.

## Session (v1.1)

- **Dernier objet rouvert automatiquement** : à l'ouverture, le programme
  recharge silencieusement le dernier objet étudié ; sans session (premier
  lancement, fichier déplacé ou supprimé) la fenêtre démarre vide, sans
  erreur. Depuis la v1.2, **tous les objets ouverts au moment de la
  fermeture** sont rouverts (pas seulement le dernier), avec leur objet
  actif.
- **Disposition des fenêtres mémorisée** : l'arrangement des fenêtres
  ancrables est sauvegardé à la fermeture et restauré au lancement suivant ;
  **Affichage → « Rétablir la disposition par défaut »** remet l'agencement
  d'usine (1/6 – 4/6 – 1/6, colonne droite 7:4).
- Ces réglages vivent dans `session.json` (répertoire de configuration
  utilisateur, à côté de `settings.json`).

## Export HTML autonome

Un **seul fichier `.html` autoportant**, à ouvrir dans n'importe quel
navigateur, sans installation, sans serveur ni connexion Internet
(plotly.js est embarqué). Il contient :

- un **sommaire** fixe en haut de page (Visualisation, Zones, Mesures,
  Photos des zones et mesures — ce dernier n'apparaît que si de telles
  photos existent) ;
- la **visualisation** : photo du panneau à gauche, spectres à droite
  (onglets XRF / OAS / Raman / XRD) avec les mêmes contrôles que les fenêtres
  d'analyse, rendus par le moteur partagé `artworkreport_spectra.js` ;
  les **zones cliquables** sont dessinées sur leur seule photo, cercles
  et traits gardant une taille apparente constante quelle que soit la
  résolution de la photo (les points de mesure n'y figurent pas) ;
- l'**arbre des zones** : cocher ou décocher filtre les courbes affichées ;
  cliquer une zone sur la photo la met en évidence ;
- les **mesures** regroupées par statut (traitées avant brutes), chaque
  fichier source étant téléchargeable individuellement ou par lots :
  boutons **« Télécharger par zone (zip) »** et **« Télécharger par type
  (zip) »** (archives assemblées dans le navigateur, sans serveur) ;
- les **photos des zones et mesures** et toutes les **pièces jointes**
  (fichiers de données d'origine) embarquées en base64, référencées avec
  le SHA-256 du fichier d'origine.

Le **dialogue d'export** permet de choisir le sort des fichiers, photos
et pièces jointes séparément : embarqués dans la page (base64), **mis
dans le dossier séparé `pieces/`** à côté du fichier HTML — images et
fichiers de mesures partagent alors le **même dossier** — ou
références seules. Le réimport relit aussi bien les fichiers embarqués
que le dossier `pieces/` (SHA-256 vérifiés dans les deux cas). Une
export sans base64 divise environ par deux la taille du HTML, utile
quand le volume de mesures devient important (un export monolithique
reste lisible jusqu'à quelques centaines de spectres).

Deux blocs JSON embarqués (`ar-manifest`, `ar-data`) décrivent l'export et
le panneau complet : le fichier exporté reste une source de données
structurée, indépendante du logiciel, exploitable pour un réimport
ultérieur. Les définitions des profils de lecture non natifs utilisés
par le panneau sont également embarquées, afin qu'un import sur une
autre machine relise les données exactement comme cet export. Les
données embarquées (photo, fichiers, images) ne figurent **qu'une
seule fois** dans le fichier, dans le bloc `ar-data` : le JavaScript
de la page alimente les images et les liens de téléchargement à
l'affichage, ce qui divise d'un tiers la taille du rapport.

## Réimport du rapport HTML

Menu **Fichier → « Importer un rapport HTML… »** : un export HTML
redevient un objet de travail. L'application vérifie le format et la
version du fichier, reconstruit le panneau complet (identifiants
permanents, zones, mesures, points, commentaires) et extrait les
fichiers embarqués — photo du panneau, fichiers de mesures, images des
zones et mesures — dans un **dossier de données choisi à l'import**,
chacun étant vérifié par son SHA-256. Les profils de lecture embarqués
sont matérialisés à côté des données et relisent les spectres
exactement comme à l'export. Les éléments non embarqués (export fait
sans pièces jointes ou sans images) restent à relocaliser, signalés
explicitement, jamais rattachés en silence. Si une base du même objet
existe déjà à l'emplacement choisi, le remplacement est demandé
(l'ancienne version est conservée en `.bak`).

## Fenêtres d'analyse (XRF / OAS / Raman / XRD)

Des fenêtres flottantes, **cachées au démarrage** et débrayables depuis
le menu Affichage (« Analyse XRF », « Analyse OAS », « Analyse Raman »,
« Analyse XRD ») :
elles peuvent être ancrées à la fenêtre principale par simple glissement.
Elles tracent en Plotly (rendu local, aucune connexion Internet) les
données de la photo affichée pour leur type d'analyse :

Chaque fenêtre est pilotée par une **famille d'analyse déclarative**
(`analyses/*.analysis.yaml` embarquées pour XRF, OAS, Raman et XRD) : axes
proposés, modes d'ordonnée, valeurs par défaut et options (arc-en-ciel,
λ par mesure, axe canal). Une nouvelle méthode de mesure s'ajoute par un
simple fichier YAML de famille + les profils de lecture qui s'y rattachent
(`import.analysis:`) — du code n'est nécessaire que pour une transformation
d'affichage physiquement nouvelle (ex. l'axe d en diffraction). Les
familles non natives voyagent avec l'export HTML et sont matérialisées à
l'import, comme les profils : les fenêtres d'analyse se reconstruisent à
l'identique sur une autre machine.

**Famille XRD** (diffraction des rayons X) : profil `XRD_pan` pour les
fichiers XRDML PANalytical — le tube (λ Kα1 en Å et matériau de l'anode,
ex. Cu) est lu dans le fichier et porté par chaque mesure (éditable dans
la fenêtre « Mesure ») ; les scans répétés d'un même fichier sont
moyennés (le compte de répétitions est conservé). L'axe s'affiche en
**2θ (deg)** ou en **d (Å)** (Bragg : d = λ / (2 sin θ)) : en d, tous les
diffractogrammes sont superposables quelle que soit la λ ; en 2θ, un
sélecteur de groupes de λ (celles effectivement présentes dans les
fichiers) n'affiche que les diffractogrammes réalisés avec le même tube —
mêmes commandes dans l'export HTML. Sans λ connue, la vue en d est
masquée (jamais devinée) et la série n'appartient à aucun groupe 2θ.

L'affichage suit simplement **les cases à cocher de la fenêtre
« Liste objet »** :

- **zone cochée** : TOUTES ses mesures du type de la fenêtre sont
  affichées, avec ou sans point de localisation ;
- **case du point décochée** (sur la ligne d'un point dans l'arbre) : la
  mesure rattachée à ce point est retirée du tracé, la zone reste cochée ;
- **zone décochée** : toutes ses mesures disparaissent des fenêtres
  d'analyse.

**Clic sur une courbe** : cliquer une courbe dans le graphique sélectionne
la mesure correspondante dans « Zone d'analyse » et « Mesure » (onglet
« Point & commentaire »), sélectionne sa zone dans l'arbre (l'entrée du
point si un point est placé, sinon la zone) et surligne la zone sur la
photo — exactement comme un clic sur le point dans le visuel.

Chaque fenêtre embarque : la bascule **données brutes / données traitées**,
les **modes de normalisation** (aire totale, soustraction du minimum,
maximum = 1, minimum soustrait puis maximum = 1) avec **bornes de
normalisation** sur l'axe X, et les unités
propres à chaque technique :

- **OAS** : absorbance vs nm par défaut ; boutons Transmittance, cm⁻¹ et
  eV ; en cm⁻¹ ou eV une **double échelle en nm** apparaît en haut du
  graphique ; une case « Couleurs absorbées » superpose l'arc-en-ciel
  (350–850 nm) au bord supérieur de la figure, recalculé au zoom ;
- **Raman** : décalage Raman (cm⁻¹) par défaut ; bouton nm ; la longueur
  d'onde d'excitation se **règle mesure par mesure** dans la fenêtre
  « Mesure » (champ « λ d'excitation », 532 nm par défaut déclaré dans
  les profils YAML `raman_raw`/`raman_processed`, section `fields:`) ;
- **XRF** : intensité vs keV ; bouton Canal (reconstruction depuis la
  calibration des fichiers MCA ; grisé si elle est indisponible).

Les unités indisponibles pour les données affichées sont automatiquement
grisées (par exemple cm⁻¹/eV sans axe en longueur d'onde, absorbance sur
des comptages bruts, canal sans calibration).

## Socle d'affichage partagé (Plotly)

La couche `artworkreport.plots` prépare les données des fenêtres d'analyse
et de l'export HTML (`payload` construit sur le même service de lecture que
le lecteur de spectre) et embarque un moteur d'affichage JavaScript partagé
(`artworkreport_spectra.js`, basé sur plotly.js — licence MIT — fourni en
local par le paquet plotly, aucune connexion Internet). Le JavaScript
effectue toutes les transformations d'affichage (unités nm/cm⁻¹/eV,
absorbance/transmittance, normalisation et bornes, échelle nm en haut,
arc-en-ciel des couleurs absorbées) : les fenêtres flottantes (XRF, OAS,
Raman) et l'export HTML autonome afficheront exactement les mêmes courbes
à partir des mêmes fichiers.

## Types de données instrumentales

Les blocs proposés sont **déclarés par les profils de lecture** : chaque
profil YAML porte une section facultative `import:` (clé, libellé et
famille d'analyse `xrf`/`oas`/`raman`) ; les profils partageant une même
clé partagent une ligne, et un profil sans section crée la sienne (clé =
`id`). Les profils embarqués couvrent Raman brut, Raman traité verre,
Raman traité altération, OAS brut (une seule ligne, couvrant TVIS et
TNIR), OAS traité (_joint), XRF brut 20/50 keV, XRF traité 20/50 keV et
`XRD_pan` (diffractogrammes XRDML PANalytical). Des champs libres (noms
de types à la carte) restent ajoutables à la demande.

Dans l'interface (Outils → « Importer les données par type… ») chaque bloc
déclare un ou plusieurs dossiers facultatifs ; l'import automatique n'attache
que les fichiers dont le nom correspond à une zone déjà identifiée, met leur
attribut `type` au bloc concerné (dans le bloc « OAS brut », le type
suit le profil détecté : TVIS, TNIR ou fichier joint), ne réimporte jamais un
fichier déjà présent (SHA-256). Le compte-rendu reste court : seuls les
types dont un dossier a été rempli apparaissent, avec le nombre de mesures
importées ; seuls les noms ambigus et les formats non reconnus sont listés
(un fichier reconnu dont le nom ne correspond à aucune zone est simplement
ignoré). Les fenêtres d'analyse reçoivent chaque famille selon le champ
`analysis` (XRF, OAS, Raman) ; un bloc sans famille n'a pas de courbe.

## Zones : retouche et visibilité

- **Tracé** : Zone → « Nouvelle zone (polygone)… » (clic sommet par sommet,
  double-clic ou Entrée pour terminer), « Nouvelle zone (rectangle)… »
  (cliquer-glisser, le rectangle devient une zone polygonale à 4 sommets
  éditable comme les autres) ou « Nouvelle zone (point)… ».
- **Tailles indépendantes de la résolution** : les zones-points, les points
  de mesure, leurs étiquettes et les poignées d'édition gardent une taille
  **constante à l'écran** (en pixels écran), quelle que soit la résolution
  de la photographie et le niveau de zoom ; la zone cliquable autour des
  points et des poignées suit le même principe (~10 px écran).
- **Redimensionner** : Zone → « Redimensionner la zone sélectionnée… » ;
  des poignées rouges apparaissent sur chaque sommet (ou sur le point) :
  le **clic gauche** glisse une poignée pour déplacer un sommet, le **clic
  droit sur une poignée supprime ce sommet** (jamais en dessous d'un
  triangle), un **clic droit sur le contour entre deux sommets insère un
  nouveau sommet** à cet endroit. **Chaque relâchement de poignée applique
  la géométrie** (écrite dans la base, journalisée — pensez à enregistrer) ;
  **Échap sort du mode d'édition** en annulant seulement les retouches pas
  encore appliquées — l'affichage reste toujours en accord avec la base.
- **Masquer / afficher** : chaque ligne de l'arbre zones
  (zone, sous-groupe, groupe) porte une case à cocher ; décocher masque la
  zone sur la photo, cocher la réaffiche, les groupes propagent aux
  enfants, l'état survit au rechargement de la vue. Masquer une zone masque
  aussi ses points de mesure ; l'arbre n'affiche que les points créés par
  l'utilisateur, rangés sous leur zone. **Élément racine « Objet : nom »**
: une seule case pour afficher/masquer l'intégralité des zones du panneau
  (première étape de la gestion multi-panneaux : un panneau = une branche).
  Le groupe et la racine passent en état intermédiaire si une seule zone est
  masquée.
- **Fenêtres ancrables : verrouillage et indocable** : chaque fenêtre ancrable
  (Liste objet, Visuel du panneau, Zone d'analyse, Mesure, analyses
  XRF/OAS/Raman/XRD)
  a une barre de titre spécifique avec, à côté des boutons standards, deux
  nouvelles commandes : **🔒 verrouiller** (fige la fenêtre dans sa position
  actuelle — impossible de la déplacer par erreur; re-cliquer déverrouille) et
  **⚓ indocable** (détache la fenêtre si besoin et lui interdit tout
  re-ancrage à la fenêtre principale pour la poser librement au-dessus de
  celle-ci : aucune zone d'ancrage n'apparaît au glissement, le relâchement
  sur la fenêtre principale est ignoré ; re-cliquer réautorise l'ancrage —
  ou utilise ⧉ pour la ré-ancrer). Le bouton ⧉ détache/ré-ancre,
  le bouton ✕ ferme (réafficher via le menu Affichage).
- **Fenêtre ancrable « Visuel du panneau »** : la photo n'est plus un
  widget central mais une fenêtre ancrable comme les autres (cachée depuis
  le menu Affichage si besoin, réaffichable, arrimable par glissement).
  Disposition par défaut identique à l'ancienne : Liste objet à gauche, photo au
  centre, Zone d'analyse / Mesure à droite. L'imbrication des docks est
  activée : plusieurs fenêtres peuvent être posées côte à côte ; déposées
  l'une sur l'autre, elles se regroupent en onglets (comportement habituel
  des docks Qt).
- **Supprimer** : Zone → « Supprimer la zone sélectionnée… » ; la zone et
  toutes ses mesures sont retirées après confirmation, l'action est
  journalisée (pensez à enregistrer).
- **Sélection au clic** : cliquer une zone sur la photo la sélectionne
  partout (arbre, propriétés, surlignage rouge).
- **Noms alternatifs** : dans la fenêtre « Zone d'analyse », une liste de
  noms alternatifs de la zone (une chaîne par ligne) ; l'association
  automatique capte tous les fichiers qui se rapportent à l'un de ces noms,
  avec priorité sur les noms de zones (l'historique « noms matching »
  déclarés sur des mesures individuelles reste honoré).
- **Fenêtre « Zone d'analyse »** : propriétés de la zone en haut
  (identifiant, nom, groupe, sous-groupe, commentaire, noms alternatifs),
  puis deux onglets — « Mesures de la zone » (liste type · statut · fichier,
  point, état du fichier ; clic pour sélectionner une mesure, double-clic
  pour l'ouvrir dans le lecteur de spectre, bouton « Ajouter une mesure… »
  puis, juste en dessous, « Supprimer la mesure sélectionnée… » ;
  la case « données brutes » en fait apparaître les mesures brutes, décochée
  seules les traitées) et « Images de la zone ».
- **Fenêtre « Mesure »** (sous « Zone d'analyse ») : le commentaire de la
  mesure reste en haut, commun aux trois onglets — « Point d'analyse »
  (nom du point, λ d'excitation pour les Raman, λ du tube pour les XRD
  (lue dans le fichier, modifiable), placer/déplacer le point,
  retirer le point ; activé automatiquement dès
  qu'une mesure est sélectionnée, même si vous étiez sur l'onglet images),
  « Images de la mesure » et « Profil » — **réassignation de la mesure à
  un autre profil de lecture** : le fichier source est relu avec le
  profil choisi (type, grandeurs et statut suivent le nouveau profil,
  λ et champs déclarés réappliqués) ; le point, le nom et le commentaire
  sont conservés ; le fichier d'origine n'est jamais modifié, et le
  changement est journalisé.
- **Avertissement à la fermeture** : quitter l'application avec des
  modifications non enregistrées propose d'**enregistrer** (tous les objets
  non enregistrés le sont, un objet jamais enregistré demande son dossier),
  de **quitter sans enregistrer** ou d'**annuler** la fermeture ;
- **Édition en direct, sans bouton de sauvegarde** : les champs des fenêtres
  « Zone d'analyse » (nom, groupe, sous-groupe, commentaire, noms
  alternatifs) et « Mesure » (commentaire, nom du point, λ d'excitation)
  s'appliquent immédiatement au modèle ; tout est capté par l'enregistrement
  JSON du panneau (Ctrl+S ou Fichier > Enregistrer le panneau).
- **Point de localisation d'une mesure** : champ « Nom du point » (ex.
  `OAS_1`, `Raman_2`) + bouton « Placer le point sur la photo… » (ou menu
  Zone), puis un clic sur la photo pose le point (Échap annule). Les points
  apparaissent dans l'arbre sous leur zone (seul le nom rentré manuellement
  y est affiché, à défaut la famille instrumentale : OAS, Raman, XRF) et se
  surlignent/sélectionnent au clic sur la photo ; « Déplacer le point… » (bouton ou menu Zone)
  recentre le point en un clic ; « Retirer le point » le supprime sans
  toucher ni à la mesure ni au fichier.
- **Visibilité individuelle des points** : chaque point de mesure de l'arbre
  porte une case à cocher pour l'afficher ou le masquer sans toucher à la
  mesure (masquer la zone masque de toute façon tous ses points).
- **Lecteur de spectre** : double-clic sur une mesure (dans la fenêtre
  « Zone d'analyse » ou via l'arbre) ouvre une fenêtre indépendante (non dockée)
  affichant la courbe auto-échelle avec graduations (valeurs numériques sur
  les axes, labels et unités issus du profil), les métadonnées, et un
  message d'erreur lisible si le fichier est introuvable (relocalisation
  nécessaire). La lecture ne modifie jamais le fichier.

## Images attachées (zones et mesures)

Chaque zone et chaque mesure peut porter plusieurs images libres avec un
**libellé libre** (MEB, zoom, détail, carte XRF…) : en fluorescence X, par
exemple, une image capturée par l'appareil accompagne chaque mesure.

- **Attachement** : bloc « Images de la zone » (fenêtre « Zone d'analyse »)
  et bloc « Images de la mesure » (fenêtre « Mesure ») ; bouton
  « Ajouter des images… » (sélection multiple), le libellé tapé est appliqué
  aux images ajoutées puis modifiable par image (« Appliquer le libellé »).
- **Fichiers référencés, jamais copiés ni modifiés** : chaque image est une
  référence robuste (chemin relatif + ancre + SHA-256), comme les fichiers de
  données ; « Retirer » détache l'image de la base sans jamais supprimer le
  fichier du disque.
- **Visionneuse** : double-clic ou « Voir… » ouvre une fenêtre indépendante
  zoom/pan (molette = zoom centré sur le curseur, boutons « + » / « − »,
  raccourcis Ctrl++ / Ctrl+- / Ctrl+0, glisser = déplacer) ; le zoom manuel
  survit au redimensionnement de la fenêtre et « Ajuster la vue » remet
  l'image à sa taille ajustée, avec navigation entre les
  images (◀ Précédente / Suivante ▶), rotation de l'affichage par pas de 90°
  (« Rotation gauche/droite » — l'image suit la taille de la fenêtre, jamais
  le fichier modifié), libellé, notes et état du fichier, et
  un bouton « Ouvrir le fichier original » (visualiseur du système).
- **Import par type** : les images présentes dans les dossiers déclarés dans
  « Importer les données par type… » sont attachées automatiquement à la zone
  dont le nom (ou un nom alternatif) fait partie du nom de l'image ; déjà
  attachées (SHA-256) non re-attachées, sans zone correspondante → à associer
  manuellement.
- **Relocalisation** : les images suivent la même mécanique que les données —
  fichier déplacé → « Outils → Relocaliser » le rattache par SHA-256. Le
  dossier supplémentaire indiqué pendant une relocalisation est **mémorisé**
  dans le panneau : toutes les lectures suivantes (spectres, photos, images,
  racines de données) y cherchent aussi, y compris après un redémarrage.
  À la
  fin de la relocalisation, la photo, les zones et les points sont rechargés
  à l'écran et les nouveaux emplacements sont **enregistrés d'office** dans
  le panneau (plus besoin de refaire la relocalisation à chaque session).
  Le
  rapport est explicite, fichier par fichier : « déplacés et retrouvés »
  (avec le chemin où chacun a été retrouvé), « restés à leur place »,
  « modifiés depuis l'enrôlement » (SHA-256 différent, non ré-attachés) et
  « introuvables » (description : mesure/image/photo de la zone concernée) ;
  fichier
  modifié → signalé (⚠) sans être réattaché silencieusement.
- **Base** : le schéma passe en version 2 (champ `images` sur les zones et
  les mesures, identifiants `i-…`) ; les panneaux de la version 1 se
  chargent sans modification.

## Profils utilisateur

Ajouter un fichier YAML (champ racine `profile`) dans un dossier déclaré à
`ReaderFactory(user_profile_dirs=[...])` : reconnaissance par extension,
première ligne, tokens de nom de fichier et sonde de colonnes ; encodage,
séparateur, décimales, entêtes, métadonnées, grandeurs/unités et
représentation déclarés sans toucher au code. Chaque profil peut aussi
déclarer, dans une section facultative `import:`, le bloc d'import auquel
il se rattache (`key`, `label`, `analysis`) : les profils partageant une
même clé partagent une ligne de l'import par type, et un profil sans
section crée la sienne (clé = `id`). Les chemins restent saisis dans
l'interface et stockés dans le panneau (`instrument_roots`), jamais dans
le YAML. **La définition de tout profil utilisateur utilisé est embarquée
dans la base de l'objet à l'enrôlement** (et rafraîchie à chaque mesure) : la
réouverture d'un objet crée localement avec ce profil relit ses mesures sans
configuration supplémentaire. le YAML. Les **familles d'analyse** utilisateur se déclarent de la même
façon : un fichier YAML à racine `analysis:` (id, libellé, axes, modes,
options) posé dans l'un des mêmes dossiers ; la fenêtre d'analyse
correspondante apparaît au menu Affichage dès qu'un objet utilise un
profil rattaché à elle.

Chaque profil peut enfin déclarer une section facultative `fields:` qui
**relie les métadonnées lues dans le fichier aux champs propres de la
mesure** (λ d'excitation Raman `excitation_nm`, λ du tube XRD
`wavelength_a`, anode `tube_anode`). Pour chaque champ : une liste
`keys:` de clés de métadonnées candidates (première présente gagne,
recherche insensible à la casse) et/ou une valeur `default:` appliquée
quand aucune clé n'est présente. Formes raccourcies acceptées :
`field: [clé1, clé2]` (clés seules) et `field: valeur` (défaut seule).
Une valeur invalide est signalée dans les avertissements de lecture et
le champ garde sa valeur par défaut — jamais devinée. Exemple :

```yaml
profile:
  id: raman_raw
  # …
  fields:
    excitation_nm:
      keys: [excitation, excitation_nm]   # facultatif : auto-lecture d'en-tête
      default: 532
```

**Tableaux multi-colonnes** : dans la section `data:`, `x_column:` et
`y_column:` (numéros de colonnes **à partir de 1**) désignent quelles
colonnes alimentent X et Y — utile quand le fichier comporte une
colonne initiale inutile (`x_column: 2, y_column: 3` pour un CSV à
trois colonnes dont la première est à ignorer). Sans ces clés, les
deux premières colonnes sont utilisées (comportement historique).

**Archiver un fichier sans le lire** (`reader: archive`) : un profil
declarant `data: {reader: archive}` rattache le fichier comme mesure
(SHA-256, export, réimport) **sans jamais parser son contenu** — aucune
courbe, aucune fenêtre d'analyse. Destiné aux formats que l'application
ne sait pas lire (HDF5, formats propriétaires…). Un profil natif
**`archive_generic`** est fourni pour l'extension `.arch` (il apparaît
comme bloc « Archive (.arch) » dans l'import par type, sans famille
d'analyse) ; pour les autres formats, **c'est votre YAML qui définit la
reconnaissance**, par extension, motif de nom de fichier ou toute autre
règle (un profil sans aucun critère de reconnaissance est ignoré par la
classification, afin de ne jamais capter les fichiers d'un autre
profil). Modèle à copier et adapter dans votre dossier de profils :

```yaml
profile:
  id: archive_h5
  version: "1.0"
  recognition:
    extension: [.h5, .hdf5]   # ou filename_contains_any: [NEUTRON], etc.
  data:
    reader: archive
  representation: file
  status: raw
  import:
    key: archive_h5
    label: "Archive HDF5"
```

### Quand un profil change, les mesures suivent

L'affichage relit toujours les fichiers avec le profil **courant** : toute
modification d'un profil (grandeurs, unités, statut brut/traité…) est donc
effectivement appliquée aux courbes affichées, même pour les mesures déjà
enrôlées. À l'ouverture d'un panneau, les instantanés stockés dans la base
JSON (`status`, `quantities`) sont également remis en accord avec les
déclarations actuelles des profils (aucun fichier scientifique n'est lu ou
modifié à cette occasion ; l'adaptation est tracée dans le journal du
panneau et signalée par la barre de statut).

## À venir

Pistes déjà discutées, dans l'ordre d'arrivée prévu :

- **Dossier de profils utilisateur dans la GUI** : aujourd'hui, un
  profil utilisateur entre dans un objet par l'import d'un rapport
  HTML qui l'embarque (ou par code) ; un réglage dans Outils
  permettrait de déclarer un dossier de profils pour les objets
  créés localement, sans script ;
- **Multi-panneau** : premier pas livré (v1.2) — plusieurs objets ouverts
  en même temps, une branche par objet dans l'arbre, une fenêtre de vue
  par objet (titre = nom de l'objet, groupée en onglets par défaut),
  import HTML en objet supplémentaire, session multi-objets. Reste à
  venir : la superposition de courbes venant d'œuvres différentes dans
  une même fenêtre d'analyse (côté application uniquement, l'export HTML
  ne comprenant qu'un panneau à la fois).
- **Interface multilingue** (livré) : le français est la langue source
  (chaînes littérales du code) et l'anglais est fourni par le catalogue
  `_TRANSLATIONS` du module `artworkreport/i18n.py`. La langue est détectée
  au démarrage (locale de l'OS : français si locale fr, anglais sinon) et le
  choix manuel se fait dans Affichage → Langue (persistant). **Toute
  nouvelle chaîne d'interface doit être enveloppée dans `_()`** et, si elle
  est dynamique (f-string), convertie en template : `_("texte {x}").format(...)`,
  puis ajoutée au catalogue anglais de `i18n.py`. Les **titres d'axes**
  des fenêtres d'analyse suivent aussi la langue : le moteur JS partagé
  traduit ses libellés via la carte `labels` passée dans les options
  (catalogue `ENGINE_LABEL_KEYS` de `plots/payload.py`, alimenté par
  l'i18n côté application et par `AR_LABELS` côté export HTML).
- **Composition chimique** : profil de lecture à définir (format à fournir).
- **CI GitHub** : actuellement en déclenchement manuel uniquement (plus de
  crédits Actions) ; la matrice macOS et Python 3.12 est commentée dans
  `.github/workflows/ci.yml` et sera réactivée sur demande.

## Création du code

Le code de ce dépôt a été écrit avec l'assistance d'un modèle de langage,
**GLM 5.3 Flash** de Z.ai, servi via la plateforme Mistral AI (assistant de
code Vibe), à partir des besoins, des données d'exemple et des corrections
décrits par le propriétaire du dépôt.

- **Licence du modèle** : GLM 5.3 Flash est un modèle tiers dont les poids
  sont publiés sous licence **MIT** (Z.ai — Copyright (c) 2026 Z.AI Co., Ltd) ;
  servi sans modification par Mistral AI, dont l'utilisation relève des
  conditions de la plateforme (https://mistral.ai/terms).
- **Coût** : développement réalisé pour un coût API équivalent d'environ
  **17 € au total** (toutes versions confondues).
- **Rôle du propriétaire du dépôt** : chaque fonctionnalité est spécifiée,
  testée et validée par le propriétaire du dépôt sur ses propres données
  (essais de laboratoire réels) avant d'être fusionnée ; les jeux de tests
  automatisés (`tests/`) valident la logique du code à chaque évolution.
- Les fichiers scientifiques restent la propriété et la responsabilité de
  leurs auteurs : le logiciel et son assistant n'y touchent jamais (lecture
  seule, cf. Garanties).

## Licences

ArtworkReport est distribué sous licence **MIT** (voir [LICENSE](LICENSE)).

L'application fait appel aux bibliothèques suivantes, citées ici conformément
aux conditions de redistribution :

- **Qt / PySide6** — boutons, galeries et affichage : licence **LGPL-3.0**
  (utilisée sous forme non modifiée, chargée dynamiquement). Conformément à
  cette licence, il est possible de remplacer la version de Qt utilisée ; son
  texte de licence est disponible sur
  [qt.io/licensing](https://www.qt.io/licensing/).
- **PyYAML** — lecture des profils de lecture : licence MIT.
- **jsonschema** (et ses dépendances) — validation de la base JSON : licences
  MIT et apparentées.
- **plotly** (export HTML interactif) : licence MIT.
