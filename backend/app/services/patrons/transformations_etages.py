"""Lot 2 (fin) : jupe et robe à étages (25/12/2026), 2 à 4 étages.

L'étage 1 est le haut de la jupe ajustée (elle reste nommée « Jupe devant / dos ») ; les étages suivants sont des rectangles froncés
(`transformations_volants.bandes_froncees`, la même construction que le volant en cascade). La longueur totale ne change pas.
Source : eP-vR4zwQnI (jupe à étages : rectangles, largeur = étage du dessus × 1,5 ; hauteurs 25, 36, 46 cm, croissantes ;
+ ourlet en bas), B_classiques/SYNTHESE_jupe_evasee_cloche.md. Le kaba à étages a sa base propre. Valeurs provisoires.
"""

from __future__ import annotations

from . import transf_outils as to
from . import transformations as trf
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import _fmt, _remarque
from .transformations_volants import AMPLEUR_TOTALE_MAX, ETAGE_MIN_CM, JUPES, _couper_bas, bandes_froncees

POIDS = (1.0, 1.4, 1.8, 2.2)        # hauteurs automatiques, croissantes comme 25 / 36 / 46 cm
HAUT_MIN_CM = 16.0                  # l'etage 1 (ajuste) doit contenir les pinces de taille


def _bases(b) -> str | None:
    if b.programme in ("jupe_ajustee", "robe_ajustee"):
        return None
    return (f"Cette transformation ne s'applique pas à « {b.label} » : les étages se posent sur une jupe ou une robe droite "
            "(le kaba à étages existe comme modèle).")


def pose_etages(ctx, variante: str, r: dict) -> None:
    n = int(r["nombre"])
    for nom in JUPES:
        if to.trouver(ctx.pieces, nom) is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe devant et dos : étages impossibles.")
    if any(p.nom.startswith(("Volant", "Étage", "Godet")) for p in ctx.pieces):
        raise TransformationImpossible("La jupe a déjà des volants, des étages ou des godets.")
    c = to.Cadre(to.trouver(ctx.pieces, JUPES[0]))
    longueur = c.haut - c.bas
    # etage 1 : sa part, sans descendre sous le minimum des pinces (+ 2 cm) ; le reste est partage entre les etages du bas
    haut_auto = max(longueur * POIDS[0] / sum(POIDS[:n]), HAUT_MIN_CM + 2.0)
    auto = [haut_auto] + [(longueur - haut_auto) * POIDS[k] / sum(POIDS[1:n]) for k in range(1, n)]
    demandees = [float(r[f"hauteur_{k}_cm"]) for k in range(2, n + 1)]
    basses = [h if h > 0 else auto[k] for k, h in enumerate(demandees, start=1)]
    h1 = longueur - sum(basses)
    for k, h in enumerate(basses, start=2):
        if h < ETAGE_MIN_CM:
            raise TransformationImpossible(f"Étage {k} de {_fmt(round(h, 1))} cm : trop bas (minimum {_fmt(ETAGE_MIN_CM)} cm).")
    if h1 < HAUT_MIN_CM:
        raise TransformationImpossible(f"Les étages du bas ({_fmt(round(sum(basses), 1))} cm) ne laissent que {_fmt(round(max(h1, 0), 1))} cm à l'étage 1 "
                                       f"(minimum {_fmt(HAUT_MIN_CM)} cm, pour les pinces). Réduire les hauteurs ou le nombre d'étages.")
    ampleurs = [float(r[f"ampleur_{k}"]) for k in range(2, n + 1)]
    cumul = 1.0
    for a in ampleurs:
        cumul *= a
    if cumul > AMPLEUR_TOTALE_MAX:
        raise TransformationImpossible(f"Ampleur cumulée de {_fmt(round(cumul, 1))} fois le bord de la jupe (maximum {_fmt(AMPLEUR_TOTALE_MAX)}) : réduire l'ampleur.")
    total_bas = sum(basses)
    coupes = [_couper_bas(ctx, nom, total_bas) for nom in JUPES]
    for piece, _e in coupes:
        y_cut = float(piece.anneau()[:, 1].min())
        if any(float(d["sommet"][1]) < y_cut + 0.5 for d in piece.pinces):
            raise TransformationImpossible("La première coupe d'étage traverse une pince : allonger l'étage 1.")
    W = {cote: float(e.longueur) for cote, (_p, e) in zip(("devant", "dos"), coupes)}
    hanches = float(ctx.corps["hips"])
    if 2.0 * (W["devant"] + W["dos"]) * ampleurs[0] < hanches:
        raise TransformationImpossible("L'étage 2 ne passerait pas les hanches : augmenter son ampleur ou allonger l'étage 1.")
    longs = bandes_froncees(ctx, coupes, basses, ampleurs, lambda k, cote: (f"etage_{k + 1}_{cote}", f"Étage {k + 1} {cote}"), "")
    to.recalculer(ctx.pieces, ctx.coutures)
    detail = " ; ".join(f"étage {k + 2} : {_fmt(round(h, 1))} cm de haut, ampleur × {_fmt(a)}, {_fmt(round(longs['devant'][k], 1))} cm (devant) et "
                        f"{_fmt(round(longs['dos'][k], 1))} cm (dos) à plat" for k, (h, a) in enumerate(zip(basses, ampleurs)))
    _remarque(ctx, f"Jupe à {n} étages : la longueur totale ne change pas. Étage 1 (haut de la jupe ajustée) : {_fmt(round(h1, 1))} cm ; {detail} "
                   "(demi-pièces au pli ; si une bande dépasse la laize, la raccorder). Chaque étage a deux fils de fronce et se coud au bas de l'étage du dessus : "
                   "coudre d'abord les côtés de chaque étage, puis assembler de haut en bas, ourler le dernier. Valeurs provisoires, à confirmer par la styliste.")


def _reglages() -> tuple:
    regl = [Reglage("nombre", "Nombre d'étages (étage du haut compris)", 3, "", 2, 4, sources=("eP-vR4zwQnI (3 étages)",), provisoire=True)]
    for k in range(2, 5):
        regl.append(Reglage(f"hauteur_{k}_cm", f"Hauteur de l'étage {k} (0 = automatique)", 0.0, "cm", 0.0, 70.0, sources=("eP-vR4zwQnI",), provisoire=True))
        regl.append(Reglage(f"ampleur_{k}", f"Ampleur de l'étage {k} par rapport à celui du dessus", 1.5, "x", 1.1, 3.0,
                            sources=("eP-vR4zwQnI (× 1,5)",), provisoire=True))
    return tuple(regl)


def _enregistrer() -> None:
    trf.enregistrer(Transformation("etages", "Jupe à étages", 2, 55, ("fronces",), _reglages(), pose_etages, _bases,
                                   sources=("eP-vR4zwQnI (jupe à étages froncés)",)))
    for autre, raison in (("volant", "les étages remplacent déjà le bas de la jupe"),
                          ("sirene", "la sirène remplace le bas de la jupe par son propre volant"),
                          ("godets", "les godets descendent jusqu'à l'ourlet que les étages remplacent"),
                          ("trainee", "la traîne se pose sur le bas de la jupe"),
                          ("asymetrie", "l'ourlet asymétrique et les étages se posent sur le même bas de jupe"),
                          ("plis_couture", "les plis de couture descendent jusqu'à l'ourlet que les étages remplacent"),
                          ("jupe_drapee", "les plis du drapé descendent jusqu'à l'ourlet que les étages remplacent"),
                          ("fente", "la fente se pose sur le bas de la jupe que les étages remplacent"),
                          ("surjupe", "la surjupe se pose sur le bas de la jupe : choisir l'une ou l'autre"),
                          ("portefeuille", "le croisement du devant et les étages se gênent"),
                          ("plis_taille", "les plis à la taille élargissent aussi le bord où se coud l'étage 2")):
        trf.incompatible("etages", autre, raison)


_enregistrer()
