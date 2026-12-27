"""
Des photos aux champs de l'application : {data, plan, non_fiables, vues, duree_s, pic_memoire_mo}, meme forme que la
chaine 21/27 (services/chaine_v4.analyser). `plan` recoit en plus, par mesure, `marge` (cm) et `au_metre`.
"""
from __future__ import annotations

import copy
import logging
import time
from pathlib import Path

from app.services import diagnostic_photos as diag

from . import emplacements
from . import estimation as E
from . import lecture as L

logger = logging.getLogger(__name__)

# Seuils de l'indice d'ampleur (estimation.indice_ampleur, cm de largeur au-dela du corps attendu).
# Simple conseil, jamais un refus : une tenue ample n'annonce pas a elle seule une erreur de mesure.
AMPLE_CM = 6.0
ETROITE_CM = -3.0


def _scalaire(v):
    return v.get(E.ARRET_REFERENCE) if isinstance(v, dict) else v


def _vue_minimale(lecture: dict) -> dict:
    """Contour du corps et tete masquee, sans zone : la chaine 21/27 n'a pas repondu, on n'invente pas d'emplacements."""
    from app.services.mesures_v4.plan_affichage import contour

    im = lecture["image"]
    masque, lm = im["masque"], im["points"]
    chemin, boite = contour(masque)
    nez_x, nez_y, haut = float(lm[0, 0]), float(lm[0, 1]), boite[1]
    rayon = 0.85 * max(nez_y - haut, 20.0)
    cx = (nez_x + float(lm[7, 0]) + float(lm[8, 0])) / 3.0
    return {"tete": [round(cx, 1), round(nez_y - 0.23 * (nez_y - haut), 1), round(rayon, 1)],
            "largeur": int(masque.shape[1]), "hauteur": int(masque.shape[0]), "contour": chemin, "boite": boite,
            "cm_par_px": round(float(im["cm_par_px"]), 5), "zones": []}


def construire_plan(res: dict, lectures: dict, sexe: str, taille_cm: float, plan_chaine: dict | None,
                    poids_kg: float | None = None) -> dict:
    """Plan d'affichage : emplacements lus sur les memes photos (emplacements.py), avec les valeurs de la methode ; a defaut
    ceux de la chaine 21/27, puis un plan reduit au contour. Le plan de la chaine passe en second : de profil, elle efface
    les bras et ses traits de longueur rentrent dans le corps (23 sur 45 a la collecte, contre 0 sur 105)."""
    from app.services.collecte_protocol import mesures_du_sexe
    from app.services.mesures_v4.definitions import PAR_CLE
    from app.services.mesures_v4.plan_affichage import GROUPE_DE, GROUPES

    femme = E.lettre(sexe) == "F"
    plan = None
    if poids_kg:
        try:
            plan = emplacements.construire(lectures, taille_cm, poids_kg, sexe,
                                           {k: _scalaire(v) for k, v in res["data"].items()})
        except Exception:
            logger.exception("Methode silhouette : emplacements non calcules, contour seul")
    if plan is None and plan_chaine:
        plan = copy.deepcopy(plan_chaine)
    if plan is None:
        cles = mesures_du_sexe("female" if femme else "male")
        plan = {"version": 1, "sexe": "female" if femme else "male", "taille_cm": taille_cm, "groupes": GROUPES,
                "mesures": [{"numero": i + 1, "cle": k, "libelle": PAR_CLE[k].libelle, "groupe": GROUPE_DE.get(k), "vues": []}
                            for i, k in enumerate(cles)],
                "vues": {v: _vue_minimale(lec) for v, lec in lectures.items()}}
    for m in plan["mesures"]:
        k = m["cle"]
        valeur = _scalaire(res["data"].get(k))
        m["valeur"] = valeur
        m.pop("non_fiable", None)
        if valeur is None:
            m["non_fiable"] = "mesure non calculée"
            m["au_metre"] = True
        else:
            m["marge"] = res["marges"][k]
            m["au_metre"] = res["au_metre"][k]
    return plan


def prechauffer_reseau() -> None:
    from app.services.chaine_v4 import mode_reseau

    if mode_reseau() != "off":
        from . import reseau

        reseau.prechauffer()


def comparer_reseau(lectures: dict, taille_cm: float, poids_kg: float, sexe: str, res: dict) -> dict | None:
    """Reseau MindSpore (reglage `mesures_reseau`) : {moteur, mesures, ecarts, part, melees}. « comparaison » : `res` n'est pas
    touche ; « actif » : le reseau entre dans `res` (reseau.meler). Une panne ne touche jamais la mesure : elle est journalisee
    et rend None."""
    from app.services.chaine_v4 import mode_reseau

    reglage, data = mode_reseau(), res["data"]
    if reglage == "off":
        return None
    try:
        from . import reseau

        moteur = reseau.moteur()
        try:
            mesures = reseau.mesurer(lectures, taille_cm, poids_kg, sexe, moteur_=moteur)
        except Exception:
            if moteur == "numpy":
                raise
            logger.exception("MindSpore en panne : meme reseau calcule avec NumPy")
            moteur = "numpy"
            mesures = reseau.mesurer(lectures, taille_cm, poids_kg, sexe, moteur_=moteur)
        ecarts = {k: round(v - _scalaire(data[k]), 1) for k, v in mesures.items() if _scalaire(data.get(k)) is not None}
        melees = reseau.meler(res, mesures) if reglage == "actif" else []
        return {"moteur": moteur, "mesures": mesures, "ecarts": ecarts, "part": reseau.PART if melees else 0.0,
                "melees": melees}
    except Exception:
        logger.exception("Reseau MindSpore en erreur : la methode repond seule")
        return None


def analyser(face: str | Path, profil: str | Path | None, dos: str | Path | None, taille_cm: float, poids_kg: float,
             sexe: str, tenue: str | None = None, chaine: dict | None = None) -> dict | None:
    """None si les photos ne se pretent pas a la methode (raison journalisee). `chaine` : resultat de la chaine 21/27 sur
    les memes photos, ou None si elle n'a pas repondu."""
    t0 = time.perf_counter()
    if not (face and profil):
        logger.info("Methode silhouette : il faut les photos de face et de profil")
        return None
    prechauffer_reseau()
    lectures = {}
    for vue, chemin in (("face", face), ("profil", profil), ("dos", dos)):
        if not chemin:
            continue
        lecture = L.lire_photo(chemin, taille_cm, vue)
        raison = L.controler(lecture, vue)
        if raison:
            logger.info("Methode silhouette : %s", raison)
            if vue != "dos":
                return None
            continue
        lectures[vue] = lecture
    indice = E.indice_ampleur(lectures, taille_cm, poids_kg, sexe)
    avertissements = []
    if indice > AMPLE_CM:
        avertissements.append(diag.probleme("tenue_ample", "face", False))
        if tenue == "fitted":
            tenue = "usual"             # vetement visiblement ample : le reglage serre ne convient pas
    elif indice < ETROITE_CM:
        avertissements.append(diag.probleme("infos_a_verifier", "infos", False))
    res = E.mesurer(lectures, taille_cm, poids_kg, sexe, tenue, (chaine or {}).get("data"))
    rn = comparer_reseau(lectures, taille_cm, poids_kg, sexe, res)          # avant le plan : il affiche les valeurs finales
    from app.services.chaine_v4 import _pic_memoire_mo

    return {
        "data": res["data"],
        "plan": construire_plan(res, lectures, sexe, taille_cm, (chaine or {}).get("plan"), poids_kg),
        "non_fiables": {k: "mesure non calculée" for k, v in res["data"].items() if v is None},
        "vues": sorted(lectures),
        "avertissements": avertissements,
        "indice_ampleur": round(indice, 1),
        "reseau": rn,
        "duree_s": round(time.perf_counter() - t0 + float((chaine or {}).get("duree_s") or 0.0), 1),
        "pic_memoire_mo": _pic_memoire_mo(),
    }
