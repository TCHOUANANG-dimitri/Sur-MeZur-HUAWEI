"""Mesures Sur-MeZur (21 homme / 27 femme) -> mesures du corps GarmentCode (cm).

Les cles lues sont celles du protocole du tailleur (`pipeline_v4/mesures_v4/
definitions.py`, `collecte/src/lib/protocol.ts`). Les anciennes cles anglaises
(chest, waist, hips...) restent acceptees (alias) pour le carnet existant.

Chaque valeur GarmentCode recoit une provenance :

- `mesuree` : prise telle quelle d'une de nos mesures ;
- `deduite` : calculee a partir de nos mesures par une regle ecrite ci-dessous
  (calibree sur 2 000 corps synthetiques, a confirmer avec une styliste) ;
- `estimee` : valeur du corps moyen GarmentCode (femme ou homme) mise a
  l'echelle de la personne.

Le tailleur voit cette provenance dans la fiche du patron : une valeur estimee
est une valeur a verifier.
"""

from __future__ import annotations

import math
from pathlib import Path

import yaml

GABARITS_DIR = Path(__file__).resolve().parents[3] / "third_party" / "garmentcode" / "assets" / "bodies"

# cle -> (libelle, min, max) : au-dela, on refuse plutot que de tracer n'importe quoi.
MESURES: dict[str, tuple[str, float, float]] = {
    "stature": ("Taille (hauteur)", 120, 215),
    "tour_cou": ("Tour de cou", 26, 55),
    "largeur_epaules": ("Largeur d'épaules", 26, 60),
    "longueur_epaule": ("Longueur d'épaule", 7, 22),
    "carrure_devant": ("Carrure devant", 22, 58),
    "carrure_dos": ("Carrure dos", 22, 60),
    "longueur_manche": ("Longueur de manche", 35, 80),
    "tour_biceps": ("Tour de biceps", 16, 60),
    "tour_poignet": ("Tour de poignet", 11, 26),
    "tour_poitrine": ("Tour de poitrine", 60, 170),
    "tour_dessus_poitrine": ("Tour de dessus de poitrine", 60, 165),
    "tour_dessous_poitrine": ("Tour de dessous de poitrine", 55, 160),
    "ecart_poitrine": ("Écart de poitrine", 10, 35),
    "hauteur_poitrine": ("Hauteur de poitrine", 18, 45),
    "hauteur_dessus_poitrine": ("Hauteur dessus de poitrine", 1, 25),
    "hauteur_dessous_poitrine": ("Hauteur dessous de poitrine", 1, 25),
    "tour_taille": ("Tour de taille", 45, 170),
    "longueur_devant": ("Longueur devant", 25, 60),
    "longueur_dos": ("Longueur dos", 28, 60),
    "tour_bassin": ("Tour de bassin", 65, 180),
    "hauteur_bassin": ("Hauteur de bassin", 8, 35),
    "hauteur_fessier": ("Hauteur fessier", 15, 50),
    "hauteur_braguette": ("Hauteur de braguette", 15, 55),
    "longueur_haut": ("Longueur du haut (au genou)", 70, 135),
    "longueur_jupe": ("Longueur de jupe (bassin-genou)", 20, 60),
    "longueur_pantalon": ("Longueur de pantalon", 70, 130),
    "tour_cuisse": ("Tour de mi-cuisse", 28, 90),
    "hauteur_cuisse": ("Hauteur de cuisse", 4, 25),
    "hauteur_genou": ("Hauteur de genou", 35, 75),
    "tour_cheville": ("Passage du pied", 24, 50),
    # hors protocole 21/27, encore lues (ancien carnet)
    "cuisse_haut": ("Tour de cuisse (haut)", 35, 100),
    "entrejambe": ("Entrejambe", 55, 100),
    "taille_sol": ("Longueur taille-sol", 75, 130),
    "tour_cheville_fin": ("Tour de cheville", 16, 35),
}
LIBELLES = {k: v[0] for k, v in MESURES.items()}
# Aisances du catalogue (cles anglaises de GarmentCode) : nom a imprimer.
LIBELLES_AISANCE = {"chest": "tour de poitrine", "waist": "tour de taille", "hips": "tour de bassin",
                    "thigh": "tour de cuisse", "biceps": "tour de biceps"}
PLAGES = {k: (v[1], v[2]) for k, v in MESURES.items()}

# Anciennes cles (carnet, ancienne chaine, tests) -> cles actuelles.
ALIAS = {
    "height": "stature", "height_total": "stature", "height_cm": "stature", "taille_cm": "stature",
    "taille": "stature",
    "chest": "tour_poitrine", "bust": "tour_poitrine",
    "underbust": "tour_dessous_poitrine",
    "waist": "tour_taille",
    "hips": "tour_bassin",
    "thigh": "cuisse_haut",
    "wrist": "tour_poignet",
    "neck": "tour_cou",
    "biceps": "tour_biceps",
    "shoulder": "largeur_epaules",
    "sleeve_length": "longueur_manche", "sleeve": "longueur_manche",
    "back_length": "longueur_dos",
    "waist_hip_height": "hauteur_bassin",
    "inseam": "entrejambe",
    "outseam": "taille_sol",
    "ankle": "tour_cheville_fin",
}

# Notre cle -> cle GarmentCode (meme definition, ou assez proche : voir la
# documentation « correspondance des mesures »).
DIRECTES = {
    "stature": "height",
    "tour_poitrine": "bust",
    "tour_dessous_poitrine": "underbust",
    "tour_taille": "waist",
    "tour_bassin": "hips",
    "cuisse_haut": "leg_circ",
    "tour_poignet": "wrist",
    "largeur_epaules": "shoulder_w",
    "longueur_manche": "arm_length",
    "longueur_dos": "waist_line",
    "hauteur_bassin": "hips_line",
    "hauteur_poitrine": "bust_line",
    "ecart_poitrine": "bust_points",
}

# Regles de deduction (femme, homme), calibrees sur les corps synthetiques
# (mediane ; ecart-type indique en commentaire).
RAPPORT_COU = 0.52  # largeur de cou GarmentCode ~ 0,52 x tour de cou
CUISSE_HAUT_SUR_MI = 1.15  # tour au plus gros / tour a mi-cuisse (gabarits GarmentCode / synthetique)
VERT_SUR_HAUTEUR_POITRINE = {"femme": 0.78, "homme": 0.86}  # C7->pointe / hauteur de poitrine (sd 0,04)
DEVANT_SUR_BUSTE_AJOUT = {"femme": 5.4, "homme": 4.9}  # waist_over_bust_line - longueur_devant (sd 0,9)
MONTANT_SUR_BRAGUETTE = {"femme": 0.945, "homme": 0.93}  # montant vertical / hauteur de braguette (sd 0,05)
CHEVILLE_SOL = 7.0  # os de la cheville -> sol

# Mesure GarmentCode estimee -> notre mesure qui donne l'echelle.
ECHELLE = {
    "underbust": "tour_poitrine", "back_width": "tour_poitrine", "bust_points": "tour_poitrine",
    "neck_w": "tour_poitrine", "shoulder_w": "tour_poitrine", "wrist": "tour_poitrine",
    "waist_back_width": "tour_taille",
    "hip_back_width": "tour_bassin", "bum_points": "tour_bassin", "leg_circ": "tour_bassin",
    # longueurs du buste : longueur de dos si connue, sinon stature
    "bust_line": "longueur_dos", "vert_bust_line": "longueur_dos",
    "waist_over_bust_line": "longueur_dos", "armscye_depth": "longueur_dos",
    "waist_line": "stature", "hips_line": "stature", "head_l": "stature",
    "arm_length": "stature", "crotch_hip_diff": "stature",
}
REFERENCES = {"tour_poitrine": "bust", "tour_taille": "waist", "tour_bassin": "hips",
              "stature": "height", "longueur_dos": "waist_line"}
# Angles : on garde ceux du gabarit.
ANGLES = ("arm_pose_angle", "hip_inclination", "shoulder_incl")


class MesuresInvalides(ValueError):
    pass


def gabarit(genre: str) -> dict:
    nom = "mean_male.yaml" if genre == "homme" else "mean_female.yaml"
    with open(GABARITS_DIR / nom, encoding="utf-8") as f:
        return dict(yaml.safe_load(f)["body"])


def normaliser(mesures: dict) -> dict:
    """Cles actuelles, valeurs numeriques positives, plages verifiees. Une cle
    actuelle l'emporte sur un alias."""
    propres: dict[str, float] = {}
    entrees = sorted((mesures or {}).items(), key=lambda kv: kv[0] in ALIAS)
    for cle, val in entrees:
        cle = ALIAS.get(cle, cle)
        if cle not in MESURES:
            continue
        try:
            v = float(val)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(v) or v <= 0:
            continue
        propres.setdefault(cle, v)
    hors = [
        f"{LIBELLES[k]} : {v:g} cm (attendu {PLAGES[k][0]:g}-{PLAGES[k][1]:g})"
        for k, v in propres.items()
        if not PLAGES[k][0] <= v <= PLAGES[k][1]
    ]
    if hors:
        raise MesuresInvalides("Mesures hors limites : " + " ; ".join(hors))
    return propres


def corps_garmentcode(mesures: dict, genre: str = "femme") -> tuple[dict, dict]:
    """Rend (mesures GarmentCode, provenance par mesure GarmentCode)."""
    genre = "homme" if genre == "homme" else "femme"
    m = normaliser(mesures)
    if "tour_taille" not in m:
        raise MesuresInvalides("Le tour de taille est indispensable.")
    g = gabarit(genre)
    gc: dict[str, float] = {}
    prov: dict[str, str] = {}

    for notre, cle in DIRECTES.items():
        if notre in m and not (cle == "bust_points" and genre == "homme"):
            gc[cle] = m[notre]
            prov[cle] = "mesuree"

    def deduire(cle: str, valeur: float) -> None:
        if cle not in gc:
            gc[cle] = round(float(valeur), 2)
            prov[cle] = "deduite"

    if "tour_cou" in m:
        deduire("neck_w", RAPPORT_COU * m["tour_cou"])
    if "tour_cuisse" in m:
        deduire("leg_circ", CUISSE_HAUT_SUR_MI * m["tour_cuisse"])
    if "hauteur_poitrine" in m:
        deduire("vert_bust_line", VERT_SUR_HAUTEUR_POITRINE[genre] * m["hauteur_poitrine"])
    if "longueur_devant" in m:
        deduire("waist_over_bust_line", m["longueur_devant"] + DEVANT_SUR_BUSTE_AJOUT[genre])
    if "stature" not in m and {"longueur_pantalon", "longueur_dos"} <= set(m):
        tete = g["head_l"]
        deduire("height", m["longueur_pantalon"] + CHEVILLE_SOL + m["longueur_dos"] + tete)

    # Rapports personne / gabarit pour mettre a l'echelle ce qui manque.
    rapports: dict[str, float | None] = {}
    for notre, cle in REFERENCES.items():
        valeur = m.get(notre, gc.get(cle))
        rapports[notre] = (valeur / g[cle]) if valeur else None
    # A defaut de la mesure de reference, on se rabat sur une voisine.
    replis = {"tour_poitrine": ["tour_bassin", "tour_taille"], "tour_bassin": ["tour_poitrine", "tour_taille"],
              "longueur_dos": ["stature"], "stature": ["longueur_dos"], "tour_taille": []}
    for notre in list(rapports):
        if rapports[notre] is None:
            rapports[notre] = next((rapports[r] for r in replis[notre] if rapports.get(r)), 1.0)

    for cle, ref in ECHELLE.items():
        if cle not in gc:
            gc[cle] = round(g[cle] * rapports[ref], 2)
            prov[cle] = "estimee"
    for cle in ANGLES:
        gc[cle] = g[cle]
        prov[cle] = "estimee"
    for cle in g:
        if cle not in gc:
            gc[cle] = round(g[cle] * rapports["stature"], 2)
            prov[cle] = "estimee"

    # Fourche : hauteur de braguette (devant) sinon entrejambe (ancien carnet).
    diff = None
    if "hauteur_braguette" in m:
        diff = MONTANT_SUR_BRAGUETTE[genre] * m["hauteur_braguette"] - gc["hips_line"]
    elif "entrejambe" in m:
        diff = gc["height"] - gc["head_l"] - gc["waist_line"] - gc["hips_line"] - m["entrejambe"]
        if not 3 <= diff <= 20:
            diff = None
    if diff is not None:
        gc["crotch_hip_diff"] = round(min(max(diff, 4.0), 18.0), 2)
        prov["crotch_hip_diff"] = "deduite"

    _coherences(gc, prov)
    return gc, prov


def _coherences(gc: dict, prov: dict) -> None:
    """Bornes sans lesquelles le trace degenere (le dos ne peut pas faire tout
    le tour, la poitrine ne peut pas etre sous la taille...)."""

    def borner(cle: str, valeur: float) -> None:
        if abs(valeur - gc[cle]) > 0.01:
            gc[cle] = round(valeur, 2)
            if prov.get(cle) == "mesuree":
                prov[cle] = "ajustee"

    borner("waist_back_width", min(gc["waist_back_width"], 0.6 * gc["waist"]))
    borner("hip_back_width", min(gc["hip_back_width"], 0.6 * gc["hips"]))
    borner("back_width", min(gc["back_width"], 0.6 * gc["bust"]))
    borner("bust_points", min(gc["bust_points"], 0.5 * (gc["bust"] - gc["back_width"]) - 1.0))
    borner("bust_line", min(max(gc["bust_line"], 0.5 * gc["waist_line"]), gc["waist_line"] - 2.0))
    borner("vert_bust_line", min(max(gc["vert_bust_line"], 0.4 * gc["waist_line"]), gc["waist_line"] - 7.0))
    borner("waist_over_bust_line", min(max(gc["waist_over_bust_line"], gc["waist_line"] - 2.0),
                                       gc["waist_line"] + 9.0))


def avec_aisances(gc: dict, aisances: dict) -> dict:
    """Ajoute les aisances (cm, tour complet) aux tours GarmentCode, en gardant
    les memes proportions devant/dos."""
    out = dict(gc)
    paires = {"chest": ("bust", "back_width"), "waist": ("waist", "waist_back_width"),
              "hips": ("hips", "hip_back_width"), "thigh": ("leg_circ", None)}
    for notre, ajout in (aisances or {}).items():
        if notre not in paires or not ajout:
            continue
        tour, dos = paires[notre]
        facteur = (out[tour] + ajout) / out[tour]
        out[tour] = round(out[tour] + ajout, 2)
        if dos:
            out[dos] = round(out[dos] * facteur, 2)
    if "chest" in (aisances or {}) and aisances["chest"]:
        out["underbust"] = round(out["underbust"] + aisances["chest"], 2)
    return out
