"""Lot 3, suite : les drapes CALCULABLES (23/12/2026).

Ce qui se calcule a plat : col benitier (ampleur ajoutee au bord d'encolure), plis ajoutes dans une couture, drape de
hanche et de buste a plis reguliers, jupe drapee (plis reguliers sur un cote). Chaque trace donne les dimensions, les
reperes de pliage et la piece de fond qui tient la forme.

Ce qui ne se calcule pas : un drape sculpte au mannequin. Pour lui (`drape_libre`) l'outil ne trace AUCUN drape : il
donne la base ajustee, la piece de tissu a prevoir (dimensions, droit-fil), les points d'attache marques sur la base et
un guide de montage, et il dit que le drape final se fait au mannequin.

Regle de calcul d'un pli couche (« knife pleat ») utilisee partout ici : un pli de profondeur p montre p de tissu sur
l'endroit et en cache 2 p dessous (trois epaisseurs sur p). Il faut donc AJOUTER 2 p de largeur au tissu a plat par pli
(American Lady Tailor : « allow twice as much for every pleat as you want to make the pleats wide » ; Hecklinger,
Handbook on dress and cloak cutting : « addition is made where pleats are wanted » ; Parisian Ladies' Tailor : bandes
inserees dans le patron aux endroits des plis). Les valeurs en cm (profondeurs, hauteurs, nombre) restent PROVISOIRES.
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon, box

from . import blocs
from . import transf_outils as to
from . import transformations as trf
from .geometrie import Arete, Piece, ligne_de_coupe
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import _bezier, _fmt, _remarque, _pince_poitrine

SOURCES_PLIS = (
    "American Lady Tailor (archive.org americanladytail00gart) : « allow twice as much for every pleat as you want to make the pleats wide »",
    "Hecklinger 1884 (Gutenberg 74716) : « when a regular pattern is cut addition is made where pleats are wanted » ; "
    "Parisian Ladies' Tailor : bandes inserees dans le patron pour former les plis",
)


# =====================================================================================================================
# 1. Col benitier
# =====================================================================================================================

def _quart_ellipse(a: float, b: float) -> float:
    """Longueur approchee d'un quart d'ellipse de demi-axes a et b (formule de Ramanujan, ordre 1)."""
    return 0.5 * math.pi * math.sqrt((a * a + b * b) / 2.0)


def _courbe_bord(dir_epaule, n_pt: np.ndarray, x_pli: float, y_haut: float) -> np.ndarray:
    """Bord superieur du col : de C' (sur la pliure, a la hauteur y_haut) au point d'encolure N. Il part de N dans le
    prolongement de la ligne d'epaule (pas de coin rentrant a la jonction epaule-col), monte, puis arrive sur la pliure
    avec une pente de 22 degres : sommet arrondi et large une fois la piece depliee."""
    c = np.array([x_pli, y_haut], dtype=float)
    s = 1.0 if n_pt[0] >= x_pli else -1.0            # sens de C' vers N (en x)
    dx = abs(float(n_pt[0]) - x_pli)
    chord = math.hypot(dx, y_haut - float(n_pt[1]))
    u_n = np.array(dir_epaule, dtype=float)           # direction unitaire de l'epaule, de l'emmanchure vers N
    th_c = math.radians(22.0)
    k = 0.36 * chord
    p_n = n_pt + k * u_n
    p_c = c + k * np.array([s * math.cos(th_c), -math.sin(th_c)])
    return _bezier(c, p_c, p_n, n_pt, 48)


def _longueur_pts(pts: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())


def _hauteur_pour_longueur(dir_epaule, n_pt: np.ndarray, x_pli: float, cible: float) -> float:
    """Hauteur de C' pour que le bord de N a C' mesure `cible` cm (la longueur croit avec la hauteur : dichotomie)."""
    lo, hi = float(n_pt[1]) - 6.0, float(n_pt[1]) + 90.0
    if _longueur_pts(_courbe_bord(dir_epaule, n_pt, x_pli, lo)) >= cible:
        return lo
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if _longueur_pts(_courbe_bord(dir_epaule, n_pt, x_pli, mid)) < cible:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def _echantillon_curviligne(pts: np.ndarray, s: float) -> np.ndarray:
    d = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(d)])
    s = min(max(s, 0.0), float(cum[-1]))
    i = min(int(np.searchsorted(cum, s, side="right") - 1), len(d) - 1)
    t = 0.0 if d[i] < 1e-12 else (s - cum[i]) / d[i]
    return pts[i] + t * (pts[i + 1] - pts[i])


def _benitier_sur(ctx, nom: str, r: dict) -> dict:
    """Col benitier sur la piece `nom` (Devant ou Dos, coupee au pli). Rend les chiffres calcules."""
    piece = to.trouver(ctx.pieces, nom)
    if piece is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de « {nom} » : col bénitier impossible.")
    pli = next((e for e in piece.aretes if e.role == "pli"), None)
    enc = t3_bord_encolure(piece)
    if pli is None or enc is None:
        raise TransformationImpossible(f"« {nom} » n'est pas coupé au pli avec une encolure libre : col bénitier impossible.")
    haut_pli = pli.pts[0] if pli.pts[0, 1] > pli.pts[-1, 1] else pli.pts[-1]
    x_pli = float(pli.pts[:, 0].mean())
    if float(np.linalg.norm(enc.pts[0] - haut_pli)) < 0.05:
        n_pt, ancien = enc.pts[-1].copy(), enc.pts.copy()
    else:
        n_pt, ancien = enc.pts[0].copy(), enc.pts[::-1].copy()      # ancien : du milieu (pliure) vers l'epaule
    a = abs(float(n_pt[0]) - x_pli)
    if a < 4.0:
        raise TransformationImpossible(f"« {nom} » : encolure trop étroite ({_fmt(2 * a)} cm de point d'encolure à point d'encolure) pour un col bénitier.")
    D = float(r["profondeur_cm"])
    ample = float(r["ampleur_cm"])
    l_ancien = _longueur_pts(ancien)
    l_boucle = _quart_ellipse(a, D)
    l_haut = max(l_boucle + ample, l_ancien + 1.5)
    # direction de l'epaule en N (vers l'exterieur du col, c'est-a-dire de l'emmanchure vers N)
    ep = next((e for e in piece.aretes if e.lettre and not e.courbe and any(float(np.linalg.norm(q - n_pt)) < 0.05 for q in (e.pts[0], e.pts[-1]))), None)
    if ep is None:
        raise TransformationImpossible(f"« {nom} » : couture d'épaule introuvable au point d'encolure : col bénitier impossible.")
    loin = ep.pts[0] if float(np.linalg.norm(ep.pts[-1] - n_pt)) < 0.05 else ep.pts[-1]
    dir_epaule = (n_pt - loin) / max(float(np.linalg.norm(n_pt - loin)), 1e-9)
    if dir_epaule[0] * (x_pli - n_pt[0]) <= 0 or dir_epaule[1] <= -0.2:
        dir_epaule = np.array([math.copysign(math.cos(math.radians(20.0)), x_pli - n_pt[0]), math.sin(math.radians(20.0))])
    y_haut = _hauteur_pour_longueur(dir_epaule, n_pt, x_pli, l_haut)
    courbe = _courbe_bord(dir_epaule, n_pt, x_pli, y_haut)
    # --- on remplace la pliure (rallongee) et l'encolure ; l'epaule ne bouge pas ---
    avant_poly = piece.polygone()
    c_haut = courbe[0]
    if float(np.linalg.norm(pli.pts[-1] - haut_pli)) < 1e-6:
        pli.pts = np.vstack([pli.pts[:-1], c_haut])
    else:
        pli.pts = np.vstack([c_haut, pli.pts[1:]])
    if float(np.linalg.norm(enc.pts[0] - haut_pli)) < 0.05:
        enc.pts = courbe.copy()
    else:
        enc.pts = courbe[::-1].copy()
    enc.courbe = True
    enc.src = None
    enc.role = ""
    enc.marge = 1.0
    piece.coupe = ligne_de_coupe(piece, 1.0)
    apres_poly = piece.polygone()
    if not apres_poly.is_valid or not avant_poly.buffer(0.05).intersection(apres_poly).area >= avant_poly.area - 0.05:
        raise TransformationImpossible(f"Col bénitier sur « {nom} » : le tracé se recoupe avec ces réglages. Réduire la profondeur ou l'ampleur.")
    # --- reperes : encolure de base, lignes de coupure (ecartement) ---
    n_coupures = 3
    e_total = l_haut - l_ancien
    pas = e_total / n_coupures
    hinge = float(r["charniere_cm"])
    apex = None
    pi = _pince_poitrine(piece)
    if pi is not None:
        apex = np.asarray(pi["sommet"], dtype=float)
    centre = np.array(avant_poly.centroid.coords[0]) if apex is None else apex
    to.repere(piece, ancien, "encolure de base (repère)")
    for k in range(1, n_coupures + 1):
        q = _echantillon_curviligne(ancien, l_ancien * k / (n_coupures + 1))
        u = centre - q
        nu = float(np.linalg.norm(u))
        u = u / nu if nu > 1e-9 else np.array([0.0, -1.0])
        h = q + u * min(hinge, max(nu - 1.0, 1.0))
        to.repere(piece, np.array([q, h]), f"coupure {k} : écarter de {_fmt(round(pas, 1))} cm")
    return {"nom": nom, "haut_ajoute": y_haut - float(haut_pli[1]), "au_dessus_epaule": y_haut - float(n_pt[1]),
            "l_ancien": l_ancien, "l_haut": _longueur_pts(courbe), "pas": pas, "x_pli": x_pli, "piece": piece,
            "enc": enc, "demi_cou": a}


def t3_bord_encolure(piece: Piece):
    from . import transf_outils_lot3 as t3
    return t3.bord_encolure(piece)


def _bande_sous_bord(piece: Piece, bord_pts: np.ndarray, x_pli: float, largeur: float, nom: str, cle: str) -> tuple[Piece, list[Arete]]:
    """Bande de `largeur` cm sous un bord de la piece (doublure ou parementure) : contour = piece ∩ epaississement du bord.
    Rend la piece et la liste de ses bords qui reposent sur le bord (a coudre), la pliure gardant son role."""
    ligne = LineString(bord_pts)
    bande = ligne.buffer(largeur, cap_style=2).intersection(piece.polygone())
    if bande.geom_type != "Polygon":
        bande = max(bande.geoms, key=lambda g: g.area)
    bande = bande.simplify(0.04)
    ring = np.asarray(bande.exterior.coords)[:-1]
    if not bande.exterior.is_ccw:
        ring = ring[::-1]
    n = len(ring)
    classes = []
    for i in range(n):
        a_, b_ = ring[i], ring[(i + 1) % n]
        m = (a_ + b_) / 2.0
        if abs(a_[0] - x_pli) < 0.05 and abs(b_[0] - x_pli) < 0.05:
            classes.append("pli")
        elif ligne.distance(Point(m)) < 0.06 and ligne.distance(Point(a_)) < 0.08 and ligne.distance(Point(b_)) < 0.08:
            classes.append("haut")
        else:
            classes.append("autre")
    debut = next((i for i in range(n) if classes[i] != classes[i - 1]), 0)
    groupes: list[tuple[str, list[int]]] = []
    for j in range(n):
        i = (debut + j) % n
        if groupes and groupes[-1][0] == classes[i]:
            groupes[-1][1].append(i)
        else:
            groupes.append((classes[i], [i]))
    aretes, haut = [], []
    for cl, segs in groupes:
        pts = np.array([ring[segs[0]]] + [ring[(i + 1) % n] for i in segs])
        morceaux = to._couper_aux_angles(pts) if cl == "autre" else [pts]
        for m_ in morceaux:
            droit = len(m_) == 2 or float(np.max(np.abs(np.cross(m_[-1] - m_[0], m_ - m_[0])))) < 0.02 * max(float(np.linalg.norm(m_[-1] - m_[0])), 1.0)
            e = Arete(m_, not droit, None, "pli" if cl == "pli" else ("" if cl == "haut" else "parementure"), "", 1.0,
                      "pli" if cl == "pli" else "couture")
            aretes.append(e)
            if cl == "haut":
                haut.append(e)
    if not haut:
        raise TransformationImpossible("Col bénitier : bord haut de la doublure introuvable.")
    out = blocs.piece_depuis(cle, nom, aretes, 1, "Couper 1 au pli")
    return out, haut


def _finition_benitier(ctx, info: dict, r: dict) -> str:
    piece = info["piece"]
    enc = info["enc"]
    doublure = r["finition"] == "doublure"
    cote = "devant" if info["nom"] == "Devant" else "dos"
    nom = (f"Doublure de col bénitier {cote}" if doublure else f"Parementure de col bénitier {cote}")
    band, haut = _bande_sous_bord(piece, enc.pts, info["x_pli"], float(r["hauteur_finition_cm"]), nom, piece.cle + "_benitier")
    band.consigne = ("Couper 1 au pli, DANS LE BIAIS (droit-fil à 45°)" if doublure else "Couper 1 au pli (+ entoilage)")
    if doublure:
        band.droit_fil = 45.0
        c = to.Cadre(band)
        y0, y1 = c.bas + 1.0, c.haut - 1.0
        xm = c.x_pli if c.x_pli is not None else (c.xmin + c.xmax) / 2.0
        L = max((y1 - y0) * 0.6, 3.0)
        to.repere(band, np.array([[xm - 0.5 * L, (y0 + y1) / 2 - 0.5 * L], [xm + 0.5 * L, (y0 + y1) / 2 + 0.5 * L]]),
                  "droit-fil en biais (45°)")
    ctx.pieces.append(band)
    blocs.couture(ctx.coutures, piece.nom, [enc], band.nom, haut)
    return band.nom


def pose_benitier(ctx, variante: str, r: dict) -> None:
    noms = {"devant": ("Devant",), "dos": ("Dos",), "devant_dos": ("Devant", "Dos")}[variante]
    infos = [_benitier_sur(ctx, n, r) for n in noms]
    bandes = [_finition_benitier(ctx, i, r) for i in infos]
    to.recalculer(ctx.pieces, ctx.coutures)
    pieces = " et ".join(f"« {i['nom']} »" for i in infos)
    chiffres = " ".join(
        f"{i['nom']} : bord d'encolure {_fmt(round(i['l_haut'], 1))} cm au lieu de {_fmt(round(i['l_ancien'], 1))} cm ; milieu "
        f"{'devant' if i['nom'] == 'Devant' else 'dos'} rehaussé de {_fmt(round(i['haut_ajoute'], 1))} cm "
        f"({_fmt(round(i['au_dessus_epaule'], 1))} cm au-dessus du point d'encolure) ; chaque coupure s'écarte de {_fmt(round(i['pas'], 1))} cm."
        for i in infos)
    fin = ("doublure du haut, coupée dans le BIAIS (repère à 45°), cousue sur tout le bord d'encolure puis retournée à l'intérieur ; "
           "le bord retourné forme la boucle du col" if r["finition"] == "doublure" else
           "parementure du haut cousue sur tout le bord d'encolure puis retournée à l'intérieur ; le bord retourné forme la boucle du col")
    _remarque(ctx, f"Col bénitier sur {pieces} : l'encolure de base est remplacée par un bord plus long (ampleur ajoutée à l'encolure par "
                   f"coupures écartées : trois lignes de coupure repérées, charnière à {_fmt(r['charniere_cm'])} cm à l'intérieur, écartement "
                   "au bord indiqué sur chaque ligne ; le tracé est déjà écarté). " + chiffres + f" Profondeur visée de la boucle : "
                   f"{_fmt(r['profondeur_cm'])} cm sous la ligne des deux points d'encolure, plus {_fmt(r['ampleur_cm'])} cm d'ampleur pour les plis "
                   f"souples. Finition : {fin}. Épaules, emmanchures et coutures de côté inchangées. Droit-fil du devant et du dos "
                   "inchangé ; pour un col très souple, tout couper dans le biais. La chute réelle dépend du tissu : essai en toile "
                   "conseillé. Valeurs provisoires, à confirmer par la styliste.")


# =====================================================================================================================
# 2. Plis ajoutes dans une couture (couture de cote d'une jupe ou d'une robe)
# =====================================================================================================================

DISTANCE_HANCHE = 3.0      # cm : le haut des plis reste au moins a cette distance sous la hanche (comme les godets)
LARGEUR_MAX_INSERT = 48.0  # cm : au-dela, une piece de tissu plus large que la laize courante


def _tracer_plis_insert(insert: Piece, n: int, p: float, variante: str, sens: str, hauteur: float) -> list[str]:
    """Repere les plis sur la piece inseree (x = 0 cote devant, x = W cote dos). Un pli couche de profondeur p occupe 3 p
    a plat : surface visible p, dessous p, retour p (ajout de 2 p cache, 1 p visible). Pour chaque pli : « depart » (ligne sur laquelle
    le dessous viendra se placer), « pli » (ligne a plier), « contre-pli » (ligne a amener sur le depart). Rend les textes des reperes."""
    W = (3.0 if variante == "couches" else 6.0) * p * n
    textes = []

    compteur = [0]

    def ligne(x: float, texte: str) -> None:
        if sens == "vers_devant":
            x = W - x
        # longueurs decalees pour que les textes de lignes voisines ne se superposent pas
        frac = (0.92, 0.66, 0.40)[compteur[0] % 3]
        compteur[0] += 1
        to.repere(insert, np.array([[x, -1.5], [x, -max(hauteur * frac, 6.0)]]), texte)
        textes.append(texte)

    for j in range(n):
        k = j + 1
        if variante == "couches":
            a = 3.0 * p * j
            ligne(a, f"{k} départ"); ligne(a + p, f"{k} pli"); ligne(a + 2 * p, f"{k} contre-pli")
        else:
            a = 6.0 * p * j
            ligne(a, f"{k}a départ"); ligne(a + p, f"{k}a pli"); ligne(a + 2 * p, f"{k}a contre-pli")
            ligne(a + 3 * p, f"{k}b contre-pli"); ligne(a + 4 * p, f"{k}b pli"); ligne(a + 5 * p, f"{k}b départ")
    return textes


def pose_plis_couture(ctx, variante: str, r: dict) -> None:
    noms = ("Jupe devant", "Jupe dos")
    lettre = next((c["lettre"] for c in ctx.coutures if {c["piece_1"], c["piece_2"]} == set(noms)), None)
    if lettre is None or any(to.trouver(ctx.pieces, n) is None for n in noms):
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de couture de côté entre la jupe devant et la jupe dos : plis dans la couture impossibles.")
    n, p, h = int(r["nombre"]), float(r["profondeur_cm"]), float(r["hauteur_cm"])
    W = (3.0 if variante == "couches" else 6.0) * p * n
    if W > LARGEUR_MAX_INSERT:
        raise TransformationImpossible(
            f"Plis dans la couture : {n} pli(s) de {_fmt(p)} cm demandent {_fmt(W)} cm de tissu ajouté dans chaque couture de côté "
            f"(maximum {_fmt(LARGEUR_MAX_INSERT)} cm). Réduire le nombre ou la profondeur.")
    infos = {}
    for nom in noms:
        piece = to.trouver(ctx.pieces, nom)
        c = to.Cadre(piece)
        e_cote = c.arete_de_cote()
        if e_cote is None:
            raise TransformationImpossible(f"Couture de côté introuvable sur « {nom} » : plis dans la couture impossibles.")
        y_hanche = float(max(e_cote.pts[0, 1], e_cote.pts[-1, 1]))
        y_top = c.bas + h
        if y_top > y_hanche - DISTANCE_HANCHE:
            raise TransformationImpossible(
                f"Plis dans la couture : à {_fmt(h)} cm de haut, les plis monteraient jusqu'à la hanche. Réduire la hauteur "
                f"({_fmt(max(y_hanche - DISTANCE_HANCHE - c.bas, 0.0))} cm au plus).")
        bas_aretes, longueur = [], 0.0
        for e in [a for a in piece.aretes if a.lettre == lettre]:
            ymax, ymin = float(e.pts[:, 1].max()), float(e.pts[:, 1].min())
            if ymax <= y_top + 1e-6:
                e.lettre = ""
                bas_aretes.append(e)
                longueur += e.longueur
            elif ymin < y_top < ymax:
                _h, b = to.couper_arete(piece, e, y_top)
                b.lettre = ""
                bas_aretes.append(b)
                longueur += b.longueur
        if not bas_aretes:
            raise TransformationImpossible(f"Plis dans la couture : couture de côté trop courte sur « {nom} ».")
        infos[nom] = (bas_aretes, longueur)
    (bf, lf), (bd, ld) = infos["Jupe devant"], infos["Jupe dos"]
    pts = [(0.0, 0.0), (0.0, -lf), (W, -ld), (W, 0.0)]
    insert = to.polygone_en_piece("pli_cote", "Pli de côté", pts, 2, "Couper 2 (un dans chaque couture de côté, gauche et droite)")
    e_g = next(e for e in insert.aretes if abs(float(e.pts[:, 0].max())) < 1e-6)
    e_d = next(e for e in insert.aretes if abs(float(e.pts[:, 0].min()) - W) < 1e-6)
    e_h = next(e for e in insert.aretes if float(e.pts[:, 1].min()) > -1e-6)
    e_h.role = "parementure"       # bord du haut : arret de piqure, surfile
    textes = _tracer_plis_insert(insert, n, p, variante, r["sens"], max(lf, ld))
    to.repere(insert, np.array([[W / 2.0, -2.0], [W / 2.0, -min(lf, ld) + 2.0]]), "droit-fil")
    to.repere(insert, np.array([[1.0, -1.0], [W - 1.0, -1.0]]), "arrêt de piqûre : haut des plis (renforcer)")
    ctx.pieces.append(insert)
    blocs.couture(ctx.coutures, "Jupe devant", bf, insert.nom, [e_g])
    blocs.couture(ctx.coutures, "Jupe dos", bd, insert.nom, [e_d])
    # repere sur les jupes : haut des plis
    for nom in noms:
        piece = to.trouver(ctx.pieces, nom)
        c = to.Cadre(piece)
        xc = c.x_cote(c.bas + h)
        sg = -1.0 if c.sens > 0 else 1.0
        to.repere(piece, np.array([[xc, c.bas + h], [xc + sg * 4.0, c.bas + h]]), "haut du pli")
    to.recalculer(ctx.pieces, ctx.coutures)
    if variante == "couches":
        desc = (f"{n} pli{'s' if n > 1 else ''} couché{'s' if n > 1 else ''} côte à côte, tous tournés vers le "
                f"{'dos' if r['sens'] == 'vers_dos' else 'devant'}")
        calc = f"chaque pli de {_fmt(p)} cm de profondeur demande 3 × {_fmt(p)} = {_fmt(3 * p)} cm de tissu à plat (1 visible, 2 cachés)"
    else:
        desc = f"{n} pli{'s' if n > 1 else ''} creux (deux plis face à face, faces visibles côte à côte, plis cachés derrière)"
        calc = f"chaque pli creux de {_fmt(p)} cm de profondeur par moitié demande 6 × {_fmt(p)} = {_fmt(6 * p)} cm de tissu à plat"
    _remarque(ctx, f"Plis dans la couture de côté : {desc}, de l'ourlet jusqu'à {_fmt(h)} cm de hauteur. Dans chaque couture de côté, le bas de la "
                   f"couture est ouvert (même longueur que la pièce « Pli de côté » : {_fmt(lf)} cm côté devant, {_fmt(ld)} cm côté dos) et on y coud la pièce "
                   f"« Pli de côté » (couper 2, une par côté), large de {_fmt(W)} cm : {calc}. Repères sur la pièce, numérotés par pli : « départ », « pli » et « contre-pli » "
                   "(plier sur la ligne « pli », amener la ligne « contre-pli » sur la ligne « départ », épingler, puis surpiquer "
                   "le haut ; pour un pli creux, « a » et « b » sont les deux moitiés). Arrêter la couture de côté et renforcer à la hauteur repérée sur la jupe ; surfiler le haut du pli. Ourlet avec la jupe. "
                   "Le tour de taille et de hanche ne change pas : les plis sont sous la hanche. Valeurs provisoires, à confirmer par la styliste.")


# =====================================================================================================================
# 3. Drape de hanche et de buste a plis reguliers (plis horizontaux sur une bande + piece de fond)
# =====================================================================================================================

def _bord_a_y(piece: Piece, y: float, tol: float = 0.35) -> list[Arete]:
    return [e for e in piece.aretes if not e.lettre and e.role in ("", "ouvert") and abs(float(e.pts[:, 1].mean()) - y) <= tol
            and float(np.ptp(e.pts[:, 1])) < 0.2]


def _gros_morceau(geom):
    if geom.geom_type == "Polygon":
        return geom
    morceaux = sorted(geom.geoms, key=lambda g: g.area, reverse=True)
    if len(morceaux) > 1 and morceaux[1].area > 0.5:
        raise TransformationImpossible("La bande tombe sur plusieurs morceaux de la pièce (encolure ou fente dans la bande) : déplacer la bande.")
    return morceaux[0]


def _piece_issue(poly, origine: Piece, nom: str, cle: str, consigne: str | None = None) -> Piece:
    pc = to._piece_de(poly, origine, nom, cle)
    pc.quantite = 1
    pc.consigne = consigne or ("Couper 1 au pli" if any(e.role == "pli" for e in pc.aretes) else "Couper 1")
    return pc


def pose_drape(ctx, variante: str, r: dict) -> None:
    hanche = variante == "hanche"
    nom_hote = "Jupe devant" if hanche else "Devant"
    host = to.trouver(ctx.pieces, nom_hote)
    if host is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de « {nom_hote} » : drapé de {'hanche' if hanche else 'buste'} impossible.")
    n, p, h = int(r["nombre"]), float(r["profondeur_cm"]), float(r["hauteur_cm"])
    if p > h / n + 1e-9:
        raise TransformationImpossible(
            f"Drapé : {n} plis de {_fmt(p)} cm sur une bande de {_fmt(h)} cm : les plis se chevaucheraient (chaque pli dispose de "
            f"{_fmt(h / n)} cm). Réduire la profondeur ou le nombre de plis, ou agrandir la bande.")
    c = to.Cadre(host)
    if hanche:
        y1 = c.haut - float(r["depuis_taille_cm"])
    else:
        pli = next((e for e in host.aretes if e.role == "pli"), None)
        if pli is None:
            raise TransformationImpossible("« Devant » n'est pas coupé au pli : drapé de buste impossible.")
        y_cf = float(max(pli.pts[0, 1], pli.pts[-1, 1]))
        y1 = y_cf - float(r["depuis_encolure_cm"])
    y2 = y1 - h
    if y2 < c.bas + 3.0:
        raise TransformationImpossible(f"Drapé de {'hanche' if hanche else 'buste'} : la bande descendrait trop près du bas de la pièce. Réduire la hauteur ou la descente.")
    zone = box(c.xmin - 5, y2 - 0.5, c.xmax + 5, y1 + 0.5)
    for d in host.pinces:
        tri = Polygon([tuple(d["a"]), tuple(d["sommet"]), tuple(d["b"])])
        if tri.intersects(zone):
            raise TransformationImpossible(
                f"Drapé de {'hanche' if hanche else 'buste'} : la bande passe sur une pince de « {nom_hote} ». Déplacer la bande "
                f"({'plus bas sous la taille' if hanche else 'plus près de l’encolure'}) ou la réduire.")
    poly = host.polygone()
    haut_p = _gros_morceau(poly.intersection(box(c.xmin - 5, y1, c.xmax + 5, c.haut + 10)))
    bande_p = _gros_morceau(poly.intersection(box(c.xmin - 5, y2, c.xmax + 5, y1)))
    bas_p = _gros_morceau(poly.intersection(box(c.xmin - 5, c.bas - 10, c.xmax + 5, y2)))
    nom_haut = f"{nom_hote} haut"
    nom_bas = f"{nom_hote} bas" if hanche else nom_hote
    suffixe = "hanche" if hanche else "buste"
    nom_fond, nom_drape = f"Fond de drapé de {suffixe}", f"Drapé de {suffixe}"
    p_haut = _piece_issue(haut_p, host, nom_haut, host.cle + "_haut")
    fond = _piece_issue(bande_p, host, nom_fond, host.cle + "_fond",
                        "Couper 1 au pli, en doublure ou en toile (pièce de fond qui tient la forme)" if any(e.role == "pli" for e in host.aretes) else None)
    p_bas = _piece_issue(bas_p, host, nom_bas, host.cle + "_bas")
    # --- piece drapee : la bande etiree dans le sens de la hauteur (n plis de 2 p chacun) ---
    k = 1.0 + 2.0 * p * n / h
    drape_aretes = []
    for e in fond.aretes:
        pts = e.pts.copy()
        pts[:, 1] = y1 - (y1 - pts[:, 1]) * k
        drape_aretes.append(Arete(pts, e.courbe, None, e.role, "", 1.0, e.nom_bord))
    drape = blocs.piece_depuis(host.cle + "_drape", nom_drape, drape_aretes, 1,
                               "Couper 1 au pli" if any(e.role == "pli" for e in fond.aretes) else "Couper 1")
    drape.droit_fil = fond.droit_fil
    i = next(j for j, x in enumerate(ctx.pieces) if x is host)
    ctx.pieces[i:i + 1] = [p_haut, fond, drape, p_bas]
    to.remplacer_nom(ctx.coutures, nom_hote, [p_haut.nom, fond.nom, p_bas.nom], ctx.pieces)
    e_hb, e_ft = _bord_a_y(p_haut, y1), _bord_a_y(fond, y1)
    e_fb, e_bt = _bord_a_y(fond, y2), _bord_a_y(p_bas, y2)
    e_dt = [e for e in drape.aretes if float(e.pts[:, 1].mean()) > y1 - 0.2 and float(np.ptp(e.pts[:, 1])) < 0.2 and e.role in ("", "ouvert")]
    e_db = [e for e in drape.aretes if abs(float(e.pts[:, 1].mean()) - (y1 - h * k)) < 0.2 and float(np.ptp(e.pts[:, 1])) < 0.2 and e.role in ("", "ouvert")]
    if not (e_hb and e_ft and e_fb and e_bt and e_dt and e_db):
        raise TransformationImpossible("Drapé : bords de couture introuvables après la découpe de la bande.")
    superposes = []
    for p1, a1, a2, a3 in ((p_haut, e_hb, e_ft, e_dt), (p_bas, e_bt, e_fb, e_db)):
        lettre = blocs.couture(ctx.coutures, p1.nom, a1, f"{fond.nom} + {drape.nom}", a2 + a3, longueur_2=sum(e.longueur for e in a2))
        superposes.append(lettre)
    to.recalculer(ctx.pieces, ctx.coutures)
    for cc in ctx.coutures:
        if cc["lettre"] in superposes:
            cc["longueur_2"] = round(sum(e.longueur for e in (e_ft if cc["lettre"] == superposes[0] else e_fb)), 1)
            cc["superpose"] = True    # la piece drapee est posee sur le fond : meme longueur, deux epaisseurs
    # --- reperes des plis (sur la piece drapee) et lignes de baitage (sur le fond) ---
    cellule = h / n + 2.0 * p
    xs = drape.anneau()[:, 0]
    x0, x1 = float(xs.min()) + 0.5, float(xs.max()) - 0.5
    bas_plie = r["sens"] == "vers_le_bas"
    for j in range(n):
        t = y1 - j * cellule
        if bas_plie:
            marques = ((t, f"{j + 1} départ"), (t - p, f"{j + 1} pli"), (t - 2 * p, f"{j + 1} contre-pli"))
        else:
            b_ = t - cellule
            marques = ((b_, f"{j + 1} départ"), (b_ + p, f"{j + 1} pli"), (b_ + 2 * p, f"{j + 1} contre-pli"))
        for yy, texte in marques:
            to.repere(drape, np.array([[x0, yy], [x1, yy]]), texte)
    for j in range(1, n):
        yy = y1 - j * h / n
        to.repere(fond, np.array([[x0, yy], [x1, yy]]), f"ligne de bâti {j} (fond)")
    to.repere(fond, np.array([[(x0 + x1) / 2, y1 - 1.0], [(x0 + x1) / 2, y2 + 1.0]]), "droit-fil")
    to.repere(drape, np.array([[(x0 + x1) / 2, y1 - 1.0], [(x0 + x1) / 2, y1 - h * k + 1.0]]), "droit-fil")
    cote = "la hanche" if hanche else "le buste"
    _remarque(ctx, f"Drapé de {suffixe} à plis réguliers : une bande de {_fmt(h)} cm de haut ({'à ' + _fmt(r['depuis_taille_cm']) + ' cm sous la taille' if hanche else 'à ' + _fmt(r['depuis_encolure_cm']) + ' cm sous le milieu devant de l’encolure'}) "
                   f"est découpée dans « {nom_hote} » : le haut devient « {nom_haut} », le bas « {nom_bas} », et la bande est remplacée par deux pièces superposées. "
                   f"« {nom_fond} » (pièce de fond, en doublure ou toile) a exactement la forme de la bande de base et tient la forme ; "
                   f"« {nom_drape} » est la même bande étirée de {_fmt(2 * p * n)} cm en hauteur ({_fmt(h)} + {n} × 2 × {_fmt(p)} = {_fmt(h + 2 * p * n)} cm) "
                   f"pour former {n} plis réguliers de {_fmt(p)} cm de profondeur, tous tournés vers le {'bas' if bas_plie else 'haut'} ; chaque pli demande 2 × {_fmt(p)} cm de tissu en plus. "
                   f"Repères sur la pièce drapée, pli par pli : « départ », « pli » (plier sur cette ligne) et « contre-pli » (à amener sur le départ). "
                   f"Plier, épingler, bâtir les plis sur le fond le long des deux côtés et des lignes de bâti, puis coudre le haut et le bas de la bande "
                   f"avec le fond (deux épaisseurs) aux coutures du haut et du bas ; les côtés de la bande sont pris dans la couture de côté (ou d'emmanchure) du fond. "
                   f"La largeur n'augmente pas : le tour de {cote} ne change pas. Ce drapé est régulier ; un drapé en biais ou sculpté se fait au mannequin "
                   "(voir « Drapé libre »). Valeurs provisoires, à confirmer par la styliste.")


# =====================================================================================================================
# 4. Jupe drapee : plis reguliers sur un cote (jupe devant coupee en deux moities, plis de la taille a l'ourlet)
# =====================================================================================================================

def _decaler_par_plis(piece: Piece, xs: list[float], s: float, dec: float) -> None:
    """Ecarte la piece a chaque coupure verticale x = xs[i] de `dec` cm vers l'exterieur (s = +1 : exterieur vers les x
    croissants). Ce qui est au-dela de la coupure suit le decalage cumule ; un bord qui traverse une coupure s'allonge de `dec`."""
    def f(pts):
        pts = np.asarray(pts, dtype=float).copy()
        k = np.zeros(len(pts))
        for x in xs:
            k += (s * (pts[:, 0] - x) > 1e-7)
        pts[:, 0] += s * dec * k
        return pts
    for e in piece.aretes:
        blocs.densifier(e, 1.0)
        e.pts = f(e.pts)
        e.courbe = e.courbe or False
    for d in piece.pinces:
        for kk in ("a", "sommet", "b"):
            d[kk] = f(np.asarray(d[kk])[None, :])[0]
    piece.reperes = [(f(r_), t) for r_, t in piece.reperes]
    piece.coupe = ligne_de_coupe(piece, 1.0)


def pose_jupe_drapee(ctx, variante: str, r: dict) -> None:
    from .transformations_lot3 import _scinder_en_deux_miroirs
    host = to.trouver(ctx.pieces, "Jupe devant")
    ceinture = to.trouver(ctx.pieces, "Ceinture devant")
    if host is None or ceinture is None or to.trouver(ctx.pieces, "Jupe dos") is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe devant avec ceinture : jupe drapée impossible.")
    c0 = to.Cadre(host)
    if c0.pli is None or to.Cadre(ceinture).pli is None:
        raise TransformationImpossible("« Jupe devant » ou « Ceinture devant » n'est pas coupée au pli : jupe drapée impossible.")
    n, p = int(r["nombre"]), float(r["profondeur_cm"])
    demi_larg = float(np.ptp(c0.a[:, 0]))
    if 2.0 * p * n > 0.8 * demi_larg:
        raise TransformationImpossible(
            f"Jupe drapée : {n} plis de {_fmt(p)} cm ajoutent {_fmt(2 * p * n)} cm de tissu à la moitié de devant ({_fmt(demi_larg)} cm de large) : "
            f"trop pour une seule moitié. Réduire le nombre ou la profondeur.")
    x_cf = float(c0.x_pli)
    s = 1.0 if (float(c0.xmax) - x_cf) > (x_cf - float(c0.xmin)) else -1.0   # exterieur : cote de la couture de cote
    g0, d0 = c0.largeur_a(c0.haut - 0.3)             # largeur de la jupe a la taille (la plus etroite pour une jupe evasee)
    largeur = abs((d0 if s > 0 else g0) - x_cf)
    pas = largeur / (n + 1)
    if pas < 3.0 * p - 1e-9:
        raise TransformationImpossible(
            f"Jupe drapée : {n} plis de {_fmt(p)} cm ne tiennent pas sur {_fmt(largeur)} cm (chaque pli prend 3 × {_fmt(p)} cm entre deux coupures, "
            f"il n'y en a que {_fmt(round(pas, 1))}). Réduire le nombre ou la profondeur.")
    zones = []
    for d in host.pinces:
        pts_x = [float(d["a"][0]), float(d["b"][0]), float(d["sommet"][0])]
        zones.append((min(pts_x) - 1.5, max(pts_x) + 1.5))

    def place(ecart: float, depart: float) -> list[float] | None:
        """Coupures espacees d'au moins `ecart`, la premiere a `depart` du milieu, sautant les pinces."""
        out, courant = [], x_cf + s * (depart - ecart)
        for _ in range(n):
            x = courant + s * ecart
            for lo, hi in zones:
                if lo <= x <= hi:
                    x = hi if s > 0 else lo
            out.append(x)
            courant = x
        if s * (out[-1] - x_cf) > largeur - 0.5:
            return None
        return out

    xs = place(pas, pas) or place(3.0 * p, max(p, 1.5))
    if xs is None:
        raise TransformationImpossible("Jupe drapée : la pince de la jupe empêche de répartir les plis. Réduire le nombre de plis ou leur profondeur.")
    ga, da = _scinder_en_deux_miroirs(ctx, host, "Jupe devant gauche", "Jupe devant droite")
    cga, cda = _scinder_en_deux_miroirs(ctx, ceinture, "Ceinture devant gauche", "Ceinture devant droite")
    cible = ga if r["cote"] == "gauche" else da
    # la moitie « droite » est le miroir : ses x sont renverses, on recalcule les coupures dessus
    cc = to.Cadre(cible)
    x_cf2 = float(np.mean([q[0] for e in cible.aretes if e.lettre and float(np.abs(e.pts[:, 0] - x_cf).max()) < 0.08 for q in e.pts] or [x_cf]))
    s2 = s if cible is ga else -s
    xs2 = [x_cf2 + s2 * abs(x - x_cf) for x in xs]
    _decaler_par_plis(cible, xs2, s2, 2.0 * p)
    # reperes de pli (3 par pli, de la taille a l'ourlet)
    haut, bas = float(cible.anneau()[:, 1].max()), float(cible.anneau()[:, 1].min())
    vers_cote = r["sens"] == "vers_le_cote"
    compteur = 0
    for j, x in enumerate(xs2):
        # x = ligne de coupure (bord de la bande cachee de 2 p, qui s'etend vers l'exterieur)
        if vers_cote:
            lignes = ((x - s2 * p, "départ"), (x, "pli"), (x + s2 * p, "contre-pli"))
        else:
            lignes = ((x + s2 * 3 * p, "départ"), (x + s2 * 2 * p, "pli"), (x + s2 * p, "contre-pli"))
        for xx, txt in lignes:
            frac = (0.93, 0.66, 0.40)[compteur % 3]
            compteur += 1
            to.repere(cible, np.array([[xx, haut - 1.0], [xx, haut - max((haut - bas) * frac, 6.0)]]), f"{j + 1} {txt}")
    lettre_taille = next((c["lettre"] for c in ctx.coutures if "Ceinture devant" in c["piece_1"] and "Jupe devant" in c["piece_2"]), None)
    for c in ctx.coutures:
        if c["lettre"] == lettre_taille:
            c["froncee"] = True        # les plis de la jupe sont repris dans la ceinture : jupe plus longue que la ceinture
    to.recalculer(ctx.pieces, ctx.coutures)
    cote_txt = "gauche" if r["cote"] == "gauche" else "droit"
    _remarque(ctx, f"Jupe drapée : plis réguliers sur le côté {cote_txt} du devant. La jupe devant est coupée en deux moitiés DISTINCTES "
                   "(« Jupe devant gauche », « Jupe devant droite » ; plus de pli, le milieu devant devient une couture) et la ceinture aussi. "
                   f"Sur la moitié {cote_txt}e, {n} plis couchés de {_fmt(p)} cm de profondeur, tous tournés vers le {'côté' if vers_cote else 'milieu'}, "
                   f"repartis à égale distance du milieu à la couture de côté ({_fmt(round(pas, 1))} cm entre deux coupures) et pressés de la taille à l'ourlet : chaque pli ajoute "
                   f"2 × {_fmt(p)} = {_fmt(2 * p)} cm de tissu, soit {_fmt(2 * p * n)} cm de plus à la taille et à l'ourlet sur cette moitié. "
                   "Repères pli par pli : « départ », « pli » (plier sur cette ligne) et « contre-pli » (à amener sur le départ). "
                   "Faire les plis, les bâtir de la taille à l'ourlet, puis coudre la moitié de jupe à sa moitié de ceinture : la jupe est plus large de "
                   f"{_fmt(2 * p * n)} cm que la ceinture avant les plis, elle l'égale une fois les plis faits. L'autre moitié et la jupe dos ne changent pas ; la "
                   "silhouette finie est celle de la base. Ce drapé est régulier et calculé à plat ; un drapé sculpté se fait au mannequin "
                   "(voir « Drapé libre »). Valeurs provisoires, à confirmer par la styliste.")


# =====================================================================================================================
# 5. Drape libre : AUCUN trace de drape. Base ajustee + piece de tissu a prevoir + points d'attache + guide de montage.
# =====================================================================================================================

PHRASE_MANNEQUIN = ("Le drapé final se fait au mannequin (ou sur la cliente) : ce patron ne donne NI les plis NI le tombé du drapé, "
                    "seulement la base ajustée, la pièce de tissu à prévoir et les points d'attache de départ, à déplacer à la main.")


def _croix(piece: Piece, pt, texte: str, r: float = 1.2) -> None:
    pt = np.asarray(pt, dtype=float)
    to.repere(piece, np.array([[pt[0] - r, pt[1]], [pt[0] + r, pt[1]]]), texte)
    to.repere(piece, np.array([[pt[0], pt[1] - r], [pt[0], pt[1] + r]]), texte)


def pose_drape_libre(ctx, variante: str, r: dict) -> None:
    from . import transf_outils_lot3 as t3
    if variante == "buste":
        host = to.trouver(ctx.pieces, "Devant")
        dos = to.trouver(ctx.pieces, "Dos")
        if host is None or dos is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de devant et de dos : drapé libre de buste impossible.")
        c = to.Cadre(host)
        pli = next((e for e in host.aretes if e.role == "pli"), None)
        if pli is None:
            raise TransformationImpossible("« Devant » n'est pas coupé au pli : drapé libre de buste impossible.")
        let = t3.lettre_epaule(ctx, host, dos)
        ep = next((e for e in host.aretes if let and e.lettre == let), None)
        if ep is None:
            raise TransformationImpossible("Couture d'épaule introuvable : drapé libre de buste impossible.")
        pa = (ep.pts[0] + ep.pts[-1]) / 2.0
        pi = _pince_poitrine(host)
        y_poitrine = float(pi["sommet"][1]) if pi is not None else (c.haut + c.bas) / 2.0
        x_pli = float(c.x_pli)
        pb = np.array([x_pli, y_poitrine])
        cote = c.arete_de_cote()
        if cote is None:
            raise TransformationImpossible("Couture de côté introuvable : drapé libre de buste impossible.")
        pc = cote.pts[int(np.argmin(cote.pts[:, 1]))].copy()
        points = [(pa, "A : épaule, au milieu de la couture d'épaule"), (pb, "B : milieu devant, à la hauteur de la poitrine"),
                  (pc, "C : couture de côté, à la taille")]
        cible = host
        zone = "buste"
    else:
        host = to.trouver(ctx.pieces, "Jupe devant")
        if host is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de « Jupe devant » : drapé libre de hanche impossible.")
        c = to.Cadre(host)
        if c.pli is None:
            raise TransformationImpossible("« Jupe devant » n'est pas coupée au pli : drapé libre de hanche impossible.")
        y_h = next((float(np.asarray(rr)[:, 1].mean()) for rr, t in host.reperes if "hanches" in t), c.haut - 20.0)
        x_pli = float(c.x_pli)
        pa = np.array([c.x_cote(c.haut - 0.3), c.haut - 0.3])
        pb = np.array([x_pli, y_h])
        points = [(pa, "A : couture de côté, à la taille"), (pb, "B : milieu devant, à la hauteur des hanches")]
        cible = host
        zone = "hanche"
    chemin = sum(float(np.linalg.norm(points[i + 1][0] - points[i][0])) for i in range(len(points) - 1))
    ampleur = float(r["ampleur"])
    L = round(chemin * ampleur + 2 * float(r["marge_ourlet_cm"]), 1)
    W = float(r["largeur_tissu_cm"])
    biais = r["sens_tissu"] == "biais"
    pts = [(0.0, 0.0), (W, 0.0), (W, L), (0.0, L)]
    piece = to.polygone_en_piece("drape_libre", "Pièce de tissu à draper", pts, 1,
                                 "Couper 1 dans le biais (à 45°)" if biais else "Couper 1 dans le droit-fil (sens de la longueur)")
    for e in piece.aretes:
        e.role = "ourlet_fin"
    piece.droit_fil = 45.0 if biais else 90.0
    to.repere(piece, np.array([[W / 2.0 - 0.5 * L * 0.3, L / 2.0 - 0.5 * L * 0.3], [W / 2.0 + 0.5 * L * 0.3, L / 2.0 + 0.5 * L * 0.3]])
              if False else np.array([[W / 2.0, 2.0], [W / 2.0, L - 2.0]]), "droit-fil" + (" (en biais : poser la pièce à 45° sur le tissu)" if biais else ""))
    to.repere(piece, np.array([[1.0, 1.0], [W - 1.0, 1.0]]), "extrémité 1 (point A) : à fixer en premier")
    ctx.pieces.append(piece)
    for pt, txt in points:
        _croix(cible, pt, f"attache {txt.split(' : ')[0]} (départ, à déplacer au mannequin)")
    biais_txt = ""
    if biais:
        cote_carre = round((L + W) / math.sqrt(2.0), 1)
        biais_txt = (f" Coupée dans le biais, la pièce se pose à 45° : elle occupe un carré d'au moins {_fmt(cote_carre)} cm de côté sur le tissu "
                     "(à compter dans le métrage).")
    etapes = [
        "1. Enfiler la base ajustée sur le mannequin (ou la cliente) et vérifier qu'elle tombe bien : le drapé s'appuie sur elle.",
        f"2. Fixer l'extrémité 1 de la pièce de tissu au point A de la base (épingles), en laissant {_fmt(r['marge_ourlet_cm'])} cm d'ourlet.",
        "3. Conduire le tissu vers les points suivants dans l'ordre (" + ", ".join(t.split(' : ')[0] for _, t in points[1:]) + "), en le laissant tomber en plis souples ; "
        "épingler à chaque point, sans tirer.",
        "4. Régler les plis à la main : plus de plis = plus de tissu retenu ; avancer ou reculer les points d'attache jusqu'au rendu voulu.",
        "5. Marquer les plis et les points d'attache définitifs à la craie ou au fil de bâti sur la base et sur la pièce.",
        "6. Retirer le drapé, le coudre à plat sur la base aux points marqués (à la main ou à la machine), puis finir les bords en ourlet roulotté.",
        "7. Remettre sur le mannequin, ajuster, puis coudre définitivement.",
    ]
    _remarque(ctx, f"Drapé libre ({zone}) : AUCUN drapé n'est tracé sur ce patron. " + PHRASE_MANNEQUIN +
              f" Base ajustée : inchangée. Pièce de tissu à prévoir : « Pièce de tissu à draper », {_fmt(W)} cm de large sur {_fmt(L)} cm de long "
              f"({'dans le biais' if biais else 'droit-fil dans le sens de la longueur'}), soit {_fmt(round(chemin, 1))} cm de trajet entre les points d'attache (mesuré en ligne droite sur la base) "
              f"× {_fmt(ampleur)} d'ampleur + 2 × {_fmt(r['marge_ourlet_cm'])} cm d'ourlet." + biais_txt +
              " Points d'attache de départ marqués sur la base par une croix : " + " ; ".join(t for _, t in points) +
              ". Guide de montage : " + " ".join(etapes) + " Dimensions et points de départ provisoires, à confirmer par la styliste.")


# =====================================================================================================================
# Enregistrement
# =====================================================================================================================

def _enregistrer() -> None:
    trf.enregistrer(Transformation(
        "benitier", "Col bénitier", 3, 80, ("devant", "dos", "devant_dos"), (
            Reglage("profondeur_cm", "Profondeur de la boucle du col sous la ligne des deux points d'encolure", 12.0, "cm", 6.0, 25.0,
                    sources=(), provisoire=True),
            Reglage("ampleur_cm", "Ampleur en plus pour les plis souples (longueur ajoutée au bord, de chaque côté du milieu)", 4.0, "cm", 0.0, 10.0,
                    sources=(), provisoire=True),
            Reglage("charniere_cm", "Lignes de coupure : distance de la charnière au bord d'encolure", 7.0, "cm", 3.0, 12.0,
                    sources=(), provisoire=True),
            Reglage("finition", "Finition du haut : doublure (dans le biais) ou parementure", "doublure", "",
                    choix=("doublure", "parementure"), provisoire=False),
            Reglage("hauteur_finition_cm", "Hauteur de la doublure ou de la parementure sous le bord", 10.0, "cm", 4.0, 25.0,
                    sources=(), provisoire=True),
        ), pose_benitier,
        trf.seulement(programmes={"haut_ajuste", "haut_basque", "robe_ajustee", "robe_cloche"},
                      pourquoi="il n'a pas de corsage ajusté coupé au pli sur lequel tracer le col"),
        sources=("col bénitier = encolure à ampleur ajoutée par coupures écartées depuis le bord, milieu rehaussé, haut doublé ou revêtu "
                 "(patronage de l'encolure drapée, usage courant des robes de cérémonie)",),
    ))
    trf.enregistrer(Transformation(
        "plis_couture", "Plis ajoutés dans une couture", 3, 81, ("couches", "creux"), (
            Reglage("nombre", "Nombre de plis (ou de plis creux) dans chaque couture de côté", 1, "", 1, 4,
                    sources=(), provisoire=True),
            Reglage("profondeur_cm", "Profondeur d'un pli (largeur visible)", 4.0, "cm", 1.5, 8.0,
                    sources=SOURCES_PLIS, provisoire=True),
            Reglage("hauteur_cm", "Hauteur des plis, de l'ourlet au haut du pli", 22.0, "cm", 10.0, 70.0,
                    sources=(), provisoire=True),
            Reglage("sens", "Plis couchés : tournés vers le dos ou vers le devant", "vers_dos", "", choix=("vers_dos", "vers_devant"),
                    provisoire=False),
        ), lambda ctx, variante, r: pose_plis_couture(ctx, variante, r),
        trf.seulement(programmes={"jupe_ajustee", "robe_ajustee"},
                      pourquoi="les plis se posent dans la couture de côté d'une jupe ou d'une robe ajustée (une jupe cloche est déjà évasée)"),
        sources=SOURCES_PLIS,
    ))
    trf.incompatible("plis_couture", "godets", "les godets et les plis se posent dans la même couture de côté")
    trf.incompatible("plis_couture", "sirene", "la sirène remplace le bas de la jupe par un volant")
    trf.incompatible("plis_couture", "asymetrie", "l'ourlet asymétrique et le panneau se posent sur le bas de la jupe où les plis sont insérés")
    trf.incompatible("plis_couture", "trainee", "la traîne se pose sur un volant de sirène ou une jupe cloche")
    trf.incompatible("plis_couture", "portefeuille", "le croisement du devant et les plis de côté se gênent")
    trf.incompatible("plis_couture", "fente", "la fente et les plis se posent sur le bas de la jupe : choisir l'un ou l'autre")
    trf.incompatible("plis_couture", "poche_cote", "la poche de côté se pose dans la couture de côté où les plis sont insérés")
    trf.enregistrer(Transformation(
        "drape", "Drapé de hanche ou de buste à plis réguliers", 3, 82, ("hanche", "buste"), (
            Reglage("nombre", "Nombre de plis", 4, "", 2, 8, sources=(), provisoire=True),
            Reglage("profondeur_cm", "Profondeur d'un pli (largeur visible)", 1.5, "cm", 0.8, 4.0, sources=SOURCES_PLIS, provisoire=True),
            Reglage("hauteur_cm", "Hauteur finie de la bande drapée", 8.0, "cm", 4.0, 25.0, sources=(), provisoire=True),
            Reglage("depuis_taille_cm", "Hanche : distance de la taille au haut de la bande", 22.0, "cm", 8.0, 45.0, sources=(), provisoire=True),
            Reglage("depuis_encolure_cm", "Buste : distance du milieu devant de l'encolure au haut de la bande", 1.0, "cm", 0.0, 10.0,
                    sources=(), provisoire=True),
            Reglage("sens", "Plis tournés vers le bas ou vers le haut", "vers_le_bas", "", choix=("vers_le_bas", "vers_le_haut"), provisoire=False),
        ), lambda ctx, variante, r: pose_drape(ctx, variante, r),
        lambda b: (None if (b.programme in {"jupe_ajustee", "robe_ajustee", "robe_cloche", "jupe_cloche"} or b.programme in {"haut_ajuste", "haut_basque"})
                   else f"Cette transformation ne s'applique pas a « {b.label} » : elle demande une jupe, une robe ou un haut ajusté coupé au pli."),
        sources=SOURCES_PLIS,
    ))
    trf.incompatible("drape", "bustier", "le bustier coupe le haut du devant où se pose la bande de buste")
    trf.incompatible("drape", "epaule", "les épaules transformées coupent le devant")
    trf.incompatible("drape", "asymetrie", "l'asymétrie coupe le devant et la jupe en moitiés distinctes")
    trf.incompatible("drape", "benitier", "le col bénitier et la bande drapée changent tous deux le haut du devant")
    trf.incompatible("drape", "portefeuille", "le croisement coupe la jupe devant en deux moitiés")
    trf.incompatible("drape", "plis_couture", "les plis de côté et la bande drapée se posent sur la même jupe devant")
    trf.incompatible("drape", "godets", "les godets et la bande drapée se posent sur la même jupe")
    trf.incompatible("drape", "sirene", "la sirène remplace le bas de la jupe")
    trf.incompatible("drape", "fente", "la fente se pose sur la jupe devant découpée par la bande")
    trf.incompatible("drape", "poche_plaquee", "la poche plaquée se pose sur le devant d'une seule pièce")
    trf.incompatible("drape", "poche_passepoilee", "la poche passepoilée se pose sur le devant d'une seule pièce")
    trf.incompatible("drape", "poche_cote", "la poche de côté se pose sur le devant d'une seule pièce")
    trf.incompatible("drape", "poche_italienne", "la poche italienne se pose sur le devant d'une seule pièce")
    trf.incompatible("drape", "poche_poitrine", "la poche de poitrine se pose sur le devant d'une seule pièce")
    trf.incompatible("drape", "pince_poitrine", "la bande de buste est placée par rapport aux pinces de la base")
    trf.incompatible("drape", "decoupe_princesse", "la bande drapée et les découpes se coupent")
    trf.incompatible("drape", "decoupe_horizontale", "la bande drapée est déjà une découpe horizontale")
    trf.incompatible("drape", "decoupe_verticale", "la bande drapée et les découpes se coupent")
    trf.enregistrer(Transformation(
        "jupe_drapee", "Jupe drapée (plis réguliers sur un côté)", 3, 83, ("plis_cote",), (
            Reglage("nombre", "Nombre de plis sur la moitié choisie", 3, "", 2, 6, sources=(), provisoire=True),
            Reglage("profondeur_cm", "Profondeur d'un pli (largeur visible)", 1.5, "cm", 1.0, 4.0, sources=SOURCES_PLIS, provisoire=True),
            Reglage("cote", "Moitié de devant qui reçoit les plis", "droite", "", choix=("gauche", "droite"), provisoire=False),
            Reglage("sens", "Plis tournés vers la couture de côté ou vers le milieu", "vers_le_cote", "", choix=("vers_le_cote", "vers_le_milieu"),
                    provisoire=False),
        ), lambda ctx, variante, r: pose_jupe_drapee(ctx, variante, r),
        trf.seulement(programmes={"jupe_ajustee"}, pourquoi="les plis se posent sur une jupe avec ceinture (jupe droite ou évasée)"),
        sources=SOURCES_PLIS,
    ))
    for autre, raison in (("plis_couture", "les plis de côté et les plis du devant se posent sur la même jupe"),
                          ("drape", "la bande drapée et la jupe drapée se posent sur la même jupe devant"),
                          ("portefeuille", "le croisement coupe aussi la jupe devant en deux moitiés"),
                          ("asymetrie", "l'asymétrie coupe aussi la jupe devant en deux moitiés"),
                          ("godets", "les godets de côté et les plis du devant se gênent"),
                          ("sirene", "la sirène remplace le bas de la jupe par un volant"),
                          ("trainee", "la traîne se pose sur un volant de sirène ou une jupe cloche"),
                          ("fente", "la fente se pose sur la jupe devant coupée en deux moitiés"),
                          ("poche_cote", "la poche de côté se pose sur le devant d'une seule pièce"),
                          ("poche_plaquee", "la poche plaquée se pose sur le devant d'une seule pièce"),
                          ("poche_italienne", "la poche italienne se pose sur le devant d'une seule pièce"),
                          ("poche_passepoilee", "la poche passepoilée se pose sur le devant d'une seule pièce"),
                          ("decoupe_verticale", "la découpe verticale et les plis se coupent"),
                          ("decoupe_horizontale", "la découpe horizontale et les plis se coupent")):
        trf.incompatible("jupe_drapee", autre, raison)
    trf.enregistrer(Transformation(
        "drape_libre", "Drapé libre (au mannequin)", 3, 84, ("buste", "hanche"), (
            Reglage("largeur_tissu_cm", "Largeur de la pièce de tissu à draper", 60.0, "cm", 20.0, 140.0, sources=(), provisoire=True),
            Reglage("ampleur", "Longueur de tissu par rapport au trajet entre les points d'attache", 2.0, "x", 1.3, 3.5, sources=(), provisoire=True),
            Reglage("marge_ourlet_cm", "Tissu en plus à chaque bout de la pièce", 4.0, "cm", 0.0, 10.0, sources=(), provisoire=True),
            Reglage("sens_tissu", "Pièce coupée dans le biais ou dans le droit-fil", "biais", "", choix=("biais", "droit_fil"), provisoire=False),
        ), lambda ctx, variante, r: pose_drape_libre(ctx, variante, r),
        lambda b: (None if b.programme in {"jupe_ajustee", "robe_ajustee", "robe_cloche", "jupe_cloche", "haut_ajuste", "haut_basque"}
                   else f"Cette transformation ne s'applique pas a « {b.label} » : elle demande une jupe, une robe ou un haut ajusté coupé au pli."),
        sources=("American Lady Tailor : « Draping can be easily learned by taking a wire stand ... and drape » (le drapé libre s'apprend sur le mannequin)",
                 "usage courant : un drapé sculpté ne se met pas en patron plat"),
    ))
    trf.incompatible("benitier", "bustier", "le bustier coupe tout le haut du corsage, col compris")
    trf.incompatible("benitier", "epaule", "les épaules transformées coupent le haut du corsage où se pose le col")
    trf.incompatible("benitier", "asymetrie", "l'encolure asymétrique et le col bénitier changent tous deux le bord d'encolure")
    trf.incompatible("benitier", "pince_poitrine", "la pince de poitrine déplacée à l'encolure serait coupée par le bord du col bénitier")


_enregistrer()
