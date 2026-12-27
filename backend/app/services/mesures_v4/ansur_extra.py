"""
Modeles ANSUR complementaires (cou a la base, passage du pied, hauteurs de la taille et des fesses...).

Version « inference seule » : l'entrainement (pipeline_v4/mesures_v4/ansur_extra.py, hors depot) lit ANSUR II et le
code de ml/scripts ; ici on ne charge que les modeles deja entraines (`app/ml/models/ansur_extra_<sexe>.joblib`,
Ridge alpha 10, memes 12 entrees + 4 rapports de forme que ml/scripts/train_v3.py : `build_matrix`, reecrit ci-dessous
pour les cibles sans socle d'ellipse, qui sont les seules ici).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

MODELES = Path(__file__).resolve().parents[2] / "ml" / "models"

CIBLES = {
    "neckcircumferencebase": "tour_cou",
    "heelanklecircumference": "tour_cheville",
    "waistheightomphalion": "controle_taille_sol",
    "kneeheightmidpatella": "controle_genou_sol",
    "cervicaleheight": "controle_nuque_sol",
    "buttockheight": "controle_fesses_sol",
    "crotchlengthomphalion": "controle_montant_total",
    "crotchlengthposterioromphalion": "controle_montant_dos",
}

_cache: dict = {}


def _matrice(features: list[str], valeurs: dict) -> np.ndarray:
    """Une ligne : les variables dans l'ordre du modele, puis bmi, waist_to_hip, chest_to_waist, torso_ratio."""
    x = [float(valeurs[k]) for k in features]
    h = float(valeurs["stature_m"])
    extra = [
        float(valeurs["weight_kg"]) / (h / 100.0) ** 2,
        float(valeurs["waistbreadth"]) / float(valeurs["hipbreadth"]),
        float(valeurs["chestbreadth"]) / float(valeurs["waistbreadth"]),
        float(valeurs["sittingheight"]) / h,
    ]
    return np.asarray([x + extra], dtype=float)


def predire(sexe: str, features: dict) -> dict[str, float]:
    """{cle v4: cm}. Vide si le modele est absent ou si une variable manque."""
    import joblib

    chemin = MODELES / f"ansur_extra_{sexe}.joblib"
    if sexe not in _cache:
        if not chemin.exists():
            return {}
        _cache[sexe] = joblib.load(chemin)
    p = _cache[sexe]
    try:
        M = _matrice(p["features"], features)
    except (KeyError, ZeroDivisionError):
        return {}
    return {cle: round(float(p["modeles"][c].predict(M)[0]), 1) for c, cle in CIBLES.items()}
