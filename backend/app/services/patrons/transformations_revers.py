"""Lot 2 (suite) : cols a revers, col tailleur (cranté) et col chale (24/12/2026).

Variantes de la transformation « col » (voir transformations_encolures.py) pour un HAUT AJUSTE seulement : le devant
s'ouvre au milieu (croisure), le revers se dessine au-dela de la ligne de pliure, la parementure de revers double le
devant. Tout est trace a la ligne de COUTURE ; les valeurs en cm sont PROVISOIRES (relevees dans des videos de couturiers,
voir Marketing\\recherche\\patrons\\videos_tailleurs\\C_transformations\\SYNTHESE_cols_encolures.md).

Repere local d'un devant : u = distance au milieu devant (positive vers l'epaule, negative au-dela du milieu, cote croisure),
y = hauteur. Le point de cassure B est sur le bord de croisure, le point de cou N au bout de l'epaule ; la ligne de pliure va de
B a N (son prolongement, pour le chale, passe sur le col du dos).

Col tailleur : bord de croisure -> B ; bord du revers B -> T (pointe du revers, a `largeur_revers` cm de la ligne de pliure) ;
bord du cran T -> M ; ligne de cou M -> N (couture du col sur le devant). Le col (une piece, bande au pli au milieu dos) se
coud sur l'encolure du dos puis sur la ligne de cou : longueur de couture = dos + ligne de cou.
Col chale : le revers et le col sont d'un seul tenant avec le devant : bord de croisure -> B ; courbe du revers B -> T0 ;
bord exterieur T0 -> Z' (parallele a la ligne de pliure) ; bord du milieu dos Z' -> Z ; bord de cou Z -> N (couture sur
l'encolure du dos : longueur = encolure du dos).
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Polygon

from . import blocs
from . import transf_outils as to
from .corps import RAPPORT_COU
from .geometrie import Arete, Piece, ligne_de_coupe
from .transformations import TransformationImpossible
from .transformations_encolures import (_Enc, _bande, _bezier, _cran, _largeur_pour_tour, _piece_de, _remodeler)
from .transformations_lot1 import _fmt, _remarque

PROGRAMMES_REVERS = {"haut_ajuste"}

REVERS_AUTO = {"tailleur": 6.4, "chale": 8.9}        # cm, valeurs de videos (provisoires)
HAUTEUR_COL_TAILLEUR = 7.0                           # cm (7 videos : 7 cm, 7,6 cm pour un blazer femme)
ANGLE_GORGE_DEG = 22.0                               # pente de la ligne de cou vers le devant (provisoire, a confirmer)
ECARTEMENT_COL_CM = 3 * 0.6                          # le col s'enroule : 3 coupes ecartees de 0,6 cm (une video)
LARGEUR_PAREMENTURE_CM = 8.0                         # largeur de la parementure sous le revers (provisoire)
EPAULE_PAREMENTURE_CM = 5.0                          # la parementure s'arrete a cette distance du point de cou sur l'epaule
CASSURE_MIN_CM = 12.0                                # longueur minimale de la ligne de pliure


def _jonction(a: np.ndarray, b: np.ndarray) -> None:
    b[0] = a[-1]


def _arete_droite(a, b, nom: str = "") -> Arete:
    pts = np.array([a, b], dtype=float)
    return Arete(pts, False, None, "", "", 1.0, nom)


def _verifier_base(ctx, variante: str) -> None:
    if ctx.base.programme not in PROGRAMMES_REVERS:
        raise TransformationImpossible(
            f"Le col {'tailleur' if variante == 'tailleur' else 'châle'} (avec revers) se pose sur un haut ajusté dont le devant s'ouvre au milieu : "
            f"« {ctx.base.label} » n'a pas de corsage ajusté qu'on puisse ouvrir (robe, kaba, tunique, chemise, veste africaine). "
            "Choisir le haut ajusté, ou un col mao, montant ou claudine.")
    for a in ctx.appliquees:
        if a["id"] == "pince_poitrine" and a["variante"] == "encolure":
            raise TransformationImpossible("La pince de poitrine ouverte à l'encolure et un col à revers ne vont pas ensemble : choisir une autre position pour la pince.")
    if any(p.nom.startswith(("Col", "Pied de col", "Parementure")) for p in ctx.pieces):
        raise TransformationImpossible(f"« {ctx.base.label} » a déjà un col.")


def pose_col_revers(ctx, variante: str, r: dict) -> None:
    _verifier_base(ctx, variante)
    tailleur = variante == "tailleur"
    c = float(r["croisure_cm"])
    w = float(r["largeur_revers_cm"]) if float(r["largeur_revers_cm"]) > 0 else REVERS_AUTO[variante]
    cran = float(r["cran_cm"])
    if 0 < float(r["largeur_revers_cm"]) < 3.0:
        raise TransformationImpossible(f"Un revers de {_fmt(float(r['largeur_revers_cm']))} cm est trop étroit pour se replier : 3 cm au moins.")
    # 1. encolure retracee au ras du cou (dos et devant glissent du meme ecart) ; le devant sera ensuite remplace par la ligne de cou
    tour_cou = float(ctx.mes.get("tour_cou") or ctx.corps["neck_w"] / RAPPORT_COU)
    large = float(r["largeur_encolure_cm"]) if float(r["largeur_encolure_cm"]) > 0 else _largeur_pour_tour(tour_cou + 1.5, 3.0, 1.5)
    infos = _remodeler(ctx, "ronde", {"largeur_cm": large, "profondeur_devant_cm": 3.0, "profondeur_dos_cm": 1.5,
                                      "fente_cm": 8.0, "fente_sur": "auto"}, tete=False)
    f, d = infos["pieces"]["devant"], infos["pieces"]["dos"]
    ef: _Enc = f["enc"]
    devant = ef.p
    dos = to.trouver(ctx.pieces, "Dos")
    Lb = d["longueur"]
    # orientation attendue : milieu devant monte, puis l'encolure, puis l'epaule
    pli = ef.pli
    if not (ef.depuis_pli and pli.pts[0][1] < pli.pts[-1][1]):
        raise TransformationImpossible("Le devant de ce modèle n'a pas l'orientation attendue : le col à revers ne peut pas y être tracé.")
    i0 = next(k for k, a in enumerate(devant.aretes) if a is pli)
    n_enc = len(f["aretes"])
    if devant.aretes[(i0 + 1) % len(devant.aretes)] is not f["aretes"][0]:
        raise TransformationImpossible("Le bord d'encolure du devant n'est pas à la suite du milieu devant : col à revers impossible sur ce modèle.")
    xp, s = ef.xp, ef.sens
    y_hem = float(pli.pts[0][1])
    y_bas = float(devant.anneau()[:, 1].min())

    def mon(u, y):
        return np.array([xp + s * u, y], dtype=float)

    def loc(p):
        return np.array([s * (float(p[0]) - xp), float(p[1])])

    N = f["N"].copy()
    Nl = loc(N)
    yN, hw = float(Nl[1]), float(Nl[0])
    # 2. points de la ligne de pliure
    y_B = y_bas + float(r["hauteur_cassure_cm"])
    B = np.array([-c, y_B])
    if yN - y_B < CASSURE_MIN_CM:
        raise TransformationImpossible(
            f"Le point de cassure est trop haut : la ligne de pliure ne ferait que {_fmt(round(yN - y_B, 1))} cm (minimum {_fmt(CASSURE_MIN_CM)} cm). "
            f"Descendre le point de cassure (maximum {_fmt(round(yN - y_bas - CASSURE_MIN_CM, 1))} cm au-dessus de la taille).")
    dv = Nl - B
    L = float(np.linalg.norm(dv))
    dd = dv / L
    nn = np.array([-dd[1], dd[0]])               # normale, vers le milieu devant et au-dela
    if tailleur:
        T = Nl + nn * w
        alpha = math.radians(ANGLE_GORGE_DEG)
        t = (yN - (T[1] - cran)) / math.sin(alpha)
        if not 3.0 <= t <= 14.0:
            raise TransformationImpossible(
                f"Le cran de {_fmt(cran)} cm avec un revers de {_fmt(round(w, 1))} cm donne une ligne de cou de {_fmt(round(t, 1))} cm (entre 3 et 14 cm attendus) : "
                "changer la largeur du revers ou la taille du cran.")
        M = np.array([hw - t * math.cos(alpha), yN - t * math.sin(alpha)])
        g_len = float(np.linalg.norm(Nl - M))
    else:
        T0 = B + 0.45 * dv + nn * w                 # fin de l'evasement du revers (pleine largeur)
        Zl = Nl + dd * Lb                           # bout du col sur la ligne de pliure prolongee : bord de cou = encolure du dos
        Zp = Zl + nn * w
        g_len = Lb
    # 3. nouveau contour du devant (en remplacement du milieu devant et de l'encolure)
    H1 = np.array([-c, y_hem])
    chaine: list[Arete] = [_arete_droite(mon(0.0, y_hem), mon(*H1)), _arete_droite(mon(*H1), mon(*B))]
    if tailleur:
        chaine += [_arete_droite(mon(*B), mon(*T)), _arete_droite(mon(*T), mon(*M)), _arete_droite(mon(*M), N)]
    else:
        ctrl = 0.30 * float(np.linalg.norm(T0 - B))
        pts_c = np.array([mon(*q) for q in _bezier3(B, B + dd * ctrl, T0 - dd * ctrl, T0, 28)])
        chaine += [Arete(pts_c, True, None, "", "", 1.0, ""), _arete_droite(mon(*T0), mon(*Zp)),
                   _arete_droite(mon(*Zp), mon(*Zl)), _arete_droite(mon(*Zl), N)]
    chaine[0].pts[0] = pli.pts[0]
    for x, y in zip(chaine[:-1], chaine[1:]):
        y.pts[0] = x.pts[-1]
    chaine[-1].pts[-1] = N
    devant.aretes[i0:i0 + 1 + n_enc] = chaine
    if not devant.polygone().is_valid:
        raise TransformationImpossible("Le revers se recoupe avec le reste du devant avec ces réglages : réduire la largeur du revers, la croisure ou le cran.")
    devant.quantite = 2
    devant.consigne = "Couper 2 (en vis-à-vis, un de chaque côté)"
    devant.coupe = ligne_de_coupe(devant, 1.0)
    # 4. parementure de revers
    facing = _parementure_revers(ctx, devant, chaine, N, ef, B, Nl, y_bas, c, tailleur)
    # 5. coutures
    nom_f = facing.nom
    # (a) parementure sur le devant : bord de croisure, revers (et, pour le chale, bord exterieur)
    # (b) col / ligne de cou
    lettre_cou = None
    if tailleur:
        h_col = float(r["hauteur_cm"]) if float(r["hauteur_cm"]) > 0 else HAUTEUR_COL_TAILLEUR
        col, b_col = _bande("Col tailleur", "col_tailleur", Lb + g_len, h_col, ECARTEMENT_COL_CM, 0.0, True,
                            "Couper 2 au pli au milieu dos (dessus et dessous) ; le dessous (pied de col) dans un tissu de col ou en feutre, "
                            "et un entoilage")
        ctx.pieces.append(col)
        bas = col.aretes[0]
        gorge = chaine[-1]
        blocs.couture(ctx.coutures, col.nom, [bas], "Devant + Dos", [gorge] + d["aretes"], montage=True)
        lettre_cou = ctx.coutures[-1]["lettre"]
        _cran(col, [Lb, 0.0], [Lb, 1.0], "cran d'épaule")
        _cran(col, [0.01, 0.0], [0.01, 1.0], "milieu dos")
        # le point M (fin de la couture du col) est marque sur le devant et la parementure
        _cran(devant, mon(*M), mon(*(M + nn * 1.2)), "fin de la couture du col (cran)")
    else:
        zone_cou = chaine[-1]
        blocs.couture(ctx.coutures, "Devant", [zone_cou], "Dos", d["aretes"], montage=True)
        lettre_cou = ctx.coutures[-1]["lettre"]
        # milieu dos du col : les deux devants se cousent bord a bord
        blocs.couture(ctx.coutures, "Devant", [chaine[-2]], "Devant", [chaine[-2]], montage=True)
    # 6. reperes
    devant_reperes(devant, mon, B, Nl, y_hem)
    _cran(dos, d["tip"], d["tip"] - np.array([0.0, 0.8]), "cran milieu dos")
    # 7. remarque de montage
    nom = "tailleur" if tailleur else "châle"
    if tailleur:
        txt = (f"Col tailleur : le devant s'ouvre au milieu (croisure de {_fmt(c)} cm, couper 2) ; point de cassure à {_fmt(round(r['hauteur_cassure_cm'], 1))} cm "
               f"au-dessus de la taille ; revers de {_fmt(round(w, 1))} cm de large (mesuré à partir de la ligne de pliure) ; cran de {_fmt(cran)} cm ; "
               f"ligne de cou de {_fmt(round(g_len, 1))} cm. Le col ({_fmt(round(h_col, 1))} cm de haut, coupé au pli au milieu dos) se coud d'un seul tenant "
               f"sur l'encolure du dos ({_fmt(round(Lb, 1))} cm) puis sur la ligne de cou du devant ({_fmt(round(g_len, 1))} cm) : couture {lettre_cou}, "
               f"{_fmt(round(Lb + g_len, 1))} cm. Le bord extérieur du col est plus long que son bord de couture (écartement de {_fmt(round(ECARTEMENT_COL_CM, 1))} cm) "
               "pour qu'il s'enroule autour du cou. ")
    else:
        txt = (f"Col châle : le devant s'ouvre au milieu (croisure de {_fmt(c)} cm, couper 2) ; point de cassure à {_fmt(round(r['hauteur_cassure_cm'], 1))} cm "
               f"au-dessus de la taille ; le revers et le col sont d'un seul tenant avec le devant (largeur {_fmt(round(w, 1))} cm) ; le bord de cou du devant "
               f"({_fmt(round(Lb, 1))} cm) se coud sur l'encolure du dos (couture {lettre_cou}), et les deux devants se cousent bord à bord au milieu dos du col. ")
    txt += (f"Parementure de revers (couper 2 + entoilage) : cousue sur le bord de croisure et le revers, retournée vers l'intérieur ; "
            f"à plat, la parementure et le devant ont le même contour. Valeurs provisoires (vidéos de couturiers) : à confirmer par la styliste.")
    _remarque(ctx, txt)


def _bezier3(p0, p1, p2, p3, n: int = 28) -> np.ndarray:
    t = np.linspace(0.0, 1.0, n)[:, None]
    p0, p1, p2, p3 = (np.asarray(x, dtype=float) for x in (p0, p1, p2, p3))
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3


def devant_reperes(devant: Piece, mon, B, Nl, y_hem) -> None:
    to.repere(devant, np.array([mon(*B), mon(*Nl)]), "ligne de pliure du revers")
    to.repere(devant, np.array([mon(0.0, y_hem), mon(0.0, B[1])]), "milieu devant (boutons)")
    to.repere(devant, np.array([mon(B[0] - 0.8, B[1]), mon(B[0] + 1.2, B[1])]), "point de cassure")


def _parementure_revers(ctx, devant: Piece, chaine: list[Arete], N, ef: _Enc, B, Nl, y_bas: float, c: float, tailleur: bool) -> Piece:
    """Parementure de revers : la partie du devant qui se trouve du cote du milieu devant d'une ligne qui part de l'epaule,
    passe sous la ligne de pliure et descend le long du devant. Son contour exterieur est le meme que celui du devant."""
    xp, s = ef.xp, ef.sens

    def mon(u, y):
        return np.array([xp + s * u, y], dtype=float)

    ws = min(EPAULE_PAREMENTURE_CM, 0.6 * ef.sh.longueur)
    Ft = N + ef.dir * ws
    Ftl = np.array([s * (Ft[0] - xp), Ft[1]])
    u_f = -c + LARGEUR_PAREMENTURE_CM
    Fm = np.array([u_f, float(B[1])])
    Fb = np.array([u_f, y_bas])
    # le bas de la ligne : elle passe a droite de la ligne de pliure au niveau de B
    loin = 200.0
    masque = Polygon([mon(*Ftl), mon(*Fm), mon(*Fb), mon(u_f, y_bas - 10.0), mon(-loin, y_bas - 10.0), mon(-loin, 400.0), mon(Ftl[0], 400.0)])
    poly = devant.polygone()
    zone = poly.intersection(masque)
    if zone.geom_type != "Polygon":
        zone = max(getattr(zone, "geoms", [zone]), key=lambda g: g.area if g.geom_type == "Polygon" else 0.0)
    if zone.is_empty or zone.area < 5.0:
        raise TransformationImpossible("La parementure de revers n'a pas de place avec ces réglages.")
    an = np.asarray(zone.exterior.coords)[:-1]
    if not zone.exterior.is_ccw:
        an = an[::-1]
    # classement des segments : sur le contour exterieur du devant (croisure, revers...) ou coupe interieure
    exter = [LineString(a.pts) for a in chaine[1:]]          # sans le petit bord du bas
    bas_ = LineString(chaine[0].pts)
    epaule = LineString([N, Ft])
    classe = []
    n = len(an)
    for i in range(n):
        a, b = an[i], an[(i + 1) % n]
        m = Point_((a + b) / 2)
        k = next((j for j, l in enumerate(exter) if l.distance(m) < 0.02), None)
        if k is not None:
            classe.append(f"x{k}")
        elif bas_.distance(m) < 0.02 or abs(a[1] - y_bas) < 0.02 and abs(b[1] - y_bas) < 0.02 and False:
            classe.append("bas")
        elif epaule.distance(m) < 0.02:
            classe.append("epaule")
        elif abs(a[1] - y_bas) < 0.02 and abs(b[1] - y_bas) < 0.02:
            classe.append("bas")
        else:
            classe.append("libre")
    debut = next((i for i in range(n) if classe[i] != classe[i - 1]), 0)
    runs: list[tuple[str, list[int]]] = []
    for j in range(n):
        i = (debut + j) % n
        if runs and runs[-1][0] == classe[i]:
            runs[-1][1].append(i)
        else:
            runs.append((classe[i], [i]))
    aretes: list[Arete] = []
    ref: list[str] = []
    for cl, idx in runs:
        pts = np.array([an[idx[0]]] + [an[(i + 1) % n] for i in idx])
        courbe = cl.startswith("x") and len(pts) > 2 and any(a.courbe for a in chaine)
        aretes.append(Arete(pts, bool(courbe) if cl != "libre" else False, None, "", "", 1.0, cl))
        ref.append(cl)
    q = Piece("parementure_revers", "Parementure de revers", aretes, 2,
              "Couper 2 (une de chaque côté, en vis-à-vis) + 2 en entoilage")
    q.coupe = ligne_de_coupe(q, 1.0)
    if not q.polygone().is_valid:
        raise TransformationImpossible("La parementure de revers se recoupe avec ces réglages.")
    ctx.pieces.append(q)
    # couture : la parementure se coud sur le devant le long du bord de croisure et du revers
    cote_f = [a for a, cl in zip(aretes, ref) if cl.startswith("x")]
    cote_d = chaine[1:-1 if tailleur else -1]
    if tailleur:
        # croisure, revers et cran : tout sauf la ligne de cou (derniere)
        cote_d = chaine[1:-1]
        cote_f = [a for a, cl in zip(aretes, ref) if cl.startswith("x") and cl != f"x{len(chaine) - 2}"]
    else:
        # chale : croisure, courbe du revers et bord exterieur ; le bord du milieu dos et le bord de cou restent libres
        cote_d = chaine[1:-2]
        cote_f = [a for a, cl in zip(aretes, ref) if cl.startswith("x") and cl not in (f"x{len(chaine) - 3}", f"x{len(chaine) - 2}")]
    if not cote_f:
        raise TransformationImpossible("La parementure de revers n'a pas pu être découpée proprement sur ce modèle.")
    blocs.couture(ctx.coutures, q.nom, cote_f, "Devant", cote_d, montage=True)
    # les autres bords de la parementure : libres (ourlet, epaule, coupe interieure)
    for a, cl in zip(aretes, ref):
        a.nom_bord = ""
    q.reperes.append((np.array([mon(-c, y_bas + 0.5), mon(-c, float(B[1]))]), "bord de croisure (couture sur le devant)"))
    return q


def Point_(p):
    from shapely.geometry import Point
    return Point(p)
