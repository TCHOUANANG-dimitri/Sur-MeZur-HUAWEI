"""
Fusion bayesienne finale de la methode « silhouette » (copie Huawei), calculee avec MindSpore : une valeur et une marge
« ± » par mesure.

Trois sources parlent de la meme mesure, chacune avec une valeur et une dispersion :
  corpulence : l'a priori, taille et poids seuls (estimation.corpulence) ;
  silhouette : les corps virtuels qui tiennent dans la silhouette (estimation.loi_silhouette) ;
  reseau     : le reseau entraine avec MindSpore (reseau.predire).
Chaque source, une fois son biais retire, est une loi normale autour de la vraie valeur. Le resultat est le PRODUIT des trois
lois : une moyenne ou la source la plus precise pese le plus, au lieu de la part fixe de 25 % d'avant.

Les trois sources lisent les memes photos, la meme taille et le meme poids : elles se trompent en partie ENSEMBLE. Cette erreur
commune ne les departage pas ; elle est mise de cote et ajoutee a la marge finale. Sans cela, la meme information serait comptee
trois fois et la marge serait trop petite.

Deux garde-fous : aucune source ne pese plus de `part_max`, et la dispersion annoncee pour une personne ne peut s'ecarter de la
dispersion habituelle que dans les bornes `ecart_dispersion`.

`calibrage_fusion.json` (scripts/calibrer_fusion.py), par sexe, nombre de photos et mesure, dans l'ordre des trois sources :
  biais (cm), propre (dispersion propre a la source, cm), typique (dispersion habituelle annoncee, cm), commune (erreur commune et
  incertitude du calibrage, cm), au_metre (a confirmer au metre). Regle sur des corps virtuels seulement : les biais y sont nuls, la
  marge est celle du calcul, constatee sur des corps virtuels : elle ne dit pas l'ecart avec un metre ruban sur une vraie personne.
Aucun chiffre ne vient d'une personne ; seul le fichier facultatif de estimation.decalages_prives() peut changer les biais.
"""
from __future__ import annotations

import json
from functools import lru_cache

import numpy as np

from . import estimation as E
from . import reseau as R

SOURCES = ("corpulence", "silhouette", "reseau")


@lru_cache(maxsize=1)
def reglages() -> dict:
    g = json.loads((E.ICI / "calibrage_fusion.json").read_text(encoding="utf-8"))
    for s, photos in E.decalages_prives().get("fusion", {}).items():
        for vues, biais in photos.items():
            for k in biais.keys() & g[s][vues].keys():
                g[s][vues][k]["biais"] = biais[k]
    return g


def colonne(cle: str) -> str:
    c = E.COLONNE.get(cle, cle)
    return f"{c}.{E.ARRET_REFERENCE}" if cle in E.ARRETS else c


@lru_cache(maxsize=2)
def dispersion_a_priori(s: str) -> np.ndarray:
    """Variete (ecart-type, cm) des corps de meme taille et meme poids, ramenee a celle d'ANSUR (estimation, « lp »)."""
    b = E.base()[s]
    w = np.exp(b["lp"] - b["lp"].max())
    w /= w.sum()
    return np.sqrt(w @ (b["rY"] - w @ b["rY"]) ** 2)


def combiner(m: np.ndarray, d: np.ndarray, par: dict, part_max: float, ecart: tuple) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Le produit des lois normales, en NumPy (meme calcul que Moteur.fusion). m, d : ... x J x 3 ; par : tableaux J x 3 et J.
    -> valeur, dispersion (... x J) et poids des sources (... x J x 3)."""
    propre = par["propre"] * np.clip(d / par["typique"], *ecart)
    p = 1 / propre ** 2
    p = p / p.sum(-1, keepdims=True)
    libre = np.where(p < part_max, p, 0.0)                 # ce qui depasse la borne revient aux autres sources
    p = np.minimum(p, part_max)
    p = p + (1 - p.sum(-1, keepdims=True)) * libre / libre.sum(-1, keepdims=True)
    return (p * (m + par["biais"])).sum(-1), np.sqrt(par["commune"] ** 2 + (p ** 2 * propre ** 2).sum(-1)), p


def tableaux(par: list[dict]) -> dict:
    return {k: np.array([p[k] for p in par], float) for k in ("biais", "propre", "typique", "commune")}


def calculer(lectures: dict, taille: float, poids: float, sexe: str, tenue: str, moteur: str, cal: dict | None = None) -> dict:
    """-> {"cles", "valeurs", "dispersions", "poids" (J x 3), "reseau"} pour la photo de face et de profil, dos facultatif."""
    s = E.lettre(sexe)
    b = E.base()[s]
    obs, rep, dos = E.preparer(lectures, taille)
    vues = "3" if dos else "2"
    cp = np.array((cal or E.calibrage())[s][vues]["cp"])
    g = reglages()
    cles = list(g[s][vues])
    cols = {str(c): i for i, c in enumerate(b["colonnes"])}
    j = np.array([cols[colonne(k)] for k in cles])
    sil, dsil = E.loi_silhouette(b, taille, poids, obs, rep, cp, dos, tenue)
    sil = sil + b.get("tenue_" + tenue, 0.0)
    m = np.stack([E.corpulence(b, taille, poids), sil], 1)[j]
    d = np.stack([dispersion_a_priori(s), dsil], 1)[j]
    par = tableaux([g[s][vues][k] for k in cles])
    x = R.entrees(b, np.array([[taille, poids]]), obs[None], rep[None], cp)
    if moteur == "mindspore":
        q = R.programme.demander({"s": s, "x": R.reduire(s, x).tolist(), "vues": vues, "cles": cles, "j": j.tolist(),
                                  "m": [m.tolist()], "d": [d.tolist()], "biais": par["biais"].tolist()})
        y, e, p, r = (np.array(q[k][0]) for k in ("y", "e", "p", "r"))
    else:
        r, er = (a[0, j] for a in R.predire(s, x, "numpy"))
        r = r + m[:, 0]
        y, e, p = combiner(np.c_[m, r], np.c_[d, er], par, g["part_max"], g["ecart_dispersion"])
    if not (np.isfinite(y).all() and np.isfinite(e).all()):
        raise ValueError("fusion : valeur non finie")
    return {"cles": cles, "vues": vues, "valeurs": y, "dispersions": e, "poids": p, "reseau": r}


def appliquer(res: dict, f: dict, s: str) -> list[str]:
    """Ecrit la fusion dans `res` (sortie de estimation.mesurer), sur place : valeurs, marges, « a confirmer au metre ». Une mesure
    venue de la premiere chaine (« directe ») reste ce qu'elle est ; une mesure a plusieurs arrets est decalee d'un bloc.
    -> cles modifiees."""
    par, changees = reglages()[s][f["vues"]], []
    for k, y, e in zip(f["cles"], f["valeurs"], f["dispersions"]):
        v = res["data"].get(k)
        ref = v.get(E.ARRET_REFERENCE) if isinstance(v, dict) else v
        if ref is None or res["calculs"].get(k) not in ("silhouette", "corpulence"):
            continue
        res["data"][k] = {a: round(x + y - ref, 1) for a, x in v.items()} if isinstance(v, dict) else round(float(y), 1)
        res["marges"][k], res["au_metre"][k], res["calculs"][k] = round(float(e), 1), par[k]["au_metre"], "fusion"
        changees.append(k)
    return changees
