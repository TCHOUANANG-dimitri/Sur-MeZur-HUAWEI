"""Lot 2 : encolures et cols (23/12/2026).

Regles communes : on travaille sur la ligne de COUTURE ; les valeurs en cm sont provisoires tant qu'il n'y a pas deux
sources citees ; un cas impossible rend une phrase claire en francais.

Encolure : le bord d'encolure du devant et du dos (pieces au pli) est retrace ; le point d'epaule cote cou glisse sur la
ligne d'epaule de la MEME longueur sur le devant et sur le dos (la couture d'epaule garde donc son ecart d'origine) ;
la finition est une parementure (piece ajoutee, cousue) ou un biais (bandes cousues).
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon

from . import blocs
from . import transf_outils as to
from . import transformations as trf
from .geometrie import Arete, Piece, ligne_de_coupe
from .transformations import Reglage, Transformation, TransformationImpossible
from .corps import RAPPORT_COU
from .transformations_lot1 import _fmt, _remarque

# Bases dont le devant et le dos sont des pieces au pli avec un bord d'encolure retraçable (pas de col, pas d'empiecement)
PROGRAMMES_ENCOLURE = {"haut_ajuste", "haut_basque", "robe_ajustee", "robe_cloche", "ample"}
SANS_COL = trf.seulement(programmes=PROGRAMMES_ENCOLURE, pourquoi="son encolure n'est pas un simple bord de devant et de dos "
                         "(col, empiècement ou pièces en plusieurs morceaux)")

TETE_MIN_CM = 52.0         # une encolure doit laisser passer la tete (tour de tete d'adulte : environ 52 a 62 cm) - provisoire
EPAULE_MIN_CM = 2.0        # il doit rester au moins cette longueur de couture d'epaule
MARGE_AISSELLE_CM = 1.0    # l'encolure s'arrete au moins ici au-dessus du creux de l'aisselle

VARIANTES_ENCOLURE = ("ronde", "v", "carree", "bateau", "coeur", "goutte", "fendue", "dos_nu")
NOMS_ENCOLURE = {"ronde": "ronde", "v": "en V", "carree": "carrée", "bateau": "bateau", "coeur": "en cœur",
                 "goutte": "goutte", "fendue": "fendue", "dos_nu": "dos nu"}


def _pres(a, b, tol: float = 0.05) -> bool:
    return bool(np.linalg.norm(np.asarray(a) - np.asarray(b)) < tol)


# --- Reperage de l'encolure d'une piece au pli --------------------------------------------------------


class _Enc:
    """Encolure d'une piece au pli : bord du haut du pli au point de cou, bord d'epaule, creux d'aisselle."""

    def __init__(self, p: Piece):
        self.p = p
        pli = next((e for e in p.aretes if e.role == "pli"), None)
        if pli is None:
            raise TransformationImpossible(f"« {p.nom} » n'est pas une pièce au pli : l'encolure ne peut pas y être retracée.")
        bouts = np.array([pli.pts[0], pli.pts[-1]])
        self.P = bouts[int(np.argmax(bouts[:, 1]))].copy()
        self.pli = pli
        self.xp = float(pli.pts[:, 0].mean())
        cand = [e for e in p.aretes if e is not pli and e.role == "" and not e.lettre and (_pres(e.pts[0], self.P) or _pres(e.pts[-1], self.P))]
        if len(cand) != 1:
            raise TransformationImpossible(f"Encolure introuvable sur « {p.nom} » : le bord d'encolure de la base doit être un seul bord partant du pli.")
        self.enc = cand[0]
        self.depuis_pli = _pres(self.enc.pts[0], self.P)
        self.N = (self.enc.pts[-1] if self.depuis_pli else self.enc.pts[0]).copy()
        sh = [e for e in p.aretes if e is not self.enc and e.lettre and (_pres(e.pts[0], self.N) or _pres(e.pts[-1], self.N))]
        if len(sh) != 1 or sh[0].courbe:
            raise TransformationImpossible(f"Épaule introuvable sur « {p.nom} » : l'encolure ne peut pas être déplacée sur l'épaule.")
        self.sh = sh[0]
        self.sh_debut = _pres(self.sh.pts[0], self.N)
        self.S = (self.sh.pts[-1] if self.sh_debut else self.sh.pts[0]).copy()
        d = self.S - self.N
        self.dir = d / np.linalg.norm(d)
        self.sens = 1.0 if self.N[0] > self.xp else -1.0
        self.hw0 = abs(float(self.N[0]) - self.xp)
        self.d0 = float(self.N[1] - self.P[1])
        self.ux = float(self.dir[0]) * self.sens           # part de l'epaule qui s'eloigne du pli
        if self.ux < 0.2:
            raise TransformationImpossible(f"L'épaule de « {p.nom} » est trop verticale pour déplacer le point de cou.")
        # creux d'aisselle : bas de la chaine des bords courbes qui suit l'epaule (emmanchure)
        n = len(p.aretes)
        i = next(k for k, x in enumerate(p.aretes) if x is self.sh)
        pas = 1 if not self.sh_debut else -1             # on s'eloigne de l'encolure
        # l'emmanchure est du cote de S
        pas = 1 if self.sh_debut else -1
        ys = []
        j = (i + pas) % n
        while p.aretes[j].courbe and p.aretes[j].lettre and len(ys) < 8:
            ys.append(float(p.aretes[j].pts[:, 1].min()))
            j = (j + pas) % n
        if not ys:
            raise TransformationImpossible(f"Emmanchure introuvable sur « {p.nom} » : la profondeur de l'encolure ne peut pas être limitée.")
        self.y_aisselle = min(ys)

    # profondeur maximale (depuis le point de cou deplace de delta)
    def limite(self, delta: float) -> float:
        return float(self.N[1] + delta * self.dir[1] - self.y_aisselle) - MARGE_AISSELLE_CM


# --- Formes (repere local : u = distance au pli, v = hauteur au-dessus du point de cou, vers le bas negatif) -------


def _ellipse(hw: float, d: float, u0: float = 0.0, n: int = 28, expo: float = 2.0) -> np.ndarray:
    t0 = math.asin(min(u0 / hw, 0.98)) if u0 > 0 else 0.0
    t = np.linspace(t0, math.pi / 2, n)
    k = 2.0 / expo
    return np.column_stack([hw * np.sin(t) ** k, -d * np.cos(t) ** k])


def _bezier(p0, p1, p2, p3=None, n: int = 24) -> np.ndarray:
    t = np.linspace(0.0, 1.0, n)[:, None]
    p0, p1, p2 = (np.asarray(x, dtype=float) for x in (p0, p1, p2))
    if p3 is None:
        return (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2
    p3 = np.asarray(p3, dtype=float)
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3


DEMI_GOUTTE_CM = 1.1       # demi-largeur de l'ouverture de la goutte au bas de l'encolure
GOUTTE_MAX_CM = 2.2        # demi-largeur maximale de la goutte


def _formes(variante: str, partie: str, hw: float, d: float, fente: float, avec_fente: bool) -> list[np.ndarray]:
    """Bords de l'encolure, du pli vers le point de cou, en coordonnees locales."""
    if variante == "v" and partie == "devant":
        return [np.array([[0.0, -d], [hw, 0.0]])]
    if variante == "carree" and partie == "devant":
        return [np.array([[0.0, -d], [hw, -d]]), np.array([[hw, -d], [hw, 0.0]])]
    if variante == "coeur" and partie == "devant":
        return [_bezier((0.0, -d), (0.10 * hw, -0.60 * d), (0.50 * hw, -0.02 * d), (hw, 0.0), 30)]
    if variante == "bateau":
        return [_ellipse(hw, d, expo=2.8)]
    if variante == "dos_nu" and partie == "dos":
        return [_ellipse(hw, d, expo=2.3)]
    if variante == "goutte" and avec_fente:
        u0 = min(DEMI_GOUTTE_CM, 0.4 * hw)
        arc = _ellipse(hw, d, u0=u0)
        j = arc[0]
        pointe = np.array([0.0, j[1] - fente])
        large = GOUTTE_MAX_CM
        ctrl = np.array([2.0 * (large - 0.25 * u0), j[1] - 0.45 * fente])
        goutte = _bezier(pointe, ctrl, j, None, 22)
        return [goutte, arc]
    return [_ellipse(hw, d)]


# --- Remodelage d'une encolure -------------------------------------------------------------------------


def _remodeler(ctx, variante: str, r: dict, avec_fente_sur: str | None = None, *, tete: bool = True) -> dict:
    """Retrace l'encolure du devant et du dos. Rend les bords neufs et les mesures."""
    devant, dos = to.trouver(ctx.pieces, "Devant"), to.trouver(ctx.pieces, "Dos")
    if devant is None or dos is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de devant et de dos séparés : l'encolure ne peut pas être retracée.")
    if any(p.nom.startswith(("Col", "Pied de col", "Empiècement")) for p in ctx.pieces):
        raise TransformationImpossible(f"« {ctx.base.label} » a déjà un col ou un empiècement à l'encolure : retracer l'encolure ici fausserait leur montage.")
    ef, ed = _Enc(devant), _Enc(dos)

    # largeur : demi-largeur au point de cou (devant), puis meme glissement sur l'epaule du dos
    defaut_large = {"bateau": 2 * ef.hw0 + 6.0, "coeur": 2 * ef.hw0 + 2.0}.get(variante, 2 * ef.hw0)
    largeur = float(r["largeur_cm"]) if float(r["largeur_cm"]) > 0 else defaut_large
    hw_f = largeur / 2
    delta = (hw_f - ef.hw0) / ef.ux
    hw_d = ed.hw0 + delta * ed.ux
    if hw_f < 3.0 or hw_d < 3.0:
        raise TransformationImpossible(f"Encolure trop étroite ({_fmt(round(2 * min(hw_f, hw_d), 1))} cm entre les points d'épaule côté cou) : "
                                       "la tête ne passerait pas. Élargir l'encolure.")
    maxi = 2 * (ef.hw0 + (min(ef.sh.longueur, ed.sh.longueur) - EPAULE_MIN_CM) * ef.ux)       # largeur maximale (devant)
    for e, nom in ((ef, "devant"), (ed, "dos")):
        reste = e.sh.longueur - delta
        if reste < EPAULE_MIN_CM:
            raise TransformationImpossible(
                f"Encolure trop large : il ne resterait que {_fmt(round(max(reste, 0.0), 1))} cm de couture d'épaule sur le {nom} "
                f"(minimum {_fmt(EPAULE_MIN_CM)} cm). Réduire la largeur de l'encolure (maximum {_fmt(math.floor(maxi * 10) / 10)} cm).")

    lim_f, lim_d = ef.limite(delta), ed.limite(delta)
    dos_nu = variante == "dos_nu"
    d_f = float(r["profondeur_devant_cm"])
    d_d = float(r["profondeur_dos_cm"])
    def_f = {"v": 18.0, "carree": ef.d0 + 1.0, "bateau": 6.0, "coeur": ef.d0 + 3.0, "goutte": min(ef.d0, 8.0)}.get(variante, ef.d0)
    def_d = 20.0 if dos_nu else (3.5 if variante == "bateau" else ed.d0)
    if d_f <= 0:
        d_f = min(def_f, lim_f)
    if d_d <= 0:
        d_d = min(def_d, lim_d)
    if d_f < 1.0 or d_d < 1.0:
        raise TransformationImpossible("La profondeur d'encolure doit être d'au moins 1 cm.")
    for d, lim, nom in ((d_f, lim_f, "devant"), (d_d, lim_d, "dos")):
        if d > lim + 1e-6:
            raise TransformationImpossible(
                f"Encolure trop profonde sur le {nom} : {_fmt(round(d, 1))} cm, alors que le creux de l'aisselle est à "
                f"{_fmt(round(lim + MARGE_AISSELLE_CM, 1))} cm sous le point de cou (maximum {_fmt(round(lim, 1))} cm).")

    # fente (goutte, fendue) : devant ou dos
    fente = float(r["fente_cm"])
    sur = avec_fente_sur
    if variante in ("goutte", "fendue"):
        sur = r["fente_sur"] if r["fente_sur"] != "auto" else ("dos" if variante == "goutte" else "devant")
    else:
        sur = None

    resultat: dict = {"delta": delta, "pieces": {}, "variante": variante, "fente": fente if sur else 0.0, "fente_sur": sur}
    for e, partie, hw, d in ((ef, "devant", hw_f, d_f), (ed, "dos", hw_d, d_d)):
        avec = sur == partie
        formes = _formes(variante, partie, hw, d, fente, avec)
        if avec and variante == "goutte":
            haut_pli = d + fente
            if haut_pli > (e.limite(delta) + 0.0) + 1e-6:
                raise TransformationImpossible(f"La goutte (profondeur {_fmt(round(d, 1))} cm + fente {_fmt(round(fente, 1))} cm) descend trop bas sur le {partie} : "
                                               f"réduire la fente ou la profondeur (maximum {_fmt(round(e.limite(delta), 1))} cm en tout).")
        resultat["pieces"][partie] = _poser(e, formes, delta, avec and variante == "fendue", fente)
        resultat["pieces"][partie]["hw"], resultat["pieces"][partie]["d"] = hw, d

    # tete : tour d'encolure
    tour = 2 * (resultat["pieces"]["devant"]["longueur"] + resultat["pieces"]["dos"]["longueur"])
    resultat["tour"] = tour
    ouvert = fente if sur else 0.0
    if tete and tour + 2 * ouvert < TETE_MIN_CM:
        raise TransformationImpossible(
            f"L'encolure ne laisse pas passer la tête : {_fmt(round(tour, 1))} cm de tour pour au moins {_fmt(TETE_MIN_CM)} cm. "
            "L'élargir, la creuser, ou prévoir une fermeture (fente ou fermeture éclair).")
    # couture d'epaule : meme glissement des deux cotes
    lettre = ef.sh.lettre
    for c in ctx.coutures:
        if c["lettre"] == lettre:
            to.recalculer(ctx.pieces, [c])
    return resultat


def _poser(e: _Enc, formes: list[np.ndarray], delta: float, fente_repere: bool, fente: float) -> dict:
    """Remplace le bord d'encolure et glisse le point de cou le long de l'epaule."""
    p = e.p
    Np = e.N + delta * e.dir
    xp, s = e.xp, e.sens
    edges = []
    for k, loc in enumerate(formes):
        pts = np.column_stack([xp + s * loc[:, 0], Np[1] + loc[:, 1]])
        edges.append(pts)
    # raccord exact du dernier point sur le point de cou deplace
    edges[-1][-1] = Np
    for a, b in zip(edges[:-1], edges[1:]):
        b[0] = a[-1]
    tip = edges[0][0].copy()
    tip[0] = xp
    edges[0][0] = tip
    new = [Arete(pts, True, e.enc.src if k == 0 else None, "", "", 0.7, "encolure") for k, pts in enumerate(edges)]
    i = next(k for k, x in enumerate(p.aretes) if x is e.enc)
    if not e.depuis_pli:
        new = [Arete(a.pts[::-1].copy(), True, a.src, "", "", 0.7, "encolure") for a in reversed(new)]
    p.aretes[i:i + 1] = new
    chaine_aretes = list(new) if e.depuis_pli else list(reversed(new))     # du pli vers le point de cou
    # pli : son bout du haut descend (ou monte) jusqu'au bas de l'encolure
    if _pres(e.pli.pts[0], e.P):
        e.pli.pts[0] = tip
    else:
        e.pli.pts[-1] = tip
    # epaule : le bout cote cou glisse de delta
    pts = e.sh.pts.copy()
    if e.sh_debut:
        pts[0] = Np
    else:
        pts[-1] = Np
    e.sh.pts = pts
    if fente_repere:
        p.reperes.append((np.array([[xp + s * 0.6, tip[1]], [xp + s * 0.6, tip[1] - fente]]), f"fente de {_fmt(round(fente, 1))} cm"))
    p.coupe = ligne_de_coupe(p, 1.0)
    p.pinces = [dd for dd in p.pinces]
    chaine = np.vstack([edges[0]] + [x[1:] for x in edges[1:]])
    return {"aretes": chaine_aretes, "chaine": chaine, "N": Np, "tip": tip, "longueur": float(sum(a.longueur for a in new)),
            "reste_epaule": float(e.sh.longueur), "piece": p, "enc": e}


# --- Finition : parementure ou biais ----------------------------------------------------------------------------


def _demi_plan(point, normale, tres_loin: float = 1e3) -> Polygon:
    """Demi-plan {X : (X - point) . normale <= 0}."""
    n = np.asarray(normale, dtype=float)
    n = n / np.linalg.norm(n)
    t = np.array([-n[1], n[0]])
    p = np.asarray(point, dtype=float)
    return Polygon([p + t * tres_loin, p + t * tres_loin - n * tres_loin, p - t * tres_loin - n * tres_loin, p - t * tres_loin]).buffer(0)


def _parementure(info: dict, largeur: float, ws: float, nom: str, cle: str) -> Piece:
    e: _Enc = info["enc"]
    p = e.p
    chaine = info["chaine"]
    xp, s = e.xp, e.sens
    miroir = chaine.copy()
    miroir[:, 0] = 2 * xp - miroir[:, 0]
    complet = np.vstack([miroir[::-1], chaine[1:]])
    bande = LineString(complet).buffer(largeur, cap_style=1, join_style=1)
    poly = p.polygone()
    if not poly.is_valid:
        poly = poly.buffer(0)
    zone = bande.intersection(poly)
    # cote de la piece seulement, et jusqu'a ws sur l'epaule
    zone = zone.intersection(_demi_plan([xp, 0.0], [-s, 0.0]))
    Np = info["N"]
    # fin de la parementure sur l'epaule : coupe parallele a la fin de l'encolure, passant par le point a `ws` cm du point de cou
    tang = chaine[-1] - chaine[-2]
    tang = tang / np.linalg.norm(tang)
    normale = np.array([-tang[1], tang[0]])
    if abs(float(tang[0] * e.dir[1] - tang[1] * e.dir[0])) < 0.6:
        normale = e.dir.copy()           # fin d'encolure presque parallele a l'epaule : coupe perpendiculaire a l'epaule
    if float(normale @ e.dir) < 0:
        normale = -normale
    zone = zone.intersection(_demi_plan(Np + e.dir * ws, normale))
    if zone.geom_type != "Polygon":
        zone = max(getattr(zone, "geoms", [zone]), key=lambda g: g.area if g.geom_type == "Polygon" else 0.0)
    if zone.is_empty or zone.area < 1.0:
        raise TransformationImpossible(f"La parementure de « {p.nom} » n'a pas de place (largeur {_fmt(largeur)} cm) : réduire sa largeur.")
    an = np.asarray(zone.exterior.coords)[:-1]
    if not zone.exterior.is_ccw:
        an = an[::-1]
    cou = LineString(chaine)
    epaule = LineString([Np, Np + e.dir * ws])
    classe = []
    n = len(an)
    for i in range(n):
        a, b = an[i], an[(i + 1) % n]
        m = Point((a + b) / 2)
        if abs(a[0] - xp) < 0.02 and abs(b[0] - xp) < 0.02:
            classe.append("pli")
        elif cou.distance(m) < 0.02:
            classe.append("cou")
        elif epaule.distance(m) < 0.02:
            classe.append("epaule")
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
    aretes = []
    for c, idx in runs:
        pts = np.array([an[idx[0]]] + [an[(i + 1) % n] for i in idx])
        if c == "pli":
            aretes.append(Arete(pts[[0, -1]], False, None, "pli", "", 0.0, "pli"))
        elif c == "epaule":
            aretes.append(Arete(pts[[0, -1]], False, None, "", "", 1.0, "couture"))
        elif c == "cou":
            aretes.append(Arete(pts, True, None, "", "", 1.0, "encolure"))
        else:
            aretes.append(Arete(pts, True, None, "", "", 1.0, "bord libre"))
    for a in aretes:
        if a.role != "pli" and a.longueur < 0.05:
            raise TransformationImpossible("Parementure d'encolure dégénérée : choisir une autre largeur.")
    q = blocs.piece_depuis(cle, nom, aretes, 1, "Couper 1 au pli (+ 1 en entoilage)")
    return q


def _poser_finition(ctx, infos: dict, r: dict, variante: str) -> str:
    """Parementure d'encolure (devant et dos cousus ensemble a l'epaule) ou bandes de biais."""
    finition = r["finition"]
    ef, ed = infos["devant"]["enc"], infos["dos"]["enc"]
    if finition == "parementure":
        w = float(r["largeur_finition_cm"])
        rem = min(infos["devant"]["reste_epaule"], infos["dos"]["reste_epaule"])
        ws = min(4.0, w - 0.3, rem - 0.5)
        if ws < 1.5:
            raise TransformationImpossible(
                f"La parementure d'encolure ne tient pas sur l'épaule (il reste {_fmt(round(rem, 1))} cm de couture d'épaule) : "
                "choisir la finition en biais ou une encolure moins large.")
        pf = _parementure(infos["devant"], w, ws, "Parementure d'encolure devant", "parementure_enc_devant")
        pd = _parementure(infos["dos"], w, ws, "Parementure d'encolure dos", "parementure_enc_dos")
        ctx.pieces += [pf, pd]
        cf = [a for a in pf.aretes if a.nom_bord == "encolure" and a.longueur > 0.05]
        cd = [a for a in pd.aretes if a.nom_bord == "encolure" and a.longueur > 0.05]
        sf = [a for a in pf.aretes if a.nom_bord == "couture"]
        sd = [a for a in pd.aretes if a.nom_bord == "couture"]
        if len(cf) != 1 or len(cd) != 1 or len(sf) != 1 or len(sd) != 1:
            raise TransformationImpossible("La parementure d'encolure n'a pas pu être découpée proprement sur ce modèle.")
        blocs.couture(ctx.coutures, pf.nom, cf, "Devant", infos["devant"]["aretes"], montage=True)
        blocs.couture(ctx.coutures, pd.nom, cd, "Dos", infos["dos"]["aretes"], montage=True)
        blocs.couture(ctx.coutures, pf.nom, sf, pd.nom, sd, montage=True)
        # reperes : milieu devant, milieu dos, point d'epaule
        pf.reperes.append((np.array([infos["devant"]["tip"], infos["devant"]["tip"] - np.array([0.0, 0.8])]), "milieu devant"))
        pd.reperes.append((np.array([infos["dos"]["tip"], infos["dos"]["tip"] - np.array([0.0, 0.8])]), "milieu dos"))
        return (f"Parementure d'encolure ({_fmt(w)} cm de large) : coudre les épaules des deux parementures (couture {ctx.coutures[-1]['lettre']}), "
                "les poser endroit contre endroit sur l'encolure, piquer, cranter la courbe, retourner vers l'intérieur et coudre à plat "
                "à quelques points aux coutures d'épaule. Entoiler les parementures.")
    L = infos["devant"]["longueur"] + infos["dos"]["longueur"]
    if finition == "volant":
        # volant d'encolure : une bande droite par moitie, froncee sur le bord de l'encolure (longueur = L x ampleur)
        h, ampl = float(r["hauteur_volant_cm"]), float(r["ampleur_volant"])
        bande = blocs.rectangle_nomme("volant_enc", "Volant d'encolure", round(L * ampl, 2), h, 2,
                                      f"Couper 2 dans le droit-fil (une bande par côté) : {_fmt(round(L * ampl, 1))} cm de long, à froncer sur {_fmt(round(L, 1))} cm")
        bas = bande.aretes[0]
        ctx.pieces.append(bande)
        blocs.couture(ctx.coutures, bande.nom, [bas], "Devant + Dos", infos["devant"]["aretes"] + infos["dos"]["aretes"], montage=True)
        ctx.coutures[-1]["froncee"] = True
        bande.reperes.append((np.array([[0.0, h - 1.0], [L * ampl, h - 1.0]]), f"froncer jusqu'à {_fmt(round(L, 1))} cm (longueur du bord de l'encolure)"))
        return (f"Volant d'encolure : bande de {_fmt(round(h, 1))} cm de haut, {_fmt(round(L * ampl, 1))} cm de long (ampleur × {_fmt(ampl)}), à couper 2 ; "
                "ourler le bord libre, froncer l'autre bord sur la longueur de l'encolure et le coudre endroit contre endroit sur l'encolure ; "
                "joindre les deux bandes au milieu dos et au milieu devant, puis finir l'encolure par un petit biais ou une parementure étroite.")
    # biais : une bande par moitie, a couper dans le biais
    w = float(r["largeur_finition_cm"])
    bande = blocs.rectangle_nomme("biais_enc", "Biais d'encolure", round(L, 2), w, 2,
                                  "Couper 2 dans le biais du tissu (une bande par côté, jointes au milieu dos)")
    bas = bande.aretes[0]
    ctx.pieces.append(bande)
    blocs.couture(ctx.coutures, bande.nom, [bas], "Devant + Dos", infos["devant"]["aretes"] + infos["dos"]["aretes"], montage=True)
    return (f"Biais d'encolure : {_fmt(round(w, 1))} cm de large, 2 bandes de {_fmt(round(L, 1))} cm coupées dans le biais ; "
            "coudre les épaules, poser le biais endroit contre endroit sur l'encolure en l'étirant à peine sur les courbes, retourner et piquer.")


def _verifier_compatibilite(ctx, variante: str) -> None:
    for a in ctx.appliquees:
        if a["id"] == "pince_poitrine" and a["variante"] == "encolure":
            raise TransformationImpossible("La pince de poitrine ouverte à l'encolure et une encolure retracée ne vont pas ensemble : "
                                           "choisir une autre position pour la pince.")


# --- Transformation « encolure » -----------------------------------------------------------------------------------


def pose_encolure(ctx, variante: str, r: dict) -> None:
    _verifier_compatibilite(ctx, variante)
    infos = _remodeler(ctx, variante, r)
    infos_f = infos["pieces"]
    texte_finition = _poser_finition(ctx, infos_f, r, variante)
    f, d = infos_f["devant"], infos_f["dos"]
    larg = 2 * f["hw"]
    nom = NOMS_ENCOLURE[variante]
    txt = (f"Encolure {nom} : largeur {_fmt(round(larg, 1))} cm entre les points d'épaule côté cou, profondeur {_fmt(round(f['d'], 1))} cm devant "
           f"et {_fmt(round(d['d'], 1))} cm au dos (mesurées sous le point de cou) ; tour d'encolure {_fmt(round(infos['tour'], 1))} cm. "
           f"Le point de cou glisse de {_fmt(round(abs(infos['delta']), 1))} cm {'vers l’emmanchure' if infos['delta'] >= 0 else 'vers le cou'} sur la couture d'épaule, "
           "du même écart devant et dos. ")
    if variante == "goutte":
        txt += (f"Goutte : ouverture en forme de goutte de {_fmt(round(infos['fente'], 1))} cm de haut sur le {infos['fente_sur']} ; "
                "fermer en haut par une ganse et un bouton. ")
    if variante == "fendue":
        txt += (f"Fente de {_fmt(round(infos['fente'], 1))} cm au milieu {infos['fente_sur']} : fendre après la pose de la parementure ou du biais, "
                "fermer en haut par une ganse et un bouton. ")
    if variante == "dos_nu":
        txt += "Dos nu : le dos est très ouvert ; entoiler la parementure et prévoir un soutien (bretelles ou doublure) selon le tissu. "
    _remarque(ctx, txt + texte_finition)


def _reglages_encolure() -> tuple:
    src = ("méthode classique : encolures du devant et du dos tracées sous le point de cou (profondeur) et sur l'épaule (largeur)",)
    return (
        Reglage("largeur_cm", "Largeur de l'encolure entre les points d'épaule côté cou (-1 : selon la forme)", -1.0, "cm", -1.0, 40.0, sources=src, provisoire=True),
        Reglage("profondeur_devant_cm", "Profondeur devant sous le point de cou (-1 : selon la forme)", -1.0, "cm", -1.0, 40.0, sources=src, provisoire=True),
        Reglage("profondeur_dos_cm", "Profondeur au dos sous le point de cou (-1 : selon la forme)", -1.0, "cm", -1.0, 40.0, sources=src, provisoire=True),
        Reglage("fente_cm", "Goutte ou encolure fendue : hauteur de la goutte ou de la fente", 8.0, "cm", 4.0, 25.0, sources=(), provisoire=True),
        Reglage("fente_sur", "Goutte ou encolure fendue : sur le devant ou le dos", "auto", "", choix=("auto", "devant", "dos"), provisoire=False),
        Reglage("finition", "Finition de l'encolure (le volant est un volant froncé tout autour de l'encolure)", "parementure", "", choix=("parementure", "biais", "volant"), provisoire=False),
        Reglage("largeur_finition_cm", "Largeur de la parementure ou du biais (avant pose)", 5.0, "cm", 2.5, 8.0, sources=(), provisoire=True),
        Reglage("hauteur_volant_cm", "Finition volant : hauteur du volant fini", 5.0, "cm", 2.5, 15.0, sources=(), provisoire=True),
        Reglage("ampleur_volant", "Finition volant : longueur de la bande par rapport au bord de l'encolure", 1.8, "x", 1.3, 3.0,
                sources=("moteur Sur-MeZur : fronces de 1,5 à 2,5 fois (kaba à empiècement froncé) ; manche volant 1,8 (transformation manche)",), provisoire=True),
    )


# --- Cols ---------------------------------------------------------------------------------------------------------------
#
# Un col est une piece ajoutee dont le bord du bas a EXACTEMENT la longueur de l'encolure (devant + dos, pieces au pli) :
# il est cousu sur l'encolure (couture declaree, de meme longueur), avec un cran de milieu dos et un cran d'epaule.
# Sur un haut ferme devant (pieces au pli), le col se coupe au pli au milieu devant et s'ouvre au milieu dos (le dos
# doit alors s'ouvrir : fermeture eclair) ; le col claudine, lui, est coupe en pieces gauche et droite.
# Sur la chemise (devant ouvert), le col se coupe au pli au milieu dos.

VARIANTES_COL = ("mao", "montant", "claudine", "chemise", "tailleur", "chale")
NOMS_COL = {"mao": "mao (col officier)", "montant": "montant", "claudine": "claudine", "chemise": "chemise avec pied de col",
            "tailleur": "tailleur (cranté, à revers)", "chale": "châle"}
AVEC_COL = trf.seulement(programmes=PROGRAMMES_ENCOLURE | {"chemise"},
                         pourquoi="il a déjà un col, ou son encolure n'est pas un simple bord de devant et de dos")
TOLERANCE_COL_CM = 0.3


def _longueur(pts: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())


def _bas_de_longueur(L: float, releve: float, n: int = 40) -> np.ndarray:
    """Bord du bas d'un col en bande : courbe douce qui remonte de `releve` cm vers le bout, de longueur L."""
    lx = L
    for _ in range(40):
        t = np.linspace(0, 1, n)
        b = np.column_stack([t * lx, releve * np.clip((t - 0.45) / 0.55, 0, 1) ** 2])
        lg = _longueur(b)
        lx *= L / lg
    return b


def _bande(nom: str, cle: str, L: float, h: float, releve: float, r_bout: float, pli: bool, consigne: str, lisse_haut: float = 0.0):
    """Col en bande au pli (x = 0) : bas de longueur L, haut parallele a `h` cm, bout arrondi de rayon r_bout (0 : droit)."""
    b = _bas_de_longueur(L, releve)
    haut = b + np.array([0.0, h])
    bout = b[-1]
    aretes = [blocs.courbe(b) if releve > 0.01 else blocs.droite(b[0], b[-1])]
    if r_bout > 0.01:
        pente = math.atan2(b[-1][1] - b[-2][1], b[-1][0] - b[-2][0])
        n_ = np.array([-math.sin(pente), math.cos(pente)])
        t_ = np.array([math.cos(pente), math.sin(pente)])
        r = min(r_bout, h * 0.6)
        haut_bout = bout + n_ * (h - r)
        centre = haut_bout - t_ * r
        arc = np.array([centre + r * (math.cos(a) * t_ + math.sin(a) * n_) for a in np.linspace(0, math.pi / 2, 12)])
        garde = haut[haut[:, 0] < arc[-1][0] - 0.3]
        chemin = np.vstack([arc[-1], garde[::-1]])
        chemin[-1] = [0.0, h]
        aretes += [blocs.droite(bout, haut_bout), blocs.courbe(arc), blocs.courbe(chemin)]
    else:
        aretes += [blocs.droite(bout, bout + np.array([0.0, h])), blocs.droite(haut[-1], (0.0, h))]
    aretes.append(blocs.droite((0.0, h), (0.0, 0.0), role="pli" if pli else ""))
    for a in aretes:
        a.nom_bord = ""
    return blocs.piece_depuis(cle, nom, aretes, 2, consigne), b


def _claudine(nom: str, cle: str, L: float, h: float, theta_deg: float, r_bout: float):
    """Col plat (claudine) : couronne de cercle, bord du bas = arc de longueur L, bout arrondi cote devant.
    Rend (piece, rayon interieur, theta)."""
    theta = math.radians(theta_deg)
    Rin = L / theta
    Rout = Rin + h
    phi = np.linspace(0.0, theta, 60)
    inner = np.column_stack([Rin * np.cos(phi), Rin * np.sin(phi)])
    r = min(r_bout, h * 0.8)
    dphi = r / Rout
    phi_o = np.linspace(0.0, theta - dphi, 50)
    outer = np.column_stack([Rout * np.cos(phi_o), Rout * np.sin(phi_o)])
    O = Rout * np.array([math.cos(theta), math.sin(theta)])
    B = O - r * np.array([math.cos(theta), math.sin(theta)])
    arrondi = _bezier(outer[-1], O, B, None, 12)
    # sens direct : on parcourt le bas de theta a 0 (bord a coudre), le bord libre cote dos, puis le haut, le bout rond, le bord devant
    bas = inner[::-1]
    aretes = [blocs.courbe(bas), blocs.droite(inner[0], outer[0]), blocs.courbe(outer), blocs.courbe(arrondi), blocs.droite(B, inner[-1])]
    pc = blocs.piece_depuis(cle, nom, aretes, 4, "Couper 4 (2 gauche, 2 droite : dessus et dessous), dans le même sens de tissu")
    if not pc.polygone().exterior.is_ccw:
        pc.aretes = [Arete(a.pts[::-1].copy(), a.courbe, None, a.role, a.lettre) for a in reversed(pc.aretes)]
    bas_idx = min(range(len(pc.aretes)), key=lambda i: abs(float(np.linalg.norm(pc.aretes[i].pts, axis=1).mean()) - Rin))
    pc.aretes = pc.aretes[bas_idx:] + pc.aretes[:bas_idx]
    pc.coupe = ligne_de_coupe(pc, 1.0)
    return pc, Rin, theta


def _cran(piece: Piece, a, b, texte: str) -> None:
    piece.reperes.append((np.array([a, b], dtype=float), texte))


def _couper_au_pli_note(variante: str) -> str:
    return ("Le dos doit s'ouvrir au milieu : couper le dos en deux en ajoutant 1,5 cm de couture au milieu dos, poser une fermeture éclair "
            "(ou une patte de boutons) jusqu'en haut du col.")


def _largeur_pour_tour(tour: float, d_f: float, d_d: float) -> float:
    """Largeur d'encolure (entre points d'epaule) pour que le tour d'une encolure ronde vaille `tour` cm."""
    lo, hi = 6.0, 40.0
    for _ in range(40):
        m = (lo + hi) / 2
        t = 2 * (_longueur(_ellipse(m / 2, d_f)) + _longueur(_ellipse(m / 2, d_d)))
        lo, hi = (m, hi) if t < tour else (lo, m)
    return round((lo + hi) / 2, 2)


def pose_col(ctx, variante: str, r: dict) -> None:
    prog = ctx.base.programme
    if variante in ("tailleur", "chale"):
        from .transformations_revers import pose_col_revers      # import tardif : ce module importe celui-ci
        return pose_col_revers(ctx, variante, r)
    for a in ctx.appliquees:
        if a["id"] == "pince_poitrine" and a["variante"] == "encolure":
            raise TransformationImpossible("La pince de poitrine ouverte à l'encolure et un col ne vont pas ensemble : choisir une autre position pour la pince.")
    if variante == "chemise":
        if prog != "chemise":
            raise TransformationImpossible(f"Le col chemise avec pied de col demande un devant ouvert avec patte de boutonnage : « {ctx.base.label} » est fermé devant. "
                                           "Choisir le col mao, montant ou claudine.")
        return _col_chemise(ctx, r)
    if prog == "chemise":
        raise TransformationImpossible("La chemise a déjà son col et son pied de col : choisir la variante « chemise » pour les retracer.")
    if any(p.nom.startswith(("Col", "Pied de col")) for p in ctx.pieces):
        raise TransformationImpossible(f"« {ctx.base.label} » a déjà un col.")
    tour_cou = float(ctx.mes.get("tour_cou") or ctx.corps["neck_w"] / RAPPORT_COU)
    h_auto = {"mao": 4.0, "montant": 6.0, "claudine": 6.5}[variante]
    h = float(r["hauteur_cm"]) if float(r["hauteur_cm"]) > 0 else h_auto
    pf_auto, pd_auto = (5.0, 2.0) if variante == "claudine" else (3.0, 1.5)
    pf = float(r["profondeur_devant_cm"]) if float(r["profondeur_devant_cm"]) > 0 else pf_auto
    pd = float(r["profondeur_dos_cm"]) if float(r["profondeur_dos_cm"]) > 0 else pd_auto
    aisance = 8.0 if variante == "claudine" else 1.5
    large = float(r["largeur_encolure_cm"]) if float(r["largeur_encolure_cm"]) > 0 else _largeur_pour_tour(tour_cou + aisance, pf, pd)
    r_enc = {"largeur_cm": large,
             "profondeur_devant_cm": pf, "profondeur_dos_cm": pd,
             "fente_cm": 8.0, "fente_sur": "auto"}
    infos = _remodeler(ctx, "ronde", r_enc, tete=False)
    f, d = infos["pieces"]["devant"], infos["pieces"]["dos"]
    Lf, Lb = f["longueur"], d["longueur"]
    L = Lf + Lb
    tour = 2 * L
    if variante in ("mao", "montant") and not (tour_cou - 1.0 <= tour <= tour_cou + 8.0):
        raise TransformationImpossible(
            f"Le col {variante} se coud sur une encolure proche du cou : l'encolure tracée fait {_fmt(round(tour, 1))} cm de tour pour un tour de cou de "
            f"{_fmt(round(tour_cou, 1))} cm (entre {_fmt(round(tour_cou - 1, 1))} et {_fmt(round(tour_cou + 8, 1))} cm attendus). Réduire la largeur ou la profondeur de l'encolure.")
    nom_col = {"mao": "Col mao", "montant": "Col montant", "claudine": "Col claudine"}[variante]
    if variante == "claudine":
        theta = float(r["ouverture_deg"])
        piece, Rin, th = _claudine(nom_col, "col_claudine", L, h, theta, 2.2)
        bas = piece.aretes[0]
        # crans : epaule a Lb du bord libre (milieu dos), milieu dos sur le bord libre
        phi_ep = th - Lf / Rin           # le bord libre (milieu dos) est a phi = 0, le devant a phi = th
        _cran(piece, Rin * np.array([math.cos(phi_ep), math.sin(phi_ep)]), (Rin + 1.2) * np.array([math.cos(phi_ep), math.sin(phi_ep)]), "cran d'épaule")
        _cran(piece, Rin * np.array([1.0, 0.0]) + [0.0, 0.5], Rin * np.array([1.0, 0.0]) + [1.5, 0.5], "milieu dos")
    else:
        piece, b = _bande(nom_col, "col_" + variante, L, h, 0.0, 1.5 if variante == "mao" else 0.0, True,
                          "Couper 2 au pli au milieu devant (dessus et dessous) ; la 2e en entoilage")
        bas = piece.aretes[0]
        _cran(piece, [Lf, 0.0], [Lf, 1.0], "cran d'épaule")
        _cran(piece, [L - 0.01, 0.0], [L - 0.01, 1.0], "milieu dos")
    ctx.pieces.append(piece)
    blocs.couture(ctx.coutures, piece.nom, [bas], "Devant + Dos", f["aretes"] + d["aretes"], montage=True)
    lettre = ctx.coutures[-1]["lettre"]
    _cran(_piece_de(ctx, "Devant"), f["tip"], f["tip"] - np.array([0.0, 0.8]), "cran milieu devant")
    _cran(_piece_de(ctx, "Dos"), d["tip"], d["tip"] - np.array([0.0, 0.8]), "cran milieu dos")
    txt = (f"Col {NOMS_COL[variante]} : {_fmt(round(h, 1))} cm de haut, cousu sur l'encolure retracée au ras du cou (couture {lettre}, "
           f"{_fmt(round(L, 1))} cm = devant {_fmt(round(Lf, 1))} cm + dos {_fmt(round(Lb, 1))} cm, pièces au pli) ; tour d'encolure {_fmt(round(tour, 1))} cm "
           f"pour un tour de cou de {_fmt(round(tour_cou, 1))} cm. Caler le cran d'épaule du col sur la couture d'épaule et le cran de milieu dos sur le milieu dos. ")
    if variante == "claudine":
        txt += ("Col plat arrondi devant : pièces gauche et droite, couper dessus et dessous, les piquer endroit contre endroit sur le bord extérieur, "
                "retourner, puis le coudre sur l'encolure et finir par une parementure ou un biais. ")
    else:
        txt += "Col coupé au pli au milieu devant (dessus et dessous), à entoiler ; piquer endroit contre endroit, retourner, coudre sur l'encolure. "
    txt += _couper_au_pli_note(variante)
    _remarque(ctx, txt)


def _piece_de(ctx, nom: str) -> Piece:
    return next(p for p in ctx.pieces if p.nom == nom)


def _col_chemise(ctx, r: dict) -> None:
    """Chemise : le pied de col (bande) et le col (avec pointes) remplacent les deux rectangles de la base ; ils se cousent sur l'encolure."""
    noms = {p.nom for p in ctx.pieces}
    if not {"Col", "Pied de col", "Devant", "Empiècement dos"} <= noms:
        raise TransformationImpossible("Cette chemise n'a pas d'empiècement dos, de col et de pied de col à retracer (col chemise demandé sur une base sans pied de col).")
    devant, emp = _piece_de(ctx, "Devant"), _piece_de(ctx, "Empiècement dos")
    # neckline du devant : bord courbe sans lettre le plus haut ; bord du dessus (croisure) : droit, sans lettre, juste avant lui
    n = len(devant.aretes)
    courbes = [i for i, a in enumerate(devant.aretes) if a.courbe and not a.lettre and a.role == ""]
    if not courbes:
        raise TransformationImpossible("Encolure du devant introuvable sur la chemise.")
    ic = max(courbes, key=lambda i: float(devant.aretes[i].pts[:, 1].mean()))
    enc_f = devant.aretes[ic]
    croisure = devant.aretes[(ic - 1) % n]
    if croisure.courbe or croisure.lettre or abs(croisure.pts[-1][1] - croisure.pts[0][1]) > 0.05:
        raise TransformationImpossible("Croisure du devant introuvable sur la chemise.")
    ep = _Enc(emp)
    Lb = ep.enc.longueur
    Lf = enc_f.longueur + croisure.longueur
    L = Lf + Lb
    hp = float(r["hauteur_pied_cm"])
    hc = float(r["hauteur_cm"]) if float(r["hauteur_cm"]) > 0 else 4.5
    pointe = float(r["pointe_cm"])
    stand, b_s = _bande("Pied de col", "pied_de_col", L, hp, 1.0, 1.0, True, "Couper 2 au pli au milieu dos (dessus et dessous) ; la 2e en entoilage")
    haut_s = stand.aretes[-2]                   # bord du haut du pied de col (celui qui recoit le col)
    Lc = haut_s.longueur
    # col : bas = bord du haut du pied de col (meme longueur), pointe tombante cote devant
    bc = _bas_de_longueur(Lc, 1.0)
    T = bc[-1] + np.array([0.8, pointe * 0.97])
    haut_c = _bezier(T, np.array([Lc * 0.5, hc + (T[1] - hc) * 0.15 - 0.3]), np.array([0.0, hc]), None, 30)
    aretes = [blocs.courbe(bc), blocs.droite(bc[-1], T), blocs.courbe(haut_c), blocs.droite((0.0, hc), (0.0, 0.0), role="pli")]
    for a in aretes:
        a.nom_bord = ""
    col = blocs.piece_depuis("col", "Col", aretes, 2, "Couper 2 au pli au milieu dos (dessus et dessous) ; la 2e en entoilage")
    if not col.polygone().is_valid:
        raise TransformationImpossible("La pointe du col chemise se recoupe : réduire la longueur de la pointe.")
    # remplace les deux rectangles de la base
    ctx.pieces[:] = [p for p in ctx.pieces if p.nom not in ("Col", "Pied de col")] + [stand, col]
    # coutures : pied de col sur l'encolure (devant + croisure, empiecement dos), col sur le haut du pied de col
    blocs.couture(ctx.coutures, "Pied de col", [stand.aretes[0]], "Devant + Empiècement dos", [enc_f, croisure, ep.enc], montage=True)
    l1 = ctx.coutures[-1]["lettre"]
    blocs.couture(ctx.coutures, "Col", [col.aretes[0]], "Pied de col", [haut_s], montage=True)
    _cran(stand, [Lb, 0.0], [Lb, 1.0], "cran d'épaule")
    _cran(stand, [0.01, 0.0], [0.01, 1.0], "milieu dos")
    _cran(col, [Lc * Lb / L, 0.0], [Lc * Lb / L, 1.0], "cran d'épaule")
    _cran(col, [0.01, 0.0], [0.01, 1.0], "milieu dos")
    _cran(emp, ep.P, ep.P - np.array([0.0, 0.8]), "cran milieu dos")
    _remarque(ctx, f"Col chemise : pied de col de {_fmt(hp)} cm et col de {_fmt(round(hc, 1))} cm au milieu dos, pointes de {_fmt(pointe)} cm ; "
                   "ces deux pièces remplacent les rectangles de la base. Le pied de col se coud sur l'encolure "
                   f"(couture {l1}, {_fmt(round(L, 1))} cm = devant avec croisure {_fmt(round(Lf, 1))} cm + empiècement dos {_fmt(round(Lb, 1))} cm), "
                   "le col se monte sur le pied de col, milieux dos l'un sur l'autre. Les pièces « Col » et « Pied de col » de la base sont remplacées.")


def _reglages_col() -> tuple:
    src = ("méthode classique : col coupé à la longueur de l'encolure (couture de même longueur, crans d'épaule et de milieu dos)",)
    return (
        Reglage("hauteur_cm", "Hauteur du col (-1 : selon le col : mao 4, montant 6, claudine 6,5, chemise 4,5, tailleur 7 ; le châle n'en a pas : sa largeur est celle du revers)", -1.0, "cm", -1.0, 12.0, sources=src, provisoire=True),
        Reglage("largeur_revers_cm", "Tailleur et châle : largeur du revers, mesurée à partir de la ligne de pliure (-1 : tailleur 6,4 ; châle 8,9)", -1.0, "cm", -1.0, 14.0,
                sources=("vidéos de couturiers : revers de 2,5 pouces (6,4 cm) pour le col tailleur (HWiTi3ydMyE 07:21), de 3,5 pouces (8,9 cm) pour le châle (MEtvbiL0K-4 03:57)",), provisoire=True),
        Reglage("croisure_cm", "Tailleur et châle : croisure (recouvrement du devant au-delà du milieu devant)", 3.0, "cm", 2.0, 4.5,
                sources=("vidéos de couturiers : 2,5 à 3,8 cm (IrHetNuNXy0 01:01, fdVUcxP8fgs 02:23, GrUziy_HUB4 01:25, Hva0gAmzNqw 04:14)",), provisoire=True),
        Reglage("hauteur_cassure_cm", "Tailleur et châle : hauteur du point de cassure au-dessus de la taille", 2.5, "cm", 0.0, 25.0,
                sources=("vidéos de couturiers : 1 à 2 pouces au-dessus de la taille (4KdNT3tCdGg 05:23, MEtvbiL0K-4 01:41, HWiTi3ydMyE 06:20) ; une vidéo à 15 cm au-dessus",), provisoire=True),
        Reglage("cran_cm", "Tailleur : profondeur du cran entre le col et la pointe du revers", 3.2, "cm", 2.0, 5.0,
                sources=("vidéos de couturiers : 3 à 4,4 cm (bkYqX8XvG5w 04:48, fdVUcxP8fgs 04:23, Hva0gAmzNqw 08:15)",), provisoire=True),
        Reglage("hauteur_pied_cm", "Chemise : hauteur du pied de col", 3.0, "cm", 2.0, 5.0, sources=("moteur Sur-MeZur (pied de col de la chemise, 3 cm)",), provisoire=True),
        Reglage("pointe_cm", "Chemise : longueur de la pointe du col", 6.5, "cm", 4.0, 10.0, sources=(), provisoire=True),
        Reglage("ouverture_deg", "Claudine : angle de la couronne (180 : col tout plat, moins : il se relève)", 150.0, "°", 110.0, 180.0, sources=(), provisoire=True),
        Reglage("largeur_encolure_cm", "Largeur de l'encolure retracée sous le col (-1 : tour de cou / 3 + 2 cm ; claudine + 4 cm)", -1.0, "cm", -1.0, 30.0,
                sources=("moteur Sur-MeZur (encolure de chemise : tour de cou / 3 + 2 cm)",), provisoire=True),
        Reglage("profondeur_devant_cm", "Profondeur de l'encolure devant sous le col (-1 : 3 cm ; claudine 5 cm)", -1.0, "cm", -1.0, 20.0, sources=(), provisoire=True),
        Reglage("profondeur_dos_cm", "Profondeur de l'encolure au dos sous le col (-1 : 1,5 cm ; claudine 2 cm)", -1.0, "cm", -1.0, 10.0, sources=(), provisoire=True),
    )

# --- Enregistrement ---------------------------------------------------------------------------------------------------


def _ajout_ids() -> None:
    trf.enregistrer(Transformation(
        "encolure", "Encolure", 2, 15, VARIANTES_ENCOLURE, _reglages_encolure(), pose_encolure, SANS_COL,
        sources=("méthode classique d'encolure : profondeur sous le point de cou, largeur sur l'épaule", "moteur Sur-MeZur (blocs.py : encolures)")))
    trf.enregistrer(Transformation(
        "col", "Col", 2, 25, VARIANTES_COL, _reglages_col(), pose_col, AVEC_COL,
        sources=("méthode classique de col (bande de longueur égale à l'encolure)", "moteur Sur-MeZur (blocs.col_mao, pied de col de la chemise)")))
    trf.incompatible("encolure", "col", "le col retrace lui-même l'encolure au ras du cou (ou sur la chemise la garde) : régler sa largeur et sa profondeur dans le col")
    trf.incompatible("col", "manche_raglan", "la manche raglan part de l'encolure : choisir l'un ou l'autre")
    trf.incompatible("col", "manche_kimono", "la manche kimono refait l'épaule à partir de l'encolure : choisir l'un ou l'autre")
    trf.incompatible("encolure", "manche_raglan", "la manche raglan part de l'encolure de la base : choisir l'un ou l'autre")
    trf.incompatible("encolure", "manche_kimono", "la manche kimono refait l'épaule et l'emmanchure à partir de l'encolure de la base : choisir l'un ou l'autre")


_ajout_ids()
