"""
Lecture d'une vue : silhouette de TOUT le corps (vetement compris, sans effacer les bras), puis bords gauche et droit du
tronc a des hauteurs fixes (fraction de la taille au-dessus du sol), identiques dans toutes les vues.

`lire_masque` est une fonction pure (masque + points) : elle sert aussi a fabriquer la base de mannequins et au calibrage.
`lire_photo` appelle MediaPipe et MobileSAM, deja utilises par l'application.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

Z = np.arange(0.30, 0.901, 0.01)          # hauteurs lues / taille (le large intervalle sert a combler les trous)
ZU = np.arange(0.48, 0.681, 0.02)         # hauteurs utilisees par le calcul
KU = [int(np.argmin(abs(Z - z))) for z in ZU]
LARGEUR_PLAUSIBLE = {"face": (14.0, 120.0), "dos": (14.0, 120.0), "profil": (8.0, 100.0)}   # cm, mediane des hauteurs
NIVEAUX_MIN = 8                           # sur les 11 hauteurs utilisees


def lire_masque(m: np.ndarray, lm: np.ndarray, cmpx: float, taille: float, vue: str) -> dict | None:
    """m : masque booleen H x W ; lm : 33 x (x, y, ..., visibilite) en pixels. -> bords et reperes, en cm."""
    H, W = m.shape
    vis = lm[:, -1]
    pieds = [lm[i, 1] for i in (29, 30, 31, 32, 27, 28) if vis[i] >= .3]
    if not pieds or not cmpx:
        return None
    sol = max(pieds)
    mil = lambda a, b: (lm[a, :2] + lm[b, :2]) / 2
    ep, ha, ge = mil(11, 12), mil(23, 24), mil(25, 26)
    sens = 1.0
    if vue == "profil":   # devant = positif : direction talon -> pointe, sinon nez par rapport aux epaules
        d = sum((lm[a, 0] - lm[b, 0]) * (vis[a] + vis[b]) for a, b in ((31, 29), (32, 30)))
        if abs(d) < 5:
            d = lm[0, 0] - ep[0]
        sens = 1.0 if d > 0 else -1.0
    G, D = np.full(len(Z), np.nan), np.full(len(Z), np.nan)
    ys, xs = [ep[1], ha[1], ge[1]], [ep[0], ha[0], ge[0]]
    o = np.argsort(ys)
    for k, z in enumerate(Z):
        y = sol - z * taille / cmpx
        yi = int(round(y))
        if not 0 <= yi < H:
            continue
        cx = float(np.interp(y, np.array(ys)[o], np.array(xs)[o]))
        r = m[yi]
        c = int(np.clip(round(cx), 0, W - 1))
        if not r[c]:
            idx = np.flatnonzero(r)
            if idx.size == 0:
                continue
            n = int(idx[np.argmin(np.abs(idx - c))])
            if abs(n - c) * cmpx > 12:
                continue
            c = n
        nz = np.flatnonzero(~r[:c])
        g = int(nz[-1]) + 1 if nz.size else 0
        nz = np.flatnonzero(~r[c:])
        d = c + int(nz[0]) - 1 if nz.size else W - 1
        a, b = (g - cx) * cmpx, (d - cx) * cmpx
        if sens < 0:
            a, b = -b, -a
        G[k], D[k] = a, b
    z = {n: round(float((sol - lm[i, 1]) * cmpx / taille), 4) for n, i in
         dict(ep_g=11, ep_d=12, cd_g=13, cd_d=14, pg_g=15, pg_d=16, ha_g=23, ha_d=24, ge_g=25, ge_d=26, ch_g=27, ch_d=28).items()}
    x = {n: round(float((lm[i, 0] - ha[0]) * cmpx * sens), 2) for n, i in
         dict(ep_g=11, ep_d=12, cd_g=13, cd_d=14, pg_g=15, pg_d=16, ha_g=23, ha_d=24).items()}
    return {"g": np.round(G, 2), "d": np.round(D, 2), "z": z, "x": x}


def comble(b: np.ndarray) -> np.ndarray:
    """Trous -> interpolation le long de la hauteur (derniere dimension)."""
    b = np.array(b, float)
    i = np.arange(b.shape[-1])
    for q in b.reshape(-1, b.shape[-1]):
        k = np.isfinite(q)
        if k.any() and not k.all():
            q[~k] = np.interp(i[~k], i[k], q[k])
        elif not k.any():
            q[:] = 0
    return b


def largeurs(lecture: dict) -> np.ndarray:
    """Largeur (face, dos) ou epaisseur (profil) aux 11 hauteurs utilisees."""
    return (comble(lecture["d"]) - comble(lecture["g"]))[KU]


def reperes(lecture: dict, taille: float) -> np.ndarray:
    """8 reperes d'une vue de face ou de dos : hauteurs, largeurs d'epaules et de hanches, longueurs de bras."""
    z, x = lecture["z"], lecture["x"]
    m = lambda n: (z[n + "_g"] + z[n + "_d"]) / 2 * taille
    o = [m("ep"), m("ha"), m("ge"), m("ch"), abs(x["ep_g"] - x["ep_d"]), abs(x["ha_g"] - x["ha_d"])]
    bras = [[np.hypot(x["ep_" + c] - x["cd_" + c], (z["ep_" + c] - z["cd_" + c]) * taille),
             np.hypot(x["cd_" + c] - x["pg_" + c], (z["cd_" + c] - z["pg_" + c]) * taille)] for c in "gd"]
    return np.array(o + list(np.mean(bras, 0)))


def controler(lecture: dict | None, vue: str) -> str | None:
    """None si la lecture est exploitable, sinon la raison."""
    if lecture is None:
        return f"{vue} : pieds ou echelle non lisibles"
    if min(np.isfinite(lecture["g"][KU]).sum(), np.isfinite(lecture["d"][KU]).sum()) < NIVEAUX_MIN:
        return f"{vue} : silhouette incomplete entre la taille et le bassin"
    lo, hi = LARGEUR_PLAUSIBLE[vue]
    med = float(np.median(largeurs(lecture)))
    if not lo <= med <= hi:
        return f"{vue} : largeur de silhouette invraisemblable"
    return None


# --------------------------------------------------------------------------- photos (MediaPipe + SAM)
def masque_corps(predicteur, image_rgb: np.ndarray, lm: np.ndarray, empreinte: str | None = None) -> np.ndarray:
    """Masque « corps entier » : cadre autour des points + graines sur tronc, tete, cuisses et mollets."""
    H, W = image_rgb.shape[:2]
    v = lm[:, 3] >= 0.3
    x0, y0 = lm[v, 0].min(), lm[v, 1].min()
    x1, y1 = lm[v, 0].max(), lm[v, 1].max()
    h = y1 - y0
    boite = np.array([max(0, x0 - .10 * h), max(0, y0 - .12 * h), min(W - 1, x1 + .10 * h), min(H - 1, y1 + .05 * h)])
    mil = lambda a, b: (lm[a, :2] + lm[b, :2]) / 2
    ep, ha = mil(11, 12), mil(23, 24)
    g = [ep * .8 + ha * .2, (ep + ha) / 2, ha, lm[0, :2]]
    for hx, gn, an in ((23, 25, 27), (24, 26, 28)):
        if lm[gn, 3] >= .3:
            g.append((lm[hx, :2] + lm[gn, :2]) / 2)
        if lm[an, 3] >= .3:
            g.append((lm[gn, :2] + lm[an, :2]) / 2)
    g = np.array(g, np.float32)
    from app.services.vision import partage

    partage.encoder(predicteur, empreinte, image_rgb)        # encodage deja fait par l'ancien calcul
    masques, scores, _ = predicteur.predict(point_coords=g, point_labels=np.ones(len(g), np.int32), box=boite,
                                            multimask_output=True)
    gy, gx = np.clip(g[:, 1].astype(int), 0, H - 1), np.clip(g[:, 0].astype(int), 0, W - 1)
    return masques[int(np.argmax([s + mk[gy, gx].mean() for mk, s in zip(masques, scores)]))].astype(bool)


def lire_photo(chemin: str | Path, taille: float, vue: str) -> dict | None:
    """-> lecture + « image » (masque et points, pour le plan d'affichage), ou None si personne n'est lue."""
    import cv2

    from app.core.config import settings
    from app.services.vision import pipeline as prod
    from app.services.vision import partage
    from app.services.vision import pose as pose_mod
    from app.services.vision import silhouette as sil
    from app.services.vision.scale import estimate_scale

    reduit = prod._downscaled(chemin)
    pose = pose_mod.extract_pose(reduit, settings.pose_min_detection_confidence)
    image = cv2.imread(str(reduit))
    modele = sil._get_predictor()
    if pose is None or image is None or modele is None:
        return None
    # Predicteur propre a cet appel (meme modele, deja charge) : `set_image` garde un etat qu'une analyse
    # menee en parallele ecraserait.
    predicteur = type(modele)(modele.model)
    lm = np.array([[q.x, q.y, q.z, q.visibility] for q in pose.landmarks], float)
    masque = masque_corps(predicteur, cv2.cvtColor(image, cv2.COLOR_BGR2RGB), lm,
                          partage.empreinte(reduit))
    cmpx = estimate_scale(pose, taille)
    lecture = lire_masque(masque, lm, cmpx or 0.0, taille, vue)
    if lecture is not None:
        lecture["image"] = {"masque": masque, "points": lm, "cm_par_px": cmpx, "chemin": str(reduit)}
    return lecture
