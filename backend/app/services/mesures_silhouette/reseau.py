"""
Reseau de neurones de la methode « silhouette », entraine avec Huawei MindSpore (scripts/entrainer_reseau_mindspore.py).

Memes entrees que la moyenne ponderee des mannequins (estimation.py) : taille, poids, largeurs de face et epaisseurs de
profil a 11 hauteurs, reperes du corps. Pour les 36 mesures de la base, il prevoit l'ECART entre la personne et le corps moyen
de meme taille et meme poids, ET sa propre incertitude. Six petits reseaux repondent chacun par une loi normale ; leur desaccord
s'ajoute a l'incertitude. Entraine sur des mannequins 3D Anny (Apache-2.0) habilles par calcul : aucune donnee de personne.

Il ne repond jamais seul : fusion.py le reunit avec les deux autres sources.

Calcul par MindSpore, dans un programme a part (moteur_mindspore.py), des que SMZ_MINDSPORE_PYTHON donne le Python ou il est
installe. Sans lui, pas de reseau : la methode « silhouette » repond comme dans l'application principale.
SMZ_RESEAU_MOTEUR=numpy refait le meme calcul en NumPy : controle des resultats et essais seulement.
"""
from __future__ import annotations

import atexit
import contextlib
import json
import logging
import os
import queue
import subprocess
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import estimation as E

logger = logging.getLogger(__name__)
ICI = Path(__file__).resolve().parent
BORNE_LOG = 2.5              # comme dans moteur_mindspore.py
# reperes utilises : hauteurs epaules, hanches, genoux ; largeur d'epaules ; bras et avant-bras (memes que TOLERANCE_REPERES)
REPERES = [0, 1, 2, 4, 6, 7]


def entrees(b: dict, X: np.ndarray, obs: np.ndarray, reperes: np.ndarray, cp: np.ndarray) -> np.ndarray:
    """n x 31 : 22 ecarts de largeur (face, profil), 6 ecarts de reperes, taille, poids, IMC.
    X : n x (taille, poids) ; obs : n x 3 x 11 ; reperes : n x 8 au moins."""
    A = np.array([E.G(*x) for x in X])
    largeurs = (obs - (A @ b["cL"]).reshape(obs.shape))[:, [0, 2]].reshape(len(A), -1)
    rep = (reperes[:, :8] - cp[:8] - (A @ b["cP"])[:, :8])[:, REPERES]
    return np.c_[largeurs, rep, A[:, 1:]]


@lru_cache(maxsize=2)
def poids_reseau(s: str) -> dict:
    with np.load(ICI / f"reseau_{s}.npz", allow_pickle=False) as a:
        return {k: a[k] for k in a.files}


def reduire(s: str, X: np.ndarray) -> np.ndarray:
    """Une lecture tres eloignee des mannequins est ramenee au bord du domaine appris : le reseau n'extrapole pas."""
    p = poids_reseau(s)
    return np.clip((np.atleast_2d(X) - p["mx"]) / p["sx"], -3.0, 3.0).astype(np.float32)


class _Programme:
    """Le programme MindSpore, lance a la premiere demande et garde ouvert (demarrage : 20 secondes, 105 sur un ordinateur tres charge)."""

    def __init__(self) -> None:
        self.verrou, self.p, self.lignes = threading.Lock(), None, None

    def _lire(self, delai: float) -> dict:
        ligne = self.lignes.get(timeout=delai)
        if not ligne:
            raise RuntimeError("le programme MindSpore s'est arrete")
        return json.loads(ligne)

    def _demarrer(self) -> None:
        # variables de NOTRE Python : gardees, elles feraient charger nos bibliotheques au lieu de celles de MindSpore
        env = {k: v for k, v in os.environ.items() if k.upper() not in ("__PYVENV_LAUNCHER__", "PYTHONPATH", "PYTHONHOME")}
        self.p = subprocess.Popen([os.environ["SMZ_MINDSPORE_PYTHON"], str(ICI / "moteur_mindspore.py")], text=True,
                                  encoding="utf-8", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        p, self.lignes = self.p, queue.Queue()

        def suivre(lignes=self.lignes):
            for ligne in p.stdout:
                lignes.put(ligne)
            lignes.put("")

        threading.Thread(target=suivre, daemon=True).start()
        logger.info("Reseau : MindSpore %s pret", self._lire(120)["pret"])

    def arreter(self) -> None:
        p, self.p = self.p, None                 # oublie d'abord : la demande suivante en lance un neuf, meme si l'arret traine
        if p is not None:
            p.kill()
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):      # ordinateur tres occupe : plus de 10 s
                p.wait(10)
                p.stdin.close()

    def demander(self, q: dict) -> dict:
        with self.verrou:
            try:
                if self.p is None or self.p.poll() is not None:
                    self._demarrer()
                self.p.stdin.write(json.dumps(q) + "\n")
                self.p.stdin.flush()
                d = self._lire(30)
            except Exception:
                self.arreter()          # repart de zero a la demande suivante
                raise
        if "y" not in d:
            raise RuntimeError(d.get("erreur", "reponse illisible"))
        return d


programme = _Programme()
atexit.register(programme.arreter)


def moteur() -> str | None:
    if os.environ.get("SMZ_RESEAU_MOTEUR", "").lower() == "numpy":
        return "numpy"
    return "mindspore" if os.environ.get("SMZ_MINDSPORE_PYTHON") else None


def prechauffer() -> None:
    """Lance le programme MindSpore en fond, pendant la lecture des photos : personne n'attend son demarrage."""
    def lancer() -> None:
        try:
            predire("F", poids_reseau("F")["mx"][None, :], "mindspore")
        except Exception:
            logger.exception("MindSpore ne demarre pas")

    if moteur() == "mindspore" and (programme.p is None or programme.p.poll() is not None):
        threading.Thread(target=lancer, daemon=True).start()


def predire(s: str, X: np.ndarray, moteur_: str) -> tuple[np.ndarray, np.ndarray]:
    """X : n x 31 -> valeurs et dispersions, n x 36, en cm : ecart avec le corps moyen de meme taille et meme poids."""
    h = reduire(s, X)
    if moteur_ == "mindspore":
        d = programme.demander({"s": s, "x": h.tolist()})
        return np.array(d["y"]), np.array(d["e"])
    p = poids_reseau(s)
    n = int(p["couches"])
    h = np.repeat(h[None], int(p["membres"]), 0)
    for i in range(n):
        h = np.matmul(h, p[f"w{i}"]) + p[f"b{i}"]
        if i < n - 1:
            h = np.maximum(h, 0.0)
    j = h.shape[2] // 2
    m, v = h[:, :, :j], BORNE_LOG * np.tanh(h[:, :, j:] / BORNE_LOG)
    return m.mean(0) * p["sy"] + p["my"], np.sqrt(np.exp(v).mean(0) + m.var(0)) * p["sy"]
