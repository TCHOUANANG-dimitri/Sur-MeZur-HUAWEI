"""
Calcul des mesures a partir des lectures de silhouettes.

`base_mannequins.npz` (fabrique par scripts/fabriquer_base_silhouette.py) : matrices precalculees sur 1 000 corps Anny par
sexe (Anny, Naver, licence Apache-2.0) ; aucune donnee de personne. `calibrage.json` (scripts/calibrer_fusion.py) :
marges et choix du calcul par mesure, regles sur des corps virtuels gardes a part ; decalages nuls, aucun chiffre de personne.
`decalages_prives.json`, facultatif et absent de ce depot : voir decalages_prives().
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import lecture as L

logger = logging.getLogger(__name__)
ICI = Path(__file__).resolve().parent
PRIVES = ICI / "decalages_prives.json"
TENUES = ("fitted", "usual", "loose")
# Tolerance au tissu selon la tenue declaree, essayee sur des mannequins habilles par calcul.
REGLAGES_TENUE = {
    "fitted": dict(m=(2.0, 2.0, 3.5), tau=1.0, neff=3.0, dedans=0.8),
    "usual": dict(m=(3.0, 3.0, 5.0), tau=1.5, neff=3.0, dedans=0.8),
    "loose": dict(m=(5.0, 5.0, 9.0), tau=2.5, neff=2.0, dedans=0.8),
}
TOLERANCE_REPERES = np.array([2., 2., 2., 9e9, 2.5, 9e9, 2., 2.] * 2) * 1.4
# cle de l'application -> colonne de la base (noms anciens des mannequins ; « longueur_epaule » y designe la largeur
# d'epaules pointe a pointe)
COLONNE = {"longueur_devant": "taille_devant", "longueur_dos": "taille_dos", "largeur_epaules": "longueur_epaule"}
ARRETS = {"longueur_haut": ("taille", "bassin", "mi_cuisse", "genou", "mi_mollet", "cheville"),
          "longueur_jupe": ("mi_cuisse", "genou", "mi_mollet", "cheville")}
ARRET_REFERENCE = "genou"


@lru_cache(maxsize=1)
def base() -> dict:
    with np.load(ICI / "base_mannequins.npz", allow_pickle=False) as a:
        return {s: {k[2:]: (a[k] if a[k].dtype.kind == "U" else a[k].astype(float)) for k in a.files if k.startswith(s + "_")}
                for s in "FH"}


@lru_cache(maxsize=1)
def decalages_prives() -> dict:
    """L'ecart habituel entre un metre ruban et la meme mesure prise sur un corps 3D ne s'apprend que sur des personnes mesurees, avec leur
    accord. Qui en dispose pose ce fichier ici ; il est ignore par git et ne quitte pas son poste. D'origine il n'y en a pas : {}, et tout
    vient des corps virtuels. Forme : {"methode": comme calibrage.json, "fusion": {sexe: {photos: {mesure: [biais des 3 sources]}}}}."""
    if not PRIVES.exists():
        return {}
    try:
        d = json.loads(PRIVES.read_text(encoding="utf-8"))
    except ValueError as e:
        logger.warning("decalages_prives.json illisible, ignore : %s", e)
        return {}
    logger.info("Decalages prives lus : ils remplacent les reglages des corps virtuels")
    return d


@lru_cache(maxsize=1)
def calibrage() -> dict:
    return {**json.loads((ICI / "calibrage.json").read_text(encoding="utf-8")), **decalages_prives().get("methode", {})}


def lettre(sexe: str) -> str:
    return "F" if (sexe or "").lower().startswith(("f", "w")) else "H"


def G(taille: float, poids: float) -> np.ndarray:
    return np.array([1.0, taille, poids, poids / (taille / 100) ** 2])


def corpulence(b: dict, taille: float, poids: float) -> np.ndarray:
    """Toutes les colonnes d'apres la taille et le poids seuls."""
    return G(taille, poids) @ b["cY"]


def poids_mannequins(b: dict, x: np.ndarray, obs: np.ndarray, vues: tuple, tenue: str) -> np.ndarray:
    """Note de chaque mannequin : il ne doit pas depasser des contours ; plus il faut supposer de tissu, plus elle baisse.
    obs : 3 x 11 (face, dos, profil) ; vues : lesquelles comptent."""
    r = REGLAGES_TENUE[tenue]
    m, tau, neff, dedans = r["m"], r["tau"], r["neff"], r["dedans"]
    W = (x @ b["cL"]).reshape(obs.shape)[None] + b["rL"].reshape(-1, *obs.shape)
    e = obs[None] - W                                   # e > 0 : tissu
    lw = b["lp"].copy()
    for v in range(3):
        if not vues[v]:
            continue
        c = np.median(e[:, v], 1)
        t = tau + 0.25 * np.clip(c, 0, None)
        lw += (np.where(c < 0, -c ** 2 / (2 * dedans ** 2), -c / m[v])
               - neff * np.mean(np.clip(np.abs(e[:, v] - c[:, None]), 0, 6 * tau) ** 2, 1) / (2 * t ** 2))
    w = np.exp(lw - lw.max())
    return w / w.sum()


def loi_silhouette(b: dict, taille: float, poids: float, obs: np.ndarray, reperes: np.ndarray | None, cp: np.ndarray,
                   avec_dos: bool, tenue: str = "usual") -> tuple[np.ndarray, np.ndarray]:
    """Moyenne ponderee et dispersion (ecart-type, cm) de toutes les colonnes. reperes : 16 nombres (face, dos) ou 8 (face)."""
    x = G(taille, poids)
    w = poids_mannequins(b, x, obs, (1, 1 if avec_dos else 0, 1), tenue)
    lw = np.log(w + 1e-300)
    if reperes is not None:
        n = 16 if avec_dos else 8
        d = ((reperes[:n] - cp[:n] - (x @ b["cP"])[:n])[None] - b["rP"][:, :n]) ** 2 / TOLERANCE_REPERES[:n] ** 2
        lw = lw - .5 * d.sum(1)
    w = np.exp(lw - lw.max())
    w /= w.sum()
    ecart = w @ b["rY"]
    return x @ b["cY"] + ecart, np.sqrt(np.clip(w @ (b["rY"] - ecart) ** 2, 0, None))


def silhouette(b: dict, taille: float, poids: float, obs: np.ndarray, reperes: np.ndarray | None, cp: np.ndarray,
               avec_dos: bool, tenue: str = "usual") -> np.ndarray:
    """La moyenne seule."""
    return loi_silhouette(b, taille, poids, obs, reperes, cp, avec_dos, tenue)[0]


def preparer(lectures: dict, taille: float) -> tuple[np.ndarray, np.ndarray, bool]:
    """-> (largeurs 3 x 11, reperes, dos present)."""
    dos = "dos" in lectures
    obs = np.zeros((3, len(L.KU)))
    obs[0], obs[2] = L.largeurs(lectures["face"]), L.largeurs(lectures["profil"])
    rep = L.reperes(lectures["face"], taille)
    if dos:
        obs[1] = L.largeurs(lectures["dos"])
        rep = np.r_[rep, L.reperes(lectures["dos"], taille)]
    return obs, rep, dos


def indice_ampleur(lectures: dict, taille: float, poids: float, sexe: str) -> float:
    """cm de largeur : de combien la silhouette (face et profil) depasse le corps attendu pour cette taille, ce poids et
    ce sexe. Grand = vetement qui s'ecarte du corps ; tres negatif = taille ou poids saisis peu coherents."""
    b = base()[lettre(sexe)]
    attendu = (G(taille, poids) @ b["cL"]).reshape(3, len(L.KU))
    return float(np.mean([np.median(L.largeurs(lectures[v]) - attendu[i]) for i, v in ((0, "face"), (2, "profil"))]))


def mesurer(lectures: dict, taille: float, poids: float, sexe: str, tenue: str | None = None,
            directes: dict | None = None, cal: dict | None = None) -> dict:
    """lectures : {"face", "profil", "dos" facultatif} (sorties de lecture.lire_masque / lire_photo, deja controlees).
    directes : mesures de la chaine 21/27 actuelle, si elle a repondu ({cle: cm ou {arret: cm}}).
    -> {"data": {cle: valeur}, "marges": {cle: cm}, "au_metre": {cle: bool}, "calculs": {cle: nom}, "tenue": ...}"""
    from app.services.mesures_v4.definitions import mesures_du_sexe

    s = lettre(sexe)
    tenue = tenue if tenue in TENUES else "usual"
    b = base()[s]
    obs, rep, dos = preparer(lectures, taille)
    reg = (cal or calibrage())[s]["3" if dos else "2"]
    cp = np.array(reg["cp"])
    sil = silhouette(b, taille, poids, obs, rep, cp, dos, tenue)
    corp = corpulence(b, taille, poids)
    cols = {str(c): i for i, c in enumerate(b["colonnes"])}
    ecart_tenue = b.get("tenue_" + tenue)          # decalage de tenue, mesure sur mannequins habilles
    directes = directes or {}
    data, marges, au_metre, calculs = {}, {}, {}, {}
    for m in mesures_du_sexe("female" if s == "F" else "male"):
        k = m.cle
        r = reg["mesures"].get(k)
        if r is None:
            data[k] = None
            continue
        nom = r["calcul"]
        directe = directes.get(k)
        if isinstance(directe, dict):
            directe = directe.get(ARRET_REFERENCE)
        if nom == "directe" and directe is None:
            nom = r["repli"]
        col = COLONNE.get(k, k)

        def valeur(colonne: str) -> float:
            i = cols[colonne]
            v = corp[i] if nom == "corpulence" else sil[i] + (0.0 if ecart_tenue is None else ecart_tenue[i])
            return round(float(v + r["decalages"][nom]), 1)

        if k in ARRETS:
            if nom == "directe":
                brut = directes[k]
                data[k] = {a: round(float(v) + r["decalages"][nom], 1) for a, v in brut.items() if v is not None}
            else:
                data[k] = {a: valeur(f"{col}.{a}") for a in ARRETS[k]}
        elif nom == "directe":
            data[k] = round(float(directe) + r["decalages"][nom], 1)
        else:
            data[k] = valeur(col)
        marges[k], au_metre[k], calculs[k] = r["marges"][nom], r["au_metre"][nom], nom
    return {"data": data, "marges": marges, "au_metre": au_metre, "calculs": calculs, "tenue": tenue,
            "vues": 3 if dos else 2}
