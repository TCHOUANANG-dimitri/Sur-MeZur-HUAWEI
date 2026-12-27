"""
Entraine le reseau de la methode « silhouette » avec Huawei MindSpore, puis ecrit app/services/mesures_silhouette/reseau_<F|H>.npz

    python scripts/entrainer_reseau_mindspore.py [--sexe F H] [--habits 24] [--tours 40]

Donnees : ml/donnees_mannequins/mannequins_<F|H>.npz, environ 1 000 corps 3D Anny par sexe (Naver, Apache-2.0), contours
lus dans leurs images de synthese. AUCUNE donnee de personne. Chaque mannequin est habille `--habits` fois par calcul.
Un mannequin sur huit n'est jamais vu a l'entrainement : c'est sur eux que l'erreur affichee est calculee.
Sur processeur : environ une minute par sexe.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "scripts"))
from app.services.mesures_silhouette import estimation as E  # noqa: E402
from app.services.mesures_silhouette import reseau as R  # noqa: E402
from app.services.mesures_silhouette.moteur_mindspore import construire  # noqa: E402
from fabriquer_base_silhouette import habiller, largeurs, lisse  # noqa: E402

DONNEES = RACINE / "ml" / "donnees_mannequins"
PART = {"moulant": .15, "ajuste": .25, "ordinaire": .45, "ample": .15}
BRUIT_REPERES = 2.0          # cm : ecart entre les reperes d'une photo et ceux d'une image de synthese
# Une vraie photo n'est pas une image de synthese : bras colles, cheveux, plis, contour imparfait. Ecart de lecture par vue
# (commun a toutes les hauteurs) puis par hauteur, en cm. Sans lui le reseau croit trop la silhouette (essai du 25/12/2026).
ECART_VUE, ECART_HAUTEUR = 1.5, 2.5
TOURS = ("tour_poitrine", "tour_taille", "tour_bassin")


def exemples(b: dict, d: dict, idx: np.ndarray, habit: str, rng, photo: bool = True) -> tuple[np.ndarray, np.ndarray]:
    obs = largeurs(habiller(d["B"][idx], rng, habit))
    if photo:
        n = len(idx)
        obs = obs + rng.normal(0, ECART_VUE, (n, 3, 1)) + ECART_HAUTEUR * lisse(rng, 3 * n, obs.shape[2], 2).reshape(obs.shape)
    rep = d["P"][idx, :8] + rng.normal(0, BRUIT_REPERES, (len(idx), 8))
    X = np.array([R.entrees(b, *d["X"][i], o, r, np.zeros(16)) for i, o, r in zip(idx, obs, rep)])
    return X, obs


def entrainer(s: str, habits: int, tours: int, graine: int = 0) -> dict:
    import mindspore as ms
    import mindspore.nn as nn
    from mindspore import ops

    ms.set_seed(graine)
    ms.set_device("CPU")
    rng = np.random.default_rng(graine)
    b = E.base()[s]
    with np.load(DONNEES / f"mannequins_{s}.npz", allow_pickle=False) as a:
        d = {k: a[k].astype(float) for k in a.files}
    n = len(d["X"])
    test = np.arange(n) % 8 == 0
    tr = np.flatnonzero(~test)
    t0 = time.time()
    noms = list(PART)
    tirage = rng.choice(noms, habits, p=list(PART.values()))
    X = np.concatenate([exemples(b, d, tr, h, rng)[0] for h in tirage])
    Y = np.tile(b["rY"][tr], (habits, 1))
    # variete realiste (ANSUR) : un corps rare compte moins
    w = np.tile(np.clip(np.exp(b["lp"][tr] - b["lp"].max()), .05, 1), habits)
    w = (w / w.mean()).astype(np.float32)
    mx, sx, my, sy = X.mean(0), X.std(0) + 1e-6, Y.mean(0), Y.std(0) + 1e-6
    Xn, Yn = np.clip((X - mx) / sx, -3, 3).astype(np.float32), ((Y - my) / sy).astype(np.float32)
    print(f"{s} : {len(X)} exemples, {X.shape[1]} entrees, {Y.shape[1]} mesures ({time.time() - t0:.0f} s)", flush=True)

    net = construire([X.shape[1], 64, 32, Y.shape[1]])
    lot, pas = 256, len(X) // 256
    lr = nn.cosine_decay_lr(1e-5, 2e-3, pas * tours, pas, tours)
    opt = nn.AdamWeightDecay(net.trainable_params(), learning_rate=lr, weight_decay=1e-2)

    def perte(x, y, p):
        return (ops.smooth_l1_loss(net(x), y, reduction="none").mean(1) * p).mean()

    grad = ms.value_and_grad(perte, None, opt.parameters)

    @ms.jit
    def etape(x, y, p):
        v, g = grad(x, y, p)
        opt(g)
        return v

    for t in range(tours):
        o = rng.permutation(len(X))
        cumul = 0.0
        for k in range(pas):
            i = o[k * lot:(k + 1) * lot]
            cumul += float(etape(ms.Tensor(Xn[i]), ms.Tensor(Yn[i]), ms.Tensor(w[i])).asnumpy())
        if t % 10 == 9 or t == tours - 1:
            print(f"  tour {t + 1:3d}  perte {cumul / pas:.4f}  {time.time() - t0:.0f} s", flush=True)
    out = dict(mx=mx.astype(np.float32), sx=sx.astype(np.float32), my=my.astype(np.float32), sy=sy.astype(np.float32),
               couches=np.array(3), version=np.array(f"mindspore {ms.__version__}"))
    for i in range(3):
        out[f"w{i}"], out[f"b{i}"] = net[2 * i].weight.asnumpy(), net[2 * i].bias.asnumpy()
    np.savez_compressed(R.ICI / f"reseau_{s}.npz", **out)
    R.poids_reseau.cache_clear()

    te = np.flatnonzero(test)
    cols = [str(c) for c in b["colonnes"]]
    j = [cols.index(k) for k in TOURS]
    bm = dict(b, lp=np.where(test, -1e9, b["lp"]))       # la moyenne ponderee ne voit pas non plus ces mannequins
    print("  mannequins jamais vus (images de synthese sans defaut), erreur moyenne en cm : poitrine taille bassin | toutes les mesures")
    for habit in noms:
        Xt, obs = exemples(b, d, te, habit, np.random.default_rng(99), photo=False)
        res = R.predire(s, Xt, "numpy")
        rep = Xt[:, 22:28]
        moy = []
        for i, o, r in zip(te, obs, rep):
            x = d["X"][i]
            complet = (E.G(*x) @ b["cP"])[:8].copy()
            complet[R.REPERES] += r
            moy.append(E.silhouette(bm, *x, o, np.r_[complet, np.zeros(8)], np.zeros(16), False) - E.corpulence(b, *x))
        ligne = []
        for nom, p in (("taille+poids", np.zeros_like(res)), ("moyenne", np.array(moy)), ("reseau", res)):
            e = p - b["rY"][te]
            e = np.abs(e - np.median(e, 0))
            ligne.append(f"{nom} {e[:, j].mean(0).round(1)} | {e.mean():.2f}")
        print(f"    {habit:10s} " + "   ".join(ligne), flush=True)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sexe", nargs="+", default=["F", "H"], choices=["F", "H"])
    ap.add_argument("--habits", type=int, default=24)
    ap.add_argument("--tours", type=int, default=40)
    a = ap.parse_args()
    for s in a.sexe:
        entrainer(s, a.habits, a.tours)
