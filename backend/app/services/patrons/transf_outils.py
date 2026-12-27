"""Outils communs aux transformations : reperage sur une piece, decoupe d'une piece le long d'une ligne,
retrait d'une partie, mise a jour des coutures. Tout travaille sur la ligne de COUTURE (cm, y vers le haut) ;
les marges sont ajoutees apres (marges.appliquer_marges).
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import split as shp_split

from . import blocs
from .geometrie import Arete, Piece, ligne_de_coupe
from .transformations import TransformationImpossible

BAS_DE_CORPS = {"jupe_ajustee", "jupe_cloche", "pantalon"}


# --- Reperage -------------------------------------------------------------------


def trouver(pieces: list[Piece], *noms: str) -> Piece | None:
    for n in noms:
        p = next((x for x in pieces if x.nom == n), None)
        if p is not None:
            return p
    return None


def hote_devant(ctx, bas: bool = True) -> Piece:
    """Piece de devant qui recoit une poche : jupe ou pantalon pour un bas, sinon le devant du haut."""
    noms = ("Jupe devant", "Pantalon devant", "Devant") if bas else ("Devant",)
    p = trouver(ctx.pieces, *noms)
    if p is None:
        raise TransformationImpossible(f"Aucune piece de devant sur « {ctx.base.label} » pour poser cette transformation.")
    return p


class Cadre:
    """Repere d'une piece : pliure ou non, sens vers l'exterieur, haut, bas, couture de cote."""

    def __init__(self, p: Piece):
        self.p = p
        self.a = p.anneau()
        self.xmin, self.xmax = float(self.a[:, 0].min()), float(self.a[:, 0].max())
        self.haut, self.bas = float(self.a[:, 1].max()), float(self.a[:, 1].min())
        pli = next((e for e in p.aretes if e.role == "pli"), None)
        self.pli = pli
        self.x_pli = float(pli.pts[:, 0].mean()) if pli is not None else None
        # milieu devant : la pliure, ou le repere « milieu devant » d'une piece ouverte (chemise, veste)
        self.x_mil = self.x_pli
        if self.x_mil is None:
            for pts, t in p.reperes:
                if t.startswith("milieu devant"):
                    self.x_mil = float(np.asarray(pts)[:, 0].mean())
                    break
        if self.x_mil is not None:
            self.sens = 1.0 if (self.x_mil - self.xmin) <= (self.xmax - self.x_mil) else -1.0
        else:
            self.sens = 1.0
        self.poly = p.polygone()
        if self.x_mil is None:
            e = self.arete_de_cote()
            if e is not None:
                self.sens = 1.0 if float(e.pts[:, 0].mean()) > float(self.a[:, 0].mean()) else -1.0

    def largeur_a(self, y: float) -> tuple[float, float]:
        ligne = LineString([(self.xmin - 5, y), (self.xmax + 5, y)])
        inter = self.poly.intersection(ligne)
        xs = [q[0] for g in getattr(inter, "geoms", [inter]) for q in g.coords]
        if not xs:
            raise TransformationImpossible(f"« {self.p.nom} » : rien a la hauteur demandee ({y:.1f} cm).")
        return min(xs), max(xs)

    def x_cote(self, y: float) -> float:
        """x de la couture de cote a la hauteur y (cote oppose a la pliure ; pantalon : cote exterieur)."""
        g, d = self.largeur_a(y)
        if self.pli is None:
            return self.x_exterieur(y)
        return d if self.sens > 0 else g

    def x_exterieur(self, y: float) -> float:
        g, d = self.largeur_a(y)
        e = self.arete_de_cote()
        if e is None:
            return d
        return d if abs(e.pts[:, 0].mean() - d) <= abs(e.pts[:, 0].mean() - g) else g

    def arete_de_cote(self) -> Arete | None:
        """Bord de la couture de cote : le plus long bord presque vertical qui touche le bas de la piece
        (hors pliure), le plus eloigne de la pliure."""
        cand = []
        for e in self.p.aretes:
            if e.role == "pli":
                continue
            dy = abs(e.pts[-1, 1] - e.pts[0, 1])
            if e.longueur < 3 or dy < 0.6 * e.longueur:
                continue
            if min(e.pts[0, 1], e.pts[-1, 1]) > self.bas + 1.5:
                continue
            cand.append(e)
        if not cand:
            return None
        if self.pli is not None:
            return max(cand, key=lambda e: self.sens * (e.pts[:, 0].mean() - self.x_pli))
        return max(cand, key=lambda e: e.longueur)

    def est_haut_a_droite(self) -> bool:
        return self.sens > 0

    def demi_largeur(self, y: float) -> float:
        """Distance entre la pliure (ou le bord) et la couture de cote a la hauteur y."""
        g, d = self.largeur_a(y)
        return d - g


def repere(p: Piece, pts, texte: str) -> None:
    p.reperes.append((np.asarray(pts, dtype=float), texte))


def rectangle_repere(p: Piece, x0: float, y0: float, x1: float, y1: float, texte: str) -> None:
    repere(p, [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]], texte)


# --- Pieces simples --------------------------------------------------------------


def contour_arrondi(l: float, h: float, r_bas: float = 2.5, r_haut: float = 0.0, n: int = 8) -> list[Arete]:
    """Rectangle l x h, origine en bas a gauche, coins du bas arrondis (rayon r_bas), sens direct."""
    r_bas = min(r_bas, l / 2, h / 2)
    t = np.linspace(0, math.pi / 2, n)
    cg = np.column_stack([r_bas - r_bas * np.cos(t), r_bas - r_bas * np.sin(t)])      # (0, r) -> (r, 0)
    cd = np.column_stack([l - r_bas + r_bas * np.sin(t), r_bas - r_bas * np.cos(t)])  # (l-r, 0) -> (l, r)
    if r_bas <= 0.01:
        return [blocs.droite((0, 0), (l, 0)), blocs.droite((l, 0), (l, h)), blocs.droite((l, h), (0, h)),
                blocs.droite((0, h), (0, 0))]
    return [blocs.courbe(cg), blocs.droite((r_bas, 0), (l - r_bas, 0)), blocs.courbe(cd), blocs.droite((l, r_bas), (l, h)),
            blocs.droite((l, h), (0, h)), blocs.droite((0, h), (0, r_bas))]


def polygone_en_piece(cle: str, nom: str, pts, quantite: int = 1, consigne: str | None = None,
                      courbes: bool = False) -> Piece:
    """Piece dont le contour est la liste de points donnee (sens direct), tous bords droits."""
    pts = np.asarray(pts, dtype=float)
    poly = Polygon(pts)
    if not poly.exterior.is_ccw:
        pts = pts[::-1]
    n = len(pts)
    aretes = [blocs.droite(pts[i], pts[(i + 1) % n]) for i in range(n)]
    return blocs.piece_depuis(cle, nom, aretes, quantite, consigne or f"Couper {quantite}")


# --- Decoupe et retrait ------------------------------------------------------------


def _distance(m: np.ndarray, lignes: list[LineString]) -> list[float]:
    pt = Point(m)
    return [l.distance(pt) for l in lignes]


def reconstruire(poly: Polygon, origine: Piece, tol: float = 2e-3) -> list[Arete]:
    """Aretes du polygone `poly` : un segment du contour qui repose sur un bord de `origine` en herite
    (pliure, lettre, valeur de couture, nom) ; les autres forment de nouveaux bords (a lettrer)."""
    anneau = np.asarray(poly.exterior.coords)[:-1]
    if not poly.exterior.is_ccw:
        anneau = anneau[::-1]
    # points alignes inutiles
    n = len(anneau)
    lignes = [LineString(e.pts) for e in origine.aretes]
    ident = []
    for i in range(n):
        a, b = anneau[i], anneau[(i + 1) % n]
        d = _distance((a + b) / 2, lignes)
        k = int(np.argmin(d))
        ident.append(k if d[k] < tol else -1)
    debut = next((i for i in range(n) if ident[i] != ident[i - 1]), 0)
    groupes: list[tuple[int, list[int]]] = []
    for j in range(n):
        i = (debut + j) % n
        if groupes and groupes[-1][0] == ident[i] and not (ident[i] == -1 and False):
            groupes[-1][1].append(i)
        else:
            groupes.append((ident[i], [i]))
    aretes = []
    for k, segs in groupes:
        pts = [anneau[segs[0]]] + [anneau[(i + 1) % n] for i in segs]
        pts = np.array(pts)
        if k >= 0:
            e = origine.aretes[k]
            aretes.append(Arete(pts, e.courbe and len(pts) > 2, e.src, e.role, e.lettre, e.marge, e.nom_bord))
        else:
            for morceau in _couper_aux_angles(pts):
                droit = len(morceau) == 2 or float(np.max(np.abs(np.cross(morceau[-1] - morceau[0], morceau - morceau[0])))) < 0.02 * max(
                    np.linalg.norm(morceau[-1] - morceau[0]), 1.0)
                aretes.append(Arete(morceau, not droit, None, "", "", 1.0, "couture"))
    return aretes


def _couper_aux_angles(pts: np.ndarray, seuil_deg: float = 35.0) -> list[np.ndarray]:
    """Un nouveau bord qui change de direction d'un coup (coin) est en realite plusieurs bords : on le coupe aux coins."""
    if len(pts) < 3:
        return [pts]
    d = np.diff(pts, axis=0)
    n = np.linalg.norm(d, axis=1)
    cuts = []
    for i in range(1, len(pts) - 1):
        if n[i - 1] < 1e-9 or n[i] < 1e-9:
            continue
        cosv = float(d[i - 1] @ d[i] / (n[i - 1] * n[i]))
        if math.degrees(math.acos(max(-1.0, min(1.0, cosv)))) > seuil_deg:
            cuts.append(i)
    out, debut = [], 0
    for i in cuts:
        out.append(pts[debut:i + 1])
        debut = i
    out.append(pts[debut:])
    return out


def _reperes_dans(poly: Polygon, reperes) -> list:
    """Reperes de l'ancienne piece qui tombent sur la nouvelle ; une ligne qui deborde est coupee au contour."""
    out = []
    zone = poly.buffer(0.05)
    for r, t in reperes:
        r = np.asarray(r, dtype=float)
        if len(r) < 2 or not zone.contains(Point(r.mean(axis=0))) and not zone.intersects(LineString(r)):
            continue
        if zone.contains(LineString(r)):
            out.append((r, t))
            continue
        inter = zone.intersection(LineString(r))
        morceaux = [g for g in getattr(inter, "geoms", [inter]) if g.geom_type == "LineString" and g.length > 0.5]
        if morceaux:
            out.append((np.asarray(max(morceaux, key=lambda g: g.length).coords), t))
    return out


def _piece_de(poly: Polygon, origine: Piece, nom: str, cle: str) -> Piece:
    p = Piece(cle, nom, reconstruire(poly, origine), origine.quantite, origine.consigne)
    p.droit_fil = origine.droit_fil
    p.decalage = origine.decalage
    p.pinces = [{**d} for d in origine.pinces if poly.buffer(0.05).contains(Point(d["sommet"]))]
    p.reperes = _reperes_dans(poly, origine.reperes)
    p.coupe = ligne_de_coupe(p, 1.0)
    return p


def prolonger(ligne: np.ndarray, d: float = 3.0) -> np.ndarray:
    """Prolonge les deux bouts d'une ligne de `d` cm (pour qu'elle traverse bien le contour)."""
    l = np.asarray(ligne, dtype=float)
    u0 = (l[0] - l[1]) / max(np.linalg.norm(l[0] - l[1]), 1e-9)
    u1 = (l[-1] - l[-2]) / max(np.linalg.norm(l[-1] - l[-2]), 1e-9)
    return np.vstack([l[0] + u0 * d, l, l[-1] + u1 * d])


def scinder(piece: Piece, ligne, nom_a: str, nom_b: str) -> tuple[Piece, Piece]:
    """Coupe `piece` le long de `ligne` (points, traversant le contour de part en part). Rend (A, B) ; le bord
    de coupe de chaque morceau est un nouveau bord sans lettre. A est le morceau le plus proche de la pliure
    (ou, sans pliure, le plus a gauche)."""
    poly = piece.polygone()
    if not poly.is_valid:
        poly = poly.buffer(0)
    morceaux = shp_split(poly, LineString(prolonger(ligne)))
    polys = [g for g in morceaux.geoms if g.area > 0.2]
    if len(polys) != 2:
        raise TransformationImpossible(f"La ligne de decoupe ne traverse pas « {piece.nom} » de part en part.")
    pli = next((e for e in piece.aretes if e.role == "pli"), None)
    cx = (lambda g: g.centroid.x)
    if pli is not None:
        x0 = float(pli.pts[:, 0].mean())
        polys.sort(key=lambda g: abs(cx(g) - x0))
    else:
        polys.sort(key=cx)
    a = _piece_de(polys[0], piece, nom_a, piece.cle + "_a")
    b = _piece_de(polys[1], piece, nom_b, piece.cle + "_b")
    return a, b


def retirer(piece: Piece, region: Polygon) -> tuple[Piece, Polygon]:
    """Retire `region` de `piece` (la region doit toucher le contour) : rend la piece amputee (meme nom) et la
    partie vraiment retiree."""
    poly = piece.polygone()
    reste = poly.difference(region)
    if reste.geom_type != "Polygon":
        reste = max(reste.geoms, key=lambda g: g.area)
    retiree = poly.intersection(region)
    if retiree.geom_type != "Polygon":
        retiree = max(retiree.geoms, key=lambda g: g.area)
    p = _piece_de(reste, piece, piece.nom, piece.cle)
    p.quantite, p.consigne, p.miroirs = piece.quantite, piece.consigne, piece.miroirs
    return p, retiree


# --- Coutures --------------------------------------------------------------------


def longueur_lettre(pieces: list[Piece], noms: list[str], lettre: str) -> float:
    return round(sum(e.longueur for p in pieces if p.nom in noms for e in p.aretes if e.lettre == lettre), 1)


def remplacer_nom(coutures: list[dict], ancien: str, nouveaux: list[str], pieces: list[Piece]) -> None:
    """Une piece est devenue plusieurs : chaque couture qui la visait vise maintenant celles des nouvelles qui
    portent sa lettre, longueur recalculee (« A + B »)."""
    for c in coutures:
        for cle, lg in (("piece_1", "longueur_1"), ("piece_2", "longueur_2")):
            noms = c[cle].split(" + ")
            if ancien not in noms:
                continue
            porteurs = [n for n in nouveaux if any(e.lettre == c["lettre"] for p in pieces if p.nom == n for e in p.aretes)]
            noms = [n for n in noms if n != ancien] + porteurs
            c[cle] = " + ".join(noms)
            c[lg] = longueur_lettre(pieces, noms, c["lettre"])


def coudre_nouveau_bord(coutures: list[dict], p1: str, aretes1: list[Arete], p2: str, aretes2: list[Arete],
                        montage: bool = False) -> str:
    return blocs.couture(coutures, p1, aretes1, p2, aretes2, montage=montage)


def recalculer(pieces: list[Piece], coutures: list[dict]) -> None:
    """Relit toutes les longueurs de couture a partir des bords lettres (noms joints par « + »)."""
    for c in coutures:
        for cle, lg in (("piece_1", "longueur_1"), ("piece_2", "longueur_2")):
            noms = c[cle].split(" + ")
            c[lg] = longueur_lettre(pieces, noms, c["lettre"])
        if c["piece_1"] == c["piece_2"]:
            c["longueur_1"] = c["longueur_2"] = round(c["longueur_1"] / 2, 1)


def couper_arete(piece: Piece, arete: Arete, y: float) -> tuple[Arete, Arete]:
    """Coupe un bord en deux a la hauteur y (le bord doit traverser y une fois). Rend (partie du dessus, partie du dessous).
    Les deux gardent lettre, role et valeur de couture ; l'appelant change ce qu'il veut."""
    pts = arete.pts
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        if (a[1] - y) * (b[1] - y) <= 0 and a[1] != b[1]:
            t = (y - a[1]) / (b[1] - a[1])
            m = a + t * (b - a)
            m[1] = y
            p1 = np.vstack([pts[:i + 1], m])
            p2 = np.vstack([m, pts[i + 1:]])
            break
    else:
        raise TransformationImpossible(f"Le bord de « {piece.nom} » ne passe pas a la hauteur {y:.1f} cm.")
    e1 = Arete(p1, arete.courbe, arete.src, arete.role, arete.lettre, arete.marge, arete.nom_bord)
    e2 = Arete(p2, arete.courbe, arete.src, arete.role, arete.lettre, arete.marge, arete.nom_bord)
    i = next(k for k, x in enumerate(piece.aretes) if x is arete)
    piece.aretes[i:i + 1] = [e1, e2]
    haut, bas = (e1, e2) if e1.pts[0][1] > e2.pts[-1][1] else (e2, e1)
    return haut, bas


# --- Defauts de la base que les transformations doivent reconnaitre ---------------------------------


def encoches_de_taille(piece: Piece, angle_max: float = 150.0, hauteur_max_cm: float = 4.0) -> list[dict]:
    """V ouverts au bas de la piece que le moteur n'a PAS reconnus comme des pinces (le reperage des pinces n'accepte que
    les V de moins de 40 degres) : sur un corps dont la poitrine est tres basse (pointe de poitrine presque a la taille),
    la pince de taille GarmentCode est tres courte et tres ouverte et reste dessinee en encoche dans le contour.
    Rend, pour chaque encoche, {a, sommet, b, largeur, profondeur, angle}. Ne modifie rien."""
    out = []
    aretes = piece.aretes
    if len(aretes) < 4:
        return out
    bas = float(piece.anneau()[:, 1].min())
    for i, a in enumerate(aretes):
        b = aretes[(i + 1) % len(aretes)]
        if a.courbe or b.courbe or a.role or b.role:
            continue
        A, T, B = a.pts[0], a.pts[-1], b.pts[-1]
        la, lb = a.longueur, b.longueur
        if min(la, lb) < 1.0 or abs(la - lb) / max(la, lb) > 0.2:
            continue
        if not np.cross(T - A, B - T) < 0:
            continue                                        # pointe vers l'exterieur : ce n'est pas un creux
        angle = math.degrees(math.acos(float(np.clip(np.dot(A - T, B - T) / (la * lb), -1, 1))))
        if not 40.0 <= angle <= angle_max:
            continue
        if max(A[1], B[1]) - bas > hauteur_max_cm:
            continue                                        # pas au bas de la piece
        out.append({"a": A.copy(), "sommet": T.copy(), "b": B.copy(), "largeur": float(np.linalg.norm(B - A)),
                    "profondeur": float(np.linalg.norm(T - (A + B) / 2)), "angle": angle})
    return out


def texte_encoche(piece: Piece, e: dict) -> str:
    f = lambda v: f"{v:.1f}".replace(".", ",")  # noqa: E731
    return (f"« {piece.nom} » : sur ce corps, la pince de taille est tracée par le patron de base en encoche ouverte "
            f"({f(e['largeur'])} cm de large pour {f(e['profondeur'])} cm de profondeur, angle de {e['angle']:.0f}°) et non en vraie pince "
            "(la pointe de poitrine est presque à la hauteur de la taille)")


def fusionner_eclats(piece: Piece) -> int:
    """Deux bords consecutifs de meme lettre (un petit bout de couture, 0,3 cm, laisse par le moteur) deviennent un seul bord.
    Le trace ne change pas (memes points). Rend le nombre de fusions."""
    n = 0
    i = 0
    while i < len(piece.aretes) - 1:
        a, b = piece.aretes[i], piece.aretes[i + 1]
        if a.lettre and a.lettre == b.lettre and a.role == b.role and np.linalg.norm(a.pts[-1] - b.pts[0]) < 0.05:
            piece.aretes[i:i + 2] = [Arete(np.vstack([a.pts, b.pts[1:]]), a.courbe or b.courbe, a.src, a.role, a.lettre, a.marge, a.nom_bord)]
            n += 1
        else:
            i += 1
    return n
