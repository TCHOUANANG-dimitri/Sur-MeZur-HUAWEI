"""Outils communs au lot 3 (ceremonie) et aux specificites africaines.

Ils ne touchent jamais au patron de base : ils coupent, retirent des coutures devenues sans objet, decoupent un bord
en segments ou retournent une moitie de piece (asymetrie).
"""

from __future__ import annotations

import numpy as np
from shapely.geometry import LineString, Polygon

from . import transf_outils as to
from .geometrie import Arete, Piece
from .transformations import TransformationImpossible


def retirer_pieces_et_coutures(ctx, noms_pieces=(), lettres_coutures=()) -> None:
    """Retire des pieces (ex. la manche d'un bustier) et les coutures qui les visent, puis efface les lettres
    devenues orphelines (un bord dont la couture n'existe plus n'est plus une couture)."""
    noms = set(noms_pieces)
    mortes = set(lettres_coutures)
    ctx.pieces[:] = [p for p in ctx.pieces if p.nom not in noms]
    garde = []
    for c in ctx.coutures:
        if c["piece_1"] in noms or c["piece_2"] in noms or c["lettre"] in mortes:
            mortes.add(c["lettre"])
            continue
        garde.append(c)
    ctx.coutures[:] = garde
    actives = {c["lettre"] for c in ctx.coutures}
    for p in ctx.pieces:
        for e in p.aretes:
            if e.lettre and e.lettre not in actives:
                e.lettre = ""


def lettre_epaule(ctx, devant: Piece, dos: Piece) -> str | None:
    """Lettre de la couture d'epaule : le bord de couture le plus haut, droit, entre le devant et le dos."""
    cands = []
    for p in (devant, dos):
        for e in p.aretes:
            if e.lettre and not e.courbe and e.role == "" and e.pts[:, 1].mean() > (p.anneau()[:, 1].max() - 9.0):
                if any(c["lettre"] == e.lettre and {c["piece_1"], c["piece_2"]} == {"Devant", "Dos"} for c in ctx.coutures):
                    cands.append((e.pts[:, 1].mean(), e.lettre))
    return max(cands)[1] if cands else None


def retirer_manches(ctx, devant: Piece, dos: Piece) -> None:
    """Retire les manches et leurs coutures (tete de manche, dessous de bras), et la couture d'epaule si on la
    demande (parametre garder_epaule). Utilisee quand le bord superieur est coupe (bustier, epaules nues...)."""
    lettres = {c["lettre"] for c in ctx.coutures if c.get("manche")}
    noms = {p.nom for p in ctx.pieces if p.nom.startswith("Manche") or p.nom.startswith("Poignet")}
    retirer_pieces_et_coutures(ctx, noms, lettres)


def region_au_dessus(xmin: float, xmax: float, f, y_haut: float, n: int = 40) -> Polygon:
    """Region situee AU-DESSUS de la courbe y = f(x) entre xmin et xmax (pour retirer le haut d'une piece)."""
    xs = np.linspace(xmin, xmax, n)
    pts = [(float(x), float(f(float(x)))) for x in xs]
    return Polygon(pts + [(float(xmax), float(y_haut)), (float(xmin), float(y_haut))])


def _garder_ourlet(host: Piece, reste: Piece) -> None:
    """Les marges sont recalculees sur la hauteur de la nouvelle piece : un ourlet courbe situe en bas du patron
    de base pourrait etre pris pour une encolure. On force le role « ouvert » (ourle comme le bas) sur les bords
    libres qui heritent d'un bord d'ourlet de la piece d'origine."""
    a = host.anneau()
    mn, mx = float(a[:, 1].min()), float(a[:, 1].max())
    haut = max(mx - mn, 1e-6)
    ourlets = set()
    for e in host.aretes:
        if e.lettre or e.role or e.src is None:
            continue
        y = float(e.pts[:, 1].mean())
        if y < mn + 0.12 * haut:
            ourlets.add(e.src)
        elif host.nom.startswith(("Jupe", "Basque", "Étage")) and e.courbe and y < mx - 0.25 * haut:
            ourlets.add(e.src)
    if not ourlets:
        return
    for e in reste.aretes:
        if e.role == "" and not e.lettre and e.src in ourlets:
            e.role = "ouvert"


def couper_au_dessus(host: Piece, region: Polygon, ctx=None) -> tuple[Piece, Polygon]:
    """Retire `region` de `host` ; si `ctx` est donne, remplace la piece dans la liste."""
    reste, retiree = to.retirer(host, region)
    _garder_ourlet(host, reste)
    if ctx is not None:
        i = next(k for k, x in enumerate(ctx.pieces) if x is host)
        ctx.pieces[i] = reste
    return reste, retiree


def scinder_bord_par_x(piece: Piece, arete: Arete, xs: list[float]) -> list[Arete]:
    """Coupe le bord `arete` aux abscisses `xs` (bord plutot horizontal) ; remplace l'arete dans la piece et rend
    les morceaux dans l'ordre du contour (tous gardent lettre et role)."""
    x0, x1 = float(arete.pts[0, 0]), float(arete.pts[-1, 0])
    sens = 1 if x1 >= x0 else -1
    cibles = sorted(xs, key=lambda x: sens * x)
    pts = arete.pts
    if sens < 0:
        pts = pts[::-1]
    morceaux = []
    courant = [pts[0]]
    for xc in cibles:
        if not (min(x0, x1) + 0.05 < xc < max(x0, x1) - 0.05):
            continue
        inter = []
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            if (a[0] - xc) * (b[0] - xc) <= 0 and abs(a[0] - b[0]) > 1e-9:
                t = (xc - a[0]) / (b[0] - a[0])
                p = a + t * (b - a)
                p[0] = xc
                inter.append((i, p))
        if not inter:
            continue
        i, p = inter[0]
        courant.append(p)
        morceaux.append(np.array(courant))
        courant = [p] + list(pts[i + 1:])
    morceaux.append(np.array(courant))
    morceaux = [m for m in morceaux if len(m) >= 2 and np.linalg.norm(np.diff(m, axis=0), axis=1).sum() > 1e-6]
    out = []
    for m in morceaux:
        if sens < 0:
            m = m[::-1]
        out.append(Arete(m, arete.courbe and len(m) > 2, arete.src, arete.role, arete.lettre, arete.marge, arete.nom_bord))
    if sens < 0:
        out = out[::-1]   # les morceaux restent dans l'ordre du contour (x decroissant)
    i = next(k for k, x in enumerate(piece.aretes) if x is arete)
    piece.aretes[i:i + 1] = out
    return out


def _point_a_longueur(pts: np.ndarray, s: float) -> np.ndarray:
    """Point de la polyligne `pts` situe a la distance curviligne `s` de son debut."""
    d = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(d)])
    s = min(max(s, 0.0), float(cum[-1]))
    i = int(np.searchsorted(cum, s, side="right") - 1)
    i = min(max(i, 0), len(d) - 1)
    if d[i] < 1e-12:
        return pts[i].copy()
    t = (s - cum[i]) / d[i]
    return pts[i] + t * (pts[i + 1] - pts[i])


def scinder_bord_longueur(piece: Piece, arete: Arete, centre_x: float, largeur: float) -> tuple[Arete, Arete]:
    """Coupe le bord `arete` en trois morceaux : un morceau central de longueur curviligne EXACTEMENT `largeur`,
    centre sur le point du bord d'abscisse `centre_x`, et les deux cotes restants. Les morceaux restent dans
    l'ordre du contour et gardent lettre et role."""
    pts = arete.pts
    cp = point_sur_bord_x(arete, centre_x)
    d = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(d)])
    # abscisse curviligne du point d'abscisse centre_x
    s0 = None
    for k in range(len(pts) - 1):
        a, b = pts[k], pts[k + 1]
        if (a[0] - centre_x) * (b[0] - centre_x) <= 0 and abs(a[0] - b[0]) > 1e-9:
            t = (centre_x - a[0]) / (b[0] - a[0])
            s0 = cum[k] + t * d[k]
            break
    if s0 is None:
        s0 = float(np.argmin(np.linalg.norm(pts - cp, axis=1)))
        s0 = cum[int(s0)]
    L = float(cum[-1])
    s1, s2 = s0 - largeur / 2.0, s0 + largeur / 2.0
    if s1 < -1e-6 or s2 > L + 1e-6:
        raise TransformationImpossible("Le bord superieur est trop court a cet endroit pour poser la bretelle.")
    p1, p2 = _point_a_longueur(pts, s1), _point_a_longueur(pts, s2)
    gauche = np.vstack([p for p, c in zip(pts, cum) if c < s1 - 1e-9] + [p1])
    milieu = np.vstack([p1] + [p for p, c in zip(pts, cum) if s1 + 1e-9 < c < s2 - 1e-9] + [p2])
    droite = np.vstack([p2] + [p for p, c in zip(pts, cum) if c > s2 + 1e-9])
    out = [Arete(m, arete.courbe and len(m) > 2, arete.src, arete.role, arete.lettre, arete.marge, arete.nom_bord)
           for m in (gauche, milieu, droite) if len(m) >= 2]
    if len(out) != 3:
        raise TransformationImpossible("Bretelle : le bord superieur est trop court a cet endroit.")
    i = next(k for k, x in enumerate(piece.aretes) if x is arete)
    piece.aretes[i:i + 1] = out
    return out[1]  # morceau central, de longueur exactement `largeur`


def miroir(piece: Piece, x_pli: float, nom: str | None = None, cle: str | None = None) -> Piece:
    """Copie miroir d'une moitie de piece au pli (axe vertical x = x_pli), dans le meme sens de contour."""
    from .geometrie import Piece as P

    def m(pts):
        q = np.asarray(pts, dtype=float).copy()
        q[:, 0] = 2 * x_pli - q[:, 0]
        return q

    aretes = []
    for e in piece.aretes:
        aretes.append(Arete(m(e.pts)[::-1].copy(), e.courbe, e.src, e.role, e.lettre, e.marge, e.nom_bord))
    aretes = aretes[::-1]
    out = P(cle or (piece.cle + "_m"), nom or piece.nom, aretes, piece.quantite, piece.consigne)
    out.pinces = [{**d, **{k: m(np.asarray(d[k])[None, :])[0] for k in ("a", "sommet", "b")}} for d in piece.pinces]
    out.reperes = [(m(r), t) for r, t in piece.reperes]
    out.droit_fil = piece.droit_fil
    out.decalage = piece.decalage
    if piece.coupe is not None:
        out.coupe = m(piece.coupe)
    return out


def couper_sous_ligne(piece: Piece, p0, p1, xmin: float, xmax: float, y_haut: float) -> tuple[Piece, Polygon]:
    """Retire de `piece` la partie situee AU-DESSUS de la droite (p0, p1), prolongee sur [xmin, xmax]."""
    p0 = np.asarray(p0, dtype=float)
    p1 = np.asarray(p1, dtype=float)
    if abs(p1[0] - p0[0]) < 1e-9:
        raise TransformationImpossible("Ligne de coupe verticale : impossible de couper au-dessus.")
    f = lambda x: float(p0[1] + (x - p0[0]) * (p1[1] - p0[1]) / (p1[0] - p0[0]))  # noqa: E731
    region = region_au_dessus(xmin, xmax, f, y_haut)
    if not Polygon(piece.anneau()).intersects(region):
        raise TransformationImpossible(f"La ligne de coupe ne rencontre pas « {piece.nom} ».")
    reste, retiree = to.retirer(piece, region)
    _garder_ourlet(piece, reste)
    return reste, retiree


def y_emmanchure(ctx, piece: Piece, lettre_manche: str | None = None) -> float:
    """Plus bas y du bord d'emmanchure de `piece` (bord de tete de manche, ou a defaut le bord courbe de cote)."""
    lettres = {c["lettre"] for c in ctx.coutures if c.get("manche") and c["piece_1"] != c["piece_2"]}
    bord = [e for e in piece.aretes if e.lettre in lettres]
    if not bord:
        bord = [e for e in piece.aretes if e.lettre == lettre_manche]
    if not bord:
        raise TransformationImpossible(f"Emmanchure introuvable sur « {piece.nom} » : pas de manche montee.")
    return float(min(e.pts[:, 1].min() for e in bord))


def y_sommet(piece: Piece) -> float:
    return float(piece.anneau()[:, 1].max())


def bord_encolure(piece: Piece) -> Arete | None:
    """Bord libre d'encolure d'une piece au pli : le bord courbe sans lettre qui part du haut de la pliure."""
    pli = next((e for e in piece.aretes if e.role == "pli"), None)
    if pli is None:
        return None
    haut = pli.pts[0] if pli.pts[0, 1] > pli.pts[-1, 1] else pli.pts[-1]
    for e in piece.aretes:
        if e is pli:
            continue
        if not e.lettre and e.role == "" and (np.linalg.norm(e.pts[0] - haut) < 0.05 or np.linalg.norm(e.pts[-1] - haut) < 0.05):
            return e
    return None


def point_sur_bord_y(arete: Arete, y: float) -> np.ndarray | None:
    """Point du bord a l'ordonnee y (bord plutot vertical), ou None si le bord ne passe pas a cette hauteur."""
    pts = arete.pts
    best, bd = None, 1e18
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        if (a[1] - y) * (b[1] - y) <= 0 and abs(a[1] - b[1]) > 1e-9:
            t = (y - a[1]) / (b[1] - a[1])
            p = a + t * (b - a)
            d = abs(p[1] - y)
            if d < bd:
                best, bd = p, d
    return best


def point_sur_bord_x(arete: Arete, x: float) -> np.ndarray:
    """Point du bord a l'abscisse x (bord plutot horizontal)."""
    pts = arete.pts
    best, bd = None, 1e18
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        if (a[0] - x) * (b[0] - x) <= 0 and abs(a[0] - b[0]) > 1e-9:
            t = (x - a[0]) / (b[0] - a[0])
            p = a + t * (b - a)
            d = abs(p[0] - x)
            if d < bd:
                best, bd = p, d
    if best is None:
        raise TransformationImpossible("Le bord ne passe pas a la position demandee.")
    return best
