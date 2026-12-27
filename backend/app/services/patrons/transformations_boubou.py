"""Boubou et agbada (specificites africaines du lot 3, 24/12/2026) : encolure a broder, largeur et retombee des pans.

- La poche devant n'est pas recodee : la poche de poitrine (lot 1) se pose sur le boubou et l'agbada (voir
  tests/test_transformations_africain.py).
- L'encolure a broder ne coupe rien : des reperes donnent la limite de la zone (aucun motif n'est dessine).
- Les pans : on change la ligne de COUTURE du devant et du dos apres le trace de base (le patron de base ne change pas).
- Toutes les valeurs en cm sont PROVISOIRES (aucune source chiffree) : a valider par la styliste.
"""

from __future__ import annotations

import numpy as np
from shapely.geometry import LineString, Polygon
from shapely.ops import linemerge, unary_union

from . import transf_outils as to
from . import transf_outils_lot3 as t3
from . import transformations as trf
from .geometrie import Piece, ligne_de_coupe
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import _fmt, _remarque

BOUBOUS = {"boubou_simple", "boubou_femme", "agbada_simple"}
GRANDS = trf.seulement(ids=BOUBOUS, pourquoi="elle se pose sur un boubou ou un agbada")
HAUTEUR_RETOMBEE_CM = 40.0   # la retombee se repartit sur les 40 cm du bas du bord de cote


def _devant_dos(ctx) -> tuple[Piece, Piece]:
    devant, dos = to.trouver(ctx.pieces, "Devant"), to.trouver(ctx.pieces, "Dos")
    if devant is None or dos is None or not all(any(e.role == "pli" for e in p.aretes) for p in (devant, dos)):
        raise TransformationImpossible("Il faut un devant et un dos entiers, coupés au pli (pas de découpe ni d'empiècement).")
    return devant, dos


# --- Encolure a broder ----------------------------------------------------------------------------------------------------


def _encolure(ctx, piece: Piece) -> np.ndarray:
    """Ligne d'encolure : du haut de la pliure jusqu'au debut de la couture d'epaule (couture entre devant et dos)."""
    epaules = {c["lettre"] for c in ctx.coutures if {c["piece_1"], c["piece_2"]} == {"Devant", "Dos"}}
    n = len(piece.aretes)
    i = next(k for k, e in enumerate(piece.aretes) if e.role == "pli")
    pli = piece.aretes[i]
    haut = max(pli.pts[0], pli.pts[-1], key=lambda q: q[1])
    # sens de parcours du contour : on part du bout HAUT de la pliure
    pas = 1 if np.linalg.norm(pli.pts[-1] - haut) < 1e-6 else -1
    pts = [np.asarray(haut, dtype=float)]
    for k in range(1, n):
        e = piece.aretes[(i + pas * k) % n]
        if e.lettre in epaules:
            break
        suite = e.pts if pas == 1 else e.pts[::-1]
        pts.extend(np.asarray(suite[1:], dtype=float))
    else:
        raise TransformationImpossible(f"Encolure introuvable sur « {piece.nom} » : couture d'épaule non reconnue.")
    if len(pts) < 2 or max(q[1] for q in pts) - min(q[1] for q in pts) > 45.0:
        raise TransformationImpossible(f"Encolure introuvable sur « {piece.nom} ».")
    return np.array(pts)


def _limite(poly: Polygon, zone) -> np.ndarray:
    """Bord de la zone a broder qui traverse la piece (sans les parties posees sur le contour)."""
    dedans = poly.intersection(zone)
    if dedans.geom_type != "Polygon":
        dedans = max(dedans.geoms, key=lambda g: g.area)
    ligne = dedans.exterior.difference(poly.exterior.buffer(0.05))
    if ligne.geom_type == "MultiLineString":
        ligne = linemerge(ligne)
    if ligne.geom_type == "MultiLineString":
        ligne = max(ligne.geoms, key=lambda g: g.length)
    if ligne.is_empty or ligne.length < 3.0:
        raise TransformationImpossible("La zone à broder sort de la pièce : réduire sa largeur.")
    return np.asarray(ligne.simplify(0.05).coords)


def pose_encolure_brodee(ctx, variante: str, r: dict) -> None:
    devant, dos = _devant_dos(ctx)
    w = float(r["largeur_bande_cm"])
    infos = []
    for piece in (devant, dos):
        c = to.Cadre(piece)
        poly = piece.polygone()
        if not poly.is_valid:
            poly = poly.buffer(0)
        enc = _encolure(ctx, piece)
        zone = LineString(enc).buffer(w)
        if piece is devant and variante != "tour":
            s, x0 = c.sens, c.x_pli
            demi = float(r["largeur_plastron_cm"]) / 2.0
            y_haut = float(enc[:, 1].max())
            y_bas = y_haut - float(r["hauteur_plastron_cm"])
            fond_enc = float(enc[:, 1].min())
            if y_bas > fond_enc - w:
                raise TransformationImpossible(
                    f"Le plastron ({_fmt(float(r['hauteur_plastron_cm']))} cm depuis l'épaule) doit descendre plus bas que la bande d'encolure : au moins "
                    f"{_fmt(round(y_haut - fond_enc + w, 1))} cm.")
            pointe = demi if variante == "pointe" else 0.0
            if y_bas - pointe < c.bas + 20.0:
                raise TransformationImpossible("Le plastron descend trop près de l'ourlet : réduire sa hauteur.")
            coins = [(x0 - s * 2.0, fond_enc), (x0 + s * demi, fond_enc), (x0 + s * demi, y_bas)]
            if pointe:
                coins += [(x0, y_bas - pointe), (x0 - s * 2.0, y_bas - pointe)]
            else:
                coins += [(x0 - s * 2.0, y_bas)]
            zone = unary_union([zone, Polygon(coins).buffer(0)])
        for pts, t in piece.reperes:
            if t.startswith("poche") and LineString(pts).intersects(zone):
                raise TransformationImpossible("La zone à broder touche la poche : réduire la largeur de la broderie ou éloigner la poche du milieu devant "
                                               "(réglage « écart au milieu » de la poche).")
        ligne = _limite(poly, zone)
        aire = float(poly.intersection(zone).area)
        dims = poly.intersection(zone).bounds  # (x0, y0, x1, y1)
        demi_large = max(abs(dims[0] - c.x_pli), abs(dims[2] - c.x_pli))
        infos.append((piece, ligne, 2 * demi_large, float(enc[:, 1].max()) - dims[1], aire * 2))
    for piece, ligne, large, haut, _ in infos:
        piece.reperes.append((ligne, f"limite broderie ({_fmt(round(large, 1))} x {_fmt(round(haut, 1))} cm)"))
    forme = {"tour": "une bande autour de l'encolure", "plastron": "bande d'encolure et plastron à bas droit devant",
             "pointe": "bande d'encolure et plastron en pointe devant"}[variante]
    txt = " ; ".join(f"{p.nom.lower()} {_fmt(round(a, 1))} x {_fmt(round(b, 1))} cm (environ {_fmt(round(s, 0))} cm²)" for p, _, a, b, s in infos)
    _remarque(ctx, f"Encolure à broder : {forme}, largeur de bande {_fmt(w)} cm à partir de la ligne de couture. Zone (pièce dépliée) : {txt}. "
                   "Aucun motif n'est dessiné. Conseil : reporter la limite sur le tissu déplié, broder, puis couper l'encolure ; "
                   "renforcer l'envers avec un entoilage sous la zone. Valeurs provisoires, à valider par la styliste.")


# --- Pans : largeur et retombee -----------------------------------------------------------------------------------------------


def _densifier(pts: np.ndarray, pas: float = 1.0) -> np.ndarray:
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        n = max(1, int(np.ceil(np.linalg.norm(b - a) / pas)))
        out.extend(a + (b - a) * (k / n) for k in range(1, n + 1))
    return np.array(out, dtype=float)


def _cadre_pans(ctx, piece: Piece) -> dict:
    c = to.Cadre(piece)
    u = lambda pts: (np.asarray(pts, dtype=float)[:, 0] - c.x_pli) * c.sens  # noqa: E731
    U = float(u(piece.anneau()).max())
    monte = ctx.base.id == "boubou_simple"   # manches montees : on elargit sous l'emmanchure seulement
    if monte:
        y_sous_bras = t3.y_emmanchure(ctx, piece)
        u0 = u_corps = 0.0
    else:
        y_sous_bras = None
        # le contour s'etire a partir de la pointe d'encolure (l'epaule reste une ligne droite) ; les reperes pres du corps (poche,
        # piqure, niveaux) ne bougent pas : leur etirement commence apres eux (u_corps), qui sert aussi de limite au retrecissement
        epaules = {c2["lettre"] for c2 in ctx.coutures if {c2["piece_1"], c2["piece_2"]} == {"Devant", "Dos"}}
        cou = [float(u(e.pts).min()) for e in piece.aretes if e.lettre in epaules and float(np.ptp(e.pts[:, 0])) > 3.0]
        u0 = max(cou) if cou else 10.0
        u_corps = u0
        for pts, _t in piece.reperes:
            us = u(pts)
            us = us[us < U - 0.5]
            if len(us):
                u_corps = max(u_corps, float(us.max()))
    return {"c": c, "U": U, "u0": u0, "u_corps": u_corps, "y_sous_bras": y_sous_bras}


def _deformer(pts, k: dict, dl: float, retombee: float, forme: str, depuis: str = "u0") -> np.ndarray:
    c, U, u0 = k["c"], k["U"], k[depuis]
    p = np.asarray(pts, dtype=float).copy()
    u = (p[:, 0] - c.x_pli) * c.sens
    y = p[:, 1].copy()
    if k["y_sous_bras"] is None:
        u_new = u + dl * np.clip((u - u0) / max(U - u0, 1e-9), 0.0, 1.0)
    else:
        s = np.clip((k["y_sous_bras"] - y) / max(k["y_sous_bras"] - c.bas, 1e-9), 0.0, 1.0)
        u_new = u + dl * s * np.clip(u / max(U, 1e-9), 0.0, 1.0)
    part = np.clip(u_new / max(U + dl, 1e-9), 0.0, 1.0)   # sur la largeur finale : le bas en pointe reste une ligne droite
    f = part ** 2 if forme == "arrondie" else part
    poids = np.clip((c.bas + HAUTEUR_RETOMBEE_CM - y) / HAUTEUR_RETOMBEE_CM, 0.0, 1.0)
    p[:, 0] = c.x_pli + c.sens * u_new
    p[:, 1] = y - retombee * f * poids
    return p


def pose_pans(ctx, variante: str, r: dict) -> None:
    devant, dos = _devant_dos(ctx)
    dl, retombee = float(r["largeur_en_plus_cm"]), float(r["retombee_cm"])
    if dl == 0.0 and retombee == 0.0:
        raise TransformationImpossible("Pans : largeur et retombée à zéro, rien à changer.")
    if retombee < 0 and retombee != -1.0:
        raise TransformationImpossible("Retombée : donner une valeur de 0 à 30 cm, ou -1 pour le calcul automatique.")
    cadres = [(p, _cadre_pans(ctx, p)) for p in (devant, dos)]
    for p, k in cadres:
        if k["y_sous_bras"] is None and k["U"] + dl < k["u_corps"] + 5.0:
            marge = round(k["U"] - k["u_corps"] - 5.0, 1)
            raise TransformationImpossible(f"« {p.nom} » : impossible de rétrécir autant sans toucher le corps du vêtement "
                                           + (f"(au plus {_fmt(marge)} cm de moins)." if marge > 0 else "(la piqûre de côté ne laisse aucune marge sur ce corps)."))
    sol = float(ctx.corps.get("height", 0.0)) - float(ctx.corps.get("head_l", 0.0))
    longueur = max(k["c"].haut - k["c"].bas for _, k in cadres)
    if retombee < 0:   # automatique (-1) : 8 cm, moins si les pans risquent de toucher le sol
        retombee = float(int(min(8.0, max(sol - 3.0 - longueur, 0.0)) * 2)) / 2 if sol else 8.0
        if dl == 0.0 and retombee == 0.0:
            raise TransformationImpossible("Le vêtement est déjà trop près du sol pour une retombée : élargir les pans ou le raccourcir.")
    if sol and retombee and longueur + retombee > sol - 3.0:
        raise TransformationImpossible(f"Avec {_fmt(retombee)} cm de retombée, les pans toucheraient le sol ({_fmt(round(longueur + retombee, 1))} cm de l'épaule "
                                       f"pour {_fmt(round(sol, 1))} cm de l'épaule au sol) : réduire la retombée ou raccourcir le vêtement "
                                       f"(au plus {_fmt(round(max(sol - 3.0 - longueur, 0.0), 1))} cm).")
    for p, k in cadres:
        for e in p.aretes:
            if e.role == "pli":
                continue
            nouveaux = _deformer(_densifier(np.asarray(e.pts, dtype=float)), k, dl, retombee, variante)
            droit = LineString([nouveaux[0], nouveaux[-1]]) if np.linalg.norm(nouveaux[-1] - nouveaux[0]) > 1e-6 else None
            if droit is not None and max(droit.distance(g) for g in LineString(nouveaux).interpolate(np.linspace(0, 1, 21), normalized=True)) < 0.03:
                e.pts, e.courbe = np.array([nouveaux[0], nouveaux[-1]]), False
            else:
                e.pts, e.courbe = np.asarray(LineString(nouveaux).simplify(0.02).coords), True
        # la poche garde sa forme (la piece de poche, elle, ne change pas)
        p.reperes = [(pts if t.startswith("poche") else _deformer(_densifier(np.asarray(pts, dtype=float)), k, dl, retombee, variante, "u_corps"), t)
                     for pts, t in p.reperes]
        p.coupe = ligne_de_coupe(p, 1.0)
    to.recalculer(ctx.pieces, [cc for cc in ctx.coutures if {cc["piece_1"], cc["piece_2"]} & {"Devant", "Dos"}])
    largeur = 2 * max(float(np.ptp(p.anneau()[:, 0])) for p, _ in cadres)
    parts = []
    if dl:
        ou = "en bas, à partir de l'emmanchure" if ctx.base.id == "boubou_simple" else "au-delà du corps, jusqu'au bord"
        parts.append(f"{'élargis' if dl > 0 else 'rétrécis'} de {_fmt(abs(dl))} cm de chaque côté ({ou})")
    if retombee:
        parts.append(f"bas {'arrondi' if variante == 'arrondie' else 'en pointe'} : il tombe de {_fmt(retombee)} cm de plus sur les côtés qu'au milieu")
    txt = f"Pans : {' ; '.join(parts)}. Devant et dos changent de la même façon ; largeur la plus grande, pièce dépliée : {_fmt(round(largeur, 1))} cm."
    if largeur > 112.0:
        txt += " Plus large qu'un pagne de 115 cm : couper dans la longueur du tissu ou ajouter une couture."
    _remarque(ctx, txt + " Valeurs provisoires, à valider par la styliste.")


# --- Enregistrement -------------------------------------------------------------------------------------------------------


def _enregistrer() -> None:
    trf.enregistrer(Transformation(
        "pans", "Boubou et agbada : largeur et retombée des pans", 3, 97, ("arrondie", "pointe"), (
            Reglage("largeur_en_plus_cm", "Largeur en plus (ou en moins) de chaque côté", 10.0, "cm", -15.0, 25.0, sources=(), provisoire=True),
            Reglage("retombee_cm", "Retombée : de combien le bas descend plus sur les côtés qu'au milieu (-1 : 8 cm, moins si les pans touchent le sol)", -1.0, "cm",
                    -1.0, 30.0, sources=(), provisoire=True)),
        pose_pans, GRANDS, sources=()))
    trf.enregistrer(Transformation(
        "encolure_brodee", "Boubou et agbada : encolure à broder", 3, 98, ("tour", "plastron", "pointe"), (
            Reglage("largeur_bande_cm", "Largeur de la bande brodée autour de l'encolure", 6.0, "cm", 2.0, 14.0, sources=(), provisoire=True),
            Reglage("largeur_plastron_cm", "Plastron : largeur totale au milieu devant", 14.0, "cm", 8.0, 36.0, sources=(), provisoire=True),
            Reglage("hauteur_plastron_cm", "Plastron : hauteur depuis l'épaule", 32.0, "cm", 15.0, 70.0, sources=(), provisoire=True)),
        pose_encolure_brodee, GRANDS, sources=()))


_enregistrer()
