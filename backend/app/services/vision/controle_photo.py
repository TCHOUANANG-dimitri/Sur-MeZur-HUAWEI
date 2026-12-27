"""Contrôle d'une photo dès l'envoi, pour demander tout de suite de la reprendre.

Sans ce contrôle, le client attend la fin de la file et de l'analyse pour apprendre que
ses pieds étaient hors du cadre. Seuls les défauts francs sont refusés. Dans le doute, ou
si le contrôle lui-même échoue ou que le serveur est chargé, la photo passe : l'analyse
reste juge, et ce contrôle ne doit jamais bloquer une bonne photo.

Seuils choisis avec de la marge :
  visibilité de la tête >= 0,5 ; des pieds >= 0,5
  part de l'image, de la tête aux pieds >= 0,30
  largeur d'épaules / torse : face >= 0,40 ; profil <= 0,50

Position des bras, inclinaisons, lumière et netteté : AVERTISSEMENTS seulement (la photo passe),
sauf une image quasi noire ou totalement floue.
"""

from __future__ import annotations

import logging
import math
import threading
from pathlib import Path

from app.core.config import settings
from app.services import diagnostic_photos as diag

from . import pose as pose_mod

logger = logging.getLogger(__name__)

VIS_MIN = 0.5
# Pieds caches ou hors cadre : sans eux, pas d'echelle, donc aucune mesure. Orteils a 2,5 % sous le bord,
# chevilles dans l'image : acceptes.
PIEDS_VIS_MIN = 0.5
PIEDS_DEBORD = 1.05
PART_CORPS_MIN = 0.30
FACE_EPAULES_MIN = 0.40
PROFIL_EPAULES_MAX = 0.50

# Deux contrôles à la fois par processus ; au-delà, la photo passe sans attendre.
_places = threading.BoundedSemaphore(2)

BRAS_COLLES_MAX = 8.0        # degres, de face : les deux bras sous ce seuil
BRAS_ECARTES_MIN = 20.0      # degres, de profil
TORSE_MAX = {"face": 6.0, "profil": 9.0}
EPAULES_MAX = 10.0
SOMBRE, NOIRE = 50.0, 12.0   # luminosite mediane de la personne (0-255)
FLOUE, ILLISIBLE = 15.0, 1.5  # variance du laplacien, personne ramenee a 600 px de haut
# La personne seule ne dit rien de la lumiere : une peau foncee ou un vetement sombre devant un mur clair (ce que nous
# demandons) n'est ni un contre-jour ni une photo sombre.
CONTRE_JOUR_PERSONNE, FOND_EBLOUI = 80.0, 235.0
FOND_SOMBRE = 80.0           # photo sombre : le fond l'est aussi


def juger_pose(pose, vue: str) -> list[dict]:
    """Défauts francs (bloquants) lus sur les points : TOUTES les raisons."""
    bloque = lambda code: diag.probleme(code, vue, True)  # noqa: E731
    if pose is None:
        # De face comme de profil : sans le profil, le calcul se rabat sur la face seule et la poitrine s'est trompee de
        # 20 cm (1 personne sur 34 a la collecte, essai complet du 24/12). On redemande la photo.
        return [bloque("personne_absente")]
    out = []
    L = pose.landmarks
    pieds = [L[k] for k in (pose_mod.LEFT_ANKLE, pose_mod.RIGHT_ANKLE, pose_mod.LEFT_HEEL,
                            pose_mod.RIGHT_HEEL, pose_mod.LEFT_FOOT_INDEX, pose_mod.RIGHT_FOOT_INDEX)]
    if L[pose_mod.NOSE].visibility < VIS_MIN:
        out.append(bloque("tete_coupee"))
    chevilles = (L[pose_mod.LEFT_ANKLE], L[pose_mod.RIGHT_ANKLE])
    if (max(p.visibility for p in pieds) < PIEDS_VIS_MIN or max(p.y for p in chevilles) > pose.image_height
            or max(p.y for p in pieds) > pose.image_height * PIEDS_DEBORD):
        out.append(bloque("pieds_coupes"))
    else:
        tete = min(L[k].y for k in range(11))
        if (max(p.y for p in pieds) - tete) / pose.image_height < PART_CORPS_MIN:
            out.append(bloque("trop_loin"))
    torse = abs((L[pose_mod.LEFT_HIP].y + L[pose_mod.RIGHT_HIP].y) / 2
                - (L[pose_mod.LEFT_SHOULDER].y + L[pose_mod.RIGHT_SHOULDER].y) / 2)
    if torse > 0:
        epaules = abs(L[pose_mod.LEFT_SHOULDER].x - L[pose_mod.RIGHT_SHOULDER].x) / torse
        if vue == "face" and epaules < FACE_EPAULES_MIN:
            out.append(bloque("vue_face_attendue"))
        if vue == "profil" and epaules > PROFIL_EPAULES_MAX:
            out.append(bloque("vue_profil_attendue"))
    return out


def juger(pose, vue: str) -> str | None:
    """Premier message à montrer au client, ou None si la photo convient."""
    defauts = juger_pose(pose, vue)
    return diag.texte(defauts[:1]) if defauts else None


def angle(a, b) -> float:
    """Degrés entre le segment a-b et la verticale."""
    return math.degrees(math.atan2(abs(b[0] - a[0]), abs(b[1] - a[1])))


def juger_position(pose, vue: str) -> list[dict]:
    """Avertissements de position (jamais bloquants)."""
    if pose is None:
        return []
    L = pose.landmarks
    p = lambda i: (L[i].x, L[i].y)  # noqa: E731
    mil = lambda a, b: ((L[a].x + L[b].x) / 2, (L[a].y + L[b].y) / 2)  # noqa: E731
    out = []
    bras = [angle(p(e), p(w)) for e, w in ((pose_mod.LEFT_SHOULDER, pose_mod.LEFT_WRIST),
                                           (pose_mod.RIGHT_SHOULDER, pose_mod.RIGHT_WRIST)) if L[w].visibility >= VIS_MIN]
    if vue == "face" and len(bras) == 2 and max(bras) < BRAS_COLLES_MAX:
        out.append("bras_colles")
    if vue == "profil" and bras and max(bras) > BRAS_ECARTES_MIN:
        out.append("bras_ecartes")
    if angle(mil(pose_mod.LEFT_SHOULDER, pose_mod.RIGHT_SHOULDER), mil(pose_mod.LEFT_HIP, pose_mod.RIGHT_HIP)) > TORSE_MAX[vue]:
        out.append("corps_penche")
    if vue == "face":
        g, d = p(pose_mod.LEFT_SHOULDER), p(pose_mod.RIGHT_SHOULDER)
        if math.degrees(math.atan2(abs(g[1] - d[1]), abs(g[0] - d[0]))) > EPAULES_MAX:
            out.append("telephone_incline")
    return [diag.probleme(c, vue, False) for c in out]


def juger_image(gris, pose, vue: str) -> list[dict]:
    """Lumière et netteté, mesurées sur la personne. `gris` : image en niveaux de gris."""
    import cv2
    import numpy as np

    if pose is None:
        visibles = []
    else:
        visibles = [(q.x, q.y) for q in pose.landmarks if q.visibility >= 0.3]
    H, W = gris.shape
    if len(visibles) >= 4:
        xs, ys = zip(*visibles)
        x0, x1 = int(max(0, min(xs))), int(min(W, max(xs) + 1))
        y0, y1 = int(max(0, min(ys))), int(min(H, max(ys) + 1))
    else:
        x0, x1, y0, y1 = 0, W, 0, H
    personne = gris[y0:y1, x0:x1]
    if personne.shape[0] < 20 or personne.shape[1] < 10:
        return []
    lum = float(np.median(personne))
    echelle = 600.0 / personne.shape[0]
    petite = cv2.resize(personne, (max(1, round(personne.shape[1] * echelle)), 600), interpolation=cv2.INTER_AREA)
    net = float(cv2.Laplacian(petite, cv2.CV_64F).var())
    autour = np.ones(gris.shape, bool)
    autour[y0:y1, x0:x1] = False
    out = []
    fond = float(np.median(gris[autour])) if autour.sum() > gris.size * 0.1 else lum
    if lum < SOMBRE and fond < FOND_SOMBRE:
        out.append(diag.probleme("photo_sombre", vue, lum < NOIRE))
    elif lum < CONTRE_JOUR_PERSONNE and fond > FOND_EBLOUI:
        out.append(diag.probleme("contre_jour", vue, False))
    if pose is not None and lum >= NOIRE and net < FLOUE:      # personne non vue : c'est la seule raison utile
        out.append(diag.probleme("photo_floue", vue, net < ILLISIBLE))
    return out


def examiner(chemin: str | Path | None, vue: str) -> list[dict]:
    """Tous les problèmes d'une photo enregistrée. Liste vide si le contrôle n'a pas pu se faire."""
    if not chemin or not settings.vision_enabled or not settings.photo_precheck_enabled:
        return []
    if not pose_mod.is_available() or not _places.acquire(blocking=False):
        return []
    try:
        import cv2

        from .pipeline import _downscaled
        reduit = _downscaled(chemin)
        pose = pose_mod.extract_pose(reduit, settings.pose_min_detection_confidence)
        problemes = juger_pose(pose, vue)
        if not any(p["code"].startswith("vue_") for p in problemes):
            problemes += juger_position(pose, vue)      # mauvaise vue : la position n'y veut rien dire
        try:
            gris = cv2.imread(str(reduit), cv2.IMREAD_GRAYSCALE)
            if gris is not None:
                problemes += juger_image(gris, pose, vue)
        except Exception:
            logger.exception("Lumière et netteté non contrôlées (%s)", vue)
        return problemes
    except Exception:
        logger.exception("Contrôle de la photo %s impossible : elle passe", vue)
        return []
    finally:
        _places.release()


class Refus(str):
    """Message de refus (texte, comme avant) portant tous les problèmes de la photo."""

    problemes: list


def verifier(chemin: str | Path | None, vue: str) -> str | None:
    """Contrôle une photo enregistrée. None si elle n'a pas de défaut franc."""
    problemes = examiner(chemin, vue)
    bloquants = [p for p in problemes if p["bloquant"]]
    if not bloquants:
        return None
    refus = Refus(diag.texte(bloquants))
    refus.problemes = problemes
    return refus


def avertissements(chemin: str | Path | None, vue: str) -> list[dict]:
    return [p for p in examiner(chemin, vue) if not p["bloquant"]]
