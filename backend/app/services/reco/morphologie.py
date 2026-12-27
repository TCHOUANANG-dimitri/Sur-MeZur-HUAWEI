"""Des mesures aux indicateurs, puis aux règles de style (M4_reco_explication.md § 2).

Les règles sont dans `regles_style_provisoires.json` : PROVISOIRES, à faire valider par une styliste.
Que des bonus : aucun modèle n'est pénalisé ou caché à cause du corps. Pas de poids, pas d'IMC,
pas de « catégorie de corps ».
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .index import Doc

FICHIER_REGLES = Path(__file__).with_name("regles_style_provisoires.json")

ALIAS = {
    "poitrine": ("tour_poitrine", "chest"),
    "taille": ("tour_taille", "waist"),
    "bassin": ("tour_bassin", "hips"),
    "epaules": ("largeur_epaules", "shoulder"),
    "entrejambe": ("entrejambe", "inseam"),
    "stature": ("stature", "height_cm"),
}


@lru_cache(maxsize=1)
def charger_regles() -> dict:
    return json.loads(FICHIER_REGLES.read_text(encoding="utf-8"))


def lire(mesures: dict, nom: str) -> float | None:
    for cle in ALIAS[nom]:
        v = mesures.get(cle)
        if isinstance(v, (int, float)) and v > 0:
            return float(v)
    return None


def ratios(mesures: dict) -> dict[str, float]:
    """Les rapports utiles. Une mesure absente = indicateur absent (aucun effet)."""
    p, t, b = lire(mesures, "poitrine"), lire(mesures, "taille"), lire(mesures, "bassin")
    e, j, s = lire(mesures, "epaules"), lire(mesures, "entrejambe"), lire(mesures, "stature")
    r: dict[str, float] = {}
    if p and b:
        r["equilibre"] = p / b
    if p and b and t:
        r["taille"] = t / ((p + b) / 2)
    if s:
        r["stature"] = s
    if j and s:
        r["jambes"] = j / s
    if e and b:
        r["carrure"] = e / b
    return r


def degre_bas(x: float, p20: float, p33: float) -> float:
    """0 au-dessus de p33, 1 sous p20, progressif entre les deux (pas d'effet de seuil)."""
    return max(0.0, min(1.0, (p33 - x) / (p33 - p20)))


def degre_haut(x: float, p67: float, p80: float) -> float:
    return max(0.0, min(1.0, (x - p67) / (p80 - p67)))


def indicateurs(mesures: dict, genre: str, regles: dict) -> dict[str, float]:
    """{nom_du_trait: degré entre 0 et 1}, seulement les degrés non nuls."""
    seuils = regles["indicateurs"].get(genre)
    if not seuils:
        return {}
    sortie: dict[str, float] = {}
    for nom, x in ratios(mesures).items():
        s = seuils[nom]
        if not s.get("actif", True):
            continue
        bas, haut = degre_bas(x, s["p20"], s["p33"]), degre_haut(x, s["p67"], s["p80"])
        if bas > 0:
            sortie[s["bas"]] = bas
        if haut > 0:
            sortie[s["haut"]] = haut
    return sortie


def score_morpho(d: Doc, traits: dict[str, float], genre: str, regles: dict) -> tuple[float, list[dict]]:
    """M = 1 - produit(1 - bonus x degré) : plusieurs règles s'ajoutent sans jamais dépasser 1."""
    reste = 1.0
    touchees: list[dict] = []
    for r in regles["regles"]:
        degre = traits.get(r["si"], 0.0)
        if r["genre"] != genre or degre <= 0:
            continue
        if any(set(d.valeurs(famille)) & set(voulues) for famille, voulues in r["alors"].items()):
            force = r["bonus"] * degre
            reste *= 1 - force
            touchees.append({"id": r["id"], "force": force, "phrase": r["phrase"]})
    touchees.sort(key=lambda x: -x["force"])
    return 1 - reste, touchees
