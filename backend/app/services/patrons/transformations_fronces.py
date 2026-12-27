"""Lot 2 (fin) : fronces (25/12/2026).

Variantes :
- « taille » : la jupe (jupe ou robe ajustée) est élargie à la pliure, les pinces de taille deviennent de l'ampleur ; la couture de
  taille finie (ceinture ou corsage) ne change pas ;
- « empiecement » : sous un empiècement demandé avec la transformation « Empiècement », le bas est élargi à la pliure ;
- « encolure » : haut ajusté ou kaba, élargi à la pliure, l'encolure froncée est reprise dans un biais à sa longueur d'origine ;
- « coulisse », « elastique » : jupe seulement ; la ceinture est remplacée par une coulisse (bande pliée en deux), la taille de la
  jupe est au moins aussi large que les hanches pour passer.
La pince de poitrine transformée en fronces existe déjà (transformation « pince_poitrine », variante « fronces »).

Règles et sources (Marketing/recherche/patrons/videos_tailleurs) :
- l'ampleur s'ajoute au milieu (à la pliure), droit jusqu'au bas : jJRxKtXhf6k@06:49, vDEwx9Xq9jk@08:14 (A_africains/SYNTHESE_kaba.md) ;
- deux fils de fronce, sans repasser : D0bVWiP1_vU@10:42, _2jkfq9GLcs@15:59 et @17:33 ;
- coulisse : passage = largeur de l'élastique + 1 cm (8Ofqs1L_3fk@11:00 ; jJRxKtXhf6k@09:54 et @11:28) ; jupe à élastique : eP-vR4zwQnI.
Ampleurs, longueur du cordon et longueur de l'élastique de taille (tour de taille - 2 cm : AUCUNE source lue pour la taille) :
provisoires, à confirmer par la styliste.
"""

from __future__ import annotations

import numpy as np

from . import blocs
from . import transf_outils as to
from . import transformations as trf
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import _fmt, _remarque

VARIANTES = ("taille", "empiecement", "encolure", "coulisse", "elastique")
AMPLEUR_ENCOLURE_MAX = 2.0
ELASTIQUE_EN_MOINS_CM = 2.0      # élastique coupé à tour de taille - 2 cm (+ 2 cm de recouvrement), provisoire
CORDON_EN_PLUS_CM = 80.0         # longueur du cordon = tour de taille + 80 cm, provisoire


def _bases(b) -> str | None:
    if b.programme in ("jupe_ajustee", "robe_ajustee", "haut_ajuste", "ample"):
        return None
    return (f"Cette transformation ne s'applique pas à « {b.label} » : les fronces sont tracées sur la jupe droite, la robe droite, "
            "le haut ajusté et le kaba.")


def _elargir(piece, ajout: float):
    """Élargit à la pliure. Rend (bord neuf du haut, bord neuf du bas)."""
    avant = {id(e) for e in piece.aretes}
    pli0 = next((e for e in piece.aretes if e.role == "pli"), None)
    x0 = float(pli0.pts[:, 0].mean()) if pli0 is not None else None
    blocs._elargir_au_pli(piece, ajout)
    pli1 = next((e for e in piece.aretes if e.role == "pli"), None)
    if x0 is not None and pli1 is not None:      # le cran de milieu suit la nouvelle pliure
        dx = float(pli1.pts[:, 0].mean()) - x0
        piece.reperes = [(np.asarray(r, dtype=float) + [dx, 0.0] if t.startswith("cran de milieu") else r, t) for r, t in piece.reperes]
    neufs = [e for e in piece.aretes if id(e) not in avant and e.role != "pli"]
    if len(neufs) != 2:
        raise TransformationImpossible(f"« {piece.nom} » n'est pas coupée au pli : fronces impossibles.")
    neufs.sort(key=lambda e: float(e.pts[:, 1].mean()))
    return neufs[1], neufs[0]


def _reperes_fronces(piece, bords: list) -> None:
    """Deux crans : début (milieu, côté pliure) et fin (côté) de la zone à froncer."""
    pli = next(e for e in piece.aretes if e.role == "pli")
    x_pli = float(pli.pts[:, 0].mean())
    pts = np.vstack([b.pts for b in bords])
    dist = np.abs(pts[:, 0] - x_pli)
    for q, texte in ((pts[int(np.argmin(dist))], "début des fronces"), (pts[int(np.argmax(dist))], "fin des fronces")):
        x = float(q[0]) + (0.0 if abs(q[0] - x_pli) > 0.05 else (0.4 if float(piece.anneau()[:, 0].mean()) > x_pli else -0.4))
        to.repere(piece, np.array([[x, float(q[1]) + 0.2], [x, float(q[1]) - 2.0]]), texte)


def _coutures_de_taille(ctx, jupe: str) -> list[dict]:
    out = []
    for c in ctx.coutures:
        noms = {c["piece_1"], c["piece_2"]}
        if jupe in noms and any(n in ("Devant", "Dos") or n.startswith("Ceinture") for n in noms - {jupe}):
            out.append(c)
    return out


def _taille_jupe(ctx, nom: str, ampleur: float, mini_hanches: bool):
    """Élargit « nom » à la pliure pour froncer la taille. Rend (pièce, bords de taille, fini, à plat, couture de taille)."""
    piece = to.trouver(ctx.pieces, nom)
    if piece is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe devant et dos : fronces à la taille impossibles.")
    c = to.Cadre(piece)
    if c.pli is None:
        raise TransformationImpossible(f"« {nom} » n'est pas coupée au pli : fronces à la taille impossibles.")
    coutures = _coutures_de_taille(ctx, nom)
    if len(coutures) != 1:
        raise TransformationImpossible(f"Couture de taille introuvable sur « {nom} » : fronces impossibles.")
    cout = coutures[0]
    lettre = cout["lettre"]
    fini = sum(e.longueur for e in piece.aretes if e.lettre == lettre)
    cordes = [e for e in piece.aretes if e.role == "corde" and float(e.pts[:, 1].mean()) > c.haut - 1.0]
    a_plat = fini + sum(e.longueur for e in cordes)
    cible = fini * ampleur
    if mini_hanches:
        y_h = c.haut - float(ctx.corps["hips_line"])
        cible = max(cible, c.demi_largeur(max(y_h, c.bas + 0.5)))
    ajout = cible - a_plat
    if ajout < 0.5:
        raise TransformationImpossible(
            f"Fronces à la taille : une ampleur de {_fmt(ampleur)} ne donne pas plus de tissu que les pinces de « {nom} » "
            f"(déjà {_fmt(round(a_plat / fini, 2))} fois la taille finie) : choisir une ampleur d'au moins {_fmt(round(a_plat / fini + 0.1, 1))}.")
    for e in cordes:
        e.role, e.lettre = "", lettre
    piece.pinces = [d for d in piece.pinces if float(d["a"][1]) < c.haut - 1.0]
    haut, _bas = _elargir(piece, ajout)
    haut.lettre = lettre
    bords = [e for e in piece.aretes if e.lettre == lettre]
    return piece, bords, fini, fini + (cible - fini), cout


def _pose_taille(ctx, r: dict) -> None:
    ampleur = float(r["ampleur"])
    infos = []
    for nom in ("Jupe devant", "Jupe dos"):
        piece, bords, fini, a_plat, cout = _taille_jupe(ctx, nom, ampleur, False)
        cout["froncee"] = True
        _reperes_fronces(piece, bords)
        infos.append((nom, fini, a_plat))
    to.recalculer(ctx.pieces, ctx.coutures)
    detail = " ; ".join(f"« {n} » : {_fmt(round(p, 1))} cm froncés à {_fmt(round(f, 1))} cm" for n, f, p in infos)
    sur = "la ceinture" if ctx.base.programme == "jupe_ajustee" else "le corsage"
    _remarque(ctx, f"Fronces à la taille (ampleur × {_fmt(ampleur)}) : les pinces de la jupe sont supprimées et le tissu est ajouté à la pliure, de la taille "
                   f"à l'ourlet. {detail} (demi-pièces au pli). Passer deux fils de fronce entre les repères « début » et « fin des fronces », tirer jusqu'à la "
                   f"longueur de {sur}, répartir, puis piquer. Ampleur provisoire, à confirmer par la styliste.")


def _pose_coulisse(ctx, variante: str, r: dict) -> None:
    if ctx.base.programme != "jupe_ajustee":
        raise TransformationImpossible("Coulisse et élastique à la taille : tracés sur une jupe seulement (sur une robe ou un haut, "
                                       "la taille est cousue au corsage et n'est pas tracée).")
    if any(p.nom.startswith(("Jupe empiècement", "Coulisse")) for p in ctx.pieces):
        raise TransformationImpossible("La jupe a un empiècement de hanches : la coulisse se pose sur une jupe d'une seule hauteur.")
    tt = ctx.mes.get("tour_taille")
    if not tt:
        raise TransformationImpossible("Tour de taille inconnu : longueur de l'élastique ou du cordon impossible à calculer.")
    w, ampleur = float(r["largeur_cm"]), float(r["ampleur"])
    passage = w + 1.0
    faits = [(nom, *_taille_jupe(ctx, nom, ampleur, True)) for nom in ("Jupe devant", "Jupe dos")]
    ceintures = [p.nom for p in ctx.pieces if p.nom.startswith("Ceinture")]
    ctx.pieces[:] = [p for p in ctx.pieces if p.nom not in ceintures]
    ctx.coutures[:] = [c for c in ctx.coutures if not ({c["piece_1"], c["piece_2"]} & set(ceintures))]
    bandes = []
    for nom, piece, bords, _fini, _p, _cout in faits:
        cote = nom.split()[-1]
        L = sum(e.longueur for e in bords)
        h = 2.0 * passage
        v = blocs.piece_depuis(f"coulisse_{cote}", f"Coulisse {cote}", [
            blocs.droite((0, 0), (L, 0)), blocs.droite((L, 0), (L, h)), blocs.droite((L, h), (0, h)),
            blocs.droite((0, h), (0, 0), role="pli")], 1, "Couper 1 au pli")
        to.repere(v, np.array([[0.3, passage], [L - 0.3, passage]]), "pli de la coulisse")
        if variante == "coulisse" and cote == "devant":
            to.repere(v, np.array([[1.5, passage / 2 - 0.4], [1.5, passage / 2 + 0.4]]), "œillet du cordon")
        ctx.pieces.append(v)
        for e in bords:
            e.lettre = ""
        blocs.couture(ctx.coutures, piece.nom, bords, v.nom, [v.aretes[0]], montage=True)
        bandes.append(v)
    blocs.couture(ctx.coutures, bandes[0].nom, [bandes[0].aretes[1]], bandes[1].nom, [bandes[1].aretes[1]])
    for _n, piece, *_ in faits:
        bords = [e for e in piece.aretes if e.lettre and any(c["lettre"] == e.lettre and "Coulisse" in c["piece_2"] for c in ctx.coutures)]
        _reperes_fronces(piece, bords)
    to.recalculer(ctx.pieces, ctx.coutures)
    total = 2.0 * sum(sum(e.longueur for e in b.aretes[0:1]) for b in bandes)
    if variante == "elastique":
        lien = (f"élastique de {_fmt(w)} cm de large, à couper à {_fmt(round(tt, 1))} cm (tour de taille {_fmt(round(tt, 1))} cm moins "
                f"{_fmt(ELASTIQUE_EN_MOINS_CM)} cm, plus 2 cm de recouvrement), à enfiler par une ouverture de 4 cm laissée dans une couture de côté")
    else:
        lien = (f"cordon de {_fmt(round(tt + CORDON_EN_PLUS_CM, 0))} cm, qui sort par deux œillets au milieu devant (à faire avant de plier la bande)")
    mot = "élastique" if variante == "elastique" else "coulisse"
    _remarque(ctx, f"Taille à {mot} : la ceinture droite ({', '.join(ceintures)}) est retirée et remplacée par une coulisse (« Coulisse devant », "
                   f"« Coulisse dos »), bande pliée en deux, passage fini {_fmt(passage)} cm (largeur {_fmt(w)} cm + 1 cm). La taille de la jupe est élargie "
                   f"à {_fmt(round(total, 1))} cm de tour pour passer les hanches ; pinces supprimées ; aucune fermeture éclair n'est nécessaire. "
                   f"Lien : {lien}. Valeurs provisoires, à confirmer par la styliste.")


def _pose_empiecement(ctx, r: dict) -> None:
    ampleur = float(r["ampleur"])
    paires = []
    for c in list(ctx.coutures):
        a, b = c["piece_1"], c["piece_2"]
        hauts = [n for n in (a, b) if n.startswith(("Empiècement ", "Jupe empiècement "))]
        bas = [n for n in (a, b) if n in ("Devant", "Dos", "Jupe devant", "Jupe dos")]
        if len(hauts) == 1 and len(bas) == 1 and hauts[0].split()[-1] == bas[0].split()[-1].lower():
            paires.append((c, hauts[0], bas[0]))
    if not paires:
        raise TransformationImpossible("Fronces sous empiècement : demander d'abord la transformation « Empiècement » sur ce modèle.")
    infos = []
    for c, haut_nom, bas_nom in paires:
        piece = to.trouver(ctx.pieces, bas_nom)
        fini = sum(e.longueur for e in to.trouver(ctx.pieces, haut_nom).aretes if e.lettre == c["lettre"])
        cad = to.Cadre(piece)
        if any(bas_nom in (k["piece_1"], k["piece_2"]) and any(n.startswith("Jupe ") and n != bas_nom for n in (k["piece_1"], k["piece_2"]))
               for k in ctx.coutures if k is not c) and not bas_nom.startswith("Jupe"):
            raise TransformationImpossible(f"Le bas de « {bas_nom} » est cousu à la jupe : froncer sous l'empiècement élargirait aussi la taille. "
                                           "Choisir un empiècement de hanches, ou un haut ou un kaba.")
        if cad.pli is None:
            raise TransformationImpossible(f"« {bas_nom} » n'est pas coupée au pli : fronces impossibles.")
        haut, _bas = _elargir(piece, fini * (ampleur - 1.0))
        haut.lettre = c["lettre"]
        c["froncee"] = True
        _reperes_fronces(piece, [e for e in piece.aretes if e.lettre == c["lettre"]])
        infos.append((bas_nom, fini))
    to.recalculer(ctx.pieces, ctx.coutures)
    detail = " ; ".join(f"« {n} » : {_fmt(round(f * ampleur, 1))} cm froncés à {_fmt(round(f, 1))} cm" for n, f in infos)
    _remarque(ctx, f"Fronces sous l'empiècement (ampleur × {_fmt(ampleur)}) : le tissu est ajouté à la pliure jusqu'au bas. {detail} (demi-pièces au pli). "
                   "Passer deux fils de fronce entre les repères, tirer jusqu'à la longueur de l'empiècement, répartir et piquer. "
                   "Ampleur provisoire, à confirmer par la styliste.")


def _pose_encolure(ctx, r: dict) -> None:
    if ctx.base.programme not in ("haut_ajuste", "ample"):
        raise TransformationImpossible("Fronces à l'encolure : tracées sur le haut ajusté et le kaba (sur une robe ajustée, l'ampleur descendrait "
                                       "jusqu'à la taille cousue à la jupe).")
    if any(p.nom.startswith(("Col", "Pied de col", "Empiècement")) for p in ctx.pieces):
        raise TransformationImpossible("Fronces à l'encolure : impossibles avec un col ou un empiècement sur cette encolure.")
    ampleur = float(r["ampleur"])
    if ampleur > AMPLEUR_ENCOLURE_MAX:
        raise TransformationImpossible(f"Fronces à l'encolure : ampleur limitée à {_fmt(AMPLEUR_ENCOLURE_MAX)} fois.")
    noms = ("Devant",) if r["ou"] == "devant" else ("Devant", "Dos")
    infos = []
    for nom in noms:
        piece = to.trouver(ctx.pieces, nom)
        if piece is None or to.Cadre(piece).pli is None:
            raise TransformationImpossible(f"« {nom} » n'est pas coupé au pli : fronces à l'encolure impossibles.")
        cad = to.Cadre(piece)
        # encolure : bords libres reliant la pliure (en haut) a l'epaule
        n = len(piece.aretes)
        i = next(k for k, e in enumerate(piece.aretes) if e.role == "pli")
        pas = 1 if piece.aretes[i].pts[-1][1] > piece.aretes[i].pts[0][1] else -1
        encolure = []
        k = (i + pas) % n
        while k != i and not piece.aretes[k].lettre and piece.aretes[k].role == "" and float(piece.aretes[k].pts[:, 1].min()) > cad.bas + 0.6 * (cad.haut - cad.bas):
            encolure.append(piece.aretes[k])
            k = (k + pas) % n
        if not encolure:
            raise TransformationImpossible(f"Encolure introuvable sur « {nom} » (ou déjà cousue) : fronces à l'encolure impossibles.")
        fini = sum(e.longueur for e in encolure)
        haut, _bas = _elargir(piece, fini * (ampleur - 1.0))
        bords = [haut, *encolure]
        h = 3.6
        cote = nom.lower()
        v = blocs.piece_depuis(f"biais_encolure_{cote}", f"Biais d'encolure froncée {cote}", [
            blocs.droite((0, 0), (fini, 0)), blocs.droite((fini, 0), (fini, h)), blocs.droite((fini, h), (0, h)),
            blocs.droite((0, h), (0, 0), role="pli")], 1, "Couper 1 au pli dans le biais")
        to.repere(v, np.array([[0.3, h / 2], [fini - 0.3, h / 2]]), "pli du biais")
        ctx.pieces.append(v)
        lettre = blocs.couture(ctx.coutures, v.nom, [v.aretes[0]], piece.nom, bords, montage=True)
        next(c for c in ctx.coutures if c["lettre"] == lettre)["froncee"] = True
        _reperes_fronces(piece, bords)
        infos.append((nom, fini, fini * ampleur))
    to.recalculer(ctx.pieces, ctx.coutures)
    detail = " ; ".join(f"« {n} » : {_fmt(round(p, 1))} cm froncés à {_fmt(round(f, 1))} cm" for n, f, p in infos)
    _remarque(ctx, f"Fronces à l'encolure (ampleur × {_fmt(ampleur)}) : le tissu est ajouté au milieu (pliure), jusqu'au bas du vêtement. {detail} "
                   "(demi-pièces au pli). Froncer l'encolure puis la monter dans le biais, coupé à la longueur de l'encolure d'origine. "
                   "Ampleur et biais provisoires, à confirmer par la styliste.")


def pose_fronces(ctx, variante: str, r: dict) -> None:
    if variante == "taille":
        if ctx.base.programme not in ("jupe_ajustee", "robe_ajustee"):
            raise TransformationImpossible("Fronces à la taille : sur une jupe droite ou une robe droite.")
        _pose_taille(ctx, r)
    elif variante == "empiecement":
        _pose_empiecement(ctx, r)
    elif variante == "encolure":
        _pose_encolure(ctx, r)
    else:
        _pose_coulisse(ctx, variante, r)


def _enregistrer() -> None:
    trf.enregistrer(Transformation(
        "fronces", "Fronces", 2, 20, VARIANTES, (
            Reglage("ampleur", "Longueur à plat par rapport à la couture finie", 1.5, "x", 1.0, 3.0,
                    sources=("A_africains/SYNTHESE_kaba.md : fronces de 1,5 à 2,5 fois",), provisoire=True),
            Reglage("ou", "Encolure : quelles pièces froncer", "devant", "", choix=("devant", "devant_et_dos"), sources=(), provisoire=True),
            Reglage("largeur_cm", "Coulisse, élastique : largeur de l'élastique ou du cordon", 3.0, "cm", 0.5, 6.0,
                    sources=("jJRxKtXhf6k@11:28 (élastique d'environ 3 cm)",), provisoire=True)),
        pose_fronces, _bases,
        sources=("ampleur ajoutée à la pliure : jJRxKtXhf6k@06:49, vDEwx9Xq9jk@08:14", "deux fils de fronce : D0bVWiP1_vU@10:42, _2jkfq9GLcs@17:33",
                 "coulisse : 8Ofqs1L_3fk@11:00, jJRxKtXhf6k@09:54, eP-vR4zwQnI")))
    for autre, raison in (("plis_taille", "les plis et les fronces se disputent la même ampleur"),
                          ("jupe_drapee", "les plis du drapé et les fronces se disputent la même ampleur"),
                          ("drape", "le drapé et les fronces se disputent la même ampleur"),
                          ("portefeuille", "le croisement coupe aussi la jupe devant en deux moitiés"),
                          ("asymetrie", "les moitiés gauche et droite ne sont plus coupées au pli"),
                          ("decoupe_princesse", "les découpes divisent les pièces à froncer"),
                          ("decoupe_verticale", "les découpes divisent les pièces à froncer"),
                          ("col", "le col et les fronces se posent sur la même encolure ou le même haut")):
        trf.incompatible("fronces", autre, raison)


_enregistrer()
