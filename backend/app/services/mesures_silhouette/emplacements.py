"""
Emplacements des mesures sur la silhouette quand la chaine 21/27 n'a pas repondu (ancien calcul en echec).

Le dessin est celui de la chaine (mesures_v4/plan_affichage.construire, memes reperes), alimente par les lectures de la
methode « silhouette » : contour et coupes sur son masque « corps entier » ; niveaux de la taille et du bassin calcules
comme dans la chaine (variables du corps -> modeles ANSUR). Ensuite on RETIRE ce qui n'a pas ete lu : point du corps peu
visible, repere seulement indicatif, largeur invraisemblable. La mesure reste dans la liste, sans trait.
"""
from __future__ import annotations

import logging
import math

logger = logging.getLogger(__name__)

VIS_MIN = 0.5
DECALAGE_COU_CM = 4.0                             # centre du trait de cou par rapport au nez
# Points MediaPipe (cote droit du sujet pour le bras et la cheville, comme le dessin) que le trait suppose visibles.
_EPAULE, _COUDE, _POIGNET, _GENOUX, _CHEVILLES = 12, 14, 16, (25, 26), (27, 28)
BESOINS = {
    "tour_biceps": (_EPAULE, _COUDE),
    "tour_poignet": (_COUDE, _POIGNET),
    "longueur_manche": (_EPAULE, _COUDE, _POIGNET),
    "tour_cheville": (28,),
    "tour_cuisse": _GENOUX,
    "hauteur_cuisse": _GENOUX,
    "hauteur_genou": _GENOUX,
    "longueur_haut": _GENOUX,
    "longueur_jupe": _GENOUX,
    "longueur_pantalon": _CHEVILLES,
}
# largeur plausible (cm) du trait d'un tour, de face : hors de la, le trait traverse un bras, un vetement ou le vide
LARGEURS = {"tour_cou": (6, 22), "tour_biceps": (4, 20), "tour_poignet": (2.5, 13), "tour_cheville": (4, 20),
            "tour_cuisse": (8, 42), "tour_poitrine": (16, 70), "tour_dessus_poitrine": (16, 70),
            "tour_dessous_poitrine": (16, 70), "tour_taille": (14, 75), "tour_bassin": (18, 80)}


def _entree(lectures: dict, taille: float, poids: float, sexe: str, valeurs: dict):
    from app.services.mesures_v4.vues import Entree, Vue
    from app.services.vision import silhouette as sil
    from app.services.vision.features import build_model_features
    from app.services.vision.pose import Landmark, PoseResult

    lues = {}
    for nom, lecture in lectures.items():
        im = lecture["image"]
        masque, lm = im["masque"], im["points"]
        pose = PoseResult([Landmark(float(p[0]), float(p[1]), 0.0, float(p[-1])) for p in lm],
                          int(masque.shape[1]), int(masque.shape[0]))
        # masque de la chaine (graines sur le tronc) pour les largeurs du torse ; deja calcule, ou donne tel quel
        torse = im.get("torse")
        if torse is None and im.get("chemin"):
            torse = sil._body_mask(im["chemin"], pose)
        lues[nom] = (pose, float(im["cm_par_px"]), masque.astype(bool), masque if torse is None else torse)
    pose_f, cmpx_f, _, torse_f = lues["face"]
    face = sil.largeurs_du_masque(torse_f, pose_f, "front")
    cote = cmpx_c = None
    if "profil" in lues:
        pose_c, cmpx_c, _, torse_c = lues["profil"]
        cote = sil.largeurs_du_masque(torse_c, pose_c, "side", face.levels if face else None)
    epaisseur = None
    if face is not None and cote is not None:
        epaisseur = sil.resolve_clothing_thickness(front=face, side=cote, front_cm_per_pixel=cmpx_f,
                                                   side_cm_per_pixel=cmpx_c, weight_kg=poids)
    features = build_model_features(pose_front=pose_f, cm_per_pixel=cmpx_f, height_cm=taille, weight_kg=poids,
                                    front_widths=face, side_widths=cote, side_cm_per_pixel=cmpx_c,
                                    clothing_thickness_cm=epaisseur)
    if not features:
        return None
    vues = {}
    for nom, (pose, cmpx, masque, _) in lues.items():
        # De profil, bras le long du corps : les effacer creuse le tronc (cause des refus de l'ancien calcul) et les traits
        # passaient a l'interieur du corps. On suit le bord du corps entier, comme la methode.
        sans_bras = None if nom == "profil" else sil._mask_without_arms(masque, pose, "front")
        niveaux = None
        if nom == "face" and face is not None:
            niveaux = {"chest": face.levels.chest, "waist": face.levels.waist, "hip": face.levels.hip}
        vues[nom] = Vue(nom, pose, cmpx, masque, None if sans_bras is None else sans_bras.astype(bool), niveaux)
    return Entree(float(taille), float(poids), sexe, vues, dict(features),
                  {"chest": valeurs.get("tour_poitrine")} if valeurs.get("tour_poitrine") else {},
                  epaisseur_vetement_cm=epaisseur)


def _honnete(e, plan: dict) -> dict:
    """Retire les traits qui ne sont pas lus sur la photo (voir l'en-tete)."""
    from app.services.mesures_v4 import reperes as R
    from app.services.mesures_v4.calculs import _Contexte
    from app.services.mesures_v4.plan_affichage import axes_cuisses, zone_cuisse

    c = _Contexte(e)
    f = c.f
    refus = {k for k, points in BESOINS.items() if any(f.pose.point(i).visibility < VIS_MIN for i in points)}
    if not c.ansur:                               # niveaux de taille et bassin incertains : pas de modele
        refus |= {"tour_taille", "tour_bassin", "hauteur_bassin", "hauteur_genou", "longueur_pantalon", "longueur_jupe",
                  "longueur_devant", "longueur_dos", "hauteur_braguette", "hauteur_fessier"}
    if not R.base_cou(f)[2]:                      # cou coupe ou cache : repli par proportion
        refus |= {"tour_cou", "longueur_epaule"}
    if c.y_mi_cuisse is None or zone_cuisse(f, c.y_mi_cuisse) is None or not axes_cuisses(f, c.y_mi_cuisse):
        refus.add("tour_cuisse")
    for nom, vue in plan["vues"].items():
        x0, y0, x1, y1 = vue["boite"]
        cm = vue["cm_par_px"]
        gardees = []
        for z in vue["zones"]:
            if z["cle"] in refus:
                continue
            ax, ay = z["ancre"]
            if not (0 <= ax <= vue["largeur"] and y0 - 5 <= ay <= y1 + 5):
                continue
            g = z["geo"]
            if nom == "face" and z["kind"] == "tour" and z["cle"] in LARGEURS:
                large = math.hypot(g["x1"] - g["x0"], g.get("y1", g["y"]) - g["y"]) * cm
                lo, hi = LARGEURS[z["cle"]]
                if not lo <= large <= hi:
                    continue
            if nom == "face" and z["cle"] == "tour_cou" and abs(ax - f.pose.point(0).x) * cm > DECALAGE_COU_CM:
                continue                                  # le trait est parti sur une epaule ou des cheveux
            if z["kind"] == "cote_v" and g["y1"] - g["y0"] < 1.0 / cm:        # cote nulle ou inversee
                continue
            gardees.append(z)
        vue["zones"] = gardees
    for m in plan["mesures"]:
        m["vues"] = [n for n, v in plan["vues"].items() if any(z["cle"] == m["cle"] for z in v["zones"])]
    return plan


def construire(lectures: dict, taille: float, poids: float, sexe: str, valeurs: dict) -> dict | None:
    """Plan au format de la chaine 21/27, ou None si rien ne peut etre place."""
    from app.services.mesures_v4.plan_affichage import construire as dessiner
    from .estimation import lettre

    e = _entree(lectures, taille, poids, "female" if lettre(sexe) == "F" else "male", valeurs)
    if e is None:
        return None
    plan = _honnete(e, dessiner(e, valeurs, {}))
    return plan if any(v["zones"] for v in plan["vues"].values()) else None
