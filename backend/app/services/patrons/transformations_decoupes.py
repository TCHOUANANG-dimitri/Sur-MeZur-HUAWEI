"""Lot 1, suite : decoupes (princesse depuis l'epaule ou l'emmanchure, droite verticale, horizontale).

Une decoupe coupe une piece en deux le long d'une ligne ; chaque morceau recoit le nom de la piece + sa place
(« Devant centre », « Devant cote », « Devant haut »...). Les pinces que la ligne rencontre sont absorbees par la decoupe
(princesse) ; sinon la decoupe est refusee avec une phrase qui dit quoi changer.
"""

from __future__ import annotations

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union

from . import blocs
from . import transf_outils as to
from . import transformations as trf
from .geometrie import Piece
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import HAUTS_AVEC_DEVANT, BAS, _fmt, _pince_poitrine, _pivoter_pince, _remarque

TOL = 1e-3


# --- Outils ---------------------------------------------------------------------------


def _coin(d: dict) -> Polygon:
    return Polygon([d["a"], d["sommet"], d["b"]])


def _sur_lignes(e, lignes: list[LineString]) -> bool:
    """Le bord est neuf (sans lettre) et repose entierement sur les lignes de decoupe (un bord peut en suivre plusieurs
    a la suite : jambe de pince, trait, jambe de pince de taille)."""
    if e.lettre or e.role in ("pli", "corde"):
        return False
    u = unary_union(lignes)
    return all(u.distance(Point(p)) < TOL for p in e.pts)


def _decouper(poly: Polygon, retirer: list[Polygon], trait: np.ndarray) -> list[Polygon]:
    """Retire les coins de pince puis coupe le long du trait : rend les morceaux."""
    coupe = poly
    for w in retirer:
        coupe = coupe.difference(w)
    if coupe.geom_type != "Polygon":
        coupe = max(coupe.geoms, key=lambda g: g.area)
    noeuds = unary_union([coupe.exterior, LineString(trait)])
    zone = coupe.buffer(1e-6)
    faces = [g for g in polygonize(noeuds) if g.area > 0.5 and zone.contains(g.representative_point())]
    return faces


def _poser_morceaux(ctx, host: Piece, morceaux: list[Polygon], noms: tuple[str, str], cles: tuple[str, str], tri, lignes: list[LineString],
                    sommets: list[np.ndarray], a_la_pliure: bool) -> tuple[Piece, Piece, str]:
    """Remplace `host` par deux pieces, les coud l'une a l'autre le long des lignes de decoupe."""
    if len(morceaux) != 2:
        raise TransformationImpossible(f"La decoupe n'a pas separe « {host.nom} » en deux morceaux : changer la position de la decoupe.")
    morceaux.sort(key=tri)
    p1 = to._piece_de(morceaux[0], host, noms[0], cles[0])
    p2 = to._piece_de(morceaux[1], host, noms[1], cles[1])
    for p in (p1, p2):
        p.pinces = [d for d in p.pinces if all(np.linalg.norm(np.asarray(d["sommet"]) - s) > 0.05 for s in sommets)]
        p.quantite, p.consigne = host.quantite, host.consigne
    if a_la_pliure:           # la piece etait montree en moitie, au pli : le morceau du centre reste au pli, l'autre est coupe en double
        p2.quantite, p2.consigne = 2, "Couper 2 (en vis-à-vis)"
    i = next(k for k, x in enumerate(ctx.pieces) if x is host)
    ctx.pieces[i:i + 1] = [p1, p2]
    to.remplacer_nom(ctx.coutures, host.nom, [p1.nom, p2.nom], ctx.pieces)
    e1 = [e for e in p1.aretes if _sur_lignes(e, lignes)]
    e2 = [e for e in p2.aretes if _sur_lignes(e, lignes)]
    if not e1 or not e2:
        raise TransformationImpossible("Bords de decoupe introuvables apres la coupe.")
    lettre = blocs.couture(ctx.coutures, p1.nom, e1, p2.nom, e2)
    return p1, p2, lettre


def _au_pli(host: Piece) -> bool:
    return any(e.role == "pli" for e in host.aretes)


def _centre_d_abord(host: Piece):
    """Cle de tri : le morceau le plus pres du milieu devant (pliure, repere « milieu devant »), a defaut le plus loin
    de la couture de cote exterieure, d'abord."""
    c = to.Cadre(host)
    if c.x_mil is not None:
        ref = c.x_mil
    else:
        ymil = (c.haut + c.bas) / 2
        g, d = c.largeur_a(ymil)
        ext = c.x_exterieur(ymil)
        ref = g if abs(ext - d) <= abs(ext - g) else d
    return lambda g: abs(g.centroid.x - ref)


def _repere_pointe(p: Piece, pt: np.ndarray, texte: str) -> None:
    """Petit trait qui part de la pointe et entre dans la piece (le repere ne sort pas du contour)."""
    c = np.asarray(p.polygone().centroid.coords[0])
    u = (c - pt) / max(np.linalg.norm(c - pt), 1e-9)
    to.repere(p, np.array([pt + u * 0.4, pt + u * 2.2]), texte)


# --- Princesse --------------------------------------------------------------------------


def _dart_taille(host: Piece, haut_y: float, apex: np.ndarray | None):
    """La pince de taille (corde plutot horizontale, vers le bas de la piece) la plus proche de la pointe de poitrine."""
    cand = [d for d in host.pinces if abs((d["b"] - d["a"])[0]) >= abs((d["b"] - d["a"])[1])]
    if apex is not None:
        cand = [d for d in cand if d["sommet"][1] < apex[1] - 0.5]
        return min(cand, key=lambda d: abs(d["sommet"][0] - apex[0]), default=None)
    return None


def _princesse_devant(ctx, host: Piece, variante: str, r: dict) -> None:
    if not [d for d in host.pinces if abs((d["b"] - d["a"])[0]) >= abs((d["b"] - d["a"])[1])]:
        enc = to.encoches_de_taille(host)
        if enc:
            raise TransformationImpossible(to.texte_encoche(host, enc[0]) + " : une princesse n'y serait pas fiable "
                                           "(voir la découpe verticale ou la découpe horizontale).")
    c0 = to.Cadre(host)
    nd = _pivoter_pince(ctx, host, "epaule" if variante == "epaule" else "emmanchure",
                        {"retrait_cm": 0.0, "position": r["position"], "hauteur_cm": 0.0})
    apex = np.asarray(nd["sommet"], dtype=float)
    d2 = _dart_taille(host, c0.haut, apex)
    c = to.Cadre(host)
    retirer = [_coin(nd)]
    lignes = [LineString([nd["a"], apex]), LineString([nd["b"], apex])]
    sommets = [apex]
    if d2 is not None:
        t = np.asarray(d2["sommet"], dtype=float)
        retirer.append(_coin(d2))
        trait = np.array([apex, t])
        lignes += [LineString(trait), LineString([d2["a"], t]), LineString([d2["b"], t])]
        sommets.append(t)
        arrivee = "à la pince de taille"
    else:
        trait = np.array([apex, [apex[0], c.bas - 1.0]])
        lignes.append(LineString(trait))
        arrivee = "jusqu'au bas de la pièce (il n'y a pas de pince de taille : le cintrage n'est pas ajouté)"
    if not LineString(trait).within(host.polygone().buffer(1e-3)) and d2 is not None:
        raise TransformationImpossible("La ligne de princesse sort de la pièce : changer la position de la découpe.")
    morceaux = _decouper(host.polygone(), retirer, trait)
    pli = _au_pli(host)
    p1, p2, lettre = _poser_morceaux(ctx, host, morceaux, (host.nom + " centre", host.nom + " côté"),
                                     (host.cle + "_centre", host.cle + "_cote"), _centre_d_abord(host), lignes, sommets, pli)
    for p in (p1, p2):
        _repere_pointe(p, apex, "pointe de poitrine")
    ou = "l'épaule" if variante == "epaule" else "l'emmanchure"
    _remarque(ctx, f"La pièce « {host.nom} » de la base est remplacée par « {p1.nom} » et « {p2.nom} ». Découpe princesse depuis {ou} (couture {lettre}) : la pince de poitrine est déplacée à {ou}, puis la ligne "
                   f"descend de la pointe de poitrine {arrivee}. Le devant est coupé en deux le long de cette ligne et chaque pince devient une ouverture de la couture. "
                   f"« {p1.nom} » {'se coupe au pli' if pli else 'se coupe 1 fois'} ; « {p2.nom} » se coupe 2 fois (une par côté). "
                   "Coudre en commençant par la pointe de poitrine, couper les valeurs de couture dans les courbes pour qu'elles se couchent. "
                   "Les pinces de poitrine et de taille de cette pièce n'existent plus : elles sont dans la couture. Position de la découpe provisoire.")


def _princesse_dos(ctx, host: Piece, r: dict) -> None:
    c = to.Cadre(host)
    darts = [d for d in host.pinces if abs((d["b"] - d["a"])[0]) >= abs((d["b"] - d["a"])[1])]
    if not darts:
        enc = to.encoches_de_taille(host)
        if enc:
            raise TransformationImpossible(to.texte_encoche(host, enc[0]) + " : pas de princesse dans le dos (voir la découpe verticale).")
        raise TransformationImpossible(f"« {host.nom} » n'a pas de pince de taille : pas de princesse dans le dos (voir la découpe verticale).")
    epaule = [e for e in host.aretes if e.lettre and e.pts[:, 1].mean() > c.haut - 8 and e.role != "pli" and not e.courbe]
    if not epaule:
        raise TransformationImpossible("Couture d'épaule introuvable dans le dos.")
    e = max(epaule, key=lambda x: x.pts[:, 1].mean())
    xs = (e.pts[0, 0], e.pts[-1, 0])
    d = min(darts, key=lambda d: min(abs(d["sommet"][0] - xs[0]), abs(d["sommet"][0] - xs[1])) if not min(xs) <= d["sommet"][0] <= max(xs)
            else 0.0)
    t = np.asarray(d["sommet"], dtype=float)
    u = (t[0] - xs[0]) / (xs[1] - xs[0]) if abs(xs[1] - xs[0]) > 1e-6 else 0.5
    u = min(max(u, 0.2), 0.8)
    P = e.pts[0] + u * (e.pts[-1] - e.pts[0])
    trait = np.array([P, t])
    if not LineString(trait).within(host.polygone().buffer(1e-3)):
        raise TransformationImpossible("La ligne de princesse du dos sort de la pièce : pas de découpe princesse possible avec cette pince.")
    lignes = [LineString(trait), LineString([d["a"], t]), LineString([d["b"], t])]
    morceaux = _decouper(host.polygone(), [_coin(d)], trait)
    pli = _au_pli(host)
    p1, p2, lettre = _poser_morceaux(ctx, host, morceaux, (host.nom + " centre", host.nom + " côté"),
                                     (host.cle + "_centre", host.cle + "_cote"), _centre_d_abord(host), lignes, [t], pli)
    _remarque(ctx, f"La pièce « {host.nom} » de la base est remplacée par « {p1.nom} » et « {p2.nom} ». Découpe princesse dans le dos (couture {lettre}) : de l'épaule à la pince de taille, qui devient la couture. "
                   f"« {p1.nom} » {'se coupe au pli' if pli else 'se coupe 1 fois'} ; « {p2.nom} » se coupe 2 fois. "
                   "L'autre pince de taille du dos reste sur le morceau du centre.")


def pose_princesse(ctx, variante: str, r: dict) -> None:
    host = to.trouver(ctx.pieces, "Devant")
    if host is None:
        raise TransformationImpossible(f"Pas de devant sur « {ctx.base.label} ».")
    piece = r["piece"]
    if _pince_poitrine(host) is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de pince de poitrine à absorber dans la découpe princesse.")
    if piece in ("devant", "devant_et_dos"):
        _princesse_devant(ctx, host, variante, r)
    if piece in ("dos", "devant_et_dos"):
        dos = to.trouver(ctx.pieces, "Dos")
        if dos is None:
            raise TransformationImpossible(f"Pas de dos sur « {ctx.base.label} ».")
        _princesse_dos(ctx, dos, r)


# --- Verticale et horizontale ---------------------------------------------------------------


def _hote(ctx, variante: str) -> Piece:
    noms = {"devant": ("Devant", "Jupe devant", "Pantalon devant"), "dos": ("Dos", "Jupe dos", "Pantalon dos")}
    if variante not in noms:
        raise TransformationImpossible(f"Variante de découpe inconnue : {variante}.")
    host = to.trouver(ctx.pieces, *noms[variante])
    if host is None:
        raise TransformationImpossible(f"Pas de pièce « {variante} » sur « {ctx.base.label} ».")
    return host


def _coins_croises(host: Piece, ligne: LineString) -> list[dict]:
    return [d for d in host.pinces if ligne.distance(_coin(d)) < 0.15]


def _coupe_nette(ctx, host: Piece, ligne: LineString, noms, cles, tri) -> tuple[Piece, Piece, str]:
    p = host.polygone()
    pts = np.asarray(ligne.coords)
    morceaux = _decouper(p, [], pts)
    return _poser_morceaux(ctx, host, morceaux, noms, cles, tri, [LineString(pts)], [], _au_pli(host))


def pose_verticale(ctx, variante: str, r: dict) -> None:
    host = _hote(ctx, variante)
    c = to.Cadre(host)
    ymil = (c.haut + c.bas) / 2
    g, d = c.largeur_a(ymil)
    if c.x_mil is not None:           # pliure ou milieu devant repere : on part de la
        ref, sens = c.x_mil, c.sens
    else:                             # sinon : du bord interieur vers la couture exterieure
        ext = c.x_exterieur(ymil)
        ref, sens = (g, 1.0) if abs(ext - d) <= abs(ext - g) else (d, -1.0)
    largeur = (d - ref) if sens > 0 else (ref - g)
    if largeur < 5:
        raise TransformationImpossible(f"« {host.nom} » est trop étroite pour une découpe verticale.")
    essais = [r["position"]] if r["position"] >= 0 else [0.5, 0.4, 0.6, 0.3, 0.7, 0.25, 0.75]
    for pos in essais:
        x = ref + sens * pos * largeur
        ligne = LineString([(x, c.haut + 1.0), (x, c.bas - 1.0)])
        if not _coins_croises(host, ligne):
            break
    else:
        raise TransformationImpossible(f"La découpe verticale rencontre une pince de « {host.nom} » : "
                                       "utiliser la découpe princesse (elle absorbe la pince) ou déplacer la découpe avec « position ».")
    p1, p2, lettre = _coupe_nette(ctx, host, ligne, (host.nom + " centre", host.nom + " côté"), (host.cle + "_centre", host.cle + "_cote"),
                                  _centre_d_abord(host))
    pli = _au_pli(host)
    _remarque(ctx, f"La pièce « {host.nom} » de la base est remplacée par « {p1.nom} » et « {p2.nom} ». Découpe verticale à {_fmt(round(100 * pos))} % de la largeur, depuis le milieu (couture {lettre}) : « {p1.nom} » "
                   f"{'se coupe au pli' if pli else 'se coupe 1 fois'}, « {p2.nom} » se coupe 2 fois (une par côté). "
                   "Les valeurs de couture sont ajoutées sur les deux bords de la découpe. Position provisoire.")


def pose_horizontale(ctx, variante: str, r: dict) -> None:
    host = _hote(ctx, variante)
    c = to.Cadre(host)
    haut_piece = c.haut - c.bas
    if r["hauteur_cm"] >= 0:
        cands = [c.haut - r["hauteur_cm"]]
    else:
        # automatique : sous la poitrine (haut), vers les hanches (bas), a la position libre la plus proche
        if ctx.base.programme in BAS:
            vise = c.haut - 18.0                       # empiècement de hanches : ~18 cm sous la taille (provisoire)
        else:
            pp = _pince_poitrine(host)
            vise = (float(pp["sommet"][1]) - 6.0) if pp is not None else c.haut - 0.6 * haut_piece   # ~6 cm sous la pointe de poitrine
        cands = [vise + k * 0.5 for k in range(0, 120)] + [vise - k * 0.5 for k in range(1, 120)]
        cands.sort(key=lambda y: abs(y - vise))
        cands = [y for y in cands if c.bas + 6 < y < c.haut - 6]
    y = None
    for yy in cands:
        ligne = LineString([(c.xmin - 1, yy), (c.xmax + 1, yy)])
        if not _coins_croises(host, ligne):
            y = yy
            break
    if y is None:
        raise TransformationImpossible(f"La découpe horizontale rencontre une pince de « {host.nom} » à toute hauteur possible : "
                                       "choisir la hauteur avec « hauteur_cm » ou utiliser la découpe princesse." if r["hauteur_cm"] < 0 else
                                       f"La découpe horizontale à {_fmt(r['hauteur_cm'])} cm du haut passe sur une pince de « {host.nom} » : "
                                       "la placer au-dessus ou au-dessous de la pince, ou utiliser la découpe princesse.")
    if r["hauteur_cm"] >= 0 and not (c.bas + 3 < y < c.haut - 3):
        raise TransformationImpossible(f"La découpe horizontale à {_fmt(r['hauteur_cm'])} cm du haut sort de « {host.nom} ».")
    ligne = LineString([(c.xmin - 1, y), (c.xmax + 1, y)])
    if _coins_croises(host, ligne):
        raise TransformationImpossible(f"La découpe horizontale à {_fmt(r['hauteur_cm'])} cm du haut passe sur une pince de « {host.nom} » : "
                                       "la descendre sous la pointe de la pince.")
    haut_nom, bas_nom = host.nom + " haut", host.nom + " bas"
    p1, p2, lettre = _coupe_nette(ctx, host, ligne, (haut_nom, bas_nom), (host.cle + "_haut", host.cle + "_bas"),
                                  lambda g: -g.centroid.y)
    # chaque morceau garde la quantite et la pliure de la piece d'origine
    for p in (p1, p2):
        p.quantite, p.consigne = host.quantite, host.consigne
    _remarque(ctx, f"La pièce « {host.nom} » de la base est remplacée par « {haut_nom} » et « {bas_nom} ». Découpe horizontale à {_fmt(round(c.haut - y, 1))} cm du haut de « {host.nom} » (couture {lettre}) : "
                   f"« {haut_nom} » et « {bas_nom} » se coupent comme la pièce d'origine. Position provisoire (à placer avec la styliste).")


# --- Enregistrement -----------------------------------------------------------------------------

_AVEC_PINCE = trf.seulement(programmes={"haut_ajuste", "haut_basque", "robe_ajustee", "robe_cloche"},
                            pourquoi="il n'a pas de pince de poitrine à absorber dans une découpe princesse")
_AVEC_DEVANT = trf.seulement(programmes=BAS | HAUTS_AVEC_DEVANT, pourquoi="il n'a pas de devant ni de dos à couper")


def _enregistrer() -> None:
    trf.enregistrer(Transformation(
        "decoupe_princesse", "Découpe princesse", 1, 20, ("epaule", "emmanchure"), (
            Reglage("position", "Position du départ sur l'épaule ou l'emmanchure (0 = côté du cou ou du corps, 1 = bout)", 0.45, "", 0.15, 0.85,
                    sources=(), provisoire=True),
            Reglage("piece", "Pièces coupées", "devant_et_dos", "", choix=("devant", "dos", "devant_et_dos"), provisoire=False)),
        pose_princesse, _AVEC_PINCE,
        sources=("méthode classique : pince de poitrine déplacée au départ de la découpe, puis ouverte en deux",)))
    trf.enregistrer(Transformation(
        "decoupe_verticale", "Découpe droite verticale", 1, 21, ("devant", "dos"), (
            Reglage("position", "Position depuis le milieu (0 à 1 de la demi-largeur, -1 : automatique, hors des pinces)", -1.0, "", -1.0, 0.9,
                    sources=(), provisoire=True),),
        pose_verticale, _AVEC_DEVANT, sources=("usage courant (panneaux)",)))
    trf.enregistrer(Transformation(
        "decoupe_horizontale", "Découpe horizontale", 1, 22, ("devant", "dos"), (
            Reglage("hauteur_cm", "Distance depuis le haut de la pièce (-1 : automatique, hors des pinces)", -1.0, "cm", -1.0, 80.0,
                    sources=(), provisoire=True),),
        pose_horizontale, _AVEC_DEVANT, sources=("usage courant (empiècements, coutures sous la poitrine ou aux hanches)",)))
    trf.incompatible("decoupe_princesse", "pince_poitrine", "la découpe princesse déplace elle-même la pince de poitrine")
    trf.incompatible("decoupe_princesse", "poche_poitrine", "la poche de poitrine se pose sur un devant en une seule pièce")


_enregistrer()
