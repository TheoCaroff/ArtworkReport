# ArtworkReport — socle de données

Socle Python du logiciel de documentation, archivage et publication en
science ouverte d'analyses scientifiques sur vitraux. Ce dépôt contient la
**couche données** (étape 1 de la réalisation) : modèle JSON du panneau,
référencement robuste des fichiers, profils de lecture et lecteurs
génériques. L'interface graphique (PySide6) et l'export HTML (Plotly) sont
des couches ultérieures.

## Installation

```bash
pip install -e .[dev]
python -m pytest tests
```

## Organigramme

```
src/artworkreport/
├── ids.py                      identifiants permanents (hash, jamais réassignés)
├── errors.py                   hiérarchie d'exceptions
├── model/
│   ├── file_ref.py             référence résiliente (chemin relatif + anchor + SHA-256)
│   └── panel.py                panel, photos, zones, mesures, data_roots, journal
├── persistence/
│   ├── panel_repository.py     lecture/écriture atomique + .bak, validation
│   └── schemas/panel.schema.json
├── services/
│   ├── file_integrity.py       SHA-256, anchors .artworkreport-anchor-*, relocalisation
│   ├── association.py          matching zones ↔ fichiers, dérivations brut→traité
│   ├── batch_import.py         import par lot : scan, propositions, validation, dérivation
│   └── panel_service.py        création panneau/zones/mesures, racines ancrées
├── profile_service.py          chargement/classification des profils YAML
├── readers/
│   ├── generic.py              lecteur générique piloté par profil
│   └── reader_factory.py       facade lecture (builtin + profils utilisateur)
└── profiles/                   profils embarqués :
    xrf_mca, xrf_processed (SHIFTED/RESAMPLED), raman_raw, raman_processed,
    optical_raw_tvis, optical_raw_tnir, optical_processed_joint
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

## Exemple d'usage (bibliothèque)

```python
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.persistence import panel_repository
from artworkreport.services import panel_service, file_integrity

panel = panel_service.create_panel("Cluny_233", building="Abbatiale")
panel_service.register_data_root(panel, "/labo/XRF", dir_du_projet)
zone = panel_service.add_zone(panel, "Cluny_233_Blanc_A", "Blanc")
factory = ReaderFactory()
mesure = panel_service.add_measurement(
    panel, "/labo/XRF/Cluny_233_Blanc_A_TVIS__0__06.txt", zone.id, factory, dir_du_projet
)
panel_repository.save(panel, "Cluny_233.panel.json")

# après un déménagement des dossiers :
print(file_integrity.relocation_report(panel, dir_du_projet, ["/disque_externe"]))
```

## Import par lot

```python
from artworkreport.services import batch_import

report = batch_import.import_all(panel, dir_du_projet, ["/labo"], factory)
# report: importés (association auto confirmée), needs_manual (ambigus),
# derivation_links (brut → traité posés automatiquement), unrecognized

# correction manuelle ponctuelle : nom de fichier → identifiant de zone
batch_import.import_all(
    panel, dir_du_projet, ["/labo"], factory,
    zone_overrides={"Bleu_1.Raman.txt": zone.id},
)
```

## Interface graphique

```bash
pip install -e .[gui]
artworkreport-gui          # ou : python -m artworkreport.gui.main_window
```

Coquille v1 : création/ouverture/enregistrement d'un panneau, visionneuse
photo avec zoom/pan, tracé de zones (polygone ou point, coordonnées en
pixels d'image), arbre des groupes, propriétés et mesures par zone,
assistant de relocalisation.

## Profils utilisateur

Ajouter un fichier YAML (champ racine `profile`) dans un dossier déclaré à
`ReaderFactory(user_profile_dirs=[...])` : reconnaissance par extension,
première ligne, tokens de nom de fichier et sonde de colonnes ; encodage,
séparateur, décimales, entêtes, métadonnées, grandeurs/unités et
représentation déclarés sans toucher au code.
