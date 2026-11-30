# Changelog

Les notes de chaque release servent de description à la release GitHub
correspondante (tag annoté + section ci-dessous).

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
