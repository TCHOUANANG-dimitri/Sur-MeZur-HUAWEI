"""Lot 2 (fin) : basque (25/12/2026) sur haut ajusté et robe (droite ou évasée).

La basque est cousue à la taille ; sa couture finie a exactement la longueur du bas du corsage (pinces cousues). Sur une robe elle
est prise dans la même couture que le corsage et la jupe (trois épaisseurs, même lettre).

Variantes et sources (Marketing/recherche/patrons/videos_tailleurs) :
- « droite » : suit la hanche sans volume (secteur de petit angle : haut = taille, bas = tour à la même hauteur sur le corps) ;
- « cercle » : secteur de couronne, rayon = tour / angle (JBJUOCeha88@01:43, T_pwExSvL48@02:02) : 90, 180, 270 ou 360 degrés ;
- « froncee » : bande droite plus longue que la taille, froncée (GhZIp4PCTl0@15:46, B_classiques/SYNTHESE_haut_corsage_basque.md) ;
- « plissee » : bande droite à plis plats, chaque pli ajoute 2 × sa profondeur (SOURCES_PLIS).
Longueur : 4 à 7 pouces (ddaJUpjZ_AY, WRLSgR2J064) ; le moteur de base accepte 8 à 35 cm. Valeurs provisoires.
"""

from __future__ import annotations

import math

import numpy as np

from . import blocs
from . import transf_outils as to
from . import transformations as trf
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_drapes import SOURCES_PLIS
from .transformations_lot1 import _fmt, _remarque
from .transformations_lot3 import _piece_secteur

VARIANTES = ("droite", "cercle", "froncee", "plissee")
NOMS = {"droite": "droite", "cercle": "en cercle", "froncee": "froncée", "plissee": "plissée"}


def _bases(b) -> str | None:
    if b.programme in ("haut_ajuste", "robe_ajustee", "robe_cloche"):
        return None
    extra = " (ce modèle a déjà sa basque)" if b.programme == "haut_basque" else ""
    return f"Cette transformation ne s'applique pas à « {b.label} » : la basque se pose sur un haut ajusté ou une robe{extra}."


def _bords_de_taille(ctx, nom: str):
    """(bords du bas du corsage, couture de taille avec la jupe ou None)."""
    piece = to.trouver(ctx.pieces, nom)
    if piece is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de « {nom} » : basque impossible.")
    if ctx.base.programme == "haut_ajuste":
        bas = float(piece.anneau()[:, 1].min())
        bords = [e for e in piece.aretes if not e.lettre and e.role == "" and float(e.pts[:, 1].mean()) < bas + 4.0
                 and abs(float(e.pts[-1, 0] - e.pts[0, 0])) > abs(float(e.pts[-1, 1] - e.pts[0, 1]))]
        cout = None
    else:
        cs = [c for c in ctx.coutures if nom in (c["piece_1"], c["piece_2"]) and any(n.startswith("Jupe") for n in (c["piece_1"], c["piece_2"]))]
        if len(cs) != 1:
            raise TransformationImpossible(f"Couture de taille introuvable sur « {nom} » : basque impossible.")
        cout = cs[0]
        bords = [e for e in piece.aretes if e.lettre == cout["lettre"]]
    if not bords:
        raise TransformationImpossible(f"Bas de « {nom} » introuvable : basque impossible.")
    return piece, bords, cout


def pose_basque(ctx, variante: str, r: dict) -> None:
    if any(p.nom.startswith("Basque") for p in ctx.pieces):
        raise TransformationImpossible("Ce modèle a déjà une basque.")
    h = float(r["longueur_cm"])
    infos = {nom: _bords_de_taille(ctx, nom) for nom in ("Devant", "Dos")}
    W = {nom: sum(e.longueur for e in b) for nom, (_p, b, _c) in infos.items()}
    T = 2.0 * sum(W.values())
    tour_t, tour_h, hl = float(ctx.corps["waist"]), float(ctx.corps["hips"]), float(ctx.corps["hips_line"])
    evase_h = 1.0 + max(tour_h / tour_t - 1.0, 0.0) * min(h / hl, 1.0)    # tour du corps a la hauteur h / tour de taille
    faits = []
    for nom in ("Devant", "Dos"):
        piece, bords, cout = infos[nom]
        cote, L = nom.lower(), W[nom]
        besoin = L * evase_h
        if variante in ("droite", "cercle"):
            if variante == "droite":
                theta = max((besoin + 0.5 - L) / h, 0.03)
            else:
                theta = math.radians(float(r["angle"])) * L / T
            R = L / theta
            if (R + h) * theta < besoin - 0.3:
                raise TransformationImpossible(f"Basque en cercle de {r['angle']}° : trop étroite pour passer les hanches à {_fmt(h)} cm "
                                               "sous la taille. Choisir un angle plus grand ou une basque plus courte.")
            v, es = _piece_secteur(f"basque_{cote}", f"Basque {cote}", R, h, 0.0, theta, 1, "Couper 1 au pli", pli=True)
            haut, cote_b = [es["in"]], es["c1"]
            a_plat = es["in"].longueur
            to.repere(v, np.array([[1.0, -R - 1.5], [1.0, -R - h + 1.5]]), "droit-fil (parallèle à la pliure)")
        else:
            n, p = int(r["nombre_plis"]), float(r["profondeur_cm"])
            a_plat = L * float(r["ampleur"]) if variante == "froncee" else L + 2.0 * p * n
            if variante == "plissee" and L / n < p + 0.5:
                raise TransformationImpossible(f"Basque plissée : {n} plis de {_fmt(p)} cm ne tiennent pas sur {_fmt(round(L, 1))} cm de taille "
                                               "(demi-pièce). Réduire le nombre ou la profondeur.")
            if a_plat < besoin - 0.3:
                raise TransformationImpossible(f"Basque {NOMS[variante]} : {_fmt(round(a_plat, 1))} cm à plat, il en faut {_fmt(round(besoin, 1))} pour les hanches "
                                               "(demi-pièce). Augmenter l'ampleur ou le nombre de plis, ou raccourcir la basque.")
            v = blocs.piece_depuis(f"basque_{cote}", f"Basque {cote}", [
                blocs.droite((0, 0), (a_plat, 0)), blocs.droite((a_plat, 0), (a_plat, h)), blocs.droite((a_plat, h), (0, h)),
                blocs.droite((0, h), (0, 0), role="pli")], 1, "Couper 1 au pli")
            haut, cote_b = [v.aretes[2]], v.aretes[1]
            to.repere(v, np.array([[1.0, 1.5], [1.0, h - 1.5]]), "droit-fil (parallèle à la pliure)")
            if variante == "froncee":
                to.repere(v, np.array([[0.4, h + 0.2], [0.4, h - 2.0]]), "début des fronces")
                to.repere(v, np.array([[a_plat, h + 0.2], [a_plat, h - 2.0]]), "fin des fronces")
            else:
                pas = (L - 0.0) / n
                for k in range(n):
                    x = pas * (k + 0.5) + 2.0 * p * k - p / 2.0 + p / 2.0
                    frac = (3.0, 5.0)[k % 2]
                    to.repere(v, np.array([[x, h], [x, max(h - frac - 2.0, 1.0)]]), f"{k + 1} pli")
                    to.repere(v, np.array([[x + 2.0 * p, h], [x + 2.0 * p, max(h - frac - 2.0, 1.0)]]), f"{k + 1} amener")
        ctx.pieces.append(v)
        if cout is None:
            lettre = blocs.couture(ctx.coutures, piece.nom, bords, v.nom, haut, montage=True)
        else:
            lettre = cout["lettre"]
            for e in haut:
                e.lettre = lettre
            ctx.coutures.append({"lettre": lettre, "piece_1": piece.nom, "longueur_1": round(L, 1), "piece_2": v.nom,
                                 "longueur_2": round(a_plat, 1), "manche": False, "bords": len(bords) + 1, "montage": True})
        nouvelle = next(c for c in ctx.coutures if c["lettre"] == lettre and c["piece_2"] == v.nom)
        if variante in ("froncee", "plissee"):
            nouvelle["froncee"] = True
        faits.append((v, cote_b, L, a_plat, lettre))
    blocs.couture(ctx.coutures, faits[0][0].nom, [faits[0][1]], faits[1][0].nom, [faits[1][1]])
    to.recalculer(ctx.pieces, ctx.coutures)
    detail = " ; ".join(f"{v.nom.lower()} : {_fmt(round(p, 1))} cm au bord du haut pour {_fmt(round(L, 1))} cm finis" for v, _c, L, p, _l in faits)
    ou = ("cousue au bas du corsage" if ctx.base.programme == "haut_ajuste"
          else "prise dans la couture de taille entre le corsage et la jupe (trois épaisseurs)")
    ourlet = ("ourlet fin de 1 cm (bord courbe : rouleauté ou biais)" if variante in ("droite", "cercle")
              else "ourlet droit replié comme celui du modèle")
    forme = {"droite": "qui suit la hanche", "cercle": f"en secteur de cercle ({r['angle']}° au total, sans fronces)",
             "froncee": f"en bande droite froncée (ampleur × {_fmt(float(r['ampleur']))})",
             "plissee": f"en bande droite à {int(r['nombre_plis'])} plis plats de {_fmt(float(r['profondeur_cm']))} cm par demi-pièce, tournés vers le côté"}[variante]
    _remarque(ctx, f"Basque {NOMS[variante]} de {_fmt(h)} cm, {forme}, {ou} (couture {', '.join(f[4] for f in faits)}) : {detail} (demi-pièces au pli). "
                   f"À faire : coudre les côtés de la basque, {ourlet}, préparer le haut (fronces ou plis s'il y en a), puis la monter à la taille. "
                   "Valeurs provisoires, à confirmer par la styliste.")


def _enregistrer() -> None:
    trf.enregistrer(Transformation(
        "basque", "Basque", 2, 58, VARIANTES, (
            Reglage("longueur_cm", "Longueur de la basque sous la taille", 16.0, "cm", 8.0, 35.0,
                    sources=("ddaJUpjZ_AY@00:00 (4 à 5 pouces)", "WRLSgR2J064@01:42 (7 pouces)"), provisoire=True),
            Reglage("angle", "En cercle : angle total de la basque", "180", "degrés", choix=("90", "180", "270", "360"),
                    sources=("JBJUOCeha88@01:43", "T_pwExSvL48@02:02"), provisoire=False),
            Reglage("ampleur", "Froncée : longueur à plat par rapport à la taille", 1.8, "x", 1.3, 3.0, sources=(), provisoire=True),
            Reglage("nombre_plis", "Plissée : nombre de plis par demi-pièce", 4, "", 2, 8, sources=(), provisoire=True),
            Reglage("profondeur_cm", "Plissée : profondeur d'un pli", 2.0, "cm", 1.0, 4.0, sources=SOURCES_PLIS, provisoire=True)),
        pose_basque, _bases,
        sources=("JBJUOCeha88, T_pwExSvL48 (cercle)", "GhZIp4PCTl0 (froncée)", "kPFlVhUsfe0 (évasée par tranches)")))
    for autre, raison in (("asymetrie", "l'asymétrie coupe le devant et le dos en moitiés distinctes"),
                          ("portefeuille", "le croisement et la basque se gênent à la taille"),
                          ("decoupe_princesse", "les découpes divisent le bas du corsage : basque non tracée"),
                          ("decoupe_verticale", "les découpes divisent le bas du corsage : basque non tracée"),
                          ("decoupe_horizontale", "les découpes divisent le corsage : basque non tracée")):
        trf.incompatible("basque", autre, raison)


_enregistrer()
