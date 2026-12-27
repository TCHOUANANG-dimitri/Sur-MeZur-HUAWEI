"""
Range les noms de `data/noms_catalogue.csv` (images regardées une par une le 25/12/2026) en PROPOSITIONS, à relire dans
Admin > Catalogue > Noms IA. Rien n'est appliqué ici : le client ne voit aucun changement avant votre relecture.

- Seuls les modèles encore nommés d'après leur fichier (« Bas 0057 ») sont concernés : un vrai nom n'est jamais remplacé.
- La description actuelle est recopiée dans la proposition, pour ne pas être effacée quand on applique.
- Une proposition déjà ignorée ou appliquée n'est pas refaite. Relançable sans risque.

Usage (depuis backend/, avec les réglages de l'API) :
    python scripts/importer_noms_catalogue.py               # compte seulement, n'écrit rien
    python scripts/importer_noms_catalogue.py --appliquer   # enregistre les propositions
Ajouter --surs pour ne prendre que les noms surs (276) et laisser de cote ceux a verifier.
"""

from __future__ import annotations

import csv
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from app.db.base import SessionLocal  # noqa: E402
from app.models.catalog import GarmentModel  # noqa: E402

NOM_DE_FICHIER = re.compile(r"\d{3,}$")


def lire(chemin: Path = RACINE / "data" / "noms_catalogue.csv") -> dict[str, dict]:
    with chemin.open(encoding="utf-8-sig", newline="") as f:
        return {"/uploads/" + x["fichier"]: x for x in csv.DictReader(f, delimiter=";")}


def surs(noms: dict[str, dict]) -> dict[str, dict]:
    return {k: x for k, x in noms.items() if x["sur"] == "oui"}


def importer(db, noms: dict[str, dict], appliquer: bool) -> dict[str, int]:
    n = {"proposes": 0, "vrai_nom_garde": 0, "deja_traite": 0, "sans_ligne": 0}
    for m in db.query(GarmentModel).all():
        x = noms.get(m.photo_url or "")
        if x is None:
            n["sans_ligne"] += 1
        elif m.ai_status in ("applied", "rejected"):
            n["deja_traite"] += 1
        elif not NOM_DE_FICHIER.search((m.name or "").strip()):
            n["vrai_nom_garde"] += 1
        else:
            n["proposes"] += 1
            if appliquer:
                m.ai_suggestion = {
                    "name": x["nom_fr"], "name_en": x["nom_en"], "description": m.description, "description_en": m.description_en,
                    "mots_cles": [t.strip() for t in x["mots_cles"].split(",") if t.strip()], "a_verifier": x["sur"] != "oui",
                    "modele": "relecture-images", "version": "2026-12-25", "date": datetime.now(timezone.utc).isoformat(),
                }
                m.ai_status = "proposed"
    if appliquer:
        db.commit()
    return n


if __name__ == "__main__":
    ecrire = "--appliquer" in sys.argv[1:]
    noms = lire()
    if "--surs" in sys.argv[1:]:
        noms = surs(noms)
    with SessionLocal() as session:
        bilan = importer(session, noms, ecrire)
    print(f"Propositions {'enregistrees' if ecrire else 'a enregistrer'} : {bilan['proposes']}")
    print(f"Vrais noms gardes : {bilan['vrai_nom_garde']} ; deja traites : {bilan['deja_traite']} ; sans ligne : {bilan['sans_ligne']}")
    if not ecrire:
        print("Rien n'a ete ecrit. Pour enregistrer : --appliquer")
