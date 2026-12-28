"""
Execute le reseau et la fusion bayesienne avec Huawei MindSpore dans un programme A PART, lance par reseau.py avec le Python
ou MindSpore est installe (variable SMZ_MINDSPORE_PYTHON). Pourquoi a part : MindSpore et MediaPipe exigent des versions
differentes de protobuf et ne tiennent pas dans le meme programme (constate le 25/12/2026).

Dialogue, une ligne JSON par echange (n personnes a la fois) :
  reseau seul : {"s": "F", "x": n x 31}                                     -> {"y": n x 36, "e": n x 36}
  fusion      : + "vues": "2", "cles": [J mesures], "j": [J colonnes], "biais": J x 3 (cm), "m" et "d": n x J x 2 (taille et
                poids, corps virtuels : valeur et dispersion en cm)         -> {"y", "e": n x J, "p": n x J x 3, "r", "er": n x J}
  y : valeur, e : dispersion (cm), p : poids des trois sources, r et er : valeur et dispersion du reseau ; ou {"erreur": "..."}.
Aucune dependance vers l'application : MindSpore et NumPy seulement.
"""
import json
import os
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
SORTIE = sys.stdout
BORNE_LOG = 2.5              # logarithme de la variance (unites reduites) tenu entre -2,5 et 2,5 : une dispersion n'est jamais nulle


def un_seul_fil() -> None:
    """Processeur, un seul fil. MindSpore en ouvre 25 d'origine ; pour d'aussi petits calculs ils s'attendent les uns les autres
    (sur un ordinateur a deux coeurs deja occupe, l'entrainement n'avancait presque plus : constate le 28/12/2026)."""
    import mindspore as ms

    ms.set_device("CPU")
    try:
        ms.device_context.cpu.op_tuning.threads_num(1)
        ms.runtime.dispatch_threads_num(1)
    except RuntimeError:          # deja regle dans ce programme
        pass


def construire(poids: list, biais: list):
    """Ensemble de petits reseaux calcules d'un bloc : poids[i] membres x entrees x sorties. Meme definition pour l'entrainement
    et l'execution. Chaque membre donne, par mesure, une loi normale : moyenne et logarithme de la variance."""
    import mindspore as ms
    import mindspore.nn as nn
    from mindspore import ops

    class Reseau(nn.Cell):
        def __init__(self):
            super().__init__()
            self.w = ms.ParameterTuple([ms.Parameter(ms.Tensor(w), name=f"w{i}") for i, w in enumerate(poids)])
            self.b = ms.ParameterTuple([ms.Parameter(ms.Tensor(b), name=f"b{i}") for i, b in enumerate(biais)])
            self.n, self.j = len(poids), poids[-1].shape[2] // 2

        def construct(self, x):                         # membres x n x 31
            for i in range(self.n):
                x = ops.bmm(x, self.w[i]) + self.b[i]
                if i < self.n - 1:
                    x = ops.relu(x)
            return x[:, :, :self.j], BORNE_LOG * ops.tanh(x[:, :, self.j:] / BORNE_LOG)

    return Reseau()


class Moteur:
    """Les deux reseaux et les reglages de la fusion, prets a repondre."""

    def __init__(self):
        import mindspore as ms
        import numpy as np

        self.ms, self.np, self.reseaux = ms, np, {}
        for s in "FH":
            with np.load(ICI / f"reseau_{s}.npz", allow_pickle=False) as a:
                p = {k: a[k] for k in a.files}
            n = int(p["couches"])
            net = construire([p[f"w{i}"] for i in range(n)], [p[f"b{i}"] for i in range(n)])
            net.set_train(False)
            self.reseaux[s] = (net, int(p["membres"]), self.t(p["my"]), self.t(p["sy"]))
        self.reglages = json.loads((ICI / "calibrage_fusion.json").read_text(encoding="utf-8"))

    def t(self, a):
        return self.ms.Tensor(self.np.asarray(a, self.np.float32))

    def reseau(self, s, x):
        """Lois normales des membres reunies en une seule : la dispersion ajoute leur desaccord."""
        from mindspore import ops

        net, membres, my, sy = self.reseaux[s]
        m, v = net(ops.tile(self.t(x)[None], (membres, 1, 1)))
        moyenne = m.mean(0)
        variance = ops.exp(v).mean(0) + ((m - moyenne) ** 2).mean(0)
        return moyenne * sy + my, ops.sqrt(variance) * sy

    def fusion(self, s, vues, cles, m, d, biais):
        """Produit des lois normales des trois sources (fusion.py explique chaque ligne et fait le meme calcul avec NumPy)."""
        from mindspore import ops

        g = self.reglages
        par = [g[s][vues][k] for k in cles]
        lire = lambda nom: self.t([p[nom] for p in par])
        borne, (bas, haut) = g["part_max"], g["ecart_dispersion"]
        propre = lire("propre") * ops.clamp(d / lire("typique"), bas, haut)
        p = 1 / propre ** 2
        p = p / p.sum(-1, keepdims=True)
        libre = ops.where(p < borne, p, 0 * p)
        p = ops.minimum(p, borne * ops.ones_like(p))
        p = p + (1 - p.sum(-1, keepdims=True)) * libre / libre.sum(-1, keepdims=True)
        y = (p * (m + self.t(biais))).sum(-1)
        e = ops.sqrt(lire("commune") ** 2 + (p ** 2 * propre ** 2).sum(-1))
        return y, e, p

    def repondre(self, q: dict) -> dict:
        from mindspore import ops

        liste = lambda a: a.asnumpy().astype(float).tolist()
        y, e = self.reseau(q["s"], q["x"])
        if "cles" not in q:
            return {"y": liste(y), "e": liste(e)}
        m, d, j = self.t(q["m"]), self.t(q["d"]), self.ms.Tensor(q["j"], self.ms.int32)
        r, er = m[:, :, 0] + ops.gather(y, j, 1), ops.gather(e, j, 1)
        y, e, p = self.fusion(q["s"], q["vues"], q["cles"], ops.cat([m, r[:, :, None]], 2), ops.cat([d, er[:, :, None]], 2), q["biais"])
        return {"y": liste(y), "e": liste(e), "p": liste(p), "r": liste(r), "er": liste(er)}


def repondre(d: dict) -> None:
    SORTIE.write(json.dumps(d) + "\n")
    SORTIE.flush()


def main() -> None:
    import mindspore as ms

    un_seul_fil()
    # la vraie sortie est gardee pour nos reponses ; les messages de MindSpore partent avec les erreurs
    global SORTIE
    SORTIE = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    moteur = Moteur()
    repondre({"pret": ms.__version__})
    for ligne in sys.stdin:
        try:
            repondre(moteur.repondre(json.loads(ligne)))
        except Exception as e:  # une demande mal formee ne ferme pas le programme
            repondre({"erreur": str(e)[:300]})


if __name__ == "__main__":
    main()
