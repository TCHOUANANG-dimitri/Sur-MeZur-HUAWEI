"""Lot 2 (suite) : plis (24/12/2026).

DEJA COUVERT par le lot 3 (transformations_drapes.py), non refait ici :
- plis couchés dans les coutures de côté (`plis_couture`, variante « couches »),
- plis creux dans les coutures de côté (`plis_couture`, variante « creux »),
- plis réguliers couchés sur un côté du devant de la jupe (`jupe_drapee`).

Ajouté ici, avec la MEME règle de tissu (SOURCES_PLIS : « compter deux fois la profondeur de chaque pli » : un pli de profondeur p
ajoute 2 p de tissu, un pli creux = deux plis dos à dos ajoute 4 p) et le même découpage « couper et écarter » (`_decaler_par_plis`) :

- plis plats répartis à la taille de la jupe (devant et dos), tous tournés dans le même sens ;
- plis creux répartis à la taille de la jupe ;
- plis religieuse (petits plis cousus sur le tissu AVANT la coupe, sur le plastron du devant ou le dos) : le contour de la pièce
  ne change pas ; on repère les plis et on calcule le tissu à plisser ;
- plis soleil : calcul du tissu seulement (aucune pièce tracée).

Valeurs en cm provisoires (à confirmer par la styliste).
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon

from . import transf_outils as to
from . import transformations as trf
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_drapes import SOURCES_PLIS, _decaler_par_plis
from .transformations_lot1 import _fmt, _remarque

JUPES = ("Jupe devant", "Jupe dos")
VARIANTES = ("plats", "creux", "religieuse", "soleil")
NOMS = {"plats": "plis plats", "creux": "plis creux", "religieuse": "plis religieuse", "soleil": "plis soleil"}


def _bases(b) -> str | None:
    if b.programme in ("jupe_ajustee", "robe_ajustee", "haut_ajuste", "haut_basque", "robe_cloche", "ample"):
        return None
    return (f"Cette transformation ne s'applique pas à « {b.label} » : il n'a ni jupe ajustée ni devant et dos coupés au pli "
            "(chemise, senator, pantalon, boubou, agbada).")


def _repere_plis(piece, c, x: float, s: float, p: float, variante: str, numero: int, haut: float, bas: float, compteur: list) -> None:
    """Lignes d'un pli plat ou creux ; la bande cachee de 2 p (plat) ou 4 p (creux) s'etend de x vers l'exterieur (s)."""
    if variante == "plats":
        lignes = ((x - s * p, "départ"), (x, "pli"), (x + s * p, "contre-pli"))
    else:
        lignes = ((x - s * p, "a départ"), (x, "a pli"), (x + s * p, "a contre-pli"),
                  (x + s * 3 * p, "b contre-pli"), (x + s * 4 * p, "b pli"), (x + s * 5 * p, "b départ"))
    for xx, txt in lignes:
        frac = (0.93, 0.66, 0.40)[compteur[0] % 3]
        compteur[0] += 1
        to.repere(piece, np.array([[xx, haut - 1.0], [xx, haut - max((haut - bas) * frac, 6.0)]]), f"{numero} {txt}")


def _pose_taille(ctx, variante: str, r: dict) -> None:
    for nom in JUPES:
        if to.trouver(ctx.pieces, nom) is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe devant et dos coupés au pli : plis à la taille impossibles.")
    if any(p.nom.startswith(("Jupe devant ", "Jupe dos ")) for p in ctx.pieces):
        raise TransformationImpossible("La jupe est déjà coupée en plusieurs morceaux (drapé, godets) : plis à la taille impossibles.")
    n, p = int(r["nombre"]), float(r["profondeur_cm"])
    ajout = 2.0 * p if variante == "plats" else 4.0 * p              # tissu ajoute par pli (regle : 2 x profondeur par pli plat)
    emprise = 3.0 * p if variante == "plats" else 6.0 * p              # largeur occupee sur le patron par un pli fini
    total_par_moitie = n * ajout
    infos = []
    lettres_taille = set()
    for nom in JUPES:
        piece = to.trouver(ctx.pieces, nom)
        c = to.Cadre(piece)
        if c.pli is None:
            raise TransformationImpossible(f"« {nom} » n'est pas coupée au pli : plis à la taille impossibles.")
        g0, d0 = c.largeur_a(c.haut - 0.3)
        s = 1.0 if (c.xmax - c.x_pli) > (c.x_pli - c.xmin) else -1.0
        largeur = abs((d0 if s > 0 else g0) - c.x_pli)
        pas = largeur / (n + 1)
        if pas < emprise - 1e-9:
            raise TransformationImpossible(
                f"Plis à la taille : {n} {NOMS[variante]} de {_fmt(p)} cm ne tiennent pas sur la moitié de « {nom} » ({_fmt(round(largeur, 1))} cm à la taille) : "
                f"chacun occupe {_fmt(emprise)} cm entre deux coupures, il y en a {_fmt(round(pas, 1))}. Réduire le nombre ou la profondeur.")
        if total_par_moitie > 1.2 * largeur:
            raise TransformationImpossible(
                f"Plis à la taille : {n} plis de {_fmt(p)} cm ajoutent {_fmt(round(total_par_moitie, 1))} cm de tissu à chaque moitié de jupe ({_fmt(round(largeur, 1))} cm à la taille) : "
                "plus d'une fois et demie la largeur, la jupe serait un rectangle. Réduire le nombre ou la profondeur.")
        zones = []
        for d in piece.pinces:
            xs = [float(d["a"][0]), float(d["b"][0]), float(d["sommet"][0])]
            zones.append((min(xs) - 1.5, max(xs) + 1.5))
        xs_cut, courant = [], c.x_pli
        for k in range(n):
            x = c.x_pli + s * pas * (k + 1)
            for lo, hi in zones:
                if lo <= x <= hi:
                    x = hi if s > 0 else lo
                    x = x + s * 0.0
            if xs_cut and s * (x - xs_cut[-1]) < emprise - 1e-9:
                x = xs_cut[-1] + s * emprise
            xs_cut.append(x)
        if s * (xs_cut[-1] - c.x_pli) > largeur - 1.0:
            raise TransformationImpossible(f"Plis à la taille : les pinces de « {nom} » empêchent de répartir {n} plis. Réduire le nombre de plis ou leur profondeur.")
        infos.append((piece, c, s, xs_cut, largeur))
        # lettres du bord de taille (haut)
        for e in piece.aretes:
            if e.lettre and float(e.pts[:, 1].mean()) > c.haut - 0.5 and abs(float(e.pts[0, 1] - e.pts[-1, 1])) < 0.5:
                lettres_taille.add(e.lettre)
    avant = {}
    for piece, c, s, xs_cut, largeur in infos:
        long_taille_avant = sum(e.longueur for e in piece.aretes if e.lettre in lettres_taille)
        avant[piece.nom] = long_taille_avant
        _decaler_par_plis(piece, xs_cut, s, ajout)
        haut, bas = float(piece.anneau()[:, 1].max()), float(piece.anneau()[:, 1].min())
        compteur = [0]
        for j, x in enumerate(xs_cut):
            # apres decalage, la bande cachee s'etend de x a x + s * ajout (le decalage porte sur ce qui est au-dela de x)
            _repere_plis(piece, c, x, s, p, variante, j + 1, haut, bas, compteur)
        e_cote = c.arete_de_cote()
        y_hanche = float(max(e_cote.pts[0, 1], e_cote.pts[-1, 1])) if e_cote is not None else haut
        xs_fin = float(piece.anneau()[:, 0].max()) if s > 0 else float(piece.anneau()[:, 0].min())
        if r["piquer_jusqu_a"] == "hanche":
            to.repere(piece, np.array([[c.x_pli + s * 1.0, y_hanche], [xs_fin, y_hanche]]), "arrêt de piqûre des plis : ligne des hanches")
        to.repere(piece, np.array([[c.x_pli + s * 1.0, haut - 0.6], [xs_fin, haut - 0.6]]), "bâtir les plis à la taille")
    for cc in ctx.coutures:
        if cc["lettre"] in lettres_taille:
            cc["froncee"] = True          # les plis sont repris dans la ceinture (ou le corsage) : jupe plus longue que le haut
    to.recalculer(ctx.pieces, ctx.coutures)
    tour = {nom: avant[nom] for nom in avant}
    sens = "plats, tous tournés dans le même sens (vers le côté)" if variante == "plats" else "creux (deux plis dos à dos, plis cachés dessous)"
    regle = (f"chaque pli plat de {_fmt(p)} cm ajoute 2 × {_fmt(p)} = {_fmt(ajout)} cm de tissu" if variante == "plats"
             else f"chaque pli creux de {_fmt(p)} cm de profondeur par moitié ajoute 2 × 2 × {_fmt(p)} = {_fmt(ajout)} cm de tissu")
    _remarque(ctx, f"Plis {sens} à la taille : {n} par moitié de jupe (devant et dos), coupés et écartés de la taille à l'ourlet ; {regle}, soit {_fmt(round(total_par_moitie, 1))} cm "
                   f"de plus à la taille ET à l'ourlet sur chaque moitié (le tour total de la jupe gagne {_fmt(round(4 * total_par_moitie, 1))} cm). "
                   "Repères pli par pli : « départ », « pli » (plier sur cette ligne) et « contre-pli » (à amener sur le départ ; pour un pli creux, « a » et « b » sont les deux moitiés). "
                   + ("Piquer les plis jusqu'à la ligne des hanches puis les laisser libres : la jupe s'évase sous la hanche. " if r["piquer_jusqu_a"] == "hanche"
                      else "Presser les plis jusqu'à l'ourlet. ")
                   + "Bâtir les plis à la taille avant de coudre la jupe à la ceinture : la jupe plissée égale le tour de taille ; la couture de taille est donc plus longue "
                   "que la ceinture avant les plis (repris dans le pli). Valeurs provisoires, à confirmer par la styliste.")


def _pose_religieuse(ctx, r: dict) -> None:
    ou = r["ou"]
    nom = "Devant" if ou == "devant" else "Dos"
    piece = to.trouver(ctx.pieces, nom)
    if piece is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de pièce « {nom} » : plis religieuse impossibles.")
    c = to.Cadre(piece)
    if c.pli is None:
        raise TransformationImpossible(f"« {nom} » n'est pas coupé au pli : plis religieuse impossibles.")
    n, p = int(r["nombre"]), float(r["profondeur_cm"])
    esp, dep, long_ = float(r["espacement_cm"]), float(r["depart_cm"]), float(r["longueur_cm"])
    s = 1.0 if (c.xmax - c.x_pli) > (c.x_pli - c.xmin) else -1.0
    poly = piece.polygone()
    zones = [Polygon([d["a"], d["sommet"], d["b"]]).buffer(0.8) for d in piece.pinces]
    lignes, gauche = [], []
    for k in range(n):
        x = c.x_pli + s * (dep + k * esp)
        v = LineString([(x, c.bas - 1.0), (x, c.haut + 1.0)]).intersection(poly)
        segs = [g for g in getattr(v, "geoms", [v]) if g.geom_type == "LineString" and g.length > 1.0]
        if not segs:
            raise TransformationImpossible(f"Plis religieuse : le pli {k + 1} sort de la pièce « {nom} » (à {_fmt(round(dep + k * esp, 1))} cm du milieu). "
                                           "Réduire le nombre de plis, leur espacement ou le départ.")
        y_max = max(float(q[1]) for g in segs for q in g.coords)
        y_min = min(float(q[1]) for g in segs for q in g.coords)
        y0 = y_max - 1.5
        y1 = max(y0 - long_, y_min + 1.0)
        if y0 - y1 < 3.0:
            raise TransformationImpossible(f"Plis religieuse : le pli {k + 1} ne ferait que {_fmt(round(y0 - y1, 1))} cm de long sur « {nom} » : réduire le départ ou la longueur.")
        ligne = LineString([(x, y0), (x, y1)])
        if any(z.intersects(ligne) for z in zones):
            raise TransformationImpossible(f"Plis religieuse : le pli {k + 1} croise une pince de « {nom} ». Déplacer les plis (départ ou espacement).")
        lignes.append(ligne)
        to.repere(piece, np.array(ligne.coords), f"pli religieuse {k + 1} (piquer à {_fmt(p)} cm du pli)")
    zone = (n - 1) * esp + 2 * p
    extra = 2.0 * p * n                                    # par moitie ; la piece est au pli : x 2 pour le devant entier
    to.repere(piece, np.array([[c.x_pli + s * (dep - 1.0), lignes[0].coords[0][1] + 0.8], [c.x_pli + s * (dep + (n - 1) * esp + 1.0), lignes[0].coords[0][1] + 0.8]]),
              "zone à plisser avant la coupe")
    _remarque(ctx, f"Plis religieuse sur « {nom} » : {n} petits plis de {_fmt(p)} cm de profondeur (cousus à {_fmt(p)} cm du pli), espacés de {_fmt(esp)} cm, "
                   f"à partir de {_fmt(dep)} cm du milieu, longs de {_fmt(long_)} cm environ (ils suivent le bord d'encolure). "
                   f"Le contour de la pièce NE CHANGE PAS : les plis se font sur le tissu AVANT de couper. Chaque pli prend 2 × {_fmt(p)} = {_fmt(2 * p)} cm de tissu : "
                   f"il faut {_fmt(round(extra, 1))} cm de tissu en plus par moitié ({_fmt(round(2 * extra, 1))} cm pour la pièce entière) dans la zone des plis. "
                   "Plisser un morceau de tissu plus large (largeur de la zone + ce supplément), piquer les plis, presser tous dans le même sens, puis couper la pièce sur ce tissu plissé. "
                   "Valeurs provisoires, à confirmer par la styliste.")


def _pose_soleil(ctx, r: dict) -> None:
    for nom in JUPES:
        if to.trouver(ctx.pieces, nom) is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe : calcul des plis soleil impossible.")
    tour_t, longueur = 0.0, 0.0
    for nom in JUPES:
        c = to.Cadre(to.trouver(ctx.pieces, nom))
        g, d = c.largeur_a(c.haut - 0.3)
        tour_t += 2.0 * (d - g)
        longueur = max(longueur, c.haut - c.bas)
    ratio, laize, npl = float(r["ampleur_ourlet"]), float(r["laize_cm"]), int(r["nombre_plis"])
    # plis soleil = plis en accordeon : le tissu a plat consomme 2 fois la largeur finie, au haut comme au bas
    haut_fini, bas_fini = tour_t, tour_t * ratio
    I, O = 2.0 * haut_fini, 2.0 * bas_fini               # circonferences a plat (interieure, exterieure)
    theta = (O - I) / longueur                           # angle du secteur pour que la couronne ait la hauteur de la jupe
    Rin, Rout = I / theta, O / theta
    secteurs = max(1, math.ceil(theta / math.pi))        # morceaux d'au plus un demi-cercle
    angle_morceau = theta / secteurs
    larg_morceau = 2.0 * Rout * math.sin(min(angle_morceau, math.pi) / 2.0)
    haut_morceau = Rout - Rin * math.cos(min(angle_morceau, math.pi) / 2.0)
    morceaux = f"{secteurs} morceau(x) d'au plus un demi-cercle"
    tissu = "tient dans la laize" if larg_morceau <= laize else "dépasse la laize : placer les morceaux en long, ou raccorder deux laizes"
    _remarque(ctx, f"Plis soleil (CALCUL DU TISSU, aucune pièce tracée) : jupe de {_fmt(round(longueur, 1))} cm de long, tour de taille fini {_fmt(round(haut_fini, 1))} cm, "
                   f"tour du bas fini {_fmt(round(bas_fini, 1))} cm (× {_fmt(ratio)}). Plis en accordéon : le tissu à plat consomme 2 × la largeur finie, soit "
                   f"{_fmt(round(I, 0))} cm en haut et {_fmt(round(O, 0))} cm en bas. La jupe à plat est une couronne de cercle de rayon intérieur {_fmt(round(Rin, 1))} cm, "
                   f"rayon extérieur {_fmt(round(Rout, 1))} cm, d'angle {_fmt(round(math.degrees(theta), 0))}°, à couper en {morceaux}. "
                   f"{npl} plis : chaque pli mesure {_fmt(round(bas_fini / npl, 1))} cm de large en bas et {_fmt(round(haut_fini / npl, 1))} cm en haut. "
                   f"Un morceau mesure environ {_fmt(round(larg_morceau, 0))} cm de large sur {_fmt(round(haut_morceau, 0))} cm de haut ; pour une laize de "
                   f"{_fmt(laize)} cm il {tissu}. Les plis soleil se font par pressage (thermoformage) chez un plisseur : le tailleur fournit la couronne coupée "
                   "et ourlée. Calcul indicatif : valeurs provisoires, à confirmer par la styliste.")


def pose_plis(ctx, variante: str, r: dict) -> None:
    if variante in ("plats", "creux"):
        if ctx.base.programme not in ("jupe_ajustee", "robe_ajustee"):
            raise TransformationImpossible(f"Les plis {'plats' if variante == 'plats' else 'creux'} se posent à la taille d'une jupe ou d'une robe ajustée : "
                                           f"« {ctx.base.label} » n'en a pas. Pour un devant, choisir les plis religieuse.")
        return _pose_taille(ctx, variante, r)
    if variante == "religieuse":
        if ctx.base.programme in ("jupe_ajustee",):
            raise TransformationImpossible("Les plis religieuse se font sur le devant ou le dos d'un haut ou d'une robe : « " + ctx.base.label + " » est une jupe.")
        return _pose_religieuse(ctx, r)
    if ctx.base.programme not in ("jupe_ajustee", "robe_ajustee"):
        raise TransformationImpossible(f"Les plis soleil se calculent pour une jupe ou une robe ajustée : « {ctx.base.label} » n'en a pas.")
    return _pose_soleil(ctx, r)


def _reglages() -> tuple:
    return (
        Reglage("nombre", "Plis plats ou creux : nombre de plis par moitié de jupe ; religieuse : nombre de petits plis", 2, "", 1, 12, sources=(), provisoire=True),
        Reglage("profondeur_cm", "Plis plats ou creux : profondeur d'un pli (largeur visible) ; religieuse : profondeur d'un petit pli", 1.5, "cm", 0.3, 8.0,
                sources=SOURCES_PLIS, provisoire=True),
        Reglage("piquer_jusqu_a", "Plis plats ou creux : piqués jusqu'aux hanches (la jupe s'évase dessous) ou pressés jusqu'à l'ourlet", "hanche", "",
                choix=("hanche", "ourlet"), provisoire=False),
        Reglage("ou", "Plis religieuse : sur le devant ou sur le dos", "devant", "", choix=("devant", "dos"), provisoire=False),
        Reglage("espacement_cm", "Plis religieuse : écart entre deux plis (pli à pli)", 1.8, "cm", 0.8, 6.0, sources=(), provisoire=True),
        Reglage("depart_cm", "Plis religieuse : distance du milieu au premier pli", 2.0, "cm", 0.5, 20.0, sources=(), provisoire=True),
        Reglage("longueur_cm", "Plis religieuse : longueur des plis (depuis le bord de l'encolure)", 14.0, "cm", 4.0, 40.0, sources=(), provisoire=True),
        Reglage("nombre_plis", "Plis soleil : nombre de plis sur le tour", 90, "", 24, 240, sources=(), provisoire=True),
        Reglage("ampleur_ourlet", "Plis soleil : tour du bas fini par rapport au tour de taille", 3.0, "x", 1.5, 6.0, sources=(), provisoire=True),
        Reglage("laize_cm", "Plis soleil : largeur du tissu (laize)", 140.0, "cm", 90.0, 160.0, sources=(), provisoire=True),
    )


def _enregistrer() -> None:
    trf.enregistrer(Transformation(
        "plis_taille", "Plis plats, creux, religieuse, soleil", 2, 57, VARIANTES, _reglages(), pose_plis, _bases,
        sources=SOURCES_PLIS))
    for autre, raison in (("plis_couture", "les plis à la taille et les plis dans la couture de côté se posent sur les mêmes pièces de jupe : choisir l'un ou l'autre"),
                          ("jupe_drapee", "la jupe drapée a déjà ses propres plis à la taille"),
                          ("godets", "les godets et les plis écartent les mêmes coutures"),
                          ("sirene", "la sirène ajuste la jupe sur la hanche : pas de plis à la taille"),
                          ("portefeuille", "le croisement du devant et les plis à la taille se gênent"),
                          ("surjupe", "la surjupe se pose sur la taille plissée : choisir l'un ou l'autre"),
                          ("asymetrie", "l'asymétrie coupe la jupe devant : choisir l'un ou l'autre"),
                          ("empiecement", "l'empiècement (hanches) coupe la jupe là où les plis sont posés"),
                          ("volant", "les plis à la taille élargissent aussi l'ourlet, où le volant du bas doit se coudre à la longueur exacte : choisir l'un ou l'autre"),
                          ("col", "")):
        if raison:
            trf.incompatible("plis_taille", autre, raison)


_enregistrer()
