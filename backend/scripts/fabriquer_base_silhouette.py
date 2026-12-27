"""
Fabrique app/services/mesures_silhouette/base_mannequins.npz (methode « le corps qui tient dans la silhouette »).

Poste de developpement seulement : lit les corps synthetiques Anny de pipeline_v4 (rendus et verites) et, pour le seul
a priori « variete des corps a taille et poids egaux », ANSUR II (domaine public). Le serveur n'a besoin ni de l'un ni de
l'autre. Aucune donnee de vraie personne de la collecte.

Licence des corps : Anny (Naver), Apache-2.0. Le fichier produit ne contient que des matrices calculees sur ces corps.

    python scripts/fabriquer_base_silhouette.py [--pipeline F:/.../pipeline_v4] [--ansur F:/.../ml/data/raw] [--cache DOSSIER]

Plusieurs minutes (lecture de 6 000 masques). `--cache` garde les lectures pour relancer en quelques secondes.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from app.services.mesures_silhouette import estimation as E  # noqa: E402
from app.services.mesures_silhouette import lecture as L  # noqa: E402

ANSUR_COL = ("chestcircumference", "waistcircumference", "buttockcircumference")
TOURS = ("tour_poitrine", "tour_taille", "tour_bassin")
# habillage numerique : (part du tissu qui tombe droit, ampleur moyenne par bord, variation)
HABITS = {"moulant": (.2, .4, .3), "ajuste": (.5, 1.0, .5), "ordinaire": (.8, 2.0, .6), "ample": (1.0, 3.5, .7)}
TENUE_HABIT = {"fitted": ("moulant", "ajuste"), "usual": ("ordinaire",), "loose": ("ample",)}


def lectures_mannequins(pipeline: Path, corps: list[dict], cache: Path | None) -> dict:
    import cv2
    f = None if cache is None else cache / "lectures_mannequins.npz"
    if f is not None and f.exists():
        a = np.load(f)
        return {int(i): (b, p) for i, b, p in zip(a["ids"], a["B"], a["P"])}
    out, t0 = {}, time.time()
    for n, d in enumerate(corps):
        dossier = pipeline / "synthetique" / "chaine" / str(d["id"])
        vues = {}
        try:
            for vue in ("face", "profil", "dos"):
                v = json.loads((dossier / vue / "vue.json").read_text(encoding="utf-8"))
                m = cv2.imread(str(dossier / vue / "masque.png"), 0) > 127
                vues[vue] = L.lire_masque(m, np.array(v["landmarks_px"], float), v["cm_par_px"], d["taille_cm"], vue)
        except Exception:
            continue
        if any(v is None for v in vues.values()):
            continue
        bords = np.array([vues[v][c] for v in ("face", "dos", "profil") for c in ("g", "d")], float)
        pts = np.r_[L.reperes(vues["face"], d["taille_cm"]), L.reperes(vues["dos"], d["taille_cm"])]
        out[d["id"]] = (bords, pts)
        if n % 200 == 0:
            print(f"  {n}/{len(corps)} {time.time() - t0:.0f} s", flush=True)
    if f is not None:
        cache.mkdir(parents=True, exist_ok=True)
        np.savez(f, ids=list(out), B=[v[0] for v in out.values()], P=[v[1] for v in out.values()])
    return out


def ansur(dossier: Path, sexe: str) -> tuple[np.ndarray, np.ndarray]:
    with open(dossier / ("ANSUR_II_%s.csv" % ("MALE" if sexe == "H" else "FEMALE")), encoding="latin-1") as g:
        r = csv.reader(g)
        t = next(r)
        lignes = list(r)
    if len(lignes[0]) == len(t) + 1:
        t = ["ligne"] + t
    i = {k: j for j, k in enumerate(t)}
    X = np.array([[float(l[i["stature_m"]]) * 100, float(l[i["weight_kg"]])] for l in lignes])
    Y = np.array([[float(l[i[k]]) / 10 for k in ANSUR_COL] for l in lignes])
    return X, Y


def lisse(rng, n, m, l):
    x = rng.normal(size=(n, m + 6 * l))
    k = np.exp(-.5 * (np.arange(-3 * l, 3 * l + 1) / l) ** 2)
    k /= np.sqrt((k ** 2).sum())
    return np.apply_along_axis(lambda v: np.convolve(v, k, "valid"), 1, x)[:, :m]


def habiller(B, rng, habit: str, plis=0.4):
    """B : n x 6 x len(Z). Vetement simple : le tissu tombe droit sous les saillies, ampleur variable avec la hauteur."""
    amax, emoy, evar = HABITS[habit]
    B = L.comble(B)
    n, _, m = B.shape
    O = np.empty_like(B)
    haut = int(np.argmin(abs(L.Z - 0.76)))
    zz = L.Z[None, :]
    ep = rng.gamma(2.0, emoy / 2.0, (n, 1))
    coupe = rng.uniform(.50, .62, (n, 1))
    bas = rng.uniform(.3, 1.0, (n, 1))
    for j in range(6):
        sg = -1 if j % 2 == 0 else 1
        b = sg * B[:, j]
        h = b.copy()
        for k in range(haut - 1, -1, -1):
            h[:, k] = np.maximum(b[:, k], h[:, k + 1])
        a = rng.uniform(0, amax, (n, 1))
        e = ep * rng.gamma(4.0, .25, (n, 1)) * np.clip(1 + evar * lisse(rng, n, m, 5), 0, None) + .1
        e = np.where(zz < coupe, e * bas, e)
        a_ = np.where(zz < coupe, a * .3, a)
        O[:, j] = sg * ((1 - a_) * b + a_ * h + e + plis * lisse(rng, n, m, 1))
    return O


def largeurs(B):
    B = L.comble(B)
    return np.stack([B[:, 1] - B[:, 0], B[:, 3] - B[:, 2], B[:, 5] - B[:, 4]], 1)[:, :, L.KU]


def construire(sexe: str, corps: list[dict], lus: dict, ansur_dir: Path) -> tuple[dict, dict]:
    M = [d for d in corps if d["sexe"] == ("male" if sexe == "H" else "female") and d["id"] in lus]
    B = np.array([lus[d["id"]][0] for d in M])
    P = np.array([lus[d["id"]][1] for d in M])
    X = np.array([[d["taille_cm"], d["poids_kg"]] for d in M])
    A = np.array([E.G(*x) for x in X])
    Lw = largeurs(B)
    cL = np.linalg.lstsq(A, Lw.reshape(len(M), -1), rcond=None)[0]
    cP = np.linalg.lstsq(A, P, rcond=None)[0]
    colonnes, valeurs = [], []
    for k, v in M[0]["verite"].items():
        for nom, lire in ([(f"{k}.{a}", lambda d, k=k, a=a: (d["verite"].get(k) or {}).get(a)) for a in v] if isinstance(v, dict)
                          else [(k, lambda d, k=k: d["verite"].get(k))]):
            y = np.array([lire(d) if isinstance(lire(d), (int, float)) else np.nan for d in M], float)
            if np.isfinite(y).sum() > 200:
                colonnes.append(nom)
                valeurs.append(y)
    Y = np.array(valeurs).T
    cY, rY = np.zeros((4, Y.shape[1])), np.zeros_like(Y)
    for j in range(Y.shape[1]):
        ok = np.isfinite(Y[:, j])
        cY[:, j] = np.linalg.lstsq(A[ok], Y[ok, j], rcond=None)[0]
        rY[:, j] = np.where(ok, Y[:, j] - A @ cY[:, j], 0.0)
    # a priori realiste : la variete des mannequins a taille et poids egaux est ramenee a celle d'ANSUR
    Xa, Ya = ansur(ansur_dir, sexe)
    Aa = np.array([E.G(*x) for x in Xa])
    Ra = Ya - Aa @ np.linalg.lstsq(Aa, Ya, rcond=None)[0]
    r = rY[:, [colonnes.index(k) for k in TOURS]]
    D = np.linalg.inv(np.cov(Ra.T)) - np.linalg.inv(np.cov(r.T))
    v, U = np.linalg.eigh(D)
    D = U @ np.diag(np.clip(v, 0, None)) @ U.T
    lp = -.5 * np.einsum("ij,jk,ik->i", r, D, r)
    b = dict(cL=cL.astype(np.float32), rL=(Lw.reshape(len(M), -1) - A @ cL).astype(np.float16), cP=cP.astype(np.float32),
             rP=(P - A @ cP).astype(np.float16), cY=cY.astype(np.float32), rY=rY.astype(np.float16),
             lp=lp.astype(np.float32), colonnes=np.array(colonnes))
    return b, dict(B=B, X=X, Y=Y, P=P)


def essai_tenue(b: dict, brut: dict, n: int = 250, graine: int = 5) -> dict:
    """Mannequins habilles, chacun retire de sa propre recherche. Rend estimations - verites par (reglage, habit)."""
    bf = {k: (v if v.dtype.kind == "U" else v.astype(float)) for k, v in b.items()}
    rng = np.random.default_rng(graine)
    te = np.sort(rng.choice(len(brut["X"]), n, replace=False))
    out = {}
    for habit in HABITS:
        obs = largeurs(habiller(brut["B"][te], rng, habit))
        for tenue in E.TENUES:
            err = []
            for i, o in zip(te, obs):
                garde = bf["lp"][i]
                bf["lp"][i] = -1e9
                est = E.silhouette(bf, *brut["X"][i], o, brut["P"][i], np.zeros(16), False, tenue)
                bf["lp"][i] = garde
                err.append(est - brut["Y"][i])
            out[tenue, habit] = np.array(err)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipeline", type=Path, default=Path("donnees_locales/pipeline_v4"))
    ap.add_argument("--ansur", type=Path, default=Path("donnees_locales/ml/data/raw"))
    ap.add_argument("--cache", type=Path, default=None)
    ap.add_argument("--sortie", type=Path, default=E.ICI / "base_mannequins.npz")
    a = ap.parse_args()
    corps = [json.loads(x) for x in open(a.pipeline / "synthetique" / "population" / "corps_recalcule.jsonl", encoding="utf-8")]
    lus = lectures_mannequins(a.pipeline, corps, a.cache)
    fichier = {}
    for s in "FH":
        b, brut = construire(s, corps, lus, a.ansur)
        cols = list(b["colonnes"])
        err = essai_tenue(b, brut)
        # decalage de tenue : ce que le reglage « usual » retire en trop (ou pas assez) sur un habit ordinaire, compare
        # au biais du reglage sur les habits qui lui correspondent.
        biais = {t: np.nanmedian(np.concatenate([err[t, h] for h in TENUE_HABIT[t]]), 0) for t in E.TENUES}
        for t in ("fitted", "loose"):
            b["tenue_" + t] = np.nan_to_num(biais["usual"] - biais[t]).astype(np.float32)
        print(f"\n{s} : {len(brut['X'])} mannequins, {len(cols)} colonnes")
        print("  erreur moyenne poitrine/taille/bassin (cm), 250 mannequins habilles, biais retire par reglage et habit")
        j = [cols.index(k) for k in TOURS]
        for habit in HABITS:
            ligne = []
            for t in E.TENUES:
                e = err[t, habit][:, j] - (biais[t][j])
                ligne.append(f"{t} " + "/".join(f"{v:.1f}" for v in np.abs(e).mean(0)))
            print(f"    habit {habit:10s}", " | ".join(ligne))
        for t in ("fitted", "loose"):
            print(f"  decalage de tenue {t:6s} poitrine/taille/bassin : " + "/".join(f"{v:+.1f}" for v in b['tenue_' + t][j]))
        fichier.update({f"{s}_{k}": v for k, v in b.items()})
    np.savez_compressed(a.sortie, **fichier)
    print(f"\n{a.sortie} : {a.sortie.stat().st_size / 1e6:.2f} Mo")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
