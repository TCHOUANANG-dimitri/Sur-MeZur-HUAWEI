"""
Reseau de neurones de la methode « silhouette », entraine avec Huawei MindSpore (scripts/entrainer_reseau_mindspore.py).

Memes entrees que la moyenne ponderee des mannequins (estimation.py) : taille, poids, largeurs de face et epaisseurs de
profil a 11 hauteurs, reperes du corps. Il prevoit l'ECART entre la personne et le corps moyen de meme taille et meme
poids, pour les 36 mesures de la base. Entraine sur des mannequins 3D Anny (Apache-2.0) habilles par calcul : aucune
donnee de personne.

Deux moteurs, memes poids, memes resultats (tests/test_reseau_mindspore.py) :
  - "mindspore" : dans un programme a part (moteur_mindspore.py), des que SMZ_MINDSPORE_PYTHON donne le Python ou MindSpore
    est installe ;
  - "numpy" : trois produits de matrices, sans cette variable ou si MindSpore tombe en panne.

Reglage `mesures_reseau` : "off", "comparaison" (calcule et garde pour l'administration, jamais montre) ou "actif" (defaut de
cette copie) : le reseau entre pour PART dans les mesures lues par la silhouette, la methode pour le reste. Seul, il est moins
juste que la methode sur de vraies personnes ; a 25 % il ne la degrade pas (README.md).
"""
from __future__ import annotations

import atexit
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
PART = 0.25          # part du reseau dans le resultat affiche, fixee avant la mesure sur les vraies personnes (25/12/2026)
# reperes utilises : hauteurs epaules, hanches, genoux ; largeur d'epaules ; bras et avant-bras (memes que TOLERANCE_REPERES)
REPERES = [0, 1, 2, 4, 6, 7]


def entrees(b: dict, taille: float, poids: float, obs: np.ndarray, reperes: np.ndarray, cp: np.ndarray) -> np.ndarray:
    """31 nombres : 22 ecarts de largeur (face, profil), 6 ecarts de reperes, taille, poids, IMC."""
    x = E.G(taille, poids)
    largeurs = (obs - (x @ b["cL"]).reshape(obs.shape))[[0, 2]].ravel()
    rep = (reperes[:8] - cp[:8] - (x @ b["cP"])[:8])[REPERES]
    return np.r_[largeurs, rep, taille, poids, x[3]]


@lru_cache(maxsize=2)
def poids_reseau(s: str) -> dict:
    with np.load(ICI / f"reseau_{s}.npz", allow_pickle=False) as a:
        return {k: a[k] for k in a.files}


class _Programme:
    """Le programme MindSpore, lance a la premiere demande et garde ouvert (demarrage : une dizaine de secondes)."""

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
        if self.p is not None:
            self.p.kill()
            self.p.wait(10)
            self.p.stdin.close()
            self.p = None

    def calculer(self, s: str, h: np.ndarray) -> np.ndarray:
        with self.verrou:
            try:
                if self.p is None or self.p.poll() is not None:
                    self._demarrer()
                self.p.stdin.write(json.dumps({"s": s, "x": h.tolist()}) + "\n")
                self.p.stdin.flush()
                d = self._lire(30)
            except Exception:
                self.arreter()          # repart de zero a la demande suivante
                raise
        if "y" not in d:
            raise RuntimeError(d.get("erreur", "reponse illisible"))
        return np.array(d["y"], np.float32)


_programme = _Programme()
atexit.register(_programme.arreter)


def _numpy(s: str, h: np.ndarray) -> np.ndarray:
    p = poids_reseau(s)
    n = int(p["couches"])
    for i in range(n):
        h = h @ p[f"w{i}"].T + p[f"b{i}"]
        if i < n - 1:
            h = np.maximum(h, 0.0)
    return h


def moteur() -> str:
    voulu = os.environ.get("SMZ_RESEAU_MOTEUR", "").lower()
    return "mindspore" if os.environ.get("SMZ_MINDSPORE_PYTHON") and voulu != "numpy" else "numpy"


def prechauffer() -> None:
    """Lance le programme MindSpore en fond, pendant la lecture des photos : personne n'attend son demarrage."""
    def lancer() -> None:
        try:
            predire("F", poids_reseau("F")["mx"][None, :], "mindspore")
        except Exception:
            logger.exception("MindSpore ne demarre pas")

    if moteur() == "mindspore" and (_programme.p is None or _programme.p.poll() is not None):
        threading.Thread(target=lancer, daemon=True).start()


def predire(s: str, X: np.ndarray, moteur_: str | None = None) -> np.ndarray:
    """X : n x 31 -> n x colonnes, ecarts en cm par rapport au corps moyen de meme taille et meme poids."""
    p = poids_reseau(s)
    # une lecture tres eloignee des mannequins est ramenee au bord du domaine appris : le reseau n'extrapole pas
    h = np.clip((np.atleast_2d(X) - p["mx"]) / p["sx"], -3.0, 3.0).astype(np.float32)
    h = _programme.calculer(s, h) if (moteur_ or moteur()) == "mindspore" else _numpy(s, h)
    return h * p["sy"] + p["my"]


@lru_cache(maxsize=1)
def decalages() -> dict:
    """Decalage par mesure (cm), regle comme celui de la methode : medianes seulement."""
    return json.loads((ICI / "calibrage_reseau.json").read_text(encoding="utf-8"))


def meler(res: dict, mesures: dict, part: float = PART) -> list[str]:
    """Fait entrer le reseau dans `res` (sortie de estimation.mesurer), sur place. Seulement les mesures lues par la silhouette ;
    une mesure a plusieurs arrets est decalee d'un bloc. -> cles modifiees."""
    changees = []
    for k, calcul in res["calculs"].items():
        v = res["data"].get(k)
        ref = v.get(E.ARRET_REFERENCE) if isinstance(v, dict) else v
        if calcul != "silhouette" or ref is None or k not in mesures:
            continue
        d = part * (mesures[k] - ref)
        res["data"][k] = {a: round(x + d, 1) for a, x in v.items()} if isinstance(v, dict) else round(v + d, 1)
        changees.append(k)
    return changees


def mesurer(lectures: dict, taille: float, poids: float, sexe: str, cal: dict | None = None, moteur_: str | None = None) -> dict:
    """-> {cle de l'application: cm}, decalages du reseau appliques."""
    from app.services.mesures_v4.definitions import mesures_du_sexe

    s = E.lettre(sexe)
    b = E.base()[s]
    deux = {v: lectures[v] for v in ("face", "profil")}
    obs, rep, _ = E.preparer(deux, taille)
    reg = (cal or E.calibrage())[s]["2"]
    valeurs = E.corpulence(b, taille, poids) + predire(s, entrees(b, taille, poids, obs, rep, np.array(reg["cp"])), moteur_)[0]
    cols = {str(c): i for i, c in enumerate(b["colonnes"])}
    out = {}
    for m in mesures_du_sexe("female" if s == "F" else "male"):
        r = reg["mesures"].get(m.cle)
        col = E.COLONNE.get(m.cle, m.cle)
        col = f"{col}.{E.ARRET_REFERENCE}" if m.cle in E.ARRETS else col
        if r is None or col not in cols:
            continue
        out[m.cle] = round(float(valeurs[cols[col]] + decalages()[s].get(m.cle, r["decalages"].get("silhouette", 0.0))), 1)
    return out
