"""
Entrées du pipeline v4 : une `Vue` par photo (face, profil, dos) et le résultat
de la production, obtenus de deux façons :

  - `depuis_photos` : les vraies photos, en appelant les briques de production
    sans les modifier (MediaPipe, SAM, échelle, modèles v3, corrections) ;
  - `depuis_cache_rd` : des points, masques et sorties déjà calculés et gardés sur le
    disque (pas de MediaPipe ni de SAM à relancer).

Les deux chemins produisent le même objet `Entree`, consommé par calculs.py.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from app.services.vision.pose import Landmark, PoseResult, WorldPoint  # noqa: E402

_ORIENTATION = {"face": "front", "profil": "side", "dos": "front"}


@dataclass
class Vue:
    nom: str                               # "face" | "profil" | "dos"
    pose: PoseResult
    cm_par_px: float | None
    masque: np.ndarray | None              # corps entier, bras compris (bool H x W)
    masque_sans_bras: np.ndarray | None    # bras effacés comme en production
    niveaux: dict | None = None            # face seulement : fractions de torse prod (chest/waist/hip)


@dataclass
class Entree:
    taille_cm: float
    poids_kg: float
    sexe: str                              # "male" | "female"
    vues: dict[str, Vue]
    features: dict[str, float]             # les variables de production (build_model_features)
    prod: dict[str, float]                 # les 12 mesures de production, corrections appliquées
    prod_brut: dict[str, float] = field(default_factory=dict)
    epaisseur_vetement_cm: float | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def femme(self) -> bool:
        return self.sexe == "female"


def _sexe(s: str) -> str:
    return "female" if (s or "").lower().startswith(("f", "w")) else "male"


def _epaisseur_depuis_features(f: dict) -> float | None:
    """La prod n'expose pas l'épaisseur, mais l'a soustraite des largeurs `_body`."""
    if "chestbreadth_body" in f and "chestbreadth" in f:
        return round((f["chestbreadth"] - f["chestbreadth_body"]) / 2.0, 2)
    return None


# ---------------------------------------------------------------------------
# Photos réelles (chaîne de production)
# ---------------------------------------------------------------------------

def depuis_photos(face: str | Path, profil: str | Path | None, dos: str | Path | None,
                  taille_cm: float, poids_kg: float, sexe: str) -> Entree | None:
    from app.core.config import settings
    from app.services.measurement_corrections import corriger_mesures
    from app.services.vision import pipeline as prod
    from app.services.vision import pose as pose_mod
    from app.services.vision import silhouette as sil
    from app.services.vision.scale import estimate_scale

    sexe = _sexe(sexe)
    resultat = prod.run(face, profil, taille_cm, poids_kg, sexe)
    if resultat is None:
        return None
    corrige = corriger_mesures(resultat.data, resultat.features, sexe)["corrige"]

    vues: dict[str, Vue] = {}
    for nom, chemin in (("face", face), ("profil", profil), ("dos", dos)):
        if not chemin:
            continue
        chemin = prod._downscaled(chemin)          # le MEME fichier que la prod
        pose = pose_mod.extract_pose(chemin, settings.pose_min_detection_confidence)
        if pose is None:
            continue
        masque = sil._body_mask(chemin, pose)
        sans_bras = None if masque is None else sil._mask_without_arms(masque, pose, _ORIENTATION[nom])
        niveaux = None
        if nom == "face":
            w = sil.measure_widths(chemin, pose, orientation="front")
            niveaux = None if w is None else {"chest": w.levels.chest, "waist": w.levels.waist,
                                              "hip": w.levels.hip}
        vues[nom] = Vue(nom, pose, estimate_scale(pose, taille_cm),
                        None if masque is None else np.asarray(masque, bool),
                        None if sans_bras is None else np.asarray(sans_bras, bool), niveaux)
    if "face" not in vues:
        return None
    return Entree(taille_cm, poids_kg, sexe, vues, dict(resultat.features), corrige,
                  prod_brut=dict(resultat.data),
                  epaisseur_vetement_cm=_epaisseur_depuis_features(resultat.features),
                  notes=list(resultat.notes))


# ---------------------------------------------------------------------------
# Lectures déjà calculées, gardées sur le disque
# ---------------------------------------------------------------------------

def _pose_depuis_json(info: dict) -> PoseResult:
    lm = [Landmark(*map(float, p[:4])) for p in info["landmarks_px"]]
    world = [WorldPoint(*map(float, p[:3])) for p in info["world_m"]] if info.get("world_m") else None
    w, h = info["image_wh"]
    return PoseResult(lm, int(w), int(h), world)


def _masque(png: Path) -> np.ndarray | None:
    import cv2
    m = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
    return None if m is None else m > 127


def depuis_cache_rd(dossier: str | Path) -> Entree:
    """`dossier` = un dossier par corps (sujet.json, face/, profil/)."""
    dossier = Path(dossier)
    s = json.loads((dossier / "sujet.json").read_text(encoding="utf-8"))
    vues: dict[str, Vue] = {}
    for nom in ("face", "profil", "dos"):
        d = dossier / nom
        if not (d / "vue.json").exists():
            continue
        info = json.loads((d / "vue.json").read_text(encoding="utf-8"))
        if not info.get("landmarks_px"):
            continue
        vues[nom] = Vue(nom, _pose_depuis_json(info), info.get("cm_par_px"),
                        _masque(d / "masque.png"), _masque(d / "masque_sans_bras.png"),
                        info.get("niveaux_torse") if nom == "face" else None)
    prod = s["prod"]
    features = dict(prod.get("variables", {}))
    corrige = dict(prod.get("corrige_deploye") or {})
    return Entree(float(s["taille_cm"]), float(s["poids_kg"]), _sexe(s["sexe"]), vues, features, corrige,
                  prod_brut=dict(prod.get("brut") or {}),
                  epaisseur_vetement_cm=s.get("epaisseur_vetement_cm") or _epaisseur_depuis_features(features),
                  notes=(["échec de la production sur ce sujet"] if prod.get("echec") else []))
