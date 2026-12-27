"""
Point d'entrée du pipeline v4.

    photos (face, profil, dos facultatif) + taille, poids, sexe
        -> chaîne de production inchangée : 12 mesures, modèles v3, corrections
        -> repères et silhouettes conservés pour chaque vue
        -> toutes les mesures du tailleur (definitions.py), avec leur méthode
           et leur statut de validation
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from .calculs import calculer
from .definitions import PAR_CLE
from .vues import Entree, depuis_photos


def mesurer_entree(e: Entree) -> dict:
    res = calculer(e)
    return {
        "sexe": e.sexe, "taille_cm": e.taille_cm, "poids_kg": e.poids_kg,
        "vues": sorted(e.vues), "epaisseur_vetement_cm": e.epaisseur_vetement_cm,
        "notes": e.notes,
        "mesures": {k: {"libelle": PAR_CLE[k].libelle, "definition": PAR_CLE[k].definition, **asdict(r)}
                    for k, r in res.items()},
        "production": e.prod,
    }


def mesurer(face: str | Path, profil: str | Path | None, dos: str | Path | None,
            taille_cm: float, poids_kg: float, sexe: str) -> dict | None:
    e = depuis_photos(face, profil, dos, taille_cm, poids_kg, sexe)
    return None if e is None else mesurer_entree(e)
