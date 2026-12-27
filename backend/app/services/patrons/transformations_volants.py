"""Lot 2 (suite) : volants (24/12/2026).

Volant du BAS d'une jupe ou d'une robe ajustee : la jupe est raccourcie de la hauteur du volant (la longueur totale ne change pas)
et le volant se coud sur le nouveau bord du bas.

- droit froncé : bande rectangulaire, `ampleur` fois plus longue que le bord de la jupe, ourlet fin en bas, froncée en haut ;
- cercle : couronne de cercle entier (rayon interieur = tour du bord / 2 pi) : pas de fronces, tombe en ondes ;
- demi-cercle : demi-couronne (rayon interieur = tour du bord / pi) : moins d'ampleur.

Pas encore faits : volant a l'encolure, a l'emmanchure, en cascade (voir TRANSFORMATIONS.md). Le volant de manche existe deja
(transformation « manche », variante « volant »). Valeurs en cm provisoires (a confirmer par la styliste).
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import box

from . import blocs
from . import transf_outils as to
from . import transformations as trf
from .geometrie import Arete
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import _fmt, _remarque
from .transformations_lot3 import _piece_secteur

JUPES = ("Jupe devant", "Jupe dos")
RESTE_MIN_CM = 12.0         # il doit rester au moins cette hauteur de jupe au-dessus du volant
VARIANTES = ("droit_fronce", "cercle", "demi_cercle", "cascade")
NOMS = {"droit_fronce": "droit froncé", "cercle": "en cercle", "demi_cercle": "en demi-cercle", "cascade": "en cascade (étages froncés)"}
ETAGE_MIN_CM = 5.0          # hauteur minimale d'un étage de la cascade
AMPLEUR_TOTALE_MAX = 8.0    # ampleur cumulée maximale (dernier étage / bord de la jupe)


def _bases(b) -> str | None:
    if b.programme in ("jupe_ajustee", "robe_ajustee"):
        return None
    return (f"Cette transformation ne s'applique pas à « {b.label} » : le volant du bas se coud sur une jupe ou une robe ajustée "
            "coupée au pli (la jupe cloche et les modèles à étages ont déjà leur propre bas).")


def _couper_bas(ctx, nom: str, h: float):
    piece = to.trouver(ctx.pieces, nom)
    if piece is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de « {nom} » : le volant du bas ne peut pas y être posé.")
    c = to.Cadre(piece)
    if c.pli is None:
        raise TransformationImpossible(f"« {nom} » n'est pas coupée au pli : volant impossible.")
    y_cut = c.bas + h
    if c.haut - y_cut < RESTE_MIN_CM:
        raise TransformationImpossible(
            f"Le volant de {_fmt(h)} cm ne tient pas : il ne resterait que {_fmt(round(max(c.haut - y_cut, 0.0), 1))} cm de « {nom} » au-dessus "
            f"(minimum {_fmt(RESTE_MIN_CM)} cm). Réduire la hauteur du volant (maximum {_fmt(round(c.haut - c.bas - RESTE_MIN_CM, 1))} cm).")
    # le bas de la jupe doit etre horizontal pour qu'un volant s'y raccorde
    bas = [e for e in piece.aretes if not e.lettre and e.role == "" and abs(float(e.pts[:, 1].mean()) - c.bas) < 0.6 and float(np.ptp(e.pts[:, 1])) < 0.6]
    if not bas:
        raise TransformationImpossible(f"Le bas de « {nom} » n'est pas droit (ourlet courbe) : volant impossible sur ce modèle.")
    reste, _ = to.retirer(piece, box(c.xmin - 10, c.bas - 10, c.xmax + 10, y_cut))
    i = next(k for k, x in enumerate(ctx.pieces) if x is piece)
    ctx.pieces[i] = reste
    nouveaux = [e for e in reste.aretes if not e.lettre and e.role == "" and float(np.ptp(e.pts[:, 1])) < 0.05
                and abs(float(e.pts[:, 1].mean()) - y_cut) < 0.05]
    if not nouveaux:
        raise TransformationImpossible(f"Le nouveau bord de « {nom} » n'a pas pu être reconnu après la coupe.")
    e = max(nouveaux, key=lambda x: x.longueur)
    return reste, e


def bandes_froncees(ctx, coupes, hauteurs, ampleurs, nommer, role_bas: str) -> dict:
    """Rectangles froncés empilés sous le bord coupé de la jupe (volant en cascade, jupe à étages). `coupes` : [(pièce, bord)] devant
    puis dos ; `nommer(k, cote)` rend (clé, nom) du rang k (à partir de 1) ; `role_bas` : rôle de l'ourlet du dernier rang.
    Rend les longueurs à plat par côté."""
    n = len(hauteurs)
    dernier, longs = {"devant": [], "dos": []}, {"devant": [], "dos": []}
    for cote, (amont, e_amont) in zip(("devant", "dos"), coupes):
        L = L_amont = float(e_amont.longueur)
        for k in range(1, n + 1):
            L = L * ampleurs[k - 1]
            hk = hauteurs[k - 1]
            cle, nom = nommer(k, cote)
            bas = blocs.droite((0, 0), (L, 0), role=role_bas if k == n else "")
            v = blocs.piece_depuis(cle, nom, [bas, blocs.droite((L, 0), (L, hk)), blocs.droite((L, hk), (0, hk)),
                                   blocs.droite((0, hk), (0, 0), role="pli")], 1, "Couper 1 au pli (le pli est le milieu devant, ou le milieu dos)")
            to.repere(v, np.array([[1.5, 1.5], [1.5, hk - 1.5]]), "droit-fil (parallèle à la pliure)")
            to.repere(v, np.array([[L * 0.12, hk - 1.5], [L - L * 0.12, hk - 1.5]]),
                      f"froncer jusqu'à {_fmt(round(L_amont, 1))} cm ({'longueur du bord de la jupe' if k == 1 else 'bas de l’étage précédent'})")
            to.repere(v, np.array([[0.4, hk + 0.2], [0.4, hk - 2.0]]), "début des fronces")
            to.repere(v, np.array([[L, hk + 0.2], [L, hk - 2.0]]), "fin des fronces")
            ctx.pieces.append(v)
            lettre = blocs.couture(ctx.coutures, amont.nom, [e_amont], v.nom, [v.aretes[2]], montage=True, longueur_2=L)
            for cc in ctx.coutures:
                if cc["lettre"] == lettre:
                    cc["longueur_1"], cc["longueur_2"] = round(L_amont, 1), round(L, 1)
                    cc["froncee"] = True
            dernier[cote].append(v)
            longs[cote].append(L)
            amont, L_amont, e_amont = v, L, v.aretes[0]
    for kf, kd in zip(dernier["devant"], dernier["dos"]):
        blocs.couture(ctx.coutures, kf.nom, [kf.aretes[1]], kd.nom, [kd.aretes[1]])
    return longs


def pose_volant(ctx, variante: str, r: dict, jupes: tuple = JUPES) -> None:   # jupes : (devant, dos) ; le kaba passe ses deux pieces
    h = float(r["hauteur_cm"])
    for nom in jupes:
        if to.trouver(ctx.pieces, nom) is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe devant et dos : volant du bas impossible.")
    if any(p.nom.startswith(("Volant", "Godet de volant")) for p in ctx.pieces):
        raise TransformationImpossible("Un volant est déjà posé au bas de la jupe.")
    pf, ef = _couper_bas(ctx, jupes[0], h)
    pb, eb = _couper_bas(ctx, jupes[1], h)
    Wf, Wb = float(ef.longueur), float(eb.longueur)
    L_ampl = float(r["ampleur"])
    if variante == "cascade":
        n = int(r["etages"])
        hk = h / n
        if hk < ETAGE_MIN_CM:
            raise TransformationImpossible(f"{n} étages sur {_fmt(h)} cm de volant donnent des étages de {_fmt(round(hk, 1))} cm : trop bas "
                                           f"(minimum {_fmt(ETAGE_MIN_CM)} cm). Réduire le nombre d'étages ou augmenter la hauteur totale.")
        if L_ampl ** n > AMPLEUR_TOTALE_MAX:
            raise TransformationImpossible(f"{n} étages froncés chacun {_fmt(L_ampl)} fois donnent une ampleur cumulée de {_fmt(round(L_ampl ** n, 1))} fois le bord "
                                           f"de la jupe (maximum {_fmt(AMPLEUR_TOTALE_MAX)}) : réduire l'ampleur ou le nombre d'étages.")
        bandes_froncees(ctx, [(pf, ef), (pb, eb)], [hk] * n, [L_ampl] * n,
                        lambda k, cote: (f"volant_{k}_{cote}", f"Volant {k} {cote}"), "ourlet_fin")
        forme = (f"{n} étages droits de {_fmt(round(hk, 1))} cm de haut chacun, chaque étage froncé {_fmt(L_ampl)} fois sur le bas de l'étage du dessus "
                 f"(le premier sur le bord de la jupe) ; le dernier étage mesure {_fmt(round(Wf * L_ampl ** n, 1))} cm de long au devant et "
                 f"{_fmt(round(Wb * L_ampl ** n, 1))} cm au dos (ampleur cumulée × {_fmt(round(L_ampl ** n, 1))})")
        etape = ("coudre les côtés des étages, ourler fin (1 cm) le dernier, froncer chaque étage sur le bas du précédent en commençant par le haut, "
                 "régler les fronces sur les crans de milieu et de côté")
    elif variante == "droit_fronce":
        vols = []
        for nom, cle, W, e_dep, jupe in (("Volant devant", "volant_devant", Wf, ef, pf), ("Volant dos", "volant_dos", Wb, eb, pb)):
            L = W * L_ampl
            v = blocs.piece_depuis(cle, nom, [
                blocs.droite((0, 0), (L, 0), role="ourlet_fin"), blocs.droite((L, 0), (L, h)), blocs.droite((L, h), (0, h)),
                blocs.droite((0, h), (0, 0), role="pli")], 1, "Couper 1 au pli (le pli est le milieu devant, ou le milieu dos)")
            to.repere(v, np.array([[1.5, 1.5], [1.5, h - 1.5]]), "droit-fil (parallèle à la pliure)")
            to.repere(v, np.array([[L * 0.12, h - 2.0], [L - L * 0.12, h - 2.0]]), f"froncer jusqu'à {_fmt(round(W, 1))} cm (longueur du bord de la jupe)")
            ctx.pieces.append(v)
            lettre = blocs.couture(ctx.coutures, jupe.nom, [e_dep], v.nom, [v.aretes[2]], montage=True, longueur_2=L)
            for cc in ctx.coutures:
                if cc["lettre"] == lettre:
                    cc["longueur_1"], cc["longueur_2"] = round(W, 1), round(L, 1)
                    cc["froncee"] = True
            vols.append(v)
        blocs.couture(ctx.coutures, vols[0].nom, [vols[0].aretes[1]], vols[1].nom, [vols[1].aretes[1]])
        forme = (f"bande droite de {_fmt(h)} cm de haut, {_fmt(round(Wf * L_ampl, 1))} cm de long au devant (ampleur × {_fmt(L_ampl)}) et "
                 f"{_fmt(round(Wb * L_ampl, 1))} cm au dos, froncée sur le bord de la jupe ({_fmt(round(Wf, 1))} cm au devant, {_fmt(round(Wb, 1))} cm au dos)")
        etape = "coudre les côtés des deux volants, ourler fin (1 cm), froncer le haut, régler les fronces sur la jupe (crans de milieu et de côté) et piquer"
    else:
        T = 2.0 * (Wf + Wb)
        angle = 2.0 * math.pi if variante == "cercle" else math.pi
        R = T / angle
        vs = []
        for nom, cle, W, e_dep, jupe in (("Volant devant", "volant_devant", Wf, ef, pf), ("Volant dos", "volant_dos", Wb, eb, pb)):
            v, es = _piece_secteur(cle, nom, R, h, 0.0, W / R, 1, "Couper 1 au pli", pli=True)
            to.repere(v, np.array([[1.5, -R - 2.0], [1.5, -R - h + 2.0]]), "droit-fil (parallèle à la pliure)")
            v.meta_volant.update({"cote": "dos" if nom.endswith("dos") else "devant", "theta": W / R})
            ctx.pieces.append(v)
            blocs.couture(ctx.coutures, jupe.nom, [e_dep], v.nom, [es["in"]], montage=True)
            vs.append((v, es))
        blocs.couture(ctx.coutures, vs[0][0].nom, [vs[0][1]["c1"]], vs[1][0].nom, [vs[1][1]["c1"]])
        forme = (f"{'couronne de cercle entier' if variante == 'cercle' else 'demi-couronne'} de {_fmt(h)} cm de haut, rayon intérieur {_fmt(round(R, 1))} cm "
                 f"(tour du bord de la jupe {_fmt(round(T, 1))} cm), sans fronces")
        etape = ("coudre les côtés des deux volants, coudre le volant sur la jupe (bord intérieur, crans de milieu et de côté), puis laisser reposer 24 h "
                 "suspendu avant d'ourler fin (1 cm) : le biais du cercle s'allonge")
    to.recalculer(ctx.pieces, ctx.coutures)
    _remarque(ctx, f"Volant du bas {NOMS[variante]} : la jupe est raccourcie de {_fmt(h)} cm (la longueur totale ne change pas) ; volant : {forme}. À faire : {etape}. "
                   "Valeurs provisoires (hauteur et ampleur), à confirmer par la styliste.")


def _reglages() -> tuple:
    return (
        Reglage("hauteur_cm", "Hauteur du volant fini (coupée sur la jupe : la longueur totale ne change pas)", 18.0, "cm", 8.0, 60.0,
                sources=(), provisoire=True),
        Reglage("ampleur", "Droit froncé : longueur de la bande par rapport au bord de la jupe", 2.0, "x", 1.3, 3.5,
                sources=("moteur Sur-MeZur : fronces de 1,5 à 2,5 fois (kaba à empiècement froncé) ; manche volant 1,8 (transformation manche)",), provisoire=True),
        Reglage("etages", "Cascade : nombre d'étages (la hauteur du volant est partagée entre eux)", 2, "", 2, 5, sources=(), provisoire=True),
    )


def _enregistrer() -> None:
    trf.enregistrer(Transformation(
        "volant", "Volant du bas", 2, 56, VARIANTES, _reglages(), pose_volant, _bases,
        sources=("méthode classique : volant droit froncé (bande plus longue que le bord) ou en cercle (couronne dont le rayon intérieur donne la longueur du bord)",
                 "moteur Sur-MeZur (transformations_lot3 : volant de sirène, couronne de cercle ; manche volant)")))
    for autre, raison in (("sirene", "la sirène remplace le bas de la jupe par son propre volant"),
                          ("godets", "les godets se posent dans les coutures de côté jusqu'à l'ourlet"),
                          ("trainee", "la traîne se pose sur le bas de la jupe"),
                          ("asymetrie", "l'ourlet asymétrique et le volant se posent sur le même bas de jupe"),
                          ("plis_couture", "les plis dans la couture de côté descendent jusqu'à l'ourlet que le volant remplace"),
                          ("jupe_drapee", "les plis du drapé descendent jusqu'à l'ourlet que le volant remplace"),
                          ("fente", "la fente et le volant se posent sur le bas de la jupe : choisir l'un ou l'autre"),
                          ("surjupe", "la surjupe se pose sur le bas de la jupe : choisir l'un ou l'autre"),
                          ("portefeuille", "le croisement du devant et le volant se gênent")):
        trf.incompatible("volant", autre, raison)


_enregistrer()
