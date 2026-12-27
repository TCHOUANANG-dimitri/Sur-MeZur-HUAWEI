# Composants repris d'autres projets

| Composant | Où | Licence |
|---|---|---|
| MindSpore (Huawei) | installé à part, `backend/scripts/entrainer_reseau_mindspore.py` | Apache 2.0 |
| Corps virtuels Anny (Naver) | mesures tirées des corps, `backend/ml/donnees_mannequins/`, `base_mannequins.npz` | Apache 2.0 |
| MobileSAM | poids `backend/ml/weights/mobile_sam.pt` | Apache 2.0 |
| MediaPipe (Google) | installé à part | Apache 2.0 |
| GarmentCode, Maria Korosteleva | `backend/third_party/garmentcode/` | MIT, voir le fichier `LICENSE` du dossier |
| ANSUR II (armée américaine) | statistiques du corps humain, modèles `.joblib` | domaine public |
| Polices Inter, Playfair Display et police des patrons | `web/public/fonts/`, `backend/app/services/patrons/assets/` | SIL OFL, textes joints |

Les autres bibliothèques sont listées dans `backend/requirements*.txt` et `web/package.json`.
