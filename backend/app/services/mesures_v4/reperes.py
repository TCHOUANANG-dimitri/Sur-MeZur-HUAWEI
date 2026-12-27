"""
Repères anatomiques lus sur une vue : niveaux verticaux et bords de silhouette.

Toutes les vues se rejoignent par la HAUTEUR AU-DESSUS DU SOL, en cm : chaque
photo a son propre cadrage et sa propre échelle, mais un repère du corps est à
la même hauteur sur les trois. `hauteur_cm(vue, y)` et `ligne_y(vue, h)`
passent de l'un à l'autre.

Conventions MediaPipe et production : y croît vers le bas ; le sol est le point
de pied visible le plus bas (comme scale.estimate_scale).
"""
from __future__ import annotations

import numpy as np

from .vues import Vue

from app.services.vision.pose import (  # noqa: E402
    LEFT_ANKLE, LEFT_FOOT_INDEX, LEFT_HEEL, LEFT_HIP, LEFT_KNEE, LEFT_SHOULDER, NOSE,
    RIGHT_ANKLE, RIGHT_FOOT_INDEX, RIGHT_HEEL, RIGHT_HIP, RIGHT_KNEE, RIGHT_SHOULDER,
)

PIEDS = (LEFT_HEEL, RIGHT_HEEL, LEFT_FOOT_INDEX, RIGHT_FOOT_INDEX, LEFT_ANKLE, RIGHT_ANKLE)
VIS_MIN = 0.3


# ---------------------------------------------------------------------------
# Lignes et hauteurs
# ---------------------------------------------------------------------------

def sol_y(vue: Vue) -> float | None:
    ys = [vue.pose.point(i).y for i in PIEDS if vue.pose.point(i).visibility >= VIS_MIN]
    return max(ys) if ys else None


def hauteur_cm(vue: Vue, y: float) -> float | None:
    sol = sol_y(vue)
    if sol is None or not vue.cm_par_px:
        return None
    return (sol - y) * vue.cm_par_px


def ligne_y(vue: Vue, h_cm: float) -> float | None:
    sol = sol_y(vue)
    if sol is None or not vue.cm_par_px:
        return None
    return sol - h_cm / vue.cm_par_px


def epaules_y(vue: Vue) -> float:
    return vue.pose.midpoint(LEFT_SHOULDER, RIGHT_SHOULDER)[1]


def hanches_y(vue: Vue) -> float:
    return vue.pose.midpoint(LEFT_HIP, RIGHT_HIP)[1]


def _moyenne_visible(vue: Vue, a: int, b: int) -> tuple[float, float]:
    pa, pb = vue.pose.point(a), vue.pose.point(b)
    if pa.visibility >= VIS_MIN and pb.visibility >= VIS_MIN:
        return (pa.x + pb.x) / 2, (pa.y + pb.y) / 2
    p = pa if pa.visibility >= pb.visibility else pb
    return p.x, p.y


def genou_y(vue: Vue) -> float:
    return _moyenne_visible(vue, LEFT_KNEE, RIGHT_KNEE)[1]


def cheville_y(vue: Vue) -> float:
    return _moyenne_visible(vue, LEFT_ANKLE, RIGHT_ANKLE)[1]


def centre_x(vue: Vue, y: float) -> float:
    """Axe du corps interpolé épaules -> hanches, prolongé verticalement (comme la prod)."""
    (sx, sy), (hx, hy) = vue.pose.midpoint(LEFT_SHOULDER, RIGHT_SHOULDER), vue.pose.midpoint(LEFT_HIP, RIGHT_HIP)
    t = 0.0 if hy == sy else max(0.0, min(1.0, (y - sy) / (hy - sy)))
    return sx + t * (hx - sx)


def niveau_torse_y(vue: Vue, frac: float) -> float:
    """Fraction de torse de la production (0 = épaules, 1 = hanches) -> ligne."""
    sy, hy = epaules_y(vue), hanches_y(vue)
    return sy + frac * (hy - sy)


# ---------------------------------------------------------------------------
# Silhouette
# ---------------------------------------------------------------------------

def segment(masque: np.ndarray, y: float, cx: float) -> tuple[int, int] | None:
    """Bords (gauche, droite) du segment CONTIGU contenant cx sur la ligne y.
    Même algorithme que silhouette._row_width_px de la production."""
    yi = int(max(0, min(masque.shape[0] - 1, round(y))))
    row = masque[yi]
    c = int(max(0, min(row.shape[0] - 1, round(cx))))
    if not row[c]:
        idx = np.where(row)[0]
        if idx.size == 0:
            return None
        c = int(idx[np.argmin(np.abs(idx - c))])
    g = d = c
    while g > 0 and row[g - 1]:
        g -= 1
    while d < row.shape[0] - 1 and row[d + 1]:
        d += 1
    return g, d


def largeur_cm(vue: Vue, masque: np.ndarray, y: float, cx: float | None = None) -> float | None:
    seg = segment(masque, y, centre_x(vue, y) if cx is None else cx)
    if seg is None or not vue.cm_par_px:
        return None
    return (seg[1] - seg[0] + 1) * vue.cm_par_px


def sens_avant(vue: Vue) -> int:
    """De profil : +1 si le devant du corps est vers les x croissants, -1 sinon.
    Lu sur le pied (bout du pied devant le talon), repli sur le nez."""
    for talon, bout in ((LEFT_HEEL, LEFT_FOOT_INDEX), (RIGHT_HEEL, RIGHT_FOOT_INDEX)):
        t, b = vue.pose.point(talon), vue.pose.point(bout)
        if t.visibility >= VIS_MIN and b.visibility >= VIS_MIN and abs(b.x - t.x) > 2:
            return 1 if b.x > t.x else -1
    nez = vue.pose.point(NOSE).x
    return 1 if nez > centre_x(vue, epaules_y(vue)) else -1


def bords_profil(vue: Vue, masque: np.ndarray, y: float) -> tuple[float, float] | None:
    """(x du devant, x du dos) sur la ligne y d'une vue de profil."""
    seg = segment(masque, y, centre_x(vue, y))
    if seg is None:
        return None
    g, d = seg
    return (d, g) if sens_avant(vue) > 0 else (g, d)


def _lisser(x: np.ndarray, k: int) -> np.ndarray:
    """Médiane glissante (retire les pics : pli, main, artefact de masque) puis
    moyenne glissante (retire l'escalier des pixels)."""
    if len(x) < k:
        return x
    h = k // 2
    pad = np.pad(x, h, mode="edge")
    med = np.array([np.median(pad[i:i + k]) for i in range(len(x))])
    pad = np.pad(med, h, mode="edge")
    return np.convolve(pad, np.ones(k) / k, mode="valid")


def chemin_bord_cm(vue: Vue, masque: np.ndarray, y0: float, y1: float, cote: str) -> float | None:
    """Longueur (cm) du bord avant ('devant') ou arrière ('dos') de la silhouette de
    profil entre deux lignes : le trajet du ruban qui suit le galbe.

    Le bord est lu ligne à ligne puis lissé sur ~2 cm : sans cela, l'escalier des
    pixels et les petits plis allongent le trajet de plusieurs centimètres."""
    if not vue.cm_par_px:
        return None
    a, b = sorted((y0, y1))
    ys, xs = [], []
    for y in np.arange(a, b + 1e-6, 1.0):
        bp = bords_profil(vue, masque, y)
        if bp is None:
            continue
        ys.append(y)
        xs.append(bp[0] if cote == "devant" else bp[1])
    if len(ys) < 3:
        return None
    k = max(3, int(round(2.0 / vue.cm_par_px)) | 1)        # fenêtre impaire ~2 cm
    xs = _lisser(np.asarray(xs, float), k)
    ys = np.asarray(ys, float)
    pas = max(1, int(round(1.0 / vue.cm_par_px)))           # un point par cm
    p = np.column_stack([xs, ys])[::pas]
    if len(p) < 2:
        return None
    return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum() * vue.cm_par_px
                 + abs(ys[-1] - p[-1, 1]) * vue.cm_par_px)


# ---------------------------------------------------------------------------
# Repères anatomiques
# ---------------------------------------------------------------------------

def entrejambe_y(vue: Vue, features: dict) -> float | None:
    """Vue de face : première ligne sous les hanches où l'axe du corps sort du masque
    (écart entre les jambes). Jupe, robe ou jambes serrées : repli sur la hauteur
    d'entrejambe de la production (features.crotchheight)."""
    m = vue.masque
    hy, gy = hanches_y(vue), genou_y(vue)
    if m is not None:
        for y in np.arange(hy, gy, 1.0):
            x = int(round(centre_x(vue, y)))
            yi = int(round(y))
            if 0 <= yi < m.shape[0] and 0 <= x < m.shape[1] and not m[yi, x]:
                return float(y)
    if "crotchheight" in features:
        return ligne_y(vue, features["crotchheight"])
    return None


# Repli quand le cou n'est pas lisible (masque coupé au col, cheveux) : la base du
# cou se trouve en moyenne à 13 % du torse au-dessus de la ligne des épaules
# (proportion déjà utilisée pour la silhouette de la landing).
REPLI_BASE_COU_TORSE = 0.13


def base_cou(vue: Vue) -> tuple[float, float | None, bool]:
    """Vue de face : (ligne, largeur cm ou None, lue_sur_photo) de la base du cou.

    On cherche le cou au plus fin entre le nez et la ligne des épaules, puis on
    redescend jusqu'à ce que la largeur dépasse 1,25 x ce minimum : c'est là que le
    cou s'évase vers les épaules. La recherche s'arrête à la ligne des ÉPAULES
    (articulations), jamais au-dessus du nez : une première version partait d'un
    « dessus d'épaule » lu en remontant une colonne du masque, qui filait dans la
    tête et les cheveux."""
    m = vue.masque
    sy, hy = epaules_y(vue), hanches_y(vue)
    repli = (sy - REPLI_BASE_COU_TORSE * (hy - sy), None, False)
    if m is None:
        return repli
    nez = vue.pose.point(NOSE).y
    ys = np.arange(nez + 0.15 * (sy - nez), sy, 1.0)
    larg = []
    for y in ys:
        seg = segment(m, y, centre_x(vue, y))
        larg.append(0.0 if seg is None else seg[1] - seg[0] + 1)
    larg = np.asarray(larg, float)
    # Masque coupé au col (vêtement seul détouré) : le cou n'est pas sur l'image.
    if not len(larg) or (larg > 0).mean() < 0.8:
        return repli
    k = int(np.argmin(np.where(larg > 0, larg, np.inf)))
    wmin = larg[k]
    for j in range(k, len(ys)):
        if larg[j] > 1.25 * wmin:
            return float(ys[j]), float(larg[j] * (vue.cm_par_px or 0)), True
    return repli


def haut_epaule_y(vue: Vue) -> float:
    """Vue de face : dessus de l'épaule près du cou (départ de la longueur du haut).
    C'est le point où l'épaule rejoint le cou, donc la hauteur de la base du cou."""
    return base_cou(vue)[0]


def aisselle_y(vue: Vue) -> float | None:
    """Vue de face ou de dos : première ligne sous les épaules où le bras se détache du
    torse (le segment contigu central devient plus étroit que l'étendue du masque).
    Bras collés au corps : repli à 20 % du torse (début de la bande poitrine prod)."""
    m = vue.masque
    sy, hy = epaules_y(vue), hanches_y(vue)
    repli = sy + 0.20 * (hy - sy)
    if m is None:
        return repli
    for y in np.arange(sy, sy + 0.45 * (hy - sy), 1.0):
        yi = int(round(y))
        idx = np.where(m[yi])[0]
        seg = segment(m, y, centre_x(vue, y))
        if seg is None or idx.size == 0:
            continue
        if (seg[1] - seg[0] + 1) < 0.92 * (idx.max() - idx.min() + 1):
            return float(y) + 2.0     # 2 px sous le décollement : le ruban passe sous l'aisselle
    return repli


def saillie_avant(vue: Vue, masque: np.ndarray, ya: float, yb: float, extremum: str = "max"):
    """Profil : ligne où le devant du corps avance le plus ('max', pointe de poitrine)
    ou le moins ('min', creux sous la poitrine) entre ya et yb. -> (y, avancée px)."""
    s = sens_avant(vue)
    best = None
    for y in np.arange(min(ya, yb), max(ya, yb), 1.0):
        bp = bords_profil(vue, masque, y)
        if bp is None:
            continue
        av = s * (bp[0] - centre_x(vue, y))
        if best is None or (av > best[1] if extremum == "max" else av < best[1]):
            best = (float(y), float(av))
    return best


def pli_fessier_y(vue: Vue, masque: np.ndarray, y_bassin: float, y_bas: float) -> float | None:
    """Profil : pli sous les fesses. Le bord arrière recule après la saillie des
    fessiers ; le pli est la ligne où il a perdu la moitié du chemin entre la saillie
    maximale et sa position au milieu de la cuisse."""
    s = sens_avant(vue)
    prof = []
    for y in np.arange(y_bassin - 0.1 * (y_bas - y_bassin), y_bas, 1.0):
        bp = bords_profil(vue, masque, y)
        if bp is not None:
            prof.append((y, -s * (bp[1] - centre_x(vue, y))))   # saillie arrière, px
    if len(prof) < 5:
        return None
    ys, sa = np.array(prof).T
    k = int(np.argmax(sa))
    cible = sa[k] - 0.5 * (sa[k] - sa[-1])
    for j in range(k, len(ys)):
        if sa[j] <= cible:
            return float(ys[j])
    return None
