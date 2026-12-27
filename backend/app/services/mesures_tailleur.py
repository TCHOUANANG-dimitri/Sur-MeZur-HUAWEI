"""
Les mesures 21 (homme) / 27 (femme) du cote tailleur (cadre TAILLEUR_21_27_2512).

Tout depend du reglage serveur `mesures_v4` : hors « actif », `data_v4`, `silhouette` et `avertissements`
valent None dans les mesures du carnet et rien ne change.

`data_v4` : cle -> valeur en cm, ou cle -> {arret: valeur} pour `longueur_haut` et `longueur_jupe`.
La silhouette d'une personne qui a PARTAGE sa mesure par invitation n'est montree au tailleur que si le
texte d'accord qu'elle a lu la mentionnait (`silhouette_ok`).
"""
from __future__ import annotations

import math

from fastapi import HTTPException

from app.models.measurements import Measurement
from app.models.tailor_tools import TailorClientMeasurement

from app.services import chaine_v4, diagnostic_photos
from app.services.collecte_protocol import MESURES_TAILLEUR, mesures_du_sexe
from app.services.mesures_v4.definitions import ARRETS, PAR_CLE
from app.services.patrons.corps import PLAGES

# Longueurs « jusqu'a l'arret choisi » : valeur par arret.
A_ARRETS = ("longueur_haut", "longueur_jupe")
PLAGE_ARRET = (10.0, 180.0)        # de « taille » a « cheville » : la plage du moteur vaut pour le genou seulement
UNPROCESSABLE = 422

# Visiteur sans compte : meme PART visible qu'avec les 12 (5 sur 12), dans cet ordre de preference.
_APERCU = ("tour_poitrine", "tour_taille", "tour_bassin", "largeur_epaules", "longueur_pantalon", "longueur_manche",
           "tour_cou", "tour_biceps", "tour_poignet", "tour_cuisse", "carrure_devant")
_GENRE = {"female": "female", "male": "male", "femme": "female", "homme": "male", "f": "female", "m": "male"}


def actif() -> bool:
    return chaine_v4.mode() == "actif"


def sexe(genre: str | None) -> str | None:
    return _GENRE.get((genre or "").strip().lower())


def champs(mesure, data_v4: dict | None = None, silhouette_permise: bool = True) -> dict:
    """Les trois champs ajoutes a une mesure lue par le tailleur. `mesure` : la `Measurement` liee (ou None) ;
    `data_v4` : la saisie portee par la ligne du carnet, qui l'emporte."""
    vide = {"data_v4": None, "silhouette": None, "avertissements": None}
    if not actif():
        return vide
    valeurs = data_v4 or (mesure.data_v4 if mesure is not None else None)
    plan = (mesure.plan_v4 or None) if mesure is not None and silhouette_permise and valeurs else None
    return {
        "data_v4": valeurs or None,
        "silhouette": _accorder(plan, valeurs),
        "avertissements": diagnostic_photos.habiller(mesure.avertissements, "tailleur") if mesure is not None else None,
    }


def dernieres_valeurs(precedente, db) -> dict:
    return _valeurs(precedente, _liee(precedente, db))


# --- ce qui est pris au metre, ce qui reste estime ---------------------------------------------------------------

def _liee(row, db):
    return db.get(Measurement, row.measurement_id) if row is not None and row.measurement_id else None


def _valeurs(row, liee) -> dict:
    return (row.data_v4 if row is not None else None) or (liee.data_v4 if liee is not None else None) or {}


def _au_metre(row, valeurs: dict) -> list[str]:
    """Cles prises au metre. Une saisie au metre anterieure au suivi l'est tout entiere."""
    if row.suivi_v4 is not None:
        return [k for k in row.suivi_v4.get("pris_au_metre", []) if k in valeurs]
    return list(valeurs) if row.source == "manual" else []


def _a_confirmer(row, liee, valeurs: dict) -> list[str]:
    if row.suivi_v4 is not None:
        return [k for k in row.suivi_v4.get("a_confirmer", []) if k in valeurs]
    if row.source == "manual" or liee is None:
        return []
    return [
        m["cle"] for m in (liee.plan_v4 or {}).get("mesures", [])
        if m.get("cle") in valeurs and m.get("valeur") is not None
        and (m.get("au_metre") is True or ("au_metre" not in m and m.get("marge") is not None))
    ]


def _identique(avant, apres) -> bool:
    if isinstance(apres, dict):
        return isinstance(avant, dict) and all(_identique(avant.get(a), v) for a, v in apres.items())
    return isinstance(avant, (int, float)) and abs(float(avant) - apres) < 0.05


def suivre(precedente, db, saisie: dict, declarees: list[str] | None) -> dict:
    """Compare la saisie avec la derniere ligne du carnet de la meme personne : une valeur identique a
    l'estimation reste estimee (et garde son « a confirmer »), sauf si elle est declaree prise au metre."""
    liee = _liee(precedente, db)
    avant = _valeurs(precedente, liee)
    deja = set(_au_metre(precedente, avant)) if precedente is not None else set()
    pris = [k for k in saisie if k in (declarees or []) or k in deja or not _identique(avant.get(k), saisie[k])]
    estimees = [k for k in saisie if k not in pris]
    suivi = {"pris_au_metre": pris, "a_confirmer": [], "origine": None, "partage": None}
    if estimees:
        ancien = precedente.suivi_v4 or {}
        douteuses = set(_a_confirmer(precedente, liee, avant))
        suivi["a_confirmer"] = [k for k in estimees if k in douteuses]
        # La ligne dont vient la silhouette : si la personne retire son accord, elle disparait avec elle.
        suivi["origine"] = ancien.get("origine") or (precedente.id if precedente.measurement_id else None)
        suivi["partage"] = precedente.measurement_id if precedente.source == "invitation" else ancien.get("partage")
    return suivi


def oublier_partage(db, tailor_client_id: str, measurement_id: str | None) -> None:
    """Accord retire : les valeurs estimees reprises du partage quittent aussi les saisies au metre.
    Ce que le tailleur a lui-meme pris au metre lui reste."""
    if not measurement_id:
        return
    lignes = db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == tailor_client_id).all()
    for row in lignes:
        suivi = row.suivi_v4 or {}
        if suivi.get("partage") != measurement_id:
            continue
        pris = set(suivi.get("pris_au_metre", []))
        row.data_v4 = {k: v for k, v in (row.data_v4 or {}).items() if k in pris} or None
        estimees_anciennes = {a for a, n in chaine_v4.CORRESPONDANCE.items() if n and n not in pris}
        row.data = {k: v for k, v in (row.data or {}).items() if k not in estimees_anciennes}
        row.suivi_v4 = {"pris_au_metre": sorted(pris), "a_confirmer": [], "origine": None, "partage": None}
        if not row.data_v4 and not row.data:
            db.delete(row)


def de_la_ligne(row, db) -> dict:
    """Les champs 21/27 d'une ligne du carnet, pour le tailleur."""
    liee = _liee(row, db)
    permise = row.source != "invitation" or bool(row.silhouette_ok)
    out = champs(liee, row.data_v4, permise)
    out.update({"pris_au_metre": None, "a_confirmer": None})
    valeurs = out["data_v4"]
    if not valeurs:
        return out
    out["pris_au_metre"] = _au_metre(row, valeurs)
    out["a_confirmer"] = _a_confirmer(row, liee, valeurs)
    origine = (row.suivi_v4 or {}).get("origine")
    if origine:
        source = db.get(TailorClientMeasurement, origine)
        if source is not None and source.tailor_client_id == row.tailor_client_id:
            dessin = _liee(source, db)
            if dessin is not None and (source.source != "invitation" or bool(source.silhouette_ok)):
                plan = dessin.plan_v4
                if plan:
                    pris = set(out["pris_au_metre"])
                    # Seulement les mesures de cette ligne : le dessin ne dit rien de plus que le carnet.
                    plan = {**plan, "mesures": [m for m in plan.get("mesures", []) if m.get("cle") in valeurs]}
                    out["silhouette"] = plan_mis_a_jour(plan, {k: v for k, v in valeurs.items() if k in pris})
    return out


def _refus(message: str) -> HTTPException:
    return HTTPException(UNPROCESSABLE, message)


def _nombre(libelle: str, valeur, plage: tuple[float, float]) -> float:
    try:
        if isinstance(valeur, bool):
            raise ValueError
        f = float(valeur)
    except (TypeError, ValueError):
        raise _refus(f"{libelle} : valeur invalide")
    if not math.isfinite(f) or not plage[0] <= f <= plage[1]:
        raise _refus(f"{libelle} : entre {plage[0]:g} et {plage[1]:g} cm")
    return round(f, 1)


def valider(data_v4, genre: str | None, deja: dict | None = None) -> dict:
    """Saisie au metre : cles 21/27 du sexe, bornes de vraisemblance par mesure. Toute erreur = 422 clair.
    Reglage non « actif » : refusee. `deja` : les valeurs deja connues ; une estimation renvoyee telle quelle
    est gardee meme hors bornes, et une valeur vide (mesure non lue) est ignoree."""
    if not actif():
        raise _refus("La saisie des 21/27 mesures n'est pas activée.")
    if not isinstance(data_v4, dict) or not data_v4:
        raise _refus("Indiquez au moins une mesure")
    s = sexe(genre)
    permises = set(mesures_du_sexe(s)) if s else set(MESURES_TAILLEUR)
    inconnues = sorted(str(k) for k in data_v4 if k not in permises)
    if inconnues:
        raise _refus(f"Mesures inconnues pour cette personne : {', '.join(inconnues)}")
    out: dict = {}
    for cle, val in data_v4.items():
        if val is None:
            continue
        if cle in (deja or {}) and deja[cle] is not None and _renvoyee(deja[cle], val):
            out[cle] = val
            continue
        libelle = PAR_CLE[cle].libelle
        if cle in A_ARRETS:
            if not isinstance(val, dict) or not val or any(a not in ARRETS for a in val):
                raise _refus(f"{libelle} : indiquez {{arrêt: valeur}} ({', '.join(ARRETS)})")
            out[cle] = {a: _nombre(f"{libelle} ({a})", v, PLAGE_ARRET) for a, v in val.items()}
        else:
            out[cle] = _nombre(libelle, val, PLAGES[cle])
    if not out:
        raise _refus("Indiquez au moins une mesure")
    return out


def _renvoyee(avant, apres) -> bool:
    if isinstance(avant, dict) or isinstance(apres, dict):
        return isinstance(avant, dict) and isinstance(apres, dict) and bool(apres) and all(
            a in avant and _renvoyee(avant[a], v) for a, v in apres.items())
    return type(apres) in (int, float) and type(avant) in (int, float) and abs(float(avant) - apres) < 0.05


def anciennes(data_v4: dict) -> dict:
    """Les anciennes cles DE MEME DEFINITION (table CORRESPONDANCE), remplies depuis les 21/27."""
    return chaine_v4.cles_anciennes({"data": data_v4 or {}})


def pour_le_patron(data_v4: dict | None) -> dict:
    """Valeurs 21/27 utilisables par le moteur de patrons : une valeur par cle, dans ses bornes (une
    estimation hors bornes est laissee de cote plutot que de faire echouer tout le patron)."""
    out: dict = {}
    for cle, val in (data_v4 or {}).items():
        if isinstance(val, dict):
            val = val.get("genou")          # le moteur lit ces deux longueurs « au genou »
        if val is None or cle not in PLAGES:
            continue
        if PLAGES[cle][0] <= float(val) <= PLAGES[cle][1]:
            out[cle] = float(val)
    return out


def _accorder(plan: dict | None, valeurs: dict | None) -> dict | None:
    """Le dessin et `data_v4` ne disent jamais deux valeurs : seules celles qui different sont reportees."""
    if not plan:
        return plan
    ecarts = {}
    for m in plan.get("mesures", []):
        v = (valeurs or {}).get(m.get("cle"))
        if isinstance(v, dict):
            v = v.get("genou")
        if v is not None and m.get("valeur") is not None and v != m["valeur"]:
            ecarts[m["cle"]] = v
    return plan_mis_a_jour(plan, ecarts) if ecarts else plan


def plan_mis_a_jour(plan: dict | None, data_v4: dict) -> dict | None:
    """Le dessin porte les valeurs : une mesure saisie au metre y remplace l'estimation."""
    if not plan:
        return plan
    mesures = []
    for m in plan.get("mesures", []):
        v = data_v4.get(m.get("cle"))
        if isinstance(v, dict):
            v = v.get("genou")
        if v is None:
            mesures.append(m)
            continue
        propre = {k: x for k, x in m.items() if k not in ("non_fiable", "marge", "au_metre")}
        mesures.append({**propre, "valeur": v, "au_metre": False})
    return {**plan, "mesures": mesures}


def apercu_invite(data_v4: dict | None, genre: str | None) -> tuple[dict | None, list[str]]:
    """Visiteur sans compte : (valeurs visibles, cles retenues). Les valeurs retenues ne quittent pas le serveur."""
    if not data_v4:
        return None, []
    s = sexe(genre) or ("female" if "tour_dessous_poitrine" in data_v4 else "male")
    cles = [k for k in mesures_du_sexe(s) if k in data_v4]
    n = round(len(cles) * 5 / 12)
    visibles = [k for k in _APERCU if k in cles][:n]
    return {k: data_v4[k] for k in visibles}, [k for k in cles if k not in visibles]
