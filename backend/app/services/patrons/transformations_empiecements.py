"""Lot 2 (suite) : empiecements (24/12/2026).

Un empiecement est une piece du haut (devant, dos) ou du bas (hanches) decoupee le long d'une ligne qui va du milieu (pliure) au
bord exterieur (emmanchure ou couture de cote) : « Empiecement devant » (ou dos) + « Devant » (ou « Dos »), ou, aux hanches,
« Jupe empiecement devant » + « Jupe devant » (idem au dos). Les deux morceaux se cousent le long de la ligne de decoupe (meme
longueur) ; la piece de base garde ses autres coutures (elles passent sur le morceau qui porte le bord).

Formes de la ligne : droit (horizontale), arrondi (creux au milieu en arc), en V (pointe au milieu), carre (marche carree autour du
milieu : bavette). Profondeur mesuree du haut de la piece (point d'epaule cote cou pour le haut, taille pour le bas) jusqu'a la
ligne, au bord exterieur ; `creux_cm` est la descente de plus au milieu (arrondi, V, carre).

Les fronces de l'empiecement (bas fronce) ne sont pas dans cette transformation : voir « Fronces ».
Valeurs en cm provisoires (a confirmer par la styliste).
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon

from . import transf_outils as to
from . import transformations as trf
from . import blocs
from .geometrie import Piece
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import _fmt, _remarque

HAUT = ("Devant", "Dos")
BAS = ("Jupe devant", "Jupe dos")
VARIANTES = ("droit", "arrondi", "v", "carre")
OU = ("devant", "dos", "devant_et_dos", "hanches")
PROFONDEUR_MIN_SOUS_ENCOLURE_CM = 2.0      # l'empiecement du devant doit descendre au moins de cela sous le bas de l'encolure
MARGE_PINCE_CM = 0.8                        # la ligne ne coupe pas une pince : elle passe au moins a cette distance
NOMS_FORMES = {"droit": "droit", "arrondi": "arrondi", "v": "en V", "carre": "carré"}


def _bases(b) -> str | None:
    ok = {"haut_ajuste", "haut_basque", "robe_ajustee", "robe_cloche", "ample", "jupe_ajustee"}
    if b.programme in ok:
        return None
    return (f"Cette transformation ne s'applique pas à « {b.label} » : il n'a pas de devant et de dos coupés au pli "
            "(ou son empiècement est déjà tracé : chemise, senator, kaba à empiècement).")


def _cibles(ctx, ou: str) -> list[str]:
    if ou == "hanches":
        noms = list(BAS)
        if any(to.trouver(ctx.pieces, n) is None for n in noms):
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe devant et dos coupés au pli : l'empiècement de hanches ne peut pas y être tracé. "
                                           "Choisir un empiècement du devant ou du dos.")
        return noms
    noms = {"devant": ["Devant"], "dos": ["Dos"], "devant_et_dos": ["Devant", "Dos"]}[ou]
    for n in noms:
        if to.trouver(ctx.pieces, n) is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de pièce « {n} » : l'empiècement ne peut pas y être tracé. "
                                           + ("Choisir « hanches »." if ctx.base.programme == "jupe_ajustee" else ""))
    if ctx.base.programme == "jupe_ajustee":
        raise TransformationImpossible(f"« {ctx.base.label} » est une jupe : l'empiècement se pose aux hanches (réglage « où » = hanches).")
    return noms


def _ligne_locale(variante: str, U: float, y_cote: float, creux: float, large_carre: float) -> np.ndarray:
    """Ligne de decoupe en coordonnees locales (u = distance a la pliure, y), de la pliure vers l'exterieur."""
    if variante == "droit":
        return np.array([[0.0, y_cote], [U, y_cote]])
    if variante == "v":
        return np.array([[0.0, y_cote - creux], [U, y_cote]])
    if variante == "arrondi":
        us = np.linspace(0.0, U, 30)
        return np.column_stack([us, y_cote - creux * np.cos(0.5 * math.pi * us / U) ** 1.0])
    # carre : bavette de largeur `large_carre` autour du milieu
    u1 = min(large_carre / 2.0, U - 2.0)
    return np.array([[0.0, y_cote - creux], [u1, y_cote - creux], [u1, y_cote], [U, y_cote]])


def _decouper(ctx, nom: str, variante: str, r: dict) -> dict:
    piece = to.trouver(ctx.pieces, nom)
    c = to.Cadre(piece)
    if c.pli is None:
        raise TransformationImpossible(f"« {nom} » n'est pas une pièce au pli : l'empiècement ne peut pas y être tracé.")
    p, creux = float(r["profondeur_cm"]), float(r["creux_cm"])
    if variante == "droit":
        creux = 0.0
    y_top = c.haut
    y_cote = y_top - p
    y_milieu = y_cote - creux
    hors_haut = nom in HAUT
    pli_haut = float(c.pli.pts[:, 1].max())
    pli_bas = float(c.pli.pts[:, 1].min())
    if y_milieu > pli_haut - (PROFONDEUR_MIN_SOUS_ENCOLURE_CM if hors_haut else 1.0):
        raise TransformationImpossible(
            f"L'empiècement ne peut pas être tracé sur « {nom} » : la ligne ({_fmt(round(y_top - y_milieu, 1))} cm sous le haut de la pièce au milieu) "
            f"passe à moins de {_fmt(PROFONDEUR_MIN_SOUS_ENCOLURE_CM)} cm du bas de l'encolure ({_fmt(round(y_top - pli_haut, 1))} cm sous le haut). "
            f"Descendre l'empiècement : au moins {_fmt(round(y_top - pli_haut + PROFONDEUR_MIN_SOUS_ENCOLURE_CM + creux, 1))} cm de profondeur.")
    if min(y_cote, y_milieu) < pli_bas + 3.0:
        raise TransformationImpossible(f"L'empiècement est trop profond pour « {nom} » : il doit rester au moins 3 cm de pièce sous la ligne (profondeur maximale "
                                       f"{_fmt(round(y_top - pli_bas - 3.0 - creux, 1))} cm).")
    try:
        x_cote = c.x_cote(y_cote)
    except TransformationImpossible:
        raise TransformationImpossible(f"« {nom} » ne descend pas assez bas pour un empiècement de {_fmt(p)} cm.")
    U = abs(x_cote - c.x_pli)
    if U < 6.0:
        raise TransformationImpossible(f"« {nom} » est trop étroit à cette hauteur ({_fmt(round(U, 1))} cm) pour un empiècement.")
    loc = _ligne_locale(variante, U, y_cote, creux, float(r["largeur_cm"]))
    ligne = np.column_stack([c.x_pli + c.sens * loc[:, 0], loc[:, 1]])
    # la ligne ne coupe pas une pince (les pinces restent entieres sur un des morceaux)
    for d in piece.pinces:
        zone = Polygon([d["a"], d["sommet"], d["b"]]).buffer(MARGE_PINCE_CM)
        if LineString(ligne).intersects(zone):
            raise TransformationImpossible(
                f"La ligne de l'empiècement coupe une pince de « {nom} » : la descendre sous la pointe de la pince, ou la remonter au-dessus. "
                "Les pinces restent entières sur un seul morceau.")
    ligne_prolongee = ligne
    ctx_nom_a, ctx_nom_b = "x", "y"
    try:
        a, b = to.scinder(piece, ligne_prolongee, ctx_nom_a, ctx_nom_b)
    except TransformationImpossible:
        raise TransformationImpossible(f"La ligne de l'empiècement ne traverse pas « {nom} » de part en part (elle sort par l'encolure ou l'emmanchure) : changer la profondeur ou le creux.")
    haut, bas = (a, b) if a.polygone().centroid.y > b.polygone().centroid.y else (b, a)
    if haut.polygone().area < 8.0 or bas.polygone().area < 8.0:
        raise TransformationImpossible(f"L'empiècement laisserait un morceau trop petit sur « {nom} » : changer la profondeur.")
    if nom in BAS:
        nom_haut = "Jupe empiècement " + nom.split(" ", 1)[1]
    else:
        nom_haut = f"Empiècement {nom.lower()}"
    haut.nom, bas.nom = nom_haut, nom
    haut.cle, bas.cle = piece.cle + "_empiecement", piece.cle
    haut.quantite = bas.quantite = piece.quantite
    haut.consigne = piece.consigne
    bas.consigne = piece.consigne
    haut.decalage = piece.decalage
    bas.decalage = piece.decalage + p
    # bords de la ligne de decoupe sur chaque morceau (geometrie : sur la ligne)
    L = LineString(ligne)

    def bords_de_coupe(q: Piece) -> list:
        return [e for e in q.aretes if e.role == "" and not e.lettre and e.longueur > 0.01 and max(L.distance(Point(q)) for q in e.pts) < 0.03]
    bh, bb = bords_de_coupe(haut), bords_de_coupe(bas)
    if not bh or not bb or abs(sum(e.longueur for e in bh) - sum(e.longueur for e in bb)) > 0.1:
        raise TransformationImpossible(f"L'empiècement n'a pas pu être découpé proprement sur « {nom} ».")
    i = ctx.pieces.index(piece)
    ctx.pieces[i:i + 1] = [haut, bas]
    to.remplacer_nom(ctx.coutures, nom, [haut.nom, bas.nom], ctx.pieces)
    blocs.couture(ctx.coutures, haut.nom, bh, bas.nom, bb, montage=True)
    lettre = ctx.coutures[-1]["lettre"]
    # reperes : milieu (pliure) et crans de la ligne
    m0 = loc[0]
    to.repere(haut, np.array([[c.x_pli + c.sens * 0.0, loc[0][1] + 0.0], [c.x_pli + c.sens * 1.5, loc[0][1]]]), "cran de milieu")
    to.repere(bas, np.array([[c.x_pli + c.sens * 0.0, loc[0][1] + 0.0], [c.x_pli + c.sens * 1.5, loc[0][1]]]), "cran de milieu")
    cote_x = c.x_pli + c.sens * (U - 0.0)
    to.repere(haut, np.array([[cote_x, y_cote], [cote_x - c.sens * 1.5, y_cote]]), "cran de côté")
    to.repere(bas, np.array([[cote_x, y_cote], [cote_x - c.sens * 1.5, y_cote]]), "cran de côté")
    long = round(sum(e.longueur for e in bh), 1)
    return {"nom": nom, "haut": haut.nom, "lettre": lettre, "longueur": long, "profondeur": p, "creux": creux, "U": U}


def pose_empiecement(ctx, variante: str, r: dict) -> None:
    ou = r["ou"]
    if any(x.nom.startswith("Empiècement") or x.nom.startswith("Jupe empiècement") for x in ctx.pieces):
        raise TransformationImpossible(f"« {ctx.base.label} » a déjà un empiècement : une seule ligne d'empiècement par pièce.")
    noms = _cibles(ctx, ou)
    for n in noms:
        if any(x.nom.startswith(("Col", "Pied de col")) for x in ctx.pieces) and n in HAUT:
            raise TransformationImpossible(f"« {ctx.base.label} » a déjà un col sur l'encolure : l'empiècement du devant et du dos recoupe son montage.")
    infos = [_decouper(ctx, n, variante, r) for n in noms]
    txt = []
    for i in infos:
        txt.append(f"« {i['haut']} » + « {i['nom']} » : couture {i['lettre']}, {_fmt(i['longueur'])} cm")
    forme = NOMS_FORMES[variante]
    creux = infos[0]["creux"]
    ou_txt = {"devant": "du devant", "dos": "du dos", "devant_et_dos": "du devant et du dos", "hanches": "des hanches (jupe devant et dos)"}[ou]
    _remarque(ctx, f"Empiècement {forme} {ou_txt} : {_fmt(round(infos[0]['profondeur'], 1))} cm de profondeur au bord extérieur"
                   + (f", {_fmt(round(creux, 1))} cm de plus au milieu" if creux else "") + ". "
                   + " ; ".join(txt) + ". Les deux morceaux se cousent bord à bord (mêmes longueurs, crans de milieu et de côté à faire correspondre) ; "
                   "les autres coutures du patron de base ne changent pas. Valeurs provisoires, à confirmer par la styliste.")


def _reglages() -> tuple:
    return (
        Reglage("ou", "Où : devant, dos, devant et dos, ou aux hanches (jupe)", "devant_et_dos", "", choix=OU, provisoire=False),
        Reglage("profondeur_cm", "Profondeur de l'empiècement au bord extérieur, mesurée depuis le haut de la pièce (point d'épaule côté cou ; taille pour les hanches)",
                18.0, "cm", 6.0, 40.0, sources=("moteur Sur-MeZur : empiècement du dos de la chemise (10 cm sous l'épaule) et du kaba à empiècement (29 cm)",), provisoire=True),
        Reglage("creux_cm", "Arrondi, V, carré : descente en plus au milieu (nul pour le droit)", 5.0, "cm", 0.0, 20.0, sources=(), provisoire=True),
        Reglage("largeur_cm", "Carré : largeur de la bavette au milieu (en tout)", 18.0, "cm", 8.0, 40.0, sources=(), provisoire=True),
    )


def _enregistrer() -> None:
    trf.enregistrer(Transformation(
        "empiecement", "Empiècement", 2, 17, VARIANTES, _reglages(), pose_empiecement, _bases,
        sources=("méthode classique : empiècement = pièce découpée le long d'une ligne du milieu au bord, recoudre bord à bord",
                 "moteur Sur-MeZur (blocs.empiecement : empiècement dos de chemise et de senator)")))
    for autre, raison in (("col", "le col se coud sur l'encolure entière : choisir l'un ou l'autre"),
                          ("benitier", "le col bénitier retrace l'encolure du devant et du dos entiers"),
                          ("decoupe_princesse", "les deux découpes se croisent sur le devant et le dos"),
                          ("decoupe_verticale", "les deux découpes se croisent sur le devant et le dos"),
                          ("decoupe_horizontale", "les deux découpes horizontales se superposent : régler l'empiècement ou la découpe"),
                          ("manche_raglan", "la manche raglan prend l'emmanchure et l'épaule du devant et du dos"),
                          ("manche_kimono", "la manche kimono réunit l'épaule, l'emmanchure et la manche"),
                          ("bustier", "le bustier coupe le haut du devant et du dos"),
                          ("pince_poitrine", "la pince de poitrine déplacée peut croiser la ligne de l'empiècement : choisir l'un ou l'autre")):
        trf.incompatible("empiecement", autre, raison)


_enregistrer()
