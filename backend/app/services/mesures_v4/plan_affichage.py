"""
Plan d'affichage des mesures sur la silhouette : pour chaque vue (face, profil, dos), le contour du corps detoure et la
GEOMETRIE de chaque zone mesuree (tour, cote, segment) avec son numero. Port, dans le depot, de
`pipeline_v4/affichage_mesures/construire_layout.py` (17/12/2026) : memes reperes que `calculs.py`, donc l'affichage montre
OU la chaine a lu chaque mesure.

Ce que le plan contient : contour, zones, numeros, libelles, valeurs. Ce qu'il ne contient JAMAIS : photo, miniature, point
du visage. La tete n'est donnee que par un cercle (centre, rayon) pour que l'interface la remplace par un ovale neutre.
Une mesure sans valeur porte `non_fiable` (raison) : l'interface ecrit « a prendre au metre », jamais un chiffre.
"""
from __future__ import annotations

import logging
import math

import numpy as np

from . import reperes as R
from .calculs import (DEMI_ECART_SUR_TOUR, SNP_AU_DESSUS_DU_CREUX_CM, _Contexte, calculer, largeur_cuisse_px,
                      plis_aisselle)
from .definitions import PAR_CLE
from .vues import Entree
from app.services.collecte_protocol import mesures_du_sexe
from app.services.vision.pose import (
    LEFT_ANKLE, LEFT_ELBOW, LEFT_HEEL, LEFT_HIP, LEFT_KNEE, LEFT_SHOULDER, LEFT_WRIST,
    RIGHT_ANKLE, RIGHT_ELBOW, RIGHT_HEEL, RIGHT_HIP, RIGHT_KNEE, RIGHT_SHOULDER, RIGHT_WRIST,
)

logger = logging.getLogger(__name__)

GROUPES = {"haut": "Cou, épaules, bras", "poitrine": "Poitrine", "taille": "Taille et bassin", "jambes": "Longueurs et jambes"}
GROUPE_DE = {}
for gid, (titre, cles) in {
    "haut": ("", ["tour_cou", "largeur_epaules", "longueur_epaule", "carrure_devant", "carrure_dos", "longueur_manche", "tour_biceps", "tour_poignet"]),
    "poitrine": ("", ["tour_poitrine", "tour_dessus_poitrine", "tour_dessous_poitrine", "ecart_poitrine", "hauteur_poitrine", "hauteur_dessus_poitrine", "hauteur_dessous_poitrine"]),
    "taille": ("", ["tour_taille", "longueur_devant", "longueur_dos", "tour_bassin", "hauteur_bassin", "hauteur_fessier", "hauteur_braguette"]),
    "jambes": ("", ["longueur_haut", "longueur_jupe", "longueur_pantalon", "tour_cuisse", "hauteur_cuisse", "hauteur_genou", "tour_cheville"]),
}.items():
    for c in cles:
        GROUPE_DE[c] = gid


# ------------------------------------------------------------------ géométrie
def contour(masque: np.ndarray) -> tuple[str, list[float]]:
    """Chemin SVG du contour extérieur du corps (plus grande composante) et sa boîte [x0, y0, x1, y1]."""
    import cv2
    m = (masque.astype(np.uint8)) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea)
    c = cv2.approxPolyDP(c, 1.6, True)[:, 0, :]
    d = "M" + " L".join(f"{x:.0f},{y:.0f}" for x, y in c) + " Z"
    x0, y0, w, h = cv2.boundingRect(c)
    return d, [float(x0), float(y0), float(x0 + w), float(y0 + h)]


def coupe_perp(masque: np.ndarray, p, direction, maxi=300, torse: np.ndarray | None = None):
    """Extrémités de la coupe du corps perpendiculaire à `direction`, passant par p.

    `torse` (masque du tronc SANS les bras) : la coupe s'arrête quand elle entre dans le tronc. Sans cela, un bras collé au
    torse (femmes fortes, corps #639) faisait traverser le buste au trait du tour de biceps."""
    d = np.asarray(direction, float)
    d = d / (np.linalg.norm(d) or 1.0)
    n = np.array([-d[1], d[0]])
    H, W = masque.shape
    ext = []
    for s in (-1, 1):
        t, last = 0.0, np.asarray(p, float)
        while t < maxi:
            q = np.asarray(p, float) + s * n * t
            x, y = int(round(q[0])), int(round(q[1]))
            if not (0 <= x < W and 0 <= y < H) or not masque[y, x]:
                break
            if torse is not None and t > 2.0 and torse[y, x]:
                break
            last, t = q, t + 1.0
        ext.append([float(last[0]), float(last[1])])
    return ext


def lisser(pts: np.ndarray, k: int = 9) -> np.ndarray:
    if len(pts) < k:
        return pts
    h = k // 2
    pad = np.pad(pts, ((h, h), (0, 0)), mode="edge")
    ker = np.ones(k) / k
    return np.column_stack([np.convolve(pad[:, i], ker, mode="valid") for i in range(2)])


def bord_profil(vp, masque, y0, y1, cote: str, pas=4):
    """Bord avant ('devant') ou arrière ('dos') du profil entre deux lignes, lissé : la courbe suivie par le ruban."""
    pts = []
    for y in np.arange(min(y0, y1), max(y0, y1) + 1e-6, pas):
        bp = R.bords_profil(vp, masque, float(y))
        if bp is not None:
            pts.append([bp[0] if cote == "devant" else bp[1], float(y)])
    if len(pts) < 3:
        return []
    a = lisser(np.array(pts), 7)
    return [[round(float(x), 1), round(float(y), 1)] for x, y in a]


# ------------------------------------------------------------------ construction
class Plan:
    def __init__(self, numeros: dict[str, int], valeurs: dict):
        self.numeros, self.valeurs, self.vues = numeros, valeurs, {}

    def zone(self, vue: str, cle: str, kind: str, ancre, **geo):
        if cle not in self.numeros:
            return
        self.vues[vue]["zones"].append({"cle": cle, "numero": self.numeros[cle], "kind": kind,
                                         "ancre": [round(float(ancre[0]), 1), round(float(ancre[1]), 1)],
                                         "geo": {k: (round(v, 1) if isinstance(v, float) else v) for k, v in geo.items()}})


def tour(P: Plan, vue, cle, y, masque, vv, cx=None, profondeur=None, x0=None, x1=None):
    if x0 is None:
        seg = R.segment(masque, y, vv_cx(vv, y) if cx is None else cx)
        if seg is None:
            return
        x0, x1 = seg
    ry = profondeur if profondeur is not None else max(8.0, 0.11 * (x1 - x0))
    P.zone(vue, cle, "tour", ((x0 + x1) / 2, y), x0=float(x0), x1=float(x1), y=float(y), ry=float(ry))


def vv_cx(v, y):
    return R.centre_x(v, y)


def cote_v(P, vue, cle, x, y0, y1, ref0, ref1):
    P.zone(vue, cle, "cote_v", (x, (y0 + y1) / 2), x=float(x), y0=float(y0), y1=float(y1), ref0=float(ref0), ref1=float(ref1))


def axes_cuisses(f, y) -> list[float]:
    """x de l'axe de chaque jambe visible à la hauteur y, la jambe DROITE du sujet d'abord. Mêmes points que
    calculs.calculer (vérifié par test_zones_chaine.py) ; la décision de lecture reste dans largeur_cuisse_px."""
    axes = []                                                     # (visibilité du genou, x)
    for hanche, genou in ((RIGHT_HIP, RIGHT_KNEE), (LEFT_HIP, LEFT_KNEE)):
        hp, kp = f.pose.point(hanche), f.pose.point(genou)
        t = (y - hp.y) / max(kp.y - hp.y, 1e-6)
        axes.append((kp.visibility, hp.x + t * (kp.x - hp.x)))
    return [x for vis, x in axes if vis >= R.VIS_MIN] or [max(axes)[1]]


def zone_cuisse(f, y) -> tuple[float, float, str] | None:
    """(x0, x1, comment) : le morceau de silhouette que la chaîne a retenu pour la cuisse."""
    centres = axes_cuisses(f, y)
    lu = largeur_cuisse_px(f.masque, y, centres)
    segs = [q for q in (R.segment(f.masque, y, x) for x in centres) if q is not None]
    if lu is None or not segs:
        return None
    largeur, comment = lu
    if comment.startswith("jambes jointes"):          # segment commun : moitié côté droit du sujet (gauche de l'image)
        return float(segs[0][0]), float(segs[0][0] + largeur - 1), comment
    if "moyenne" in comment:                          # moyenne des deux : on dessine la jambe droite
        q = segs[0]
    else:                                             # la plus étroite, ou la seule lisible
        q = min(segs, key=lambda s: abs(s[1] - s[0] + 1 - largeur))
    return float(q[0]), float(q[1]), comment


def construire(e: Entree, valeurs: dict, resultats: dict | None = None) -> dict:
    """Plan d'affichage de l'entree `e` (une analyse). `valeurs` : {cle: cm} ; `resultats` : sortie de `calculer(e)`
    (evite de la recalculer ; sinon elle est recalculee pour les statuts « non fiable »)."""
    sexe = e.sexe
    cles = mesures_du_sexe(sexe)
    numeros = {k: i + 1 for i, k in enumerate(cles)}
    P = Plan(numeros, valeurs)
    c = _Contexte(e)
    f, p, d = c.f, c.p, c.d
    cm = f.cm_par_px
    for nom, vue in e.vues.items():
        m = vue.masque_sans_bras if vue.masque_sans_bras is not None else vue.masque
        chemin, bbox = contour(vue.masque)
        nez = vue.pose.point(0)
        haut_tete = bbox[1]
        r_tete = 0.85 * max(nez.y - haut_tete, 20.0)          # demi-hauteur de tête ≈ 0,77 x (sommet -> nez) + marge
        oreilles = [vue.pose.point(i).x for i in (7, 8)]
        cx_tete = (nez.x + sum(oreilles)) / 3.0
        P.vues[nom] = {"tete": [round(float(cx_tete), 1), round(float(nez.y - 0.23 * (nez.y - haut_tete)), 1), round(float(r_tete), 1)],
                       "largeur": int(vue.pose.image_width), "hauteur": int(vue.pose.image_height), "contour": chemin,
                       "boite": bbox, "cm_par_px": round(float(vue.cm_par_px), 5), "zones": []}

    # niveaux (cm au-dessus du sol), partagés par les trois vues
    h = c.h
    h_cou = h(R.base_cou(f)[0])
    h_taille, h_bassin, h_genou = h(c.y_taille), h(c.y_bassin), h(c.y_genou)
    h_cheville, h_entre, h_mcuisse = h(c.y_cheville), h(c.y_entre), h(c.y_mi_cuisse)
    h_ais = h(c.y_aisselle)
    h_epaules = h(R.epaules_y(f))
    niv = f.niveaux or {}
    h_poitrine = h(R.niveau_torse_y(f, niv["chest"])) if "chest" in niv else None
    apex = c.apex()
    h_apex = None if apex is None else apex[0]
    h_dessous = None if h_apex is None else c.dessous_poitrine(h_apex)
    h_dessus = None if h_ais is None else h_ais - 4.0
    ax = c.ansur or {}
    h_c7 = ax.get("controle_nuque_sol")
    pli = None
    if c.m_profil is not None and h_mcuisse is not None and h_bassin is not None:
        yp = R.pli_fessier_y(p, c.m_profil, c.y_profil(h_bassin), c.y_profil(h_mcuisse))
        pli = None if yp is None else R.hauteur_cm(p, yp)

    # ------------------------------------------------------------------ FACE
    try:
        M = f.masque_sans_bras if f.masque_sans_bras is not None else f.masque
        sR = -1            # le côté DROIT du sujet est à gauche de l'image, de face
        cx = lambda y: R.centre_x(f, y)  # noqa: E731
        y_of = lambda hh: R.ligne_y(f, hh)  # noqa: E731
        pt = lambda i: f.pose.point(i)  # noqa: E731
        y_cou, w_cou, _ = R.base_cou(f)
        tour(P, "face", "tour_cou", y_cou, f.masque, f)
        if h_poitrine is not None:
            tour(P, "face", "tour_poitrine", y_of(h_poitrine), M, f)
        tour(P, "face", "tour_taille", c.y_taille, M, f)
        tour(P, "face", "tour_bassin", c.y_bassin, M, f)
        if sexe == "female":
            if h_dessus is not None:
                tour(P, "face", "tour_dessus_poitrine", y_of(h_dessus), M, f)
            if h_dessous is not None:
                tour(P, "face", "tour_dessous_poitrine", y_of(h_dessous), M, f)
        # cuisse : lecture de la chaîne (calculs.largeur_cuisse_px), dessinée sur une jambe
        if c.y_mi_cuisse is not None:
            lu = None if f.masque is None else zone_cuisse(f, c.y_mi_cuisse)
            if lu is None:                            # non lisible : repère indicatif autour de l'axe de la jambe
                x = axes_cuisses(f, c.y_mi_cuisse)[0]
                lu = (x - 8.0 / cm, x + 8.0 / cm, "")
            tour(P, "face", "tour_cuisse", c.y_mi_cuisse, M, f, x0=lu[0], x1=lu[1])
        # cheville : boucle talon + cou-de-pied, jambe droite
        a = pt(RIGHT_ANKLE)
        seg = R.segment(f.masque, a.y, a.x)
        if seg is not None:
            tour(P, "face", "tour_cheville", a.y, M, f, x0=seg[0], x1=seg[1], profondeur=9.0)
        # bras droit : biceps, poignet, manche
        sh, el, wr = pt(RIGHT_SHOULDER), pt(RIGHT_ELBOW), pt(RIGHT_WRIST)
        dir_bras = (el.x - sh.x, el.y - sh.y)
        mid = ((sh.x + el.x) / 2, (sh.y + el.y) / 2)
        e0, e1 = coupe_perp(f.masque, mid, dir_bras, torse=M)
        P.zone("face", "tour_biceps", "tour", mid, x0=e0[0], y=e0[1], x1=e1[0], y1=e1[1], ry=7.0, oblique=True)
        dir_av = (wr.x - el.x, wr.y - el.y)
        w0, w1 = coupe_perp(f.masque, (wr.x - dir_av[0] * 0.08, wr.y - dir_av[1] * 0.08), dir_av)
        P.zone("face", "tour_poignet", "tour", ((w0[0] + w1[0]) / 2, (w0[1] + w1[1]) / 2), x0=w0[0], y=w0[1], x1=w1[0], y1=w1[1], ry=5.0, oblique=True)
        pointe = (sh.x + sR * 0.045 * abs(pt(LEFT_SHOULDER).x - sh.x), sh.y)   # pointe d'épaule ≈ articulation + 4,5 % de la corde (acromion)
        P.zone("face", "longueur_manche", "polyligne", (el.x, el.y), points=[[pointe[0], pointe[1]], [el.x, el.y], [wr.x, wr.y]])
        # épaule : point d'épaule côté cou -> pointe
        half = (w_cou or 12.0) / cm / 2
        snp = (cx(y_cou) + sR * half, y_cou - SNP_AU_DESSUS_DU_CREUX_CM / cm)
        P.zone("face", "longueur_epaule", "polyligne", ((snp[0] + pointe[0]) / 2, (snp[1] + pointe[1]) / 2), points=[list(snp), list(pointe)])
        # carrure devant : mi-hauteur d'emmanchure
        y_mid = (c.y_aisselle + R.epaules_y(f)) / 2
        seg = R.segment(M, y_mid, cx(y_mid))
        if seg:
            P.zone("face", "carrure_devant", "ligne", ((seg[0] + seg[1]) / 2, y_mid), x0=float(seg[0]), x1=float(seg[1]), y=float(y_mid))
        # poitrine : pointes, hauteur, écart
        if apex is not None:
            ya = y_of(h_apex)
            tp = (e.prod.get("chest") or 90.0)
            demi = DEMI_ECART_SUR_TOUR * tp / cm
            apx = (cx(ya) + sR * demi, ya)
            P.zone("face", "hauteur_poitrine", "polyligne", ((snp[0] + apx[0]) / 2, (snp[1] + apx[1]) / 2), points=[list(snp), list(apx)])
            if sexe == "female":
                P.zone("face", "ecart_poitrine", "ligne", (cx(ya), ya), x0=cx(ya) - demi, x1=cx(ya) + demi, y=float(ya))
                if h_dessus is not None:
                    P.zone("face", "hauteur_dessus_poitrine", "cote_v", (apx[0], (ya + y_of(h_dessus)) / 2), x=apx[0], y0=float(y_of(h_dessus)), y1=float(ya), ref0=apx[0], ref1=apx[0])
                if h_dessous is not None:
                    P.zone("face", "hauteur_dessous_poitrine", "cote_v", (apx[0], (ya + y_of(h_dessous)) / 2), x=apx[0], y0=float(ya), y1=float(y_of(h_dessous)), ref0=apx[0], ref1=apx[0])
        # longueur devant / braguette (axe du corps)
        P.zone("face", "longueur_devant", "polyligne", (cx(c.y_taille), (y_cou + c.y_taille) / 2), points=[[cx(y_cou), y_cou], [cx(c.y_taille), c.y_taille]])
        if c.y_entre is not None:
            P.zone("face", "hauteur_braguette", "polyligne", (cx(c.y_taille), (c.y_taille + c.y_entre) / 2), points=[[cx(c.y_taille), c.y_taille], [cx(c.y_entre), c.y_entre]])
        # cotes latérales
        def jambe(y, cote):
            """Bord extérieur de la jambe (droite du sujet = gauche de l'image) à la hauteur y, sous l'entrejambe."""
            h_, k_, a_ = ((pt(RIGHT_HIP), pt(RIGHT_KNEE), pt(RIGHT_ANKLE)) if cote == "R"
                          else (pt(LEFT_HIP), pt(LEFT_KNEE), pt(LEFT_ANKLE)))
            x = float(np.interp(y, [h_.y, k_.y, a_.y], [h_.x, k_.x, a_.x]))
            s = R.segment(f.masque, y, x)
            return None if s is None else (s[0] if cote == "R" else s[1])

        def bord_droit(y):  # bord du corps côté droit du sujet (gauche de l'image)
            if c.y_entre is not None and y > c.y_entre + 10:
                v = jambe(y, "R")
                if v is not None:
                    return v
            s = R.segment(M, y, cx(y))
            return (s[0] if s else cx(y) - 120)

        def bord_gauche(y):
            if c.y_entre is not None and y > c.y_entre + 10:
                v = jambe(y, "L")
                if v is not None:
                    return v
            s = R.segment(M, y, cx(y))
            return (s[1] if s else cx(y) + 120)

        xg = min(bord_droit(c.y_taille), bord_droit(c.y_bassin))
        cote_v(P, "face", "hauteur_bassin", xg - 50, c.y_taille, c.y_bassin, bord_droit(c.y_taille), bord_droit(c.y_bassin))
        xl = min(xg, f.pose.point(RIGHT_WRIST).x)
        if sexe == "male":
            cote_v(P, "face", "hauteur_genou", xg - 100, c.y_taille, c.y_genou, bord_droit(c.y_taille), bord_droit(c.y_genou))
        cote_v(P, "face", "longueur_pantalon", xg - 150, c.y_taille, c.y_cheville, bord_droit(c.y_taille), bord_droit(c.y_cheville))
        xd = max(bord_gauche(c.y_taille), bord_gauche(c.y_bassin)) + 60
        if sexe == "male":
            cote_v(P, "face", "longueur_haut", xd, snp[1], c.y_genou, bord_gauche(snp[1] + 30), bord_gauche(c.y_genou))
        else:
            cote_v(P, "face", "longueur_jupe", xd, c.y_bassin, c.y_genou, bord_gauche(c.y_bassin), bord_gauche(c.y_genou))
        if c.y_mi_cuisse is not None:
            cote_v(P, "face", "hauteur_cuisse", xd + 55, c.y_mi_cuisse, c.y_genou, bord_gauche(c.y_mi_cuisse), bord_gauche(c.y_genou))

    except Exception as ex:  # une vue qui échoue ne doit pas faire perdre les autres
        logger.warning("plan d'affichage : vue de face en erreur : %r", ex)

    # ------------------------------------------------------------------ DOS
    try:
        if d is not None:
            Md = d.masque_sans_bras if d.masque_sans_bras is not None else d.masque
            cxd = lambda y: R.centre_x(d, y)  # noqa: E731
            yd = lambda hh: R.ligne_y(d, hh)  # noqa: E731
            ptd = lambda i: d.pose.point(i)  # noqa: E731
            # dos : le côté droit du sujet est à droite de l'image
            s_r, s_l = ptd(RIGHT_SHOULDER), ptd(LEFT_SHOULDER)
            ys = (s_r.y + s_l.y) / 2
            x_a, x_b = min(s_r.x, s_l.x) - 8, max(s_r.x, s_l.x) + 8
            P.zone("dos", "largeur_epaules", "arc", ((x_a + x_b) / 2, ys), x0=x_a, x1=x_b, y=float(ys - 6), fleche=26.0)
            # carrure dos : bouts = plis d'aisselle lus par la chaîne (calculs.plis_aisselle, au creux des
            # aisselles) ; le trait est tracé à mi-hauteur d'emmanchure, là où le ruban passe (définition)
            if sexe == "female":
                plis = plis_aisselle(d)
                if plis is not None:
                    gauche, droite, y_creux = plis
                else:                                 # non fiable : repère indicatif entre les points d'épaule
                    gauche, droite = sorted((s_l.x, s_r.x))
                    y_creux = R.aisselle_y(d)
                ym = (R.epaules_y(d) + y_creux) / 2
                P.zone("dos", "carrure_dos", "ligne", ((gauche + droite) / 2, ym), x0=float(gauche), x1=float(droite), y=float(ym))
            if h_c7 is not None and h_taille is not None:
                P.zone("dos", "longueur_dos", "polyligne", (cxd(yd(h_taille)), (yd(h_c7) + yd(h_taille)) / 2),
                       points=[[cxd(yd(h_c7)), yd(h_c7)], [cxd(yd(h_taille)), yd(h_taille)]])
            if sexe == "female" and pli is not None and h_taille is not None:
                xs = cxd(yd(h_taille)) + 55
                cote_v(P, "dos", "hauteur_fessier", xs, yd(h_taille), yd(pli), xs, xs)
            # rappel des tours (même numéro que de face)
            for cle, hh in (("tour_poitrine", h_poitrine), ("tour_taille", h_taille), ("tour_bassin", h_bassin)):
                if hh is not None:
                    tour(P, "dos", cle, yd(hh), Md, d)

    except Exception as ex:  # une vue qui échoue ne doit pas faire perdre les autres
        logger.warning("plan d'affichage : vue de dos en erreur : %r", ex)

    # ------------------------------------------------------------------ PROFIL
    try:
        if p is not None and c.m_profil is not None:
            mp = c.m_profil
            yp_ = lambda hh: R.ligne_y(p, hh)  # noqa: E731
            for cle, hh in (("tour_poitrine", h_poitrine), ("tour_taille", h_taille), ("tour_bassin", h_bassin),
                            ("tour_cuisse", h_mcuisse), ("tour_dessous_poitrine", h_dessous if sexe == "female" else None),
                            ("tour_dessus_poitrine", h_dessus if sexe == "female" else None)):
                if hh is None:
                    continue
                y = yp_(hh)
                seg = R.segment(mp, y, R.centre_x(p, y))
                if seg:
                    P.zone("profil", cle, "profondeur", ((seg[0] + seg[1]) / 2, y), x0=float(seg[0]), x1=float(seg[1]), y=float(y))
            if h_cou is not None and h_taille is not None:
                courbe = bord_profil(p, mp, yp_(h_cou), yp_(h_taille), "devant")
                if courbe:
                    P.zone("profil", "longueur_devant", "polyligne", courbe[len(courbe) // 2], points=courbe)
            if h_c7 is not None and h_taille is not None:
                courbe = bord_profil(p, mp, yp_(h_c7), yp_(h_taille), "dos")
                if courbe:
                    P.zone("profil", "longueur_dos", "polyligne", courbe[len(courbe) // 2], points=courbe)
            if sexe == "female" and pli is not None and h_taille is not None:
                courbe = bord_profil(p, mp, yp_(h_taille), yp_(pli), "dos")
                if courbe:
                    P.zone("profil", "hauteur_fessier", "polyligne", courbe[len(courbe) // 2], points=courbe)
            if apex is not None:
                ya = yp_(h_apex)
                bp = R.bords_profil(p, mp, ya)
                if bp:
                    if sexe == "female" and h_dessus is not None:
                        courbe = bord_profil(p, mp, ya, yp_(h_dessus), "devant")
                        if courbe:
                            P.zone("profil", "hauteur_dessus_poitrine", "polyligne", courbe[len(courbe) // 2], points=courbe)
                    if sexe == "female" and h_dessous is not None:
                        courbe = bord_profil(p, mp, ya, yp_(h_dessous), "devant")
                        if courbe:
                            P.zone("profil", "hauteur_dessous_poitrine", "polyligne", courbe[len(courbe) // 2], points=courbe)

    except Exception as ex:  # une vue qui échoue ne doit pas faire perdre les autres
        logger.warning("plan d'affichage : vue de profil en erreur : %r", ex)

    # ------------------------------------------------------------------ table + valeurs
    lues = resultats if resultats is not None else calculer(e)   # le statut vient de la chaîne (plages plausibles comprises)
    mesures = []
    for k in cles:
        m = {"numero": numeros[k], "cle": k, "libelle": PAR_CLE[k].libelle, "groupe": GROUPE_DE.get(k), "valeur": valeurs.get(k),
             "vues": [n for n, vv in P.vues.items() if any(z["cle"] == k for z in vv["zones"])]}
        if valeurs.get(k) is None:
            # Jamais de chiffre a cote d'une zone que la chaine n'a pas su lire : « a prendre au metre » a l'ecran.
            r = lues.get(k)
            raison = (r.detail if r is not None else "") or "mesure non lue"
            m["valeur"] = None
            m["non_fiable"] = raison.replace("NON FIABLE : ", "").replace("NON FIABLE ", "")
        mesures.append(m)
    return {"version": 1, "sexe": sexe, "taille_cm": e.taille_cm, "groupes": GROUPES, "mesures": mesures, "vues": P.vues}
