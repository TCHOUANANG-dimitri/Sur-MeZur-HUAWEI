"""
Entraine le reseau de la methode « silhouette » avec Huawei MindSpore, puis ecrit app/services/mesures_silhouette/reseau_<F|H>.npz

    python scripts/entrainer_reseau_mindspore.py [--sexe F H] [--habits 48] [--tours 30] [--membres 6] [--lot 1024]

Donnees : ml/donnees_mannequins/mannequins_<F|H>.npz, environ 1 000 corps 3D Anny par sexe (Naver, Apache-2.0), contours
lus dans leurs images de synthese. AUCUNE donnee de personne. Chaque mannequin est habille `--habits` fois par calcul.

Le reseau donne une valeur ET son incertitude : l'erreur a reduire est la vraisemblance d'une loi normale (moyenne et variance).
Six petits reseaux apprennent ensemble ; chacun ignore un sixieme des corps, et leur desaccord mesure ce que les corps vus ne
disent pas. Deux mannequins sur huit ne sont jamais montres : un pour les choix, un pour le controle final (calibrer_fusion.py).
Sur processeur : quelques minutes par sexe. Chaque fichier de reseau garde sa recette (« recette »).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE), str(RACINE / "scripts")]
import fabriquer_base_silhouette as B  # noqa: E402
from app.services.mesures_silhouette import estimation as E  # noqa: E402
from app.services.mesures_silhouette import reseau as R  # noqa: E402
from app.services.mesures_silhouette.moteur_mindspore import construire, un_seul_fil  # noqa: E402

DONNEES = RACINE / "ml" / "donnees_mannequins"
CONTROLE, CHOIX = (0,), (4,)         # huitiemes des mannequins gardes pour le controle final et pour les choix
CACHES = CONTROLE + CHOIX
PART = {"moulant": .15, "ajuste": .25, "ordinaire": .45, "ample": .15}
BRUIT_REPERES = 2.0          # cm : ecart entre les reperes d'une photo et ceux d'une image de synthese
# Une vraie photo n'est pas une image de synthese : bras colles, cheveux, plis, contour imparfait. Ecart de lecture par vue
# (commun a toutes les hauteurs) puis par hauteur, en cm. Sans lui le reseau croit trop la silhouette (essai du 25/12/2026).
ECART_VUE, ECART_HAUTEUR = 1.5, 2.5
COUCHES = (64, 32)
MOYENNE_D_ABORD = 0.5        # « beta-NLL » : sans lui, le reseau se dit incertain au lieu d'apprendre les corps difficiles


def lisse(rng, n, m, l):
    """Meme bruit regulier que fabriquer_base_silhouette.lisse, calcule d'un bloc (20 fois plus vite)."""
    x = rng.normal(size=(n, m + 6 * l))
    k = np.exp(-.5 * (np.arange(-3 * l, 3 * l + 1) / l) ** 2)
    k /= np.sqrt((k ** 2).sum())
    noyau = np.zeros((m + 6 * l, m))
    for j in range(m):
        noyau[j:j + 6 * l + 1, j] = k
    return x @ noyau


B.lisse = lisse


def donnees(s: str) -> tuple[dict, np.ndarray]:
    """-> contours, taille et poids, reperes des mannequins ; huitieme de chacun."""
    with np.load(DONNEES / f"mannequins_{s}.npz", allow_pickle=False) as a:
        d = {k: a[k].astype(float) for k in a.files}
    return d, np.arange(len(d["X"])) % 8


def lectures(d: dict, idx: np.ndarray, habit: str, rng, defauts: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Mannequins habilles par calcul -> largeurs n x 3 x 11 et reperes n x 8. `defauts` : force des defauts d'une vraie photo
    (0 : image de synthese parfaite ; 1 : ceux de l'entrainement)."""
    n = len(idx)
    obs = B.largeurs(B.habiller(d["B"][idx], rng, habit))
    if defauts:
        obs = obs + defauts * (rng.normal(0, ECART_VUE, (n, 3, 1)) + ECART_HAUTEUR * lisse(rng, 3 * n, obs.shape[2], 2).reshape(obs.shape))
    return obs, d["P"][idx, :8] + rng.normal(0, BRUIT_REPERES, (n, 8))


def entrainer(s: str, habits: int, tours: int, membres: int, lot: int, graine: int = 0) -> None:
    import mindspore as ms
    import mindspore.nn as nn
    from mindspore import ops

    ms.set_seed(graine)
    un_seul_fil()
    rng = np.random.default_rng(graine)
    b = E.base()[s]
    d, pli = donnees(s)
    tr = np.flatnonzero(~np.isin(pli, CACHES))
    t0 = time.time()
    tirage = rng.choice(list(PART), habits, p=list(PART.values()))
    X = np.concatenate([R.entrees(b, d["X"][tr], *lectures(d, tr, h, rng), np.zeros(16)) for h in tirage])
    Y = np.tile(b["rY"][tr], (habits, 1))
    P = np.tile(pli[tr], habits)
    # variete realiste (ANSUR) : un corps rare compte moins
    w = np.tile(np.clip(np.exp(b["lp"][tr] - b["lp"].max()), .05, 1), habits)
    w = (w / w.mean()).astype(np.float32)
    mx, sx, my, sy = X.mean(0), X.std(0) + 1e-6, Y.mean(0), Y.std(0) + 1e-6
    Xn, Yn = np.clip((X - mx) / sx, -3, 3).astype(np.float32), ((Y - my) / sy).astype(np.float32)
    print(f"{s} : {len(X)} exemples, {X.shape[1]} entrees, {Y.shape[1]} mesures, {membres} reseaux ({time.time() - t0:.0f} s)", flush=True)

    dims = [X.shape[1], *COUCHES, 2 * Y.shape[1]]
    g = np.random.default_rng(graine + 1)
    net = construire([g.uniform(-1, 1, (membres, i, o)).astype(np.float32) / np.float32(np.sqrt(i)) for i, o in zip(dims, dims[1:])],
                     [np.zeros((membres, 1, o), np.float32) for o in dims[1:]])
    appris = [k for k in range(8) if k not in CACHES]
    siens = [np.flatnonzero(P != appris[m % len(appris)]) for m in range(membres)]
    pas = min(len(q) for q in siens) // lot
    lr = nn.cosine_decay_lr(1e-5, 2e-3 * (lot / 256) ** .5, pas * tours, pas, tours)     # lots plus grands, pas plus longs
    opt = nn.AdamWeightDecay(net.trainable_params(), learning_rate=lr, weight_decay=1e-2)

    def perte(x, y, p):
        m, v = net(x)
        e = 0.5 * (v + (y - m) ** 2 * ops.exp(-v)) * ops.stop_gradient(ops.exp(MOYENNE_D_ABORD * v))
        return (e.mean(2) * p).mean()

    grad = ms.value_and_grad(perte, None, opt.parameters)

    @ms.jit
    def etape(x, y, p):
        v, gr = grad(x, y, p)
        opt(gr)
        return v

    for t in range(tours):
        o = np.stack([q[rng.permutation(len(q))[:pas * lot]] for q in siens]).reshape(membres, pas, lot)
        cumul = 0.0
        for k in range(pas):
            i = o[:, k]
            cumul += float(etape(ms.Tensor(Xn[i]), ms.Tensor(Yn[i]), ms.Tensor(w[i])).asnumpy())
        if t % 5 == 4 or t == tours - 1:
            print(f"  tour {t + 1:3d}  perte {cumul / pas:.4f}  {time.time() - t0:.0f} s", flush=True)
    n = len(dims) - 1
    out = dict(mx=mx.astype(np.float32), sx=sx.astype(np.float32), my=my.astype(np.float32), sy=sy.astype(np.float32),
               couches=np.array(n), membres=np.array(membres), version=np.array(f"mindspore {ms.__version__}"),
               recette=np.array(f"{habits} habits, {tours} tours, lots de {lot}"))
    for i in range(n):
        out[f"w{i}"], out[f"b{i}"] = net.w[i].asnumpy(), net.b[i].asnumpy()
    np.savez_compressed(R.ICI / f"reseau_{s}.npz", **out)
    R.poids_reseau.cache_clear()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sexe", nargs="+", default=["F", "H"], choices=["F", "H"])
    ap.add_argument("--habits", type=int, default=48)
    ap.add_argument("--tours", type=int, default=30)
    ap.add_argument("--membres", type=int, default=6)
    ap.add_argument("--lot", type=int, default=1024, help="exemples par pas : plus grand = moins de pas, donc plus court")
    a = ap.parse_args()
    for s in a.sexe:
        entrainer(s, a.habits, a.tours, a.membres, a.lot)
