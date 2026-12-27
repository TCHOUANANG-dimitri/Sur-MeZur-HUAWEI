"""
Execute le reseau avec Huawei MindSpore dans un programme A PART, lance par reseau.py avec le Python ou MindSpore est installe
(variable SMZ_MINDSPORE_PYTHON). Pourquoi a part : MindSpore et MediaPipe exigent des versions differentes de protobuf et ne
tiennent pas dans le meme programme (constate le 25/12/2026).

Dialogue, une ligne JSON par echange : {"s": "F", "x": [[...31 nombres reduits...]]} -> {"y": [[...]]} ou {"erreur": "..."}.
Aucune dependance vers l'application : MindSpore et NumPy seulement.
"""
import json
import os
import sys
from pathlib import Path

SORTIE = sys.stdout


def construire(tailles: list):
    """Couches Dense + ReLU ; meme definition pour l'entrainement et l'execution."""
    import mindspore.nn as nn

    couches = []
    for i, (n, m) in enumerate(zip(tailles[:-1], tailles[1:])):
        couches.append(nn.Dense(n, m))
        if i < len(tailles) - 2:
            couches.append(nn.ReLU())
    return nn.SequentialCell(*couches)


def charger(s: str):
    import mindspore as ms
    import numpy as np

    with np.load(Path(__file__).resolve().parent / f"reseau_{s}.npz", allow_pickle=False) as a:
        p = {k: a[k] for k in a.files}
    n = int(p["couches"])
    net = construire([p["w0"].shape[1]] + [p[f"w{i}"].shape[0] for i in range(n)])
    for i in range(n):
        net[2 * i].weight.set_data(ms.Tensor(p[f"w{i}"]))
        net[2 * i].bias.set_data(ms.Tensor(p[f"b{i}"]))
    net.set_train(False)
    return net


def repondre(d: dict) -> None:
    SORTIE.write(json.dumps(d) + "\n")
    SORTIE.flush()


def main() -> None:
    import mindspore as ms
    import numpy as np

    ms.set_device("CPU")
    # la vraie sortie est gardee pour nos reponses ; les messages de MindSpore partent avec les erreurs
    global SORTIE
    SORTIE = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    reseaux = {s: charger(s) for s in "FH"}
    repondre({"pret": ms.__version__})
    for ligne in sys.stdin:
        try:
            d = json.loads(ligne)
            repondre({"y": reseaux[d["s"]](ms.Tensor(np.array(d["x"], np.float32))).asnumpy().tolist()})
        except Exception as e:  # une demande mal formee ne ferme pas le programme
            repondre({"erreur": str(e)[:300]})


if __name__ == "__main__":
    main()
