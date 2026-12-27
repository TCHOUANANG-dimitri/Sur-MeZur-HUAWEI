"""Lot 1, fin : manche kimono (une piece avec le corsage) et manche raglan (22/12/2026).

Regles communes : on travaille sur la ligne de COUTURE ; les valeurs en cm sont provisoires tant qu'il n'y a pas
deux sources citees ; un cas impossible rend une phrase claire en francais.
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import split as shp_split

from . import blocs
from . import transf_outils as to
from . import transformations as trf
from .geometrie import Arete, Piece
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import _analyse_manche, _fmt, _remarque, _retirer_poignets

PROGRAMMES_MANCHE = {"haut_ajuste", "haut_basque", "chemise", "ample", "senator", "veste", "robe_ajustee", "robe_cloche"}
AVEC_MANCHE = trf.seulement(programmes=PROGRAMMES_MANCHE, pourquoi="il n'a pas de manche montée à l'emmanchure")


# --- Outils communs -----------------------------------------------------------------------------

def _lettre_epaule(ctx, host: Piece) -> str | None:
    """Lettre de la couture d'epaule (Devant <-> Dos) portee par `host`."""
    c0 = to.Cadre(host)
    for c in ctx.coutures:
        if c.get("manche") or "Manche" in (c["piece_1"], c["piece_2"]):
            continue
        if {c["piece_1"], c["piece_2"]} == {"Devant", "Dos"} or host.nom in (c["piece_1"], c["piece_2"]):
            if any(e.lettre == c["lettre"] and not e.courbe and e.pts[:, 1].mean() > c0.haut - 8 for e in host.aretes):
                # verifier que c'est bien l'epaule : la couture relie Devant et Dos (ou porte une lettre haute de l'autre piece)
                if {c["piece_1"], c["piece_2"]} == {"Devant", "Dos"}:
                    return c["lettre"]
    return None


def _bezier_quad(p0, pc, p1, n: int = 12) -> np.ndarray:
    t = np.linspace(0.0, 1.0, n)[:, None]
    return (1 - t) ** 2 * p0 + 2 * (1 - t) * t * pc + t ** 2 * p1


def _chaine_emmanchure(host: Piece, montees: set) -> list[Arete]:
    """Bords d'emmanchure de `host` qui se suivent dans l'ordre du contour."""
    aretes = host.aretes
    k0 = next((i for i, e in enumerate(aretes) if e.lettre in montees), None)
    if k0 is None:
        return []
    out = [aretes[k0]]
    i = k0
    while True:
        i = (i + 1) % len(aretes)
        if aretes[i].lettre in montees and not any(aretes[i] is x for x in out):
            out.append(aretes[i])
        else:
            break
    return out


def _points_chaine(aretes: list[Arete]) -> np.ndarray:
    pts = [aretes[0].pts]
    for a in aretes[1:]:
        p = a.pts if np.linalg.norm(a.pts[0] - pts[-1][-1]) < np.linalg.norm(a.pts[-1] - pts[-1][-1]) else a.pts[::-1]
        pts.append(p[1:])
    return np.vstack(pts)


def _point_sur_bords(aretes: list[Arete], dist: float, depuis: np.ndarray) -> np.ndarray:
    """Point a `dist` cm de `depuis` le long des bords (dans l'ordre du contour)."""
    chaine = _points_chaine(aretes)
    if np.linalg.norm(chaine[0] - depuis) > np.linalg.norm(chaine[-1] - depuis):
        chaine = chaine[::-1]
    seg = np.linalg.norm(np.diff(chaine, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    d = min(max(dist, 0.0), float(cum[-1]) - 0.3)
    x = float(np.interp(d, cum, chaine[:, 0]))
    y = float(np.interp(d, cum, chaine[:, 1]))
    return np.array([x, y])


def _arrondir_sommet(poly: Polygon, U: np.ndarray, rayon: float) -> Polygon:
    """Remplace le coin `U` du contour par un arrondi (courbe de Bezier) sans toucher aux bords voisins."""
    an = np.asarray(poly.exterior.coords)[:-1]
    if not poly.exterior.is_ccw:
        an = an[::-1]
    n = len(an)
    k = int(np.argmin(np.linalg.norm(an - U, axis=1)))
    # avancer dans le sens du contour (indices croissants) de `rayon`
    d, i = 0.0, k
    while d < rayon:
        j = (i + 1) % n
        seg = float(np.linalg.norm(an[j] - an[i]))
        if d + seg >= rayon:
            Pin = an[i] + (rayon - d) / max(seg, 1e-9) * (an[j] - an[i])
            i_f = j
            break
        d += seg
        i = j
        if i == k:
            return poly
    else:
        return poly
    # reculer (indices decroissants)
    d, i = 0.0, k
    while d < rayon:
        j = (i - 1) % n
        seg = float(np.linalg.norm(an[j] - an[i]))
        if d + seg >= rayon:
            Pout = an[i] + (rayon - d) / max(seg, 1e-9) * (an[j] - an[i])
            i_b = j
            break
        d += seg
        i = j
        if i == k:
            return poly
    arc = _bezier_quad(Pout, an[k], Pin, 60)
    # contour : de i_f jusqu'a i_b en passant par le reste, puis Pout, l'arc, Pin (points exacts des bords d'origine)
    ordre = []
    i = i_f
    while True:
        ordre.append(an[i])
        if i == i_b:
            break
        i = (i + 1) % n
    pts = np.vstack([np.array(ordre), arc])
    p2 = Polygon(pts)
    if not p2.is_valid:
        p2 = p2.buffer(0)
        if p2.geom_type != "Polygon":
            p2 = max(p2.geoms, key=lambda g: g.area)
    return p2


def _sous_et_bas(piece: Piece, U: np.ndarray, He: np.ndarray, T: np.ndarray) -> tuple[list[Arete], list[Arete]]:
    """Bords neufs de la manche kimono : dessous de bras (pres de He-U) et bas de manche (pres de T-He)."""
    seg_u = LineString([tuple(U), tuple(He)])
    seg_b = LineString([tuple(T), tuple(He)])
    neuves = [e for e in piece.aretes if not e.lettre and e.role not in ("pli", "corde") and e.longueur > 0.6]
    sous, bas = [], []
    for e in neuves:
        ls = LineString(e.pts)
        m = ls.interpolate(0.5, normalized=True)
        if seg_u.distance(m) < 2.0:
            sous.append(e)
        elif seg_b.distance(m) < 3.0:
            bas.append(e)
    return sous, bas


# --- Kimono -------------------------------------------------------------------------------------

def _kimono_cote(ctx, host: Piece, lettre_epaule: str, montees: set, r: dict):
    c = to.Cadre(host)
    aretes_e = [e for e in host.aretes if e.lettre == lettre_epaule and not e.courbe and e.pts[:, 1].mean() > c.haut - 8]
    if not aretes_e:
        raise TransformationImpossible(f"Couture d'épaule introuvable sur « {host.nom} » : manche kimono impossible.")
    e_ep = max(aretes_e, key=lambda e: e.pts[:, 1].mean())
    arm = _chaine_emmanchure(host, montees)
    if not arm:
        raise TransformationImpossible(f"Emmanchure introuvable sur « {host.nom} » : manche kimono impossible.")
    pts_arm = _points_chaine(arm)
    # S = point d'emmanchure qui touche l'epaule ; U = aisselle (autre bout)
    meilleur, S = 1e18, None
    for p in e_ep.pts:
        d = float(np.min(np.linalg.norm(pts_arm - p, axis=1)))
        if d < meilleur:
            meilleur, S = d, p
    if S is None or meilleur > 1.0:
        S = pts_arm[0]
    if np.linalg.norm(pts_arm[0] - S) > np.linalg.norm(pts_arm[-1] - S):
        pts_arm = pts_arm[::-1]
    S, U = pts_arm[0], pts_arm[-1]
    N = e_ep.pts[-1] if np.linalg.norm(e_ep.pts[0] - S) < np.linalg.norm(e_ep.pts[-1] - S) else e_ep.pts[0]
    u_s = (S - N) / max(float(np.linalg.norm(S - N)), 1e-9)
    sgn = 1.0 if u_s[0] >= 0 else -1.0
    pente = math.radians(float(r["pente_deg"]))
    dirv = np.array([sgn * math.cos(pente), -math.sin(pente)])
    T = S + float(r["longueur_cm"]) * dirv
    perp = np.array([-dirv[1], dirv[0]])
    if perp[1] > 0:
        perp = -perp
    w2 = float(r["poignet_cm"]) / 2.0
    He = T + w2 * perp
    if sgn * (He[0] - U[0]) < -0.5:
        raise TransformationImpossible(
            f"La manche kimono n'a pas assez d'aisance sous le bras pour cette pente ({_fmt(r['pente_deg'])}°) : "
            "le bas de manche passe du mauvais côté de l'aisselle. Réduire l'angle ou allonger la manche.")
    L_u = float(np.linalg.norm(He - U))
    if L_u < 10.0 or He[1] > U[1] + 2.0:
        raise TransformationImpossible(
            f"La manche kimono n'a pas assez d'aisance sous le bras pour cette pente ({_fmt(r['pente_deg'])}°) : "
            f"le dessous de bras ne mesure que {_fmt(round(L_u, 1))} cm. Réduire l'angle, allonger la manche ou élargir le poignet.")
    region = Polygon(np.vstack([pts_arm, [He, T]]))
    if not region.is_valid or region.area < 1.0:
        raise TransformationImpossible("La manche kimono ne se forme pas correctement sur cette pièce.")
    poly = host.polygone().union(region)
    if poly.geom_type != "Polygon":
        poly = max(getattr(poly, "geoms", [poly]), key=lambda g: g.area)
    poly = _arrondir_sommet(poly, U, float(r["rayon_aisselle_cm"]))
    np_ = to._piece_de(poly, host, host.nom, host.cle)
    np_.quantite, np_.consigne = host.quantite, host.consigne
    np_.reperes = list(host.reperes)
    i0 = next(i for i, x in enumerate(ctx.pieces) if x is host)
    ctx.pieces[i0] = np_
    sous, bas = _sous_et_bas(np_, U, He, T)
    if not sous:
        raise TransformationImpossible(f"Dessous de manche kimono introuvable sur « {host.nom} ».")
    for e in sous:
        e.role = ""
    for e in bas:
        e.role = "ourlet"
        e.marge = 3.0
    return np_, sous, bas, U, He, T


def _lettres_originales(ctx) -> tuple:
    # on garde les objets eux-memes : ainsi leurs adresses ne peuvent pas etre reutilisees par les coutures neuves
    return {c["lettre"] for c in ctx.coutures}, list(ctx.coutures)


def _renommer_coutures_neuves(ctx, orig: tuple) -> None:
    """Une couture creee par la transformation ne doit pas reprendre une lettre de la base (la longueur d'origine
    de cette lettre servirait de reference au controle). On lui donne une lettre encore jamais utilisee."""
    lettres, anciennes = orig
    prises = set(lettres) | {c["lettre"] for c in ctx.coutures}
    neuves = [c for c in ctx.coutures if c["lettre"] in lettres and all(c is not o for o in anciennes)]
    for c in neuves:
        k = 0
        while True:
            lettre = chr(ord("A") + k) if k < 26 else f"A{k}"
            if lettre not in prises:
                break
            k += 1
        prises.add(lettre)
        ancienne = c["lettre"]
        c["lettre"] = lettre
        for q in ctx.coutures:
            if q["lettre"] == ancienne and q is not c:
                q["lettre"] = lettre
        for p in ctx.pieces:
            for e in p.aretes:
                if e.lettre == ancienne:
                    e.lettre = lettre


def _fusionner_avec_piece(ctx, piece: Piece, autre_nom: str) -> Piece:
    """Fusionne `piece` avec une piece voisine (ex. « Empiècement dos » + « Dos » de la chemise) le long de leur couture
    commune : la couture est retiree, les contours sont mis dans le meme repere (rotation + translation) puis unis.
    Rend la piece fusionnee (meme nom) posee dans ctx.pieces."""
    autre = to.trouver(ctx.pieces, autre_nom)
    if autre is None:
        return piece
    # couture commune
    c = next((q for q in ctx.coutures if {q["piece_1"], q["piece_2"]} == {piece.nom, autre.nom}), None)
    if c is None:
        return piece
    L = c["lettre"]
    ea = [e for e in piece.aretes if e.lettre == L]
    eb = [e for e in autre.aretes if e.lettre == L]
    if not ea or not eb:
        return piece
    A = _points_chaine(ea)
    B = _points_chaine(eb)

    def _angle(p0, p1, q0, q1):
        vp, vq = p1 - p0, q1 - q0
        return math.atan2(vq[1], vq[0]) - math.atan2(vp[1], vp[0])

    ang = _angle(B[0], B[-1], A[-1], A[0])

    def rigid(pts_src, p0, p1, q0, q1):
        """Rotation + translation qui amene p0->q0 et p1->q1 (chord match)."""
        an = _angle(p0, p1, q0, q1)
        c_, s_ = math.cos(an), math.sin(an)
        R = np.array([[c_, -s_], [s_, c_]])
        return (np.asarray(pts_src) - p0) @ R.T + q0
    # sens : les deux bords sont parcourus en sens inverse l'un de l'autre sur la couture
    T = rigid(autre.polygone().exterior.coords[:-1], B[0], B[-1], A[-1], A[0])
    poly = Polygon(T)
    union = piece.polygone().union(poly)
    if union.geom_type != "Polygon":
        union = max(getattr(union, "geoms", [union]), key=lambda g: g.area)
    # bords de la piece voisine, deplaces dans le repere de `piece` (pour rendre leurs lettres aux bords fusionnes)
    bords_autre = []
    for e in autre.aretes:
        if e.lettre and e.lettre != L:
            pts = (np.asarray(e.pts, dtype=float) - B[0]) @ np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]]) + A[-1]
            bords_autre.append((LineString(pts), e))
    # retirer la couture commune et la piece voisine
    ctx.coutures[:] = [q for q in ctx.coutures if q is not c]
    ctx.pieces[:] = [p for p in ctx.pieces if p is not autre]
    np_ = to._piece_de(union, piece, piece.nom, piece.cle)
    np_.quantite, np_.consigne = piece.quantite, piece.consigne
    np_.reperes = list(piece.reperes)
    i0 = next(i for i, x in enumerate(ctx.pieces) if x is piece)
    ctx.pieces[i0] = np_
    to.remplacer_nom(ctx.coutures, autre.nom, [piece.nom], ctx.pieces)
    for e in np_.aretes:
        if e.lettre:
            continue
        ls = LineString(e.pts)
        m = ls.interpolate(0.5, normalized=True)
        for lb, eb in bords_autre:
            if lb.distance(m) < 0.05 and abs(lb.length - ls.length) < 0.3:
                e.lettre, e.role, e.marge, e.courbe = eb.lettre, eb.role, eb.marge, eb.courbe
                break
    to.recalculer(ctx.pieces, ctx.coutures)
    _remarque(ctx, f"La pièce « {autre.nom} » est réunie au « {piece.nom} » (la couture {L} disparaît) pour tracer la manche d'une seule pièce.")
    return np_


def pose_kimono(ctx, variante: str, r: dict) -> None:
    if variante not in ("classique", "gousset"):
        raise TransformationImpossible(f"Variante de manche kimono inconnue : {variante}.")
    orig = _lettres_originales(ctx)
    m, tete, y_bas, y_haut, y_bras, centre, demi = _analyse_manche(ctx)
    montees = {c["lettre"] for c in ctx.coutures if c.get("manche") and c["piece_1"] != c["piece_2"]}
    dev = to.trouver(ctx.pieces, "Devant")
    dos = to.trouver(ctx.pieces, "Dos")
    if dos is not None and to.trouver(ctx.pieces, "Empiècement dos") is not None:
        dos = _fusionner_avec_piece(ctx, dos, "Empiècement dos")
    if dev is None or dos is None or len(montees) < 2:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de devant et de dos à emmanchures montées.")
    lettre_dev, lettre_dos = _lettre_epaule(ctx, dev), _lettre_epaule(ctx, dos)
    if not lettre_dev or not lettre_dos:
        raise TransformationImpossible("Couture d'épaule introuvable : manche kimono impossible.")
    _retirer_poignets(ctx)
    ctx.pieces[:] = [p for p in ctx.pieces if p is not m]
    ctx.coutures[:] = [c for c in ctx.coutures if "Manche" not in (c["piece_1"], c["piece_2"]) and "Poignet" not in (c["piece_1"], c["piece_2"])]
    dev2, sous_dev, bas_dev, U_dev, He_dev, T_dev = _kimono_cote(ctx, dev, lettre_dev, montees, r)
    dos2, sous_dos, bas_dos, U_dos, He_dos, T_dos = _kimono_cote(ctx, dos, lettre_dos, montees, r)
    Lf = sum(e.longueur for e in sous_dev)
    Lb = sum(e.longueur for e in sous_dos)
    # couture d'epaule : on la redeclare entre les deux pieces transformees (sur la chemise la lettre etait portee par
    # l'empecement de dos, desormais reuni au dos)
    ep_dev = [e for e in dev2.aretes if e.lettre == lettre_dev]
    ep_dos = [e for e in dos2.aretes if e.lettre == lettre_dos]
    if ep_dev and ep_dos:
        for e in ep_dev + ep_dos:
            e.lettre = ""
        ctx.coutures[:] = [q for q in ctx.coutures if q["lettre"] not in (lettre_dev, lettre_dos)]
        blocs.couture(ctx.coutures, dev2.nom, ep_dev, dos2.nom, ep_dos)
    if variante == "classique" and abs(Lf - Lb) > 0.45:
        # les emmanchures devant et dos n'ont pas exactement la meme longueur : on avance le coin du bas de manche
        # de la moitie la plus longue, le long du dessous de bras, pour que la couture s'assemble (ecart ramene a zero).
        if Lf > Lb:
            piece, He, U, U_n, T, k = dev2, He_dev, U_dev, "devant", T_dev, 0
        else:
            piece, He, U, U_n, T, k = dos2, He_dos, U_dos, "dos", T_dos, 1
        trop = abs(Lf - Lb)
        poly = piece.polygone()
        an = np.asarray(poly.exterior.coords)[:-1]
        j = int(np.argmin(np.linalg.norm(an - He, axis=1)))
        u = U - He
        He2 = He + (trop / max(float(np.linalg.norm(u)), 1e-9)) * u
        an2 = an.copy()
        an2[j] = He2
        poly2 = Polygon(an2)
        if not poly2.is_valid:
            poly2 = poly2.buffer(0)
            if poly2.geom_type != "Polygon":
                poly2 = max(poly2.geoms, key=lambda g: g.area)
        np2 = to._piece_de(poly2, piece, piece.nom, piece.cle)
        np2.quantite, np2.consigne = piece.quantite, piece.consigne
        np2.reperes = list(piece.reperes)
        i0 = next(i for i, x in enumerate(ctx.pieces) if x is piece)
        ctx.pieces[i0] = np2
        sous2, bas2 = _sous_et_bas(np2, U, He2, T)
        for e in sous2:
            e.role = ""
        for e in bas2:
            e.role = "ourlet"
            e.marge = 3.0
        if U_n == "devant":
            dev2, sous_dev = np2, sous2
        else:
            dos2, sous_dos = np2, sous2
        Lf = sum(e.longueur for e in sous_dev)
        Lb = sum(e.longueur for e in sous_dos)
    if variante == "gousset":
        g = float(r["gousset_cm"])
        cles = "gousset_kimono"
        # trapeze : cote devant (longueur Lf) et cote dos (longueur Lb), pli au milieu de la hauteur
        a0, a1, b1, b0 = (0.0, 0.0), (Lf, 0.0), (Lb, 2 * g), (0.0, 2 * g)
        gous = to.polygone_en_piece(cles, "Gousset", [a0, a1, b1, b0], 1, "Couper 1 (plier en 2 dans la hauteur)")
        aretes = gous.aretes
        e_dev = next(e for e in aretes if abs(float(e.pts[:, 1].mean())) < 1e-6)
        e_dos = next(e for e in aretes if abs(float(e.pts[:, 1].mean()) - 2 * g) < 1e-6)
        for e in aretes:
            if e is not e_dev and e is not e_dos:
                e.role = "ourlet"
                e.marge = 1.5
        to.repere(gous, np.array([[0.0, g], [Lf, g]]), f"plier ici (gousset {_fmt(g)} cm de large, plié en 2)")
        ctx.pieces.append(gous)
        blocs.couture(ctx.coutures, dev2.nom, sous_dev, gous.nom, [e_dev])
        blocs.couture(ctx.coutures, dos2.nom, sous_dos, gous.nom, [e_dos])
        txt_g = (f" Gousset sous le bras : pièce « Gousset » de {_fmt(round(Lf, 1))} × {_fmt(round(2 * g, 1))} cm, pliée en 2 "
                 f"dans la hauteur ({_fmt(g)} cm de large fini), montée entre les deux dessous de manche "
                 "(une couture sur chaque long bord) pour donner du jeu au bras levé.")
    else:
        blocs.couture(ctx.coutures, dev2.nom, sous_dev, dos2.nom, sous_dos)
        txt_g = " Sans gousset : les dessous de manche devant et dos sont cousus directement l'un à l'autre."
    _renommer_coutures_neuves(ctx, orig)
    _remarque(ctx, f"Manche kimono coupée d'une seule pièce avec le corsage, devant et dos (l'emmanchure disparaît) : "
                   f"couture d'épaule prolongée sous {_fmt(r['pente_deg'])}° par rapport à l'horizontale sur {_fmt(r['longueur_cm'])} cm, "
                   f"bas de manche de {_fmt(r['poignet_cm'])} cm de tour ({_fmt(round(r['poignet_cm'] / 2, 1))} cm dans le patron, "
                   f"coupé au pli avec le corsage), dessous de bras arrondi à l'aisselle (rayon {_fmt(r['rayon_aisselle_cm'])} cm), "
                   f"sous-bras de {_fmt(round(Lf, 1))} cm devant et {_fmt(round(Lb, 1))} cm dos." + txt_g
                   + " La manche montée de la base et son poignet sont retirés. Ourler le bas de manche à 3 cm, surfiler le dessous de bras. "
                   "Valeurs provisoires (à confirmer par la styliste : pente 25°, longueur 57 cm, poignet 28 cm, gousset 8 cm).")


def _enregistrer_kimono() -> None:
    if "manche_kimono" in trf.REGISTRE:
        return
    trf.enregistrer(Transformation(
        "manche_kimono", "Manche kimono", 1, 31, ("classique", "gousset"), (
            Reglage("pente_deg", "Angle de la manche sous l'horizontale (pente de l'épaule prolongée)", 25.0, "°", 10.0, 60.0,
                    sources=("méthode classique du prolongement de la ligne d'épaule (manche kimono)",), provisoire=True),
            Reglage("longueur_cm", "Longueur de la manche depuis le point d'épaule", 57.0, "cm", 20.0, 80.0,
                    sources=("usage courant (longueur d'une manche longue)",), provisoire=True),
            Reglage("poignet_cm", "Tour du bas de manche (poignet, largeur totale)", 28.0, "cm", 16.0, 60.0,
                    sources=(), provisoire=True),
            Reglage("gousset_cm", "Gousset : largeur finie sous le bras (plier en 2 dans la hauteur)", 8.0, "cm", 4.0, 20.0,
                    sources=(), provisoire=True),
            Reglage("rayon_aisselle_cm", "Arrondi du dessous de bras à l'aisselle", 4.0, "cm", 1.0, 8.0,
                    sources=(), provisoire=True)),
        pose_kimono, AVEC_MANCHE,
        sources=("méthode classique de la manche kimono (une pièce avec le corsage, épaules prolongées)",)))


_enregistrer_kimono()


# --- Raglan -------------------------------------------------------------------------------------
# Methode (22/12, orientation de la coordination) : on ne cherche pas la couture raglan apres coup, on la CONSTRUIT.
# Pour le devant puis le dos : (1) ligne raglan P (encolure) -> Q (emmanchure) tracee sur le corsage, qui est coupe en
# un corps et un triangle d'epaule ; (2) la manche est coupee en deux demi-manches par sa ligne du milieu ; (3) le
# triangle est reporte sur la demi-manche par un deplacement RIGIDE (rotation, eventuellement reflet, + translation :
# aucune deformation), son point d'epaule sur le sommet de la tete de manche, son bord d'emmanchure le long de la tete.
# La ligne raglan du corps et le bord raglan de la manche sont la meme polyligne : meme longueur par construction.

def _coupe_arete(e: Arete, d: float) -> tuple[Arete, Arete]:
    """Coupe un bord a `d` cm de son debut : rend (debut, fin), memes attributs, point de coupe commun."""
    pts = np.asarray(e.pts, dtype=float)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    d = min(max(d, 0.0), float(cum[-1]))
    k = min(max(int(np.searchsorted(cum, d, side="right")) - 1, 0), len(seg) - 1)
    t = (d - cum[k]) / max(float(seg[k]), 1e-12)
    X = pts[k] + t * (pts[k + 1] - pts[k])
    a = np.vstack([pts[:k + 1], X]) if t > 1e-9 else pts[:k + 1].copy()
    b = np.vstack([X, pts[k + 1:]]) if t < 1 - 1e-9 else pts[k + 1:].copy()
    if len(a) < 2:
        a = np.vstack([pts[0], X])
    if len(b) < 2:
        b = np.vstack([X, pts[-1]])
    a[-1], b[0] = X, X

    def mk(q):
        return Arete(q, bool(e.courbe and len(q) > 2), e.src, e.role, e.lettre, e.marge, e.nom_bord)
    return mk(a), mk(b)


def _copie(e: Arete, pts: np.ndarray, lettre: str | None = None) -> Arete:
    return Arete(np.asarray(pts, dtype=float), e.courbe, e.src, e.role, e.lettre if lettre is None else lettre, e.marge, e.nom_bord)


def _inverse(e: Arete) -> Arete:
    return Arete(e.pts[::-1].copy(), e.courbe, e.src, e.role, e.lettre, e.marge, e.nom_bord)


def _longueur_pts(pts) -> float:
    pts = np.asarray(pts, dtype=float)
    return float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())


def _chemin_arete(aretes: list[Arete]) -> np.ndarray:
    pts = [np.asarray(aretes[0].pts, dtype=float)]
    for e in aretes[1:]:
        pts.append(np.asarray(e.pts, dtype=float)[1:])
    return np.vstack(pts)


def _ligne_raglan(poly: Polygon, P: np.ndarray, Q: np.ndarray) -> np.ndarray:
    """Ligne raglan de P (encolure) a Q (emmanchure) : droite si elle reste dans le corsage, sinon legerement bombee."""
    P, Q = np.asarray(P, dtype=float), np.asarray(Q, dtype=float)
    interieur = poly.buffer(-0.05)
    mid = (P + Q) / 2.0
    cible = np.array(poly.centroid.coords[0]) - mid
    if np.linalg.norm(cible) < 1e-6:
        cible = np.array([1.0, 0.0])
    cible = cible / np.linalg.norm(cible)
    t = np.linspace(0.0, 1.0, 25)[:, None]
    for b in np.linspace(0.0, 12.0, 49):
        C = mid + cible * b
        pts = (1 - t) ** 2 * P + 2 * (1 - t) * t * C + t ** 2 * Q
        if all(interieur.contains(Point(q)) for q in pts[2:-2]):
            return np.array([P, Q]) if b == 0.0 else pts
    raise TransformationImpossible("La ligne raglan ne peut pas passer dans le corsage : réduire le départ ou la profondeur.")


def _cote_raglan(host: Piece, lettre_ep: str, montees: set, dep: float, prof: float) -> dict:
    """Decoupe le corsage `host` (devant ou dos) : corps + triangle d'epaule, bords lettres conserves."""
    ring = list(host.aretes)
    c = to.Cadre(host)
    cand = [i for i, e in enumerate(ring) if e.lettre == lettre_ep and not e.courbe and e.pts[:, 1].mean() > c.haut - 8]
    if not cand:
        raise TransformationImpossible(f"Couture d'épaule introuvable sur « {host.nom} » : manche raglan impossible.")
    i_ep = max(cand, key=lambda i: ring[i].pts[:, 1].mean())
    n = len(ring)
    e_ep = ring[i_ep]
    e_col = ring[(i_ep - 1) % n]
    if e_col.lettre or e_col.role in ("pli", "corde") or np.linalg.norm(e_col.pts[-1] - e_ep.pts[0]) > 0.05:
        raise TransformationImpossible(f"Encolure introuvable sur « {host.nom} » : manche raglan impossible.")
    chaine, j = [], (i_ep + 1) % n
    while ring[j].lettre in montees and j != i_ep and len(chaine) < n:
        chaine.append(ring[j])
        j = (j + 1) % n
    if not chaine or np.linalg.norm(chaine[0].pts[0] - e_ep.pts[-1]) > 0.05:
        raise TransformationImpossible(f"Emmanchure introuvable sur « {host.nom} » : manche raglan impossible.")
    reste = [ring[(j + k) % n] for k in range((i_ep - 1 - j) % n)]
    lettre_arm = chaine[0].lettre
    L_col, L_arm = e_col.longueur, sum(e.longueur for e in chaine)
    if dep > L_col - 1.0:
        raise TransformationImpossible(f"Le départ sur l'encolure ({_fmt(dep)} cm) dépasse l'encolure de « {host.nom} » "
                                       f"({_fmt(round(float(L_col), 1))} cm entre le point d'épaule et le milieu). Réduire le départ.")
    if prof > L_arm - 3.0:
        raise TransformationImpossible(f"La profondeur à l'aisselle ({_fmt(prof)} cm) dépasse l'emmanchure de « {host.nom} » : réduire.")
    col_corps, col_tri = _coupe_arete(e_col, L_col - dep)
    arm_tri, arm_corps, acc = [], [], 0.0
    s_q = L_arm - prof
    for e in chaine:
        if prof <= 0.01 or acc + e.longueur <= s_q + 1e-9:
            arm_tri.append(e)
        elif acc >= s_q - 1e-9:
            arm_corps.append(e)
        else:
            a, b = _coupe_arete(e, s_q - acc)
            arm_tri.append(a)
            arm_corps.append(b)
        acc += e.longueur
    P = col_tri.pts[0]
    Q = arm_tri[-1].pts[-1]
    ligne = _ligne_raglan(host.polygone(), P, Q)
    rag = Arete(np.asarray(ligne, dtype=float), len(ligne) > 2, None, "", "", 1.0, "couture")
    corps = [col_corps, rag] + arm_corps + reste
    return {"host": host, "S": e_ep.pts[-1], "N": e_ep.pts[0], "P": P, "Q": Q, "e_ep": e_ep, "col_tri": col_tri,
            "arm_tri": arm_tri, "rag": rag, "corps": corps, "lettre_arm": lettre_arm, "L_arm": L_arm,
            "s_arm": sum(e.longueur for e in arm_tri), "lettre_ep": lettre_ep}


def _moitie_manche(m: Piece, lettre_1: str, lettre_2: str):
    """Coupe l'anneau de la manche par la ligne du milieu (du sommet de la tete au bas) : rend
    (demi 1, demi 2, sommet) ; chaque demi est (aretes dans le sens du contour, aretes de tete, bord du milieu)."""
    ring = list(m.aretes)
    n = len(ring)
    idx1 = [i for i, e in enumerate(ring) if e.lettre == lettre_1]
    idx2 = [i for i, e in enumerate(ring) if e.lettre == lettre_2]
    if not idx1 or not idx2:
        raise TransformationImpossible("Tête de manche introuvable : manche raglan impossible.")
    # la tete 1 est suivie de la tete 2 dans le sens du contour (sinon on echange les roles)
    suivant = {(i + 1) % n for i in idx1}
    inverse = not (set(idx2) & suivant)
    if inverse:
        idx1, idx2 = idx2, idx1
    k0 = next(i for i in idx1 if (i - 1) % n not in idx1)
    ch1 = []
    j = k0
    while j in idx1:
        ch1.append(ring[j])
        j = (j + 1) % n
    ch2 = []
    while j in idx2:
        ch2.append(ring[j])
        j = (j + 1) % n
    X = []
    while j != k0:
        X.append(ring[j])
        j = (j + 1) % n
    sommet = ch1[-1].pts[-1]
    if np.linalg.norm(ch2[0].pts[0] - sommet) > 0.05:
        raise TransformationImpossible("Sommet de la tête de manche introuvable : manche raglan impossible.")
    # croisement de la verticale du sommet avec le bas (liste X)
    xa = float(sommet[0])
    cut = None
    for k, e in enumerate(X):
        pts = e.pts
        for q in range(len(pts) - 1):
            a, b = pts[q], pts[q + 1]
            if min(a[0], b[0]) + 1e-6 < xa < max(a[0], b[0]) - 1e-6 and max(a[1], b[1]) < sommet[1] - 3.0:
                cut = (k, q, a + (xa - a[0]) / (b[0] - a[0]) * (b - a))
                break
        if cut:
            break
        if abs(float(pts[-1][0]) - xa) < 0.05 and float(pts[-1][1]) < sommet[1] - 3.0 and k < len(X) - 1:
            cut = (k, None, pts[-1])
            break
    if cut is None:
        raise TransformationImpossible("Ligne du milieu de la manche introuvable : manche raglan impossible.")
    k, q, Xc = cut
    if q is None:
        tete_x, queue_x = X[:k + 1], X[k + 1:]
    else:
        e = X[k]
        d = _longueur_pts(np.vstack([e.pts[:q + 1], Xc]))
        a, b = _coupe_arete(e, d)
        tete_x, queue_x = X[:k] + [a], [b] + X[k + 1:]
    bas = np.asarray(Xc, dtype=float)
    # demi 1 : (queue de X) + tete 1 + milieu (sommet -> bas) ; demi 2 : milieu (bas -> sommet) + tete 2 + (debut de X)
    milieu_1 = Arete(np.array([sommet, bas]), False, None, "", "", 1.0, "couture")
    milieu_2 = Arete(np.array([bas, sommet]), False, None, "", "", 1.0, "couture")
    demi_1 = (queue_x, ch1, milieu_1)
    demi_2 = (tete_x, ch2, milieu_2)
    return (demi_2, demi_1, sommet) if inverse else (demi_1, demi_2, sommet)


def _tete_depuis_sommet(chaine: list[Arete], sommet: np.ndarray) -> np.ndarray:
    pts = _chemin_arete(chaine)
    return pts if np.linalg.norm(pts[0] - sommet) <= np.linalg.norm(pts[-1] - sommet) else pts[::-1]


def _echantillon(pts: np.ndarray, n: int = 30) -> np.ndarray:
    pts = np.asarray(pts, dtype=float)
    cum = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    x = np.linspace(0.0, cum[-1], n)
    return np.column_stack([np.interp(x, cum, pts[:, 0]), np.interp(x, cum, pts[:, 1])])


def _mat(reflet: bool, ang: float) -> np.ndarray:
    M = np.array([[1.0, 0.0], [0.0, -1.0]]) if reflet else np.eye(2)
    c, s = math.cos(ang), math.sin(ang)
    return np.array([[c, -s], [s, c]]) @ M


def _ajuster(arc_corps: np.ndarray, arc_tete: np.ndarray, reflet: bool) -> np.ndarray:
    """Matrice du deplacement rigide qui amene l'arc d'emmanchure S->Q le long de la tete (S sur le sommet) : rotation
    (avec ou sans reflet) qui rapproche au mieux les deux arcs echantillonnes a longueur egale, sommet fixe."""
    M = np.array([[1.0, 0.0], [0.0, -1.0]]) if reflet else np.eye(2)
    a = (arc_corps - arc_corps[0]) @ M.T
    b = arc_tete - arc_tete[0]
    ang = math.atan2(float(np.sum(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])), float(np.sum(a * b)))
    return _mat(reflet, ang)


def _placer_cote(R: dict, demi, sommet: np.ndarray, poly_demi: Polygon, pivot_deg: float = 0.0) -> dict:
    """Reporte le triangle d'epaule de `R` sur la demi-manche `demi` ; rend les bords exterieurs a ajouter, dans le sens du contour."""
    queue_x, tete, milieu = demi
    cap = _tete_depuis_sommet(tete, sommet)             # sommet -> aisselle
    cum = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(cap, axis=0), axis=1))])
    L_cap = float(cum[-1])
    s = min(R["s_arm"], L_cap)
    arc_corps = _echantillon(_chemin_arete(R["arm_tri"]), 30)
    x = np.linspace(0.0, s, 30)
    arc_tete = np.column_stack([np.interp(x, cum, cap[:, 0]), np.interp(x, cum, cap[:, 1])])
    S = np.asarray(R["S"], dtype=float)
    meilleur = None
    for reflet in (False, True):
        Rm = _ajuster(arc_corps, arc_tete, reflet)
        tr = lambda p, Rm=Rm: (np.asarray(p, dtype=float) - S) @ Rm.T + sommet           # noqa: E731
        tri = Polygon(np.vstack([tr(_chemin_arete([R["col_tri"], R["e_ep"]] + R["arm_tri"])), tr(R["rag"].pts[::-1])[1:]]))
        if not tri.is_valid:
            tri = tri.buffer(0)
        part = tri.intersection(poly_demi).area / max(tri.area, 1e-6)
        if meilleur is None or part < meilleur[0]:
            meilleur = (part, reflet, Rm, tr)
    part, reflet, Rm, tr = meilleur
    if abs(pivot_deg) > 1e-9:
        # variante en une piece : le triangle pivote autour du sommet pour ouvrir la pince d'epaule (l'ecart avec la tete grandit)
        Rm = _mat(False, math.radians(pivot_deg)) @ Rm
        tr = lambda p, Rm=Rm: (np.asarray(p, dtype=float) - S) @ Rm.T + sommet           # noqa: E731
    # ecart entre le bord d'emmanchure du triangle et la tete de manche (au plus grand)
    arc_t = tr(arc_corps)
    tete_ls = LineString(cap[: int(np.searchsorted(cum, s)) + 2])
    ecart = max(float(tete_ls.distance(Point(p))) for p in arc_t)
    Qt = tr(R["Q"])
    col = _copie(R["col_tri"], tr(R["col_tri"].pts))
    ep = _copie(R["e_ep"], tr(R["e_ep"].pts))
    rag = Arete(tr(R["rag"].pts), R["rag"].courbe, None, "", "", 1.0, "couture")
    if not reflet:        # sens du contour : P->N, N->S, (S->Q), Q->P ; on part de Q
        rag_i = _inverse(rag)
        exterieur = [rag_i, col, ep]
        rag_in = rag_i
    else:                 # sens inverse : (Q->S), S->N, N->P, P->Q ; on part du sommet
        ep_i, col_i = _inverse(ep), _inverse(col)
        exterieur = [ep_i, col_i, rag]
        rag_in = rag
    return {"reflet": reflet, "recouvrement": part, "ecart": ecart, "ext": exterieur, "Qt": Qt, "cap": cap, "s": s,
            "L_cap": L_cap, "rag_manche": rag_in, "ep_manche": ep if not reflet else ep_i, "col_manche": col if not reflet else col_i,
            "e_jonction": float(np.linalg.norm(Qt - np.array([np.interp(s, cum, cap[:, 0]), np.interp(s, cum, cap[:, 1])])))}


PIVOT_MAX_DEG = 12.0      # pivot maximal de chaque triangle pour ouvrir la pince d'epaule (une piece)
ECART_MAX_CM = 2.0      # ecart admis entre le bord d'emmanchure du triangle et la tete de manche (cm)


def _reste_de_tete(P_: dict, tete: list[Arete], prof: float) -> list[Arete]:
    """Bord de tete qui reste sur la manche, de l'aisselle jusqu'au point Q du triangle (de Q vers l'aisselle). Le raccord
    avec le point Q du triangle se fait un peu plus bas que le point de meme longueur, pour eviter un crochet."""
    if prof <= 0.01:
        return []
    cap = P_["cap"]                                   # sommet -> aisselle
    cum = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(cap, axis=0), axis=1))])
    s_join = P_["s"] + max(0.8, 1.5 * P_["e_jonction"])
    if s_join >= cum[-1] - 0.3:
        pts = np.vstack([P_["Qt"], cap[-1]])
    else:
        k = int(np.searchsorted(cum, s_join, side="right"))
        J = np.array([np.interp(s_join, cum, cap[:, 0]), np.interp(s_join, cum, cap[:, 1])])
        pts = np.vstack([P_["Qt"], J, cap[k:]])
    mod = tete[0]
    return [Arete(pts, bool(mod.courbe and len(pts) > 2), mod.src, mod.role, mod.lettre, mod.marge, mod.nom_bord)]


def _fermer(aretes: list[Arete]) -> list[Arete]:
    """Raccorde les bouts qui ne se touchent pas (ecart < 0,6 cm) en deplacant le debut de l'arete qui suit."""
    n = len(aretes)
    for i in range(n):
        a, b = aretes[i], aretes[(i + 1) % n]
        d = float(np.linalg.norm(a.pts[-1] - b.pts[0]))
        if d > 1e-6:
            if d > 0.6:
                raise TransformationImpossible("Manche raglan : le contour de la manche ne se ferme pas (écart de "
                                               f"{_fmt(round(d, 1))} cm entre la tête de manche et le triangle d'épaule) : "
                                               "relever la fin de la couture raglan au-dessus de l'aisselle.")
            b.pts = b.pts.copy()
            b.pts[0] = a.pts[-1]
    return aretes


def _contour_ok(aretes: list[Arete]) -> Polygon | None:
    try:
        poly = Polygon(np.vstack([e.pts[:-1] for e in aretes]))
    except ValueError:
        return None
    return poly if poly.is_valid and poly.area > 1.0 else None


def _piece_manche(m: Piece, cle: str, nom: str, aretes: list[Arete]) -> Piece:
    p = blocs.piece_depuis(cle, nom, aretes, m.quantite, "Couper 2 (une manche raglan)" if m.quantite == 2 else m.consigne)
    p.droit_fil, p.decalage, p.miroirs = m.droit_fil, m.decalage, dict(m.miroirs)
    p.reperes = list(to._reperes_dans(p.polygone(), m.reperes))
    return p


def _piece_corps(host: Piece, aretes: list[Arete]) -> Piece:
    p = blocs.piece_depuis(host.cle, host.nom, aretes, host.quantite, host.consigne)
    p.droit_fil, p.decalage, p.miroirs = host.droit_fil, host.decalage, dict(host.miroirs)
    poly = p.polygone()
    p.pinces = [{**d} for d in host.pinces if poly.buffer(0.05).contains(Point(np.asarray(d["sommet"], dtype=float)))]
    p.reperes = list(to._reperes_dans(poly, host.reperes))
    return p


def _recalculer_lettres(ctx, lettres: set) -> None:
    for c in ctx.coutures:
        if c["lettre"] not in lettres:
            continue
        for cle, lg in (("piece_1", "longueur_1"), ("piece_2", "longueur_2")):
            c[lg] = to.longueur_lettre(ctx.pieces, c[cle].split(" + "), c["lettre"])
        if c["piece_1"] == c["piece_2"]:
            c["longueur_1"] = c["longueur_2"] = round(c["longueur_1"] / 2, 1)


def _recouper_empiecement(corps: Piece, empiecement: Piece, ligne: np.ndarray) -> tuple[Piece, Piece]:
    """Le dos (empiecement fusionne, ligne raglan deja coupee) est recoupe sur la ligne d'empiecement de la base :
    rend (dos, empiecement) ; chaque morceau herite des bords du dos (pli, encolure, raglan...)."""
    from shapely.ops import split as _split
    ligne = np.asarray(ligne, dtype=float)
    poly = corps.polygone()
    morceaux = [g for g in _split(poly, LineString(to.prolonger(ligne, 40.0))).geoms if g.area > 0.2]
    if len(morceaux) != 2:
        raise TransformationImpossible("Manche raglan : la ligne d'empiècement du dos ne coupe pas le dos en deux après la coupe raglan "
                                       "(réduire la hauteur de fin de couture ou le départ sur l'encolure).")
    morceaux.sort(key=lambda g: g.centroid.y)
    bas, haut = morceaux
    p_bas = to._piece_de(bas, corps, corps.nom, corps.cle)
    p_haut = to._piece_de(haut, corps, empiecement.nom, empiecement.cle)
    p_bas.quantite, p_bas.consigne = corps.quantite, corps.consigne
    p_haut.quantite, p_haut.consigne = empiecement.quantite, empiecement.consigne
    p_haut.droit_fil, p_haut.decalage, p_haut.miroirs = empiecement.droit_fil, empiecement.decalage, dict(empiecement.miroirs)
    p_bas.droit_fil, p_bas.decalage, p_bas.miroirs = corps.droit_fil, corps.decalage, dict(corps.miroirs)
    return p_bas, p_haut


def pose_raglan(ctx, variante: str, r: dict) -> None:
    if variante not in ("une_piece", "deux_pieces"):
        raise TransformationImpossible(f"Variante de manche raglan inconnue : {variante}.")
    orig = _lettres_originales(ctx)
    m, tete, y_bas, y_haut, y_bras, centre, demi = _analyse_manche(ctx)
    montees = {c["lettre"] for c in ctx.coutures if c.get("manche") and c["piece_1"] != c["piece_2"]}
    if len(montees) < 2:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas d'emmanchures montées.")
    dev = to.trouver(ctx.pieces, "Devant")
    dos = to.trouver(ctx.pieces, "Dos")
    empiecement, ligne_emp = to.trouver(ctx.pieces, "Empiècement dos"), None
    if dos is not None and empiecement is not None:
        # ligne d'empiecement (couture entre l'empiecement et le dos) : retracee apres la coupe raglan
        cc = next((q for q in ctx.coutures if {q["piece_1"], q["piece_2"]} == {dos.nom, empiecement.nom}), None)
        ea = [e for e in dos.aretes if cc is not None and e.lettre == cc["lettre"]]
        ligne_emp = _points_chaine(ea) if ea else None
        dos = _fusionner_avec_piece(ctx, dos, "Empiècement dos")
        ctx.remarques[:] = [t for t in ctx.remarques if not t.startswith("La pièce « Empiècement dos » est réunie")]
    if dev is None or dos is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de devant et de dos à emmanchures montées.")
    lettre_dev, lettre_dos = _lettre_epaule(ctx, dev), _lettre_epaule(ctx, dos)
    if not lettre_dev or not lettre_dos:
        raise TransformationImpossible("Couture d'épaule introuvable : manche raglan impossible.")
    dep, prof = float(r["depart_encolure_cm"]), float(r["profondeur_aisselle_cm"])
    Rd = _cote_raglan(dev, lettre_dev, montees, dep, prof)
    Rb = _cote_raglan(dos, lettre_dos, montees, dep, prof)
    d1, d2, sommet = _moitie_manche(m, Rd["lettre_arm"], Rb["lettre_arm"])

    def poly_de(d):
        queue_x, tete_, milieu = d
        return Polygon(_chemin_arete(list(queue_x) + list(tete_) + [milieu])[:-1])
    pivot_d = pivot_b = 0.0
    DELTA_PINCE = 4.0           # ouverture de la pince d'epaule (degres), variante en une piece

    def construire(pd_deg: float, pb_deg: float):
        Pd = _placer_cote(Rd, d1, sommet, poly_de(d1), pd_deg)
        Pb = _placer_cote(Rb, d2, sommet, poly_de(d2), pb_deg)
        for nom, P_, reflet_attendu in (("devant", Pd, False), ("dos", Pb, True)):
            if P_["recouvrement"] > 0.25 or P_["reflet"] != reflet_attendu:
                raise TransformationImpossible(f"Manche raglan : le triangle d'épaule du {nom} ne se pose pas au-dessus de la tête de manche.")
            if P_["ecart"] > ECART_MAX_CM:
                raise TransformationImpossible(
                    f"Manche raglan{' en une pièce' if variante == 'une_piece' else ''} impossible : l'emmanchure du {nom} et la tête de manche "
                    f"s'écartent de {_fmt(round(P_['ecart'], 1))} cm (au plus {_fmt(ECART_MAX_CM)} cm) : relever la fin de la couture raglan "
                    f"au-dessus de l'aisselle{' (essayer 7 cm ou plus) ou choisir la variante en deux pièces' if variante == 'une_piece' else ' (essayer 3 cm ou plus)'}.")
        reste_1 = _reste_de_tete(Pd, d1[1], prof)
        reste_2 = _reste_de_tete(Pb, d2[1], prof)
        # demi 1 (devant) : bas, bord de tete restant (aisselle -> Q), triangle (Q -> sommet), milieu (sommet -> bas)
        a1 = [*[_copie(e, e.pts) for e in d1[0]], *[_inverse(e) for e in reste_1], *Pd["ext"], d1[2]]
        # demi 2 (dos)    : milieu (bas -> sommet), triangle (sommet -> Q), bord de tete restant (Q -> aisselle), bas
        a2 = [d2[2], *Pb["ext"], *reste_2, *[_copie(e, e.pts) for e in d2[0]]]
        return Pd, Pb, a1, a2

    def angle_epaule(P_):
        pts = np.asarray(P_["ep_manche"].pts)
        v = pts[0] - sommet if np.linalg.norm(pts[0] - sommet) > np.linalg.norm(pts[-1] - sommet) else pts[-1] - sommet
        return math.degrees(math.atan2(v[1], v[0]))

    Pd, Pb, a1, a2 = construire(0.0, 0.0)
    cle = m.cle + "_raglan"
    ouverture = 0.0
    if variante == "deux_pieces":
        if _contour_ok(_fermer(a1)) is None or _contour_ok(_fermer(a2)) is None:
            raise TransformationImpossible("Manche raglan en deux pièces : le contour d'une demi-manche se recoupe.")
        nouvelles = [_piece_manche(m, cle + "_dev", "Manche raglan devant", a1), _piece_manche(m, cle + "_dos", "Manche raglan dos", a2)]
        n_dev, n_dos = nouvelles[0].nom, nouvelles[1].nom
    else:
        th_d, th_b = angle_epaule(Pd), angle_epaule(Pb)
        # devant a droite (epaule penchee vers la gauche si th_d > 90), dos a gauche ; ouverture voulue de DELTA_PINCE degres
        chevauche = (th_d - th_b) + DELTA_PINCE
        if chevauche > 0:
            phi = chevauche / 2.0
            if phi > PIVOT_MAX_DEG:
                raise TransformationImpossible(
                    f"Manche raglan en une pièce impossible sur « {ctx.base.label} » : l'épaule est trop penchée par rapport à la tête de manche "
                    f"(les deux épaules se chevauchent de {_fmt(round(chevauche - DELTA_PINCE))}° au sommet, la pince d'épaule ne peut pas s'ouvrir "
                    "sans déformer la manche). Choisir la variante en deux pièces.")
            pivot_d, pivot_b = -phi * (1 if th_d > 90 else -1), phi * (1 if th_b < 90 else -1)
            Pd, Pb, a1, a2 = construire(pivot_d, pivot_b)
        ouverture = abs(angle_epaule(Pd) - angle_epaule(Pb))
        unique = _fermer(a1[:-1] + a2[1:])
        poly = _contour_ok(unique)
        if poly is None:
            raise TransformationImpossible(
                "Manche raglan en une pièce impossible sur « " + ctx.base.label + " » : au sommet de la manche, les deux épaules "
                "reportées se chevauchent (l'ancienne couture d'épaule ne peut pas devenir une pince). Choisir la variante en deux pièces.")
        nouvelles = [_piece_manche(m, cle, "Manche raglan", unique)]
        n_dev = n_dos = nouvelles[0].nom
    # --- corps du devant et du dos ---
    corps_dev, corps_dos = _piece_corps(dev, Rd["corps"]), _piece_corps(dos, Rb["corps"])
    for p in (corps_dev, corps_dos):
        if _contour_ok(p.aretes) is None:
            raise TransformationImpossible(f"Manche raglan : le contour de « {p.nom} » se recoupe après la coupe raglan.")
    # --- l'empiecement du dos est retrace sur le reste du dos (la partie au-dela de la ligne raglan part avec le triangle) ---
    yoke_piece = None
    if ligne_emp is not None:
        corps_dos, yoke_piece = _recouper_empiecement(corps_dos, empiecement, ligne_emp)
    # --- remplacement des pieces et des coutures (le poignet de la base reste : le bas de manche ne change pas) ---
    i_m = next(i for i, x in enumerate(ctx.pieces) if x is m)
    ctx.pieces[i_m:i_m + 1] = nouvelles
    for ancien, nouveau in ((dev, corps_dev), (dos, corps_dos)):
        i0 = next(i for i, x in enumerate(ctx.pieces) if x is ancien or x.nom == ancien.nom)
        ctx.pieces[i0] = nouveau
        if nouveau is corps_dos and yoke_piece is not None:
            ctx.pieces.insert(i0, yoke_piece)
    touchees = set()
    for c in ctx.coutures:
        if c["lettre"] == Rd["lettre_arm"] and "Manche" in (c["piece_1"], c["piece_2"]):
            c["piece_1"], c["piece_2"] = (n_dev, "Devant") if c["piece_1"] == "Manche" else ("Devant", n_dev)
            touchees.add(c["lettre"])
        elif c["lettre"] == Rb["lettre_arm"] and "Manche" in (c["piece_1"], c["piece_2"]):
            c["piece_1"], c["piece_2"] = (n_dos, "Dos") if c["piece_1"] == "Manche" else ("Dos", n_dos)
            touchees.add(c["lettre"])
        elif c["piece_1"] == c["piece_2"] == "Manche":
            c["piece_1"], c["piece_2"] = n_dev, n_dos
            touchees.add(c["lettre"])
    # couture d'epaule : redeclaree entre les pieces de manche (sur la chemise, la lettre etait portee par l'empiecement du dos)
    ep_dev = [e for x in nouvelles for e in x.aretes if e.lettre == lettre_dev]
    ep_dos = [e for x in nouvelles for e in x.aretes if e.lettre == lettre_dos]
    ctx.coutures[:] = [q for q in ctx.coutures if q["lettre"] not in (lettre_dev, lettre_dos)]
    for e in ep_dev + ep_dos:
        e.lettre = ""
    if ep_dev and ep_dos:
        blocs.couture(ctx.coutures, n_dev, ep_dev, n_dos, ep_dos)
    # les coutures neuves : raglan devant, raglan dos, ligne du milieu (deux pieces)
    rag_dev_corps = next(e for e in corps_dev.aretes if e is Rd["rag"])
    if yoke_piece is None:
        rag_dos_corps = [next(e for e in corps_dos.aretes if e is Rb["rag"])]
        noms_dos = corps_dos.nom
    else:
        ligne_rag = LineString(Rb["rag"].pts)
        rag_dos_corps = [e for x in (yoke_piece, corps_dos) for e in x.aretes
                         if not e.lettre and e.role not in ("pli", "corde") and e.longueur > 0.05
                         and all(ligne_rag.distance(Point(q)) < 0.01 for q in (e.pts[0], e.pts[-1], e.pts[len(e.pts) // 2]))]
        noms_dos = f"{corps_dos.nom} + {yoke_piece.nom}"
        lg = sum(e.longueur for e in rag_dos_corps)
        if abs(lg - Rb["rag"].longueur) > 0.05:
            raise TransformationImpossible("Manche raglan : la ligne raglan du dos est mal coupée par la ligne d'empiècement.")
        e_emp_haut = [e for e in yoke_piece.aretes if not e.lettre and e.role not in ("pli", "corde") and all(e is not r_ for r_ in rag_dos_corps)
                      and all(abs(float(q[1]) - float(ligne_emp[:, 1].mean())) < 0.3 for q in (e.pts[0], e.pts[-1]))]
        e_emp_bas = [e for e in corps_dos.aretes if not e.lettre and e.role not in ("pli", "corde") and all(e is not r_ for r_ in rag_dos_corps)
                     and all(abs(float(q[1]) - float(ligne_emp[:, 1].mean())) < 0.3 for q in (e.pts[0], e.pts[-1]))]
        if not e_emp_haut or not e_emp_bas:
            raise TransformationImpossible("Manche raglan : la ligne d'empiècement du dos n'a pas pu être retracée.")
        blocs.couture(ctx.coutures, yoke_piece.nom, e_emp_haut, corps_dos.nom, e_emp_bas, montage=True)
    blocs.couture(ctx.coutures, corps_dev.nom, [rag_dev_corps], n_dev, [Pd["rag_manche"]])
    blocs.couture(ctx.coutures, noms_dos, rag_dos_corps, n_dos, [Pb["rag_manche"]])
    if variante == "deux_pieces":
        blocs.couture(ctx.coutures, n_dev, [d1[2]], n_dos, [d2[2]])
    _recalculer_lettres(ctx, touchees)
    _renommer_coutures_neuves(ctx, orig)
    lg_rag = round(float(Rd["rag"].longueur), 1), round(float(Rb["rag"].longueur), 1)
    txt = ("deux pièces (couture sur le dessus du bras : l'ancienne couture d'épaule se prolonge par la ligne du milieu de la manche)"
           if variante == "deux_pieces" else "une pièce (l'ancienne couture d'épaule devient une pince au sommet de la manche)")
    _remarque(ctx, f"La manche de la base est remplacée par « {' » et « '.join(x.nom for x in nouvelles)} ». Manche raglan en {txt}. Couture raglan en biais de l'encolure à {_fmt(round(prof, 1))} cm au-dessus de l'aisselle "
                   f"(départ sur l'encolure à {_fmt(dep)} cm du point d'épaule), de {_fmt(lg_rag[0])} cm devant et {_fmt(lg_rag[1])} cm dos : "
                   "le triangle d'épaule du corsage est reporté sans déformation sur la manche (même longueur des deux côtés). "
                   f"Écart entre l'emmanchure et la tête de manche absorbé à la couture : {_fmt(round(Pd['ecart'], 1))} cm devant, "
                   f"{_fmt(round(Pb['ecart'], 1))} cm dos. Coudre d'abord les coutures raglan devant et dos, puis la couture sur le dessus "
                   "du bras et le dessous de manche ; l'encolure garde sa longueur (une partie est portée par la manche). "
                   "Le poignet de la base est conservé (le bas de manche ne change pas)."
                   + (" Empiècement du dos : la ligne raglan le traverse ; la partie au-delà part avec le triangle sur la manche, le reste de "
                      "l'empiècement reste cousu au dos sur la même ligne d'empiècement et se coud aussi à la manche (couture raglan)." if yoke_piece is not None else "")
                   + (f" Pince d'épaule au sommet de la manche : {_fmt(round(ouverture, 1))}° d'ouverture, de l'encolure au sommet de la tête." if variante == "une_piece" else "") + " "
                   "Valeurs provisoires (à confirmer par la styliste).")


def _enregistrer_raglan() -> None:
    if "manche_raglan" in trf.REGISTRE:
        return
    trf.enregistrer(Transformation(
        "manche_raglan", "Manche raglan", 1, 32, ("une_piece", "deux_pieces"), (
            Reglage("depart_encolure_cm", "Départ de la couture raglan sur l'encolure, depuis le point d'épaule", 5.0, "cm", 2.0, 10.0,
                    sources=("méthode classique de la manche raglan (départ sur l'encolure)",), provisoire=True),
            Reglage("profondeur_aisselle_cm", "Fin de la couture raglan au-dessus de l'aisselle (hauteur)", 6.0, "cm", 0.0, 10.0,
                    sources=(), provisoire=True)),
        pose_raglan, AVEC_MANCHE,
        sources=("méthode classique de la manche raglan (couture en biais de l'encolure à l'aisselle)",)))
    trf.incompatible("manche_kimono", "manche_raglan",
                     "la manche est déjà coupée d'une pièce avec le corsage ; on ne peut pas aussi la couper en raglan.")


_enregistrer_raglan()
