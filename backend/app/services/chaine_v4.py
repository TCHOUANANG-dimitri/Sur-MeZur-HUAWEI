"""
Passerelle entre l'application et la chaine de mesure 21 (homme) / 27 (femme) (`services/mesures_v4`).

Reglage serveur `mesures_v4` (page Reglages de l'administration) :
  - "off"         : cette chaine n'est meme pas importee ; l'application se comporte comme avant.
  - "comparaison" : la chaine est calculee en plus de l'ancienne, ses resultats et les ecarts sont gardes en base ;
                    RIEN n'est montre au client ni au tailleur.
  - "actif"       (par defaut depuis le 25/12/2026) : les 21/27 mesures et la silhouette sont servies (sauf aux invites). L'ancien calcul reste calcule
                    et enregistre dans `Measurement.data` (patrons, carnet du tailleur, fiches partagees et
                    recommandation lisent toujours les 12 anciennes cles).

Reglage `mesures_methode` (lu seulement si `mesures_v4` n'est pas « off ») : "chaine" (le calcul ci-dessus) ou
"silhouette" (defaut ; services/mesures_silhouette : les valeurs 21/27 viennent de « le corps qui tient dans la silhouette » ; la
chaine 21/27 est toujours calculee, pour les emplacements du plan et quelques lectures directes). Avec « actif » +
« silhouette », la methode repond aussi quand l'ANCIEN calcul a echoue (voir `secours`).

Une panne de cette chaine ne doit JAMAIS faire echouer une mesure par ailleurs reussie : toute erreur est journalisee
et la mesure est enregistree sans les champs v4.

ATTENTION : la methode « chaine » n'est calibree sur AUCUNE vraie personne (corps synthetiques seulement) ; « silhouette »
est reglee sur un petit groupe de volontaires.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any

from app.services.platform_settings import get_setting

logger = logging.getLogger(__name__)

MODES = ("off", "comparaison", "actif")
METHODES = ("chaine", "silhouette")

# Ancienne cle -> (nouvelle cle, meme definition ?). Source : services/patrons/corps.py (ALIAS) et mesures_v4/calculs.py.
# Les definitions changees ne sont PAS interchangeables : leur ecart n'est pas une erreur mais une autre mesure.
CORRESPONDANCE: dict[str, tuple[str | None, bool, str]] = {
    "chest": ("tour_poitrine", True, ""),
    "waist": ("tour_taille", True, ""),
    "hips": ("tour_bassin", True, ""),
    "biceps": ("tour_biceps", True, ""),
    "wrist": ("tour_poignet", True, ""),
    "sleeve_length": ("longueur_manche", True, ""),
    "shoulder": ("carrure_devant", False, "carrure : autre niveau de lecture (mi-emmanchure) ; ne pas confondre avec largeur_epaules"),
    "neck": ("tour_cou", False, "mi-cou -> base du cou"),
    "thigh": ("tour_cuisse", False, "haut de cuisse -> mi-cuisse"),
    "ankle": ("tour_cheville", False, "plus fin de la cheville -> passage du pied"),
    "back_length": ("longueur_dos", False, "haut des epaules -> taille devient bosse de la nuque (C7) -> taille"),
    "inseam": (None, False, "pas d'equivalent dans le protocole 21/27"),
}


def mode() -> str:
    try:
        m = get_setting("mesures_v4")
    except Exception:  # base injoignable : comportement d'avant
        return "off"
    return m if m in MODES else "off"


def methode() -> str:
    try:
        m = get_setting("mesures_methode")
    except Exception:
        return "silhouette"
    return m if m in METHODES else "silhouette"


def mode_reseau() -> str:
    """Reseau MindSpore (mesures_silhouette/reseau.py) : off, comparaison (jamais montre) ou actif (entre dans le resultat)."""
    try:
        m = get_setting("mesures_reseau")
    except Exception:
        return "off"
    return m if m in MODES else "off"


def _pic_memoire_mo() -> float | None:
    """Pic de memoire residente du processus (Mo), si on sait le lire."""
    try:
        import psutil

        mi = psutil.Process(os.getpid()).memory_info()
        return round(float(getattr(mi, "peak_wset", mi.rss)) / 1e6, 1)
    except Exception:
        try:
            import resource

            return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
        except Exception:
            return None


def _valeur(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: (None if x is None else round(float(x), 1)) for k, x in v.items()}
    return None if v is None else round(float(v), 1)


def _scalaire(v: Any) -> float | None:
    """Valeur utilisable pour un affichage ou un ecart : pour un dictionnaire d'arrets, l'arret « genou »."""
    if isinstance(v, dict):
        v = v.get("genou")
    return None if v is None else float(v)


def analyser(face: str, profil: str | None, dos: str | None, taille_cm: float, poids_kg: float, sexe: str) -> dict | None:
    """Analyse complete par la chaine 21/27. -> {data, plan, non_fiables, duree_s, pic_memoire_mo, vues} ou None.

    Leve rien d'attendu : None si la chaine ne trouve pas de personne sur la photo de face."""
    from .mesures_v4.calculs import calculer
    from .mesures_v4.plan_affichage import construire
    from .mesures_v4.vues import depuis_photos

    t0 = time.perf_counter()
    e = depuis_photos(face, profil, dos, taille_cm, poids_kg, sexe)
    if e is None:
        return None
    res = calculer(e)
    data = {k: _valeur(r.valeur) for k, r in res.items()}
    valeurs = {k: _scalaire(v) for k, v in data.items()}
    plan = construire(e, valeurs, res)
    non_fiables = {k: r.detail for k, r in res.items() if _scalaire(r.valeur) is None}
    return {
        "data": data,
        "plan": plan,
        "non_fiables": non_fiables,
        "vues": sorted(e.vues),
        "duree_s": round(time.perf_counter() - t0, 1),
        "pic_memoire_mo": _pic_memoire_mo(),
    }


def comparer(data_v1: dict, v4: dict) -> dict:
    """Ecarts entre l'ancien calcul (12 cles) et la nouvelle chaine : seulement des chiffres, pour l'administration."""
    paires = []
    for ancienne, (nouvelle, meme, note) in CORRESPONDANCE.items():
        a = data_v1.get(ancienne)
        b = _scalaire(v4["data"].get(nouvelle)) if nouvelle else None
        paires.append({
            "ancienne": ancienne, "nouvelle": nouvelle, "meme_definition": meme, "note": note,
            "valeur_ancienne": a, "valeur_nouvelle": b,
            "ecart": None if (a is None or b is None) else round(float(b) - float(a), 1),
        })
    return {
        "paires": paires, "vues": v4["vues"], "non_fiables": sorted(v4["non_fiables"]),
        "duree_s": v4["duree_s"], "pic_memoire_mo": v4["pic_memoire_mo"],
    }


def cles_anciennes(v4: dict) -> dict:
    """Valeurs de la nouvelle methode pour les anciennes cles DE MEME DEFINITION seulement (CORRESPONDANCE)."""
    out = {}
    for ancienne, (nouvelle, meme, _) in CORRESPONDANCE.items():
        valeur = _scalaire(v4["data"].get(nouvelle)) if nouvelle and meme else None
        if valeur is not None:
            out[ancienne] = valeur
    return out


def profil_non_lu(plan: dict | None) -> dict | None:
    """Methode « silhouette » demandee mais profil illisible : les valeurs viennent de la face seule, sans marge connue.
    Toutes les mesures sont alors a verifier au metre."""
    if not plan:
        return plan
    return {**plan, "mesures": [{**m, "au_metre": True} for m in plan.get("mesures", [])]}


def analyser_silhouette(front: str, side: str | None, taille_cm: float, poids_kg: float, sexe: str,
                        tenue: str | None, chaine: dict | None) -> dict | None:
    """Methode « silhouette ». Toute panne est journalisee et rend None."""
    try:
        from .mesures_silhouette.service import analyser as lire

        return lire(front, side, None, float(taille_cm), float(poids_kg), sexe, tenue, chaine)
    except Exception:
        logger.exception("Methode silhouette en erreur")
        return None


def analyser_pour_session(front: str | None, side: str | None, taille_cm: float | None, poids_kg: float | None,
                          sexe: str | None, data_v1: dict, tenue: str | None = None) -> dict | None:
    """Appel depuis la tache de mesure. -> {"data_v4", "plan_v4", "comparaison_v4"} ou None (reglage eteint, echec, rien)."""
    if mode() == "off":
        return None
    if not (front and taille_cm and poids_kg and sexe):
        return None
    silhouette = methode() == "silhouette"
    v4 = None
    try:
        v4 = analyser(front, side, None, float(taille_cm), float(poids_kg), sexe)
        if v4 is None:
            logger.info("Chaine 21/27 : aucune personne trouvee sur la photo de face")
    except Exception:
        logger.exception("Chaine 21/27 en erreur")
    utilisee = "chaine"
    if silhouette:
        nouveau = analyser_silhouette(front, side, taille_cm, poids_kg, sexe, tenue, v4)
        if nouveau is not None:
            v4, utilisee = nouveau, "silhouette"
    if v4 is None:
        return None
    try:
        comparaison = comparer(data_v1, v4)
        if silhouette:
            comparaison["methode"] = utilisee
            comparaison["indice_ampleur"] = v4.get("indice_ampleur")
            if v4.get("reseau"):
                comparaison["reseau"] = v4["reseau"]
        sortie = {"data_v4": v4["data"], "plan_v4": v4["plan"], "comparaison_v4": comparaison}
        if mode() == "actif" and v4.get("avertissements"):
            sortie["avertissements"] = v4["avertissements"]
        if mode() == "actif" and utilisee == "silhouette":
            # Une personne ne doit pas voir deux valeurs differentes : les anciennes cles de meme definition prennent les
            # nouvelles valeurs (l'ancienne reste dans la comparaison, faite ci-dessus).
            sortie["data_v1"] = cles_anciennes(v4)
        return sortie
    except Exception:
        logger.exception("Chaine 21/27 en erreur : mesure enregistree sans les champs v4")
        return None


def secours(front: str | None, side: str | None, taille_cm: float | None, poids_kg: float | None,
            sexe: str | None, tenue: str | None = None) -> dict | None:
    """L'ancien calcul a refuse les photos. Seulement avec « actif » + « silhouette » : la nouvelle methode repond-elle ?
    -> memes champs que `analyser_pour_session`, plus "data_v1" : les anciennes cles DE MEME DEFINITION seulement
    (CORRESPONDANCE). Les autres (cou, cuisse, cheville, carrure, longueur dos, entrejambe) restent vides."""
    try:
        if mode() != "actif" or methode() != "silhouette":
            return None
        if not (front and taille_cm and poids_kg and sexe):
            return None
        v4 = analyser_silhouette(front, side, taille_cm, poids_kg, sexe, tenue, None)
        if v4 is None:
            return None
        data_v1 = cles_anciennes(v4)
        data_v1["height_total"] = round(float(taille_cm), 1)
        comparaison = comparer({}, v4)
        comparaison["methode"] = "silhouette"
        comparaison["ancien_calcul"] = "echec"
        comparaison["indice_ampleur"] = v4.get("indice_ampleur")
        if v4.get("reseau"):
            comparaison["reseau"] = v4["reseau"]
        return {"data_v1": data_v1, "data_v4": v4["data"], "plan_v4": v4["plan"], "comparaison_v4": comparaison,
                "avertissements": v4.get("avertissements")}
    except Exception:
        logger.exception("Methode silhouette (secours) en erreur")
        return None
