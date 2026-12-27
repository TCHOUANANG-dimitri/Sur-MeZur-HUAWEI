"""Lot 1 des transformations : poches (ce fichier), puis fentes, formes de manche, pinces deplacees, decoupes.

Chaque transformation :
- travaille sur la ligne de COUTURE ;
- ajoute les pieces (poches, parementures, sacs...), les reperes et les consignes de montage ;
- declare ses valeurs en cm avec leurs sources (voir recettes/PARTICULARITES.md) ; une valeur qui n'a pas deux
  sources reste PROVISOIRE (liste des questions de la styliste).
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import Polygon, box

from . import blocs
from . import transformations as trf
from .geometrie import Arete, Piece, ligne_de_coupe
from .transformations import Reglage, Transformation, TransformationImpossible
from . import transf_outils as to

BAS = {"jupe_ajustee", "jupe_cloche", "pantalon"}
HAUTS_AVEC_DEVANT = {"haut_ajuste", "haut_basque", "chemise", "ample", "senator", "veste", "robe_ajustee", "robe_cloche",
                     "agbada", "boubou_femme", "sirene"}


def _fmt(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def _y_taille(ctx, host: Piece, c: to.Cadre) -> float:
    """Hauteur de la ligne de taille sur la piece : le haut pour un bas, sinon le haut moins la longueur de taille."""
    if ctx.base.programme in BAS:
        return c.haut
    wl = ctx.corps.get("waist_line")
    if not wl:
        raise TransformationImpossible("Hauteur de taille inconnue : mesure « longueur taille » absente.")
    return c.haut + host.decalage * 0 - float(wl)


def _poser_rectangle(ctx, host: Piece, c: to.Cadre, y_haut: float, largeur: float, hauteur: float, dist_cote: float,
                     texte: str) -> tuple[float, float, float, float]:
    """Repere d'un rectangle pose sur la piece : bord exterieur a `dist_cote` de la couture de cote. Verifie qu'il tient."""
    bas = y_haut - hauteur
    if bas < c.bas + 2.0:
        raise TransformationImpossible(
            f"« {host.nom} » est trop courte : la poche ({_fmt(hauteur)} cm de haut) descendrait a {_fmt(round(bas - c.bas, 1))} cm "
            "de l'ourlet. Reduire la hauteur ou la descente.")
    x_c = min(c.x_cote(y_haut), c.x_cote(bas)) if c.sens > 0 else max(c.x_cote(y_haut), c.x_cote(bas))
    x_ext = x_c - c.sens * dist_cote
    x_int = x_ext - c.sens * largeur
    if c.pli is not None:
        marge_pli = abs(x_int - c.x_pli)
        if marge_pli < 3.0 or (x_int - c.x_pli) * c.sens < 0:
            raise TransformationImpossible(
                f"La poche de {_fmt(largeur)} cm ne tient pas sur « {host.nom} » : elle toucherait le milieu. Reduire la largeur ou l'ecart de cote.")
    x0, x1 = sorted((x_int, x_ext))
    to.rectangle_repere(host, x0, bas, x1, y_haut, texte)
    _avertir_pinces(ctx, host, x0, bas, x1, y_haut)
    return x0, bas, x1, y_haut


def _avertir_pinces(ctx, host: Piece, x0, y0, x1, y1) -> None:
    """Une poche qui recouvre une pince : on le dit (la pince reste tracee, a deplacer ou fermer)."""
    zone = box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    for d in host.pinces:
        tri = Polygon([d["a"], d["sommet"], d["b"]])
        if tri.is_valid and not tri.is_empty and zone.intersects(tri.buffer(0.2)):
            _remarque(ctx, f"Attention : la poche posée sur « {host.nom} » recouvre une pince. Déplacer la poche, "
                           "raccourcir la pince, ou coudre la pince avant de poser la poche.")
            return


def _remarque(ctx, texte: str) -> None:
    if texte not in ctx.remarques:
        ctx.remarques.append(texte)


# --- Poche plaquee -------------------------------------------------------------------


def _piece_plaquee(cle, nom, l, h, quantite, rabat=3.0, arrondi=True, pointe=False):
    """Poche plaquee : l x h = taille FINIE ; la piece porte aussi le rabat du haut (`rabat` cm)."""
    H = h + rabat
    if pointe:
        pts = [(0, H), (0, 2.0), (l / 2, 0), (l, 2.0), (l, H)]
        p = to.polygone_en_piece(cle, nom, pts, quantite)
    else:
        aretes = to.contour_arrondi(l, H, 2.5 if arrondi else 0.0)
        p = blocs.piece_depuis(cle, nom, aretes, quantite, f"Couper {quantite}")
    blocs_rep = np.array([[0.0, H - rabat], [l, H - rabat]])
    p.reperes.append((blocs_rep, f"plier le rabat de {_fmt(rabat)} cm"))
    return p


def pose_plaquee(ctx, variante: str, r: dict) -> None:
    bas = ctx.base.programme in BAS
    if variante == "dos":
        if not bas:
            raise TransformationImpossible("Poche plaquee de dos : seulement sur une jupe ou un pantalon.")
        host = to.trouver(ctx.pieces, "Jupe dos", "Pantalon dos")
    else:
        host = to.hote_devant(ctx, bas=True)
    if host is None:
        raise TransformationImpossible(f"Pas de piece de dos sur « {ctx.base.label} ».")
    c = to.Cadre(host)
    y_t = _y_taille(ctx, host, c)
    y_haut = y_t - r["descente_cm"]
    x0, y0, x1, y1 = _poser_rectangle(ctx, host, c, y_haut, r["largeur_cm"], r["hauteur_cm"], r["ecart_cote_cm"],
                                      f"poche plaquée {_fmt(r['largeur_cm'])} x {_fmt(r['hauteur_cm'])} (finie)")
    p = _piece_plaquee("poche_plaquee_" + variante, "Poche plaquée", r["largeur_cm"], r["hauteur_cm"], 2,
                       rabat=r["rabat_cm"], arrondi=(r["forme"] != "carree"), pointe=(r["forme"] == "pointue"))
    ctx.pieces.append(p)
    _remarque(ctx, f"Poche plaquée ({'dos' if variante == 'dos' else 'devant'}) : piece finie {_fmt(r['largeur_cm'])} x "
                   f"{_fmt(r['hauteur_cm'])} cm. Ourler le haut (rabat de {_fmt(r['rabat_cm'])} cm piqué), replier 1 cm sur les autres bords, "
                   "piquer sur la piece aux reperes (l'ouverture en haut), renforcer les coins du haut par un petit rectangle de piqures. "
                   "Poser les poches AVANT de fermer les coutures de cote.")


def _regl_plaquee(bas: bool) -> tuple:
    return (
        Reglage("largeur_cm", "Largeur de la poche finie", 14.0, "cm", 8.0, 26.0, sources=("moteur veste (16 cm)", "DK blazer, rabat 20 cm"), provisoire=True),
        Reglage("hauteur_cm", "Hauteur de la poche finie", 16.0, "cm", 8.0, 30.0, sources=("moteur veste (18 cm)",), provisoire=True),
        Reglage("descente_cm", "Haut de la poche sous la ligne de taille", 9.0, "cm", 0.0, 40.0, sources=("usage courant", ), provisoire=True),
        Reglage("ecart_cote_cm", "Ecart entre la couture de cote et la poche", 5.0, "cm", 2.0, 20.0, sources=("moteur veste (6 cm)",), provisoire=True),
        Reglage("rabat_cm", "Rabat du haut (ourlet de poche)", 3.0, "cm", 1.0, 6.0, sources=("DK blazer rabat",), provisoire=True),
        Reglage("forme", "Forme du bas", "arrondie", "", choix=("arrondie", "carree", "pointue"), provisoire=False),
    )


# --- Poche poitrine ------------------------------------------------------------------


def pose_poitrine(ctx, variante: str, r: dict) -> None:
    host = to.trouver(ctx.pieces, "Devant")
    if host is None:
        raise TransformationImpossible(f"Pas de devant sur « {ctx.base.label} » pour une poche de poitrine.")
    c = to.Cadre(host)
    bl = ctx.mes.get("hauteur_poitrine") or ctx.corps.get("bust_line")
    if not bl:
        raise TransformationImpossible("Hauteur de poitrine inconnue : impossible de placer la poche de poitrine.")
    y_haut = c.haut - float(bl) + r["au_dessus_poitrine_cm"]
    bas = y_haut - r["hauteur_cm"]
    if bas < c.bas + 3:
        raise TransformationImpossible(
            "Le devant est trop court pour une poche de poitrine a cette hauteur : la pointe de poitrine est a "
            f"{_fmt(float(bl))} cm sous le haut du devant, qui ne mesure que {_fmt(c.haut - c.bas)} cm "
            f"(poche de {_fmt(r['hauteur_cm'])} cm). Sur ce corps la poitrine est presque a la taille : placer la poche a la main.")
    # distance au milieu devant (pliure ou bord)
    if c.x_mil is None:
        raise TransformationImpossible("Milieu devant introuvable sur « Devant » : poche de poitrine non posee.")
    ref_x = c.x_mil
    x_int = ref_x + c.sens * r["ecart_milieu_cm"]
    x_ext = x_int + c.sens * r["largeur_cm"]
    g, d = c.largeur_a(y_haut - r["hauteur_cm"] / 2)
    if (x_ext - c.sens * 3 - (d if c.sens > 0 else g)) * c.sens > 0:
        raise TransformationImpossible("La poche de poitrine sort du devant (emmanchure) : reduire la largeur ou rapprocher du milieu.")
    x0, x1 = sorted((x_int, x_ext))
    to.rectangle_repere(host, x0, bas, x1, y_haut,
                        f"poche gauche {_fmt(r['largeur_cm'])} x {_fmt(r['hauteur_cm'])}")
    # le texte se pose au milieu du trait : partir du milieu du bas le place au milieu du haut, dans la poche (et non a un coin)
    pts, t = host.reperes[-1]
    xm = (x0 + x1) / 2.0
    host.reperes[-1] = (np.array([[xm, bas], [x1, bas], [x1, y_haut], [x0, y_haut], [x0, bas], [xm, bas]]), t)
    p = _piece_plaquee("poche_poitrine", "Poche poitrine", r["largeur_cm"], r["hauteur_cm"], 1, rabat=r["rabat_cm"],
                       arrondi=(r["forme"] == "arrondie"), pointe=(r["forme"] == "pointue"))
    ctx.pieces.append(p)
    _remarque(ctx, f"Poche de poitrine : une seule, du côté gauche du vêtement (le devant est dessiné en moitié : le repère n'est "
                   f"à reporter que d'un côté). Pièce finie {_fmt(r['largeur_cm'])} x {_fmt(r['hauteur_cm'])} cm, haut ourlé, piquée avant "
                   "de fermer les épaules et les côtés.")


# --- Poche dans la couture de cote --------------------------------------------------


def _sac_cote(cle, nom, l, h, ouverture, quantite):
    """Sac en forme de D. Le bord gauche (x = 0) se pose le long de la couture de cote ; l'ouverture est son haut ;
    le coin du bas, loin de la couture, est arrondi."""
    r = max(2.0, min(l * 0.5, h * 0.45))
    t = np.linspace(0, math.pi / 2, 10)
    coin = np.column_stack([l - r + r * np.sin(t), r - r * np.cos(t)])        # (l-r, 0) -> (l, r)
    aretes = [blocs.droite((0, 0), (l - r, 0)), blocs.courbe(coin), blocs.droite((l, r), (l, h)),
              blocs.droite((l, h), (0, h)), blocs.droite((0, h), (0, h - ouverture)), blocs.droite((0, h - ouverture), (0, 0))]
    return blocs.piece_depuis(cle, nom, aretes, quantite, f"Couper {quantite}")


def _isoler_ouverture(host: Piece, lettre: str, y1: float, y2: float) -> list[Arete]:
    """Decoupe le bord de couture de cote en trois (dessus, ouverture, dessous) et rend les bords de l'ouverture :
    on ne les coud pas au dos, mais au sac."""
    for y in (y1, y2):
        for e in [a for a in host.aretes if a.lettre == lettre and a.pts[:, 1].min() < y - 0.01 and a.pts[:, 1].max() > y + 0.01]:
            to.couper_arete(host, e, y)
    dedans = [a for a in host.aretes if a.lettre == lettre and a.pts[:, 1].max() <= y1 + 0.01 and a.pts[:, 1].min() >= y2 - 0.01]
    if not dedans:
        raise TransformationImpossible(f"Ouverture de poche introuvable sur la couture de cote de « {host.nom} ».")
    return dedans


def pose_cote(ctx, variante: str, r: dict) -> None:
    bas = ctx.base.programme in BAS
    noms = (("Jupe devant", "Jupe dos"), ("Pantalon devant", "Pantalon dos"), ("Devant", "Dos"))
    paire = next(((to.trouver(ctx.pieces, a), to.trouver(ctx.pieces, b)) for a, b in noms
                  if to.trouver(ctx.pieces, a) and to.trouver(ctx.pieces, b)), None)
    if paire is None:
        raise TransformationImpossible(f"Pas de devant et de dos sur « {ctx.base.label} » : pas de couture de cote ou poser la poche.")
    devant, dos = paire
    ouvertures: dict = {}
    for host in (devant, dos):
        c = to.Cadre(host)
        y_t = _y_taille(ctx, host, c)
        y1 = y_t - r["descente_cm"]
        y2 = y1 - r["ouverture_cm"]
        if y2 < c.bas + 3:
            raise TransformationImpossible(f"« {host.nom} » est trop courte pour une ouverture de {_fmt(r['ouverture_cm'])} cm placee a {_fmt(r['descente_cm'])} cm de la taille.")
        e = c.arete_de_cote()
        if e is None:
            raise TransformationImpossible(f"Couture de cote introuvable sur « {host.nom} ».")
        xa, xb = c.x_cote(y1), c.x_cote(y2)
        ouvertures[host.nom] = _isoler_ouverture(host, e.lettre, y1, y2)
        dehors = 0.8 * c.sens if host is devant else 0.8 * c.sens
        to.repere(host, [[xa - dehors, y1], [xb - dehors, y2]], f"ouverture {_fmt(r['ouverture_cm'])} cm")
        to.repere(host, [[xa - c.sens * 2.5, y1], [xa + c.sens * 0.3, y1]], "haut de poche")
        to.repere(host, [[xb - c.sens * 2.5, y2], [xb + c.sens * 0.3, y2]], "bas de poche")
    sac_dev = _sac_cote("sac_cote_devant", "Sac de poche de côté devant", r["largeur_sac_cm"], r["hauteur_sac_cm"], r["ouverture_cm"], 2)
    sac_dos = _sac_cote("sac_cote_dos", "Sac de poche de côté dos", r["largeur_sac_cm"], r["hauteur_sac_cm"], r["ouverture_cm"], 2)
    ctx.pieces += [sac_dev, sac_dos]
    for sac, host in ((sac_dev, devant), (sac_dos, dos)):
        bord = [a for a in sac.aretes if abs(a.pts[0][0]) < 1e-6 and abs(a.pts[-1][0]) < 1e-6 and a.longueur > r["ouverture_cm"] - 0.5][0]
        blocs.couture(ctx.coutures, sac.nom, [bord], host.nom, ouvertures[host.nom], montage=True)
    lettres_cote = {e.lettre for h in (devant, dos) for e in ouvertures[h.nom]}
    for cc in ctx.coutures:
        if cc["lettre"] in lettres_cote:
            to.recalculer(ctx.pieces, [cc])
    # les deux sacs (identiques) se ferment l'un sur l'autre sur tout leur pourtour, sauf le bord de l'ouverture
    bord_dev = next(a for a in sac_dev.aretes if abs(a.pts[0][0]) < 1e-6 and abs(a.pts[-1][0]) < 1e-6 and a.longueur > r["ouverture_cm"] - 0.5)
    bord_dos = next(a for a in sac_dos.aretes if abs(a.pts[0][0]) < 1e-6 and abs(a.pts[-1][0]) < 1e-6 and a.longueur > r["ouverture_cm"] - 0.5)
    l_sacs = blocs.couture(ctx.coutures, sac_dev.nom, [a for a in sac_dev.aretes if a is not bord_dev],
                           sac_dos.nom, [a for a in sac_dos.aretes if a is not bord_dos])
    _remarque(ctx, f"Poches dans les coutures de côté : ouverture de {_fmt(r['ouverture_cm'])} cm, haut à {_fmt(r['descente_cm'])} cm sous la taille. "
                   "Coudre chaque sac au bord de couture de cote (devant et dos) le long de l'ouverture, endroit contre endroit, "
                   "retourner et surpiquer le bord ; puis coudre le cote d'un seul trait : au-dessus du haut de poche, le long de "
                   "l'ouverture on contourne, et on ferme les deux sacs ensemble autour (coin arrondi). Renforcer d'un petit "
                   "arret aux deux extremites de l'ouverture. Cote exterieur du sac en doublure ou en tissu fin.")


# --- Poche italienne (en biais, a l'ouverture coupee dans le devant) ------------------


def _ordre(a: Arete, p: np.ndarray, q: np.ndarray, tol: float = 0.05) -> bool:
    """Le bord relie-t-il les points p et q (dans un sens ou dans l'autre) ?"""
    return ((np.linalg.norm(a.pts[0] - p) < tol and np.linalg.norm(a.pts[-1] - q) < tol)
            or (np.linalg.norm(a.pts[0] - q) < tol and np.linalg.norm(a.pts[-1] - p) < tol))


def pose_italienne(ctx, variante: str, r: dict) -> None:
    """Poche italienne : le coin taille/cote du devant est decoupe le long de l'ouverture (p1 p2).
    - « Côté devant de poche » : le coin + le dos du sac, dans le tissu, jusqu'a la taille et a la couture de cote ;
    - « Sac de poche » (doublure) : meme contour que le cote devant, avec en haut un bord de la forme de l'ouverture ;
    - « Parement de poche » : bande le long de l'ouverture, qui cache la doublure."""
    if ctx.base.programme not in BAS:
        raise TransformationImpossible("La poche italienne se pose a la hanche d'une jupe ou d'un pantalon.")
    host = to.hote_devant(ctx, bas=True)
    c = to.Cadre(host)
    haut = c.haut
    y2 = haut - r["descente_cote_cm"]
    sac_h, sac_l = r["sac_hauteur_cm"], r["sac_largeur_cm"]
    y_bas = haut - sac_h
    if y2 < c.bas + 8 or y_bas < c.bas + 3:
        raise TransformationImpossible(f"« {host.nom} » est trop courte pour une poche italienne descendant a {_fmt(r['descente_cote_cm'])} cm "
                                       f"avec un sac de {_fmt(sac_h)} cm de haut.")
    if y_bas > y2 - 4.0:
        raise TransformationImpossible("Le sac de la poche italienne doit descendre d'au moins 4 cm sous l'ouverture : augmenter sa hauteur.")
    x_c_haut = c.x_cote(haut - 0.02)
    x_c_2 = c.x_cote(y2)
    x_c_bas = c.x_cote(y_bas)
    x_p1 = x_c_haut - c.sens * r["ecart_taille_cm"]
    x_in = x_c_bas - c.sens * sac_l
    if c.pli is not None and ((x_p1 - c.x_pli) * c.sens < 3.0 or (x_in - c.x_pli) * c.sens < 2.0):
        raise TransformationImpossible("La poche italienne arriverait trop pres du milieu devant : reduire l'ecart a la couture de cote ou la largeur du sac.")
    p1 = np.array([x_p1, haut])
    p2 = np.array([x_c_2, y2])
    long_e = float(np.linalg.norm(p2 - p1))
    poly_h = host.polygone()
    ext = c.sens * 12.0
    # 1. le coin retire du devant (au-dessus et du cote de la ligne p1-p2)
    region = Polygon([p1, p2, (p2[0] + ext, p2[1]), (x_c_haut + ext, haut + 6), (p1[0], haut + 6)])
    reste, coin = to.retirer(host, region)
    # une pince du devant ne doit pas etre coupee par l'ouverture, ni disparaitre avec le coin
    pinces_sous_poche = []
    for dd in host.pinces:
        tri = Polygon([dd["a"], dd["sommet"], dd["b"]])
        if tri.is_valid and not tri.is_empty and coin.buffer(0.3).intersects(tri):
            raise TransformationImpossible(
                "La pince du devant est coupée par l'ouverture de la poche italienne (ou tombe dans le coin découpé). "
                "Rapprocher l'ouverture de la couture de côté (réduire « distance de la couture de côté, à la taille »), "
                "ou déplacer la pince vers le milieu devant.")
    # 2. le cote devant : coin + sac, jusqu'a la taille et a la couture de cote
    pente = (np.array([x_in, y_bas]) - p1)
    haut_ext = p1 + pente / pente[1] * 6.0 if abs(pente[1]) > 1e-9 else p1     # le bord interieur, prolonge de 6 cm au-dessus de la taille
    pts_region = [(haut_ext[0], haut + 6.0), (x_c_haut + ext, haut + 6.0), (x_c_bas + ext, y_bas), (x_in, y_bas)]
    region_cd = Polygon(pts_region)
    region_cd = region_cd.buffer(-3.0).buffer(3.0)             # coins arrondis (ceux du dessus et de cote sont hors du devant)
    cd_poly = poly_h.intersection(region_cd)
    if cd_poly.geom_type != "Polygon":
        cd_poly = max(cd_poly.geoms, key=lambda g: g.area)
    cote_devant = to._piece_de(cd_poly, host, "Côté devant de poche", host.cle + "_cote")
    cote_devant.quantite = 2
    cote_devant.consigne = "Couper 2 (1 par côté), dans le tissu"
    cote_devant.reperes, cote_devant.pinces = [], []
    # 3. le sac : la partie du cote devant qui est du cote interieur de la ligne d'ouverture (intersection avec un demi-plan)
    d0 = (p2 - p1) / long_e
    n0 = np.array([-d0[1], d0[0]])
    if n0 @ ((p1 + p2) / 2 - np.array([x_c_haut, haut])) < 0:
        n0 = -n0
    demi_plan = Polygon([p1 - d0 * 40, p2 + d0 * 40, p2 + d0 * 40 + n0 * 80, p1 - d0 * 40 + n0 * 80])
    sac_poly = cd_poly.intersection(demi_plan)
    if sac_poly.geom_type != "Polygon":
        sac_poly = max(sac_poly.geoms, key=lambda g: g.area)
    sac = to._piece_de(sac_poly, host, "Sac de poche", "sac_italienne")
    sac.quantite = 2
    sac.consigne = "Couper 2 (1 par côté), en doublure"
    sac.reperes, sac.pinces = [], []
    # 4. le parement : bande le long de l'ouverture
    d = (p2 - p1) / long_e
    n = np.array([-d[1], d[0]])
    if n @ ((p1 + p2) / 2 - np.array([x_c_haut, haut])) < 0:
        n = -n                                     # n pointe vers l'interieur du devant (loin du coin)
    lg = r["parement_cm"]
    bande = [p1, p2, p2 + n * lg, p1 + n * lg]
    if not reste.polygone().buffer(0.05).contains(Polygon(bande)):
        raise TransformationImpossible("Le parement de la poche italienne sort du devant : reduire sa largeur.")
    parement = to.polygone_en_piece("parement_poche", "Parement de poche", bande, 2, "Couper 2 (1 par côté), dans le tissu")
    # le devant garde son nom et son role ; on remplace la piece
    i = ctx.pieces.index(host)
    reste.reperes = list(host.reperes)
    ctx.pieces[i] = reste
    ctx.pieces.insert(i + 1, cote_devant)
    ctx.pieces += [sac, parement]
    # la couture de cote : sous l'ouverture, les bords du cote devant et du sac sont pris dans la couture de cote, entre eux
    lettre_cote = c.arete_de_cote().lettre if c.arete_de_cote() is not None else ""
    if not lettre_cote:
        raise TransformationImpossible("Couture de cote introuvable pour poser le sac de la poche italienne.")
    bas_cd = []
    for e in [a for a in cote_devant.aretes if a.lettre == lettre_cote]:
        if e.pts[:, 1].max() <= y2 + 0.01:
            bas_cd.append(e)
        elif e.pts[:, 1].min() < y2 - 0.01:
            bas_cd.append(to.couper_arete(cote_devant, e, y2)[1])
    side_sac = [a for a in sac.aretes if a.lettre == lettre_cote]
    if not bas_cd or not side_sac:
        raise TransformationImpossible("Couture de cote introuvable pour poser le sac de la poche italienne.")
    for e in bas_cd + side_sac:
        e.lettre = ""
    to.remplacer_nom(ctx.coutures, host.nom, [reste.nom, cote_devant.nom], ctx.pieces)
    l_cote = blocs.couture(ctx.coutures, cote_devant.nom, bas_cd, sac.nom, side_sac)
    # pourtour du sac : cote devant et sac cousus ensemble (bas et bord interieur)
    cd_libres = [a for a in cote_devant.aretes if not a.lettre]
    lip = next((a for a in sac.aretes if _ordre(a, p1, p2)), None)
    sac_libres = [a for a in sac.aretes if not a.lettre and a is not lip]
    if lip is None or not cd_libres or not sac_libres:
        raise TransformationImpossible("Contour du sac de poche italienne introuvable.")
    l_tour = blocs.couture(ctx.coutures, cote_devant.nom, cd_libres, sac.nom, sac_libres)
    # ouverture : devant <-> parement <-> sac
    ouv = next((a for a in reste.aretes if _ordre(a, p1, p2)), None)
    if ouv is None:
        raise TransformationImpossible("Bord d'ouverture du devant introuvable.")
    p_lip = next(a for a in parement.aretes if _ordre(a, p1, p2))
    p_int = next(a for a in parement.aretes if _ordre(a, p1 + n * lg, p2 + n * lg))
    l_ouv = blocs.couture(ctx.coutures, reste.nom, [ouv], parement.nom, [p_lip], montage=True)
    l_sac = blocs.couture(ctx.coutures, parement.nom, [p_int], sac.nom, [lip], montage=True)
    # reperes
    to.repere(cote_devant, np.array([p1, p2]), "bord de l'ouverture : le bord du devant se pose ici")
    for pt in (p1, p2):
        to.repere(cote_devant, np.array([pt - n * 0.0, pt + n * 1.5]), "arrêt")
    to.repere(reste, np.array([p1 + n * lg, p2 + n * lg]), "bord intérieur du parement (le parement se coud au revers)")
    to.repere(sac, np.array([lip.pts[0], lip.pts[-1]]), f"bouche : {_fmt(round(long_e, 1))} cm, sur le parement")
    sous = [dd for dd in host.pinces if (lambda t: t.is_valid and not t.is_empty and (t.intersects(Polygon(bande)) or t.intersects(sac_poly)))(
        Polygon([dd["a"], dd["sommet"], dd["b"]]))]
    txt_pince = (" La pince du devant se trouve devant le parement et le sac (posés au revers) : la coudre et la repasser vers le milieu devant AVANT de poser "
                 "le parement ; le parement et le sac se posent ensuite sur le devant pince cousue, le sac restant libre derrière la pince "
                 "(méthode des patrons de poche dessinés avec la pince fermée : PatternReview, « Drafting slant pockets in skirt »). "
                 "Si la pince gêne quand même, la déplacer vers le milieu devant ou changer l'angle de l'ouverture (forum Seamly Patterns). ") if sous else ""
    _remarque(ctx, f"Poche italienne (en biais) : ouverture de {_fmt(round(long_e, 1))} cm, de {_fmt(r['ecart_taille_cm'])} cm de la couture de côté à la taille "
                   f"jusqu'à {_fmt(r['descente_cote_cm'])} cm plus bas sur la couture de côté. Sac de {_fmt(sac_l)} x {_fmt(sac_h)} cm. "
                   f"Montage : 1. coudre le parement au bord d'ouverture du devant (couture {l_ouv}), endroit contre endroit, retourner et surpiquer ; "
                   f"2. coudre le bord haut du sac sur le bord intérieur du parement (couture {l_sac}) ; "
                   f"3. poser le devant sur le côté devant (bord d'ouverture sur le repère), bâtir à la taille et au côté ; "
                   f"4. coudre le contour du sac au côté devant (couture {l_tour}), bas et bord intérieur, puis surfiler ; "
                   f"5. fermer la couture de côté en prenant le sac et le côté devant ensemble sous l'ouverture (couture {l_cote}) ; "
                   "la taille prend toutes les épaisseurs. Dimensions d'après la jupe crayon DK (côté devant 19,4 x 20,5 ; sac 18,8 x 20,0 ; "
                   "parement 10,8 x 17,4) : ici le sac a le même contour que le côté devant." + txt_pince + " Recette à confirmer avec la styliste.")


# --- Poche passepoilee -----------------------------------------------------------------


def pose_passepoilee(ctx, variante: str, r: dict) -> None:
    bas = ctx.base.programme in BAS
    if variante == "poitrine":
        host = to.trouver(ctx.pieces, "Devant")
    elif variante == "dos":
        if not bas:
            raise TransformationImpossible("Poche passepoilee de dos : seulement sur une jupe ou un pantalon.")
        host = to.trouver(ctx.pieces, "Jupe dos", "Pantalon dos")
    else:
        host = to.hote_devant(ctx, bas=True)
    if host is None:
        raise TransformationImpossible(f"Pas de piece pour poser une poche passepoilee ({variante}) sur « {ctx.base.label} ».")
    c = to.Cadre(host)
    b = r["bouche_cm"]
    if variante == "poitrine":
        bl = ctx.mes.get("hauteur_poitrine") or ctx.corps.get("bust_line")
        if not bl:
            raise TransformationImpossible("Hauteur de poitrine inconnue.")
        y = c.haut - float(bl) + r["au_dessus_poitrine_cm"]
        if c.x_mil is None:
            raise TransformationImpossible("Milieu devant introuvable sur « Devant » : poche non posee.")
        ref_x = c.x_mil
        x_int = ref_x + c.sens * r["ecart_milieu_cm"]
        x_ext = x_int + c.sens * b
        incl = 0.0
    else:
        y = _y_taille(ctx, host, c) - r["descente_cm"]
        xc = c.x_cote(y)
        x_ext = xc - c.sens * r["ecart_cote_cm"]
        x_int = x_ext - c.sens * b
        incl = r["inclinaison_cm"] if variante == "hanche" else 0.0     # bout interieur plus bas que le bout du cote
    sac_h = r["sac_hauteur_cm"]
    if y - sac_h < c.bas + 2:
        if variante == "poitrine" and y - c.bas - 2.0 >= 8.0:
            sac_h = round(y - c.bas - 2.0, 1)    # le sac s'arrete avant la couture du bas du corsage
        else:
            raise TransformationImpossible("La piece est trop courte pour cette poche passepoilee (le sac depasserait l'ourlet).")
    if c.pli is not None and (x_int - c.x_pli) * c.sens < 1.5:
        raise TransformationImpossible("La poche passepoilee toucherait le milieu : reduire la bouche ou l'ecart.")
    y_int, y_ext = y - incl, y
    pa, pb = ((x_int, y_int), (x_ext, y_ext))
    x0, x1 = sorted((x_int, x_ext))
    to.repere(host, [list(pa), list(pb)], f"bouche de poche passepoilée {_fmt(b)} cm (couper entre les passepoils)")
    _avertir_pinces(ctx, host, x0, y - 1.5, x1, y + 1.5)
    to.rectangle_repere(host, x0 - 1.5, y - 1.5, x1 + 1.5, y + 1.5, "passepoils (3 cm de haut)")
    n = r["nombre"]
    passepoil = blocs.piece_depuis("passepoil_poche", "Passepoil de poche", [
        blocs.droite((0, 0), (b + 4.0, 0)), blocs.droite((b + 4.0, 0), (b + 4.0, 6.0)), blocs.droite((b + 4.0, 6.0), (0, 6.0)),
        blocs.droite((0, 6.0), (0, 0))], n, f"Couper {n} (+ entoilage)")
    sac = blocs.piece_depuis("sac_passepoil", "Sac de poche passepoilée", to.contour_arrondi(b + 4.0, sac_h, 3.0), 2 * n,
                             f"Couper {2 * n} (doublure)")
    ctx.pieces += [passepoil, sac]
    # le sac (2 epaisseurs de la meme piece) se ferme sur son pourtour ; son haut se coud au passepoil
    contour = [a for k, a in enumerate(sac.aretes) if k != 4]
    perim = round(sum(a.longueur for a in contour), 1)
    l_sac = blocs.couture(ctx.coutures, sac.nom, contour, sac.nom, [], longueur_2=perim)
    for cc in ctx.coutures:
        if cc["lettre"] == l_sac:
            cc["bords"] = 2
    blocs.couture(ctx.coutures, passepoil.nom, [passepoil.aretes[0]], sac.nom, [sac.aretes[4]], montage=True)
    _remarque(ctx, f"Poche passepoilée {'de poitrine' if variante == 'poitrine' else ('de hanche' if variante == 'hanche' else 'de dos')} : bouche {_fmt(b)} cm, "
                   f"passepoil coupé {_fmt(b + 4)} x 6 cm (plié en 2, entoilé), sac {_fmt(b + 4)} x {_fmt(sac_h)} cm. "
                   "Poser le passepoil à cheval sur le trait de la bouche, piquer le sac par-dessus, fendre entre les piqûres (jusqu'aux coins en V), "
                   "retourner, piquer les triangles de coins. Valeurs provisoires (à confirmer avec la styliste).")



# --- Fentes -------------------------------------------------------------------------------


def _ouvrir_et_fendre(ctx, host: Piece, h: float, etiquette: str) -> Arete:
    """Transforme la pliure de `host` en couture de milieu (piece coupee en 2) et laisse les `h` cm du bas ouverts."""
    c = to.Cadre(host)
    if c.pli is None:
        raise TransformationImpossible(f"« {host.nom} » n'est pas coupee au pli : fente de milieu impossible.")
    if h > (c.haut - c.bas) * 0.7:
        raise TransformationImpossible(f"Fente de {_fmt(h)} cm trop haute pour « {host.nom} » ({_fmt(round(c.haut - c.bas, 1))} cm).")
    pli = c.pli
    pli.role = ""
    lettre = blocs.couture(ctx.coutures, host.nom, [pli], host.nom, [], longueur_2=0.0)
    haut_e, bas_e = to.couper_arete(host, pli, c.bas + h)
    bas_e.lettre, bas_e.role = "", "fente"
    host.quantite = 2
    host.consigne = "Couper 2 (en vis-à-vis)"
    for cc in ctx.coutures:
        if cc["lettre"] == lettre:
            cc["longueur_1"] = cc["longueur_2"] = round(haut_e.longueur, 1)
            cc["bords"] = 2
    to.repere(host, np.array([[c.x_pli + c.sens * 0.8, c.bas], [c.x_pli + c.sens * 0.8, c.bas + h]]),
              f"fente ouverte : {_fmt(h)} cm")
    to.repere(host, np.array([[c.x_pli, c.bas + h], [c.x_pli + c.sens * 3.0, c.bas + h]]), "arrêt de la fente")
    return bas_e


def _prolonger_au_bord(piece: Piece, lettre: str, haut: bool) -> None:
    """Apres `ouvrir_pli`, le bord de croisure est relie au reste par deux petits bords (haut et bas) : celui qui se
    coud (le haut d'une jupe, le bas d'une ceinture) recoit la lettre de la couture, pour que sa longueur compte."""
    i = next(k for k, a in enumerate(piece.aretes) if a.role == "croisure")
    voisins = [piece.aretes[(i - 1) % len(piece.aretes)], piece.aretes[(i + 1) % len(piece.aretes)]]
    e = max(voisins, key=lambda a: a.pts[:, 1].mean()) if haut else min(voisins, key=lambda a: a.pts[:, 1].mean())
    e.lettre = lettre


def pose_fente(ctx, variante: str, r: dict) -> None:
    h = r["hauteur_cm"]
    if ctx.style.get("fente_cm") and variante.startswith("dos"):
        raise TransformationImpossible("La fente du dos est deja tracee par le reglage « Fente dos » : choisir l'un ou l'autre.")
    if variante == "cote":
        noms = (("Jupe devant", "Jupe dos"), ("Pantalon devant", "Pantalon dos"), ("Devant", "Dos"))
        paire = next(((to.trouver(ctx.pieces, a), to.trouver(ctx.pieces, b)) for a, b in noms
                      if to.trouver(ctx.pieces, a) and to.trouver(ctx.pieces, b)), None)
        if paire is None:
            raise TransformationImpossible("Pas de devant et de dos : pas de couture de cote ou ouvrir.")
        modif = []
        for host in paire:
            c = to.Cadre(host)
            e = c.arete_de_cote()
            if e is None or not e.lettre:
                raise TransformationImpossible(f"Couture de cote introuvable sur « {host.nom} ».")
            if h > (c.haut - c.bas) * 0.6:
                raise TransformationImpossible(f"Fente de {_fmt(h)} cm trop haute pour « {host.nom} ».")
            lettre = e.lettre
            haut_e, bas_e = to.couper_arete(host, e, c.bas + h)
            bas_e.lettre, bas_e.role = "", "fente"
            modif.append(lettre)
            xs = c.x_cote(c.bas + h)
            to.repere(host, np.array([[xs - c.sens * 2.5, c.bas + h], [xs + c.sens * 0.3, c.bas + h]]),
                      f"arrêt de la fente de côté : {_fmt(h)} cm")
        to.recalculer(ctx.pieces, [cc for cc in ctx.coutures if cc["lettre"] in set(modif)])
        _remarque(ctx, f"Fentes de côté de {_fmt(h)} cm : coudre la couture de côté seulement jusqu'au repère d'arrêt (renforcer par un point d'arrêt), "
                       "laisser le bas ouvert, ourler les bords de la fente à 1 cm puis l'ourlet du bas.")
        return
    if variante in ("dos", "dos_sous_patte"):
        host = to.trouver(ctx.pieces, "Jupe dos", "Pantalon dos")
        if host is None or ctx.base.programme not in BAS:
            raise TransformationImpossible("La fente de milieu dos se pose sur une jupe (ou un pantalon).")
        if ctx.base.programme == "pantalon":
            raise TransformationImpossible("Pas de fente de milieu dos sur un pantalon.")
        bord_fente = _ouvrir_et_fendre(ctx, host, h, "dos")
        if variante == "dos_sous_patte":
            l = r["sous_patte_cm"]
            sp = to.polygone_en_piece("sous_patte_fente", "Sous-patte de fente", [(0, 0), (l, 0), (l, h), (0, h)], 1,
                                      "Couper 1")
            ctx.pieces.append(sp)
            bord_sp = next(x for x in sp.aretes if abs(x.pts[0][0]) < 1e-6 and abs(x.pts[-1][0]) < 1e-6)
            blocs.couture(ctx.coutures, sp.nom, [bord_sp], host.nom, [bord_fente], montage=True)
        _remarque(ctx, f"Fente de milieu dos de {_fmt(h)} cm : le dos est coupé en 2 (couper 2, pas au pli) avec 1,5 cm de couture au milieu. "
                       + (f"Sous-patte de {_fmt(r['sous_patte_cm'])} cm de large cousue sur l'un des côtés (le côté qui passe dessus est celui du « dessus » de la fente) ; "
                          if variante == "dos_sous_patte" else "Sans sous-patte : les deux bords de la fente se croisent librement, ourler chacun à 1 cm ; ")
                       + "coudre le milieu jusqu'au repère d'arrêt.")
        return
    if variante == "devant":
        host = to.trouver(ctx.pieces, "Jupe devant")
        if host is None or ctx.base.programme not in BAS or ctx.base.programme == "pantalon":
            raise TransformationImpossible("La fente de milieu devant se pose sur une jupe.")
        _ouvrir_et_fendre(ctx, host, h, "devant")
        _remarque(ctx, f"Fente de milieu devant de {_fmt(h)} cm : le devant est coupé en 2 (couper 2, pas au pli) avec 1,5 cm de couture au milieu ; "
                       "coudre le milieu jusqu'au repère d'arrêt, ourler les bords de la fente à 1 cm.")
        return
    if variante == "portefeuille":
        host = to.trouver(ctx.pieces, "Jupe devant")
        if host is None or ctx.base.programme not in BAS or ctx.base.programme == "pantalon":
            raise TransformationImpossible("Le portefeuille se fait sur une jupe.")
        from .geometrie import ouvrir_pli
        croisure = r["croisure_cm"]
        ceinture = to.trouver(ctx.pieces, "Ceinture devant")
        lettre_taille = None
        if ceinture is not None:
            lettre_taille = next((c["lettre"] for c in ctx.coutures if {c["piece_1"], c["piece_2"]} == {ceinture.nom, host.nom}), None)
        milieu = ouvrir_pli(host, croisure, 1.0, role_bord="croisure")
        if milieu is None:
            raise TransformationImpossible("« Jupe devant » n'est pas coupee au pli.")
        host.quantite = 2
        host.consigne = "Couper 2 (en vis-à-vis)"
        to.repere(host, milieu, "milieu devant (le bord extérieur est le bord de croisure)")
        txt_ceinture = ""
        if ceinture is not None and lettre_taille:
            _prolonger_au_bord(host, lettre_taille, haut=True)
            if ouvrir_pli(ceinture, croisure, 1.0, role_bord="croisure") is None:
                raise TransformationImpossible("« Ceinture devant » n'est pas coupee au pli : portefeuille impossible.")
            _prolonger_au_bord(ceinture, lettre_taille, haut=False)
            ceinture.quantite = 2
            ceinture.consigne = "Couper 2 (en vis-à-vis)"
            to.recalculer(ctx.pieces, [c for c in ctx.coutures if c["lettre"] == lettre_taille])
            for cc in ctx.coutures:
                if cc["lettre"] == lettre_taille:
                    cc["croisure_cm"] = croisure
            bout = next(a for a in ceinture.aretes if a.role == "croisure")
            liens = blocs.rectangle_nomme("liens_portefeuille", "Lien de portefeuille", round(bout.longueur, 1), r["lien_cm"], 2,
                                          "Couper 2 (plier en 2 dans la longueur)")
            ctx.pieces.append(liens)
            lettre_lien = blocs.couture(ctx.coutures, ceinture.nom, [bout], liens.nom, [liens.aretes[0]], montage=True)
            long_c = round(sum(a.longueur for a in ceinture.aretes if a.lettre == lettre_taille), 1)
            txt_ceinture = (f" Ceinture devant : 2 pièces (une par moitié) de {_fmt(long_c)} cm chacune, soit la moitié de devant + {_fmt(croisure)} cm "
                            f"de croisure (couture {lettre_taille}) ; la ceinture entière fait donc le tour de taille + {_fmt(2 * croisure)} cm de recouvrement. "
                            f"Coudre un lien (couture {lettre_lien}) au bout de chaque ceinture, côté croisure.")
        else:
            liens = blocs.rectangle_nomme("liens_portefeuille", "Lien de portefeuille", 5.0, r["lien_cm"], 2,
                                          "Couper 2 (plier en 2 dans la longueur)")
            ctx.pieces.append(liens)
            txt_ceinture = (" Cette jupe n'a pas de ceinture : finir le haut des deux moitiés par un biais ou une parementure, "
                            "coudre les liens sur le bord de croisure, en haut.")
        _remarque(ctx, f"Jupe portefeuille : chaque moitié de devant déborde de {_fmt(croisure)} cm au-delà du milieu (croisure totale "
                       f"{_fmt(2 * croisure)} cm). Ourler le bord de croisure et le bas en biais." + txt_ceinture
                       + f" Liens de {_fmt(r['lien_cm'])} cm. Valeurs provisoires.")
        return
    raise TransformationImpossible(f"Variante de fente inconnue : {variante}.")


# --- Formes de manche ---------------------------------------------------------------------

PRESETS_MANCHE = {   # tete_cm, largeur_bas, largeur_milieu  (a confirmer avec la styliste)
    "bouffante_tete": (5.0, 1.0, 1.0),
    "bouffante_bas": (0.0, 1.7, 1.0),
    "ballon": (4.0, 1.6, 1.2),
    "papillon": (0.0, 2.0, 1.0),
    "cloche": (0.0, 2.0, 1.0),
}


def _analyse_manche(ctx):
    m = to.trouver(ctx.pieces, "Manche")
    if m is None:
        raise TransformationImpossible(
            f"« {ctx.base.label} » n'a pas de manche : choisir d'abord une manche (courte, au coude, trois-quarts ou longue).")
    to.fusionner_eclats(m)      # un petit bout de couture (0,3 cm) peut couper la tete en 3 bords sur certains corps
    montees = {c["lettre"] for c in ctx.coutures if c.get("manche") and c["piece_1"] != c["piece_2"]}
    tete = [a for a in m.aretes if a.lettre in montees]
    if not tete:
        raise TransformationImpossible("Tête de manche introuvable.")
    a = m.anneau()
    bas, haut = float(a[:, 1].min()), float(a[:, 1].max())
    y_bras = min(float(e.pts[:, 1].min()) for e in tete)
    xs = np.concatenate([e.pts[e.pts[:, 1] < y_bras + 0.5][:, 0] for e in tete])
    centre = float((xs.min() + xs.max()) / 2)
    demi = float((xs.max() - xs.min()) / 2)
    return m, tete, bas, haut, y_bras, centre, demi


def _longueurs_tete(m, tete) -> float:
    return sum(e.longueur for e in tete)


def _deformation_manche(centre, demi, y_bas, y_bras, y_haut, tete_cm, k_bas, k_mil, debut=0.0, lisse=False):
    """Deformation de la manche : bas elargi (k_bas, k_mil) et tete rehaussee de `tete_cm` (sans toucher a la largeur de la tete :
    l'ampleur de la tete, elle, est ajoutee par `_tete_ecartee`). `lisse` : la largeur part en douceur de la ligne d'aisselle."""
    zone = max(y_bras - debut - y_bas, 1.0)

    def f(pts):
        x, y = pts[:, 0], pts[:, 1]
        t = np.clip((y_bras - debut - y) / zone, 0.0, 1.0)
        if debut > 0 or lisse:
            t = t * t * (3 - 2 * t)          # depart en douceur (coude, ou ligne d'aisselle)
        w = 1.0 + (k_bas - 1.0) * t + (k_mil - 1.0) * np.sin(np.pi * t)
        s = np.clip((y - y_bras) / max(y_haut - y_bras, 1.0), 0.0, 1.0)
        g = np.clip(1.0 - ((x - centre) / max(demi, 1.0)) ** 2, 0.0, 1.0)
        out = pts.copy()
        out[:, 0] = centre + (x - centre) * w
        out[:, 1] = y + tete_cm * g * s
        return out
    return f


def _lisser(pts: np.ndarray, passes: int = 40, pas: float = 0.5) -> np.ndarray:
    """Adoucit une polyligne (les deux bouts ne bougent pas) : reechantillonnage tous les `pas` cm puis lissage."""
    pts = np.asarray(pts, dtype=float)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    n = max(int(round(cum[-1] / pas)), 4)
    xs = np.linspace(0.0, cum[-1], n + 1)
    q = np.column_stack([np.interp(xs, cum, pts[:, 0]), np.interp(xs, cum, pts[:, 1])])
    for _ in range(passes):
        q[1:-1] = (q[:-2] + 2 * q[1:-1] + q[2:]) / 4.0
    return q


def _bezier(p0, p1, p2, p3, n: int = 28) -> np.ndarray:
    t = np.linspace(0.0, 1.0, n)[:, None]
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3


def _demi_tete_ecartee(pts: np.ndarray, cx: float, y_sommet: float, rehaut: float, theta: float, fraction: float):
    """Une moitie de tete (de l'aisselle au sommet), « coupee et ecartee » : le bas de la tete (jusqu'a `fraction` de la longueur)
    garde sa courbe d'origine, tournee de `theta` autour du point d'aisselle ; le milieu est redessine en un dome qui monte
    de `rehaut` cm. Rend la nouvelle moitie, ou None si la tete deborde du milieu."""
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    t = fraction * cum[-1]
    k = min(max(int(np.searchsorted(cum, t, side="right") - 1), 0), len(pts) - 2)
    u = (t - cum[k]) / max(seg[k], 1e-9)
    J = pts[k] + u * (pts[k + 1] - pts[k])
    tangente = pts[k + 1] - pts[k]
    bas = np.vstack([pts[:k + 1], J])
    A = pts[0]
    gauche = A[0] < cx
    ang = theta if gauche else -theta
    c, sn = math.cos(ang), math.sin(ang)
    R = np.array([[c, -sn], [sn, c]])
    bas_r = A + (bas - A) @ R.T
    tg = tangente @ R.T
    tg = tg / max(np.linalg.norm(tg), 1e-9)
    Jp = bas_r[-1]
    if (cx - Jp[0]) * (1 if gauche else -1) < 1.0:
        return None
    sommet = np.array([cx, y_sommet + rehaut])
    d = float(np.linalg.norm(sommet - Jp))
    h2 = 0.5 * abs(sommet[0] - Jp[0])
    dome = _bezier(Jp, Jp + tg * 0.4 * d, sommet + np.array([h2 if not gauche else -h2, 0.0]), sommet)
    return np.vstack([bas_r[:-1], dome])


def _tete_ecartee(m: Piece, tete: list, y_bras: float, centre: float, rehaut: float, ampleur: float, fraction: float = 0.3):
    """Remplace la tete de manche par une tete bouffante : longueur = ancienne + `ampleur`, sommet rehausse de `rehaut` cm.
    Rend (nouvelle longueur, y du sommet avant, y du sommet apres)."""
    chaine = _chaine_tete(m, tete)
    if chaine is None or len(tete) != 2:
        raise TransformationImpossible("Tête de manche inattendue : forme bouffante impossible sur cette manche.")
    i_top = int(np.argmax(chaine[:, 1]))
    haut_av = float(chaine[i_top, 1])
    moitie_1, moitie_2 = chaine[:i_top + 1], chaine[i_top:][::-1]     # chacune va de l'aisselle au sommet
    L0 = float(sum(np.linalg.norm(np.diff(h, axis=0), axis=1).sum() for h in (moitie_1, moitie_2)))
    cible = L0 + ampleur

    def construire(theta):
        a = _demi_tete_ecartee(moitie_1, centre, haut_av, rehaut, theta, fraction)
        b = _demi_tete_ecartee(moitie_2, centre, haut_av, rehaut, theta, fraction)
        if a is None or b is None:
            return None, None
        longueur = float(sum(np.linalg.norm(np.diff(h, axis=0), axis=1).sum() for h in (a, b)))
        return (a, b), longueur
    res, lg = construire(0.0)
    theta = 0.0
    if res is None:
        raise TransformationImpossible("Tête de manche trop étroite pour la rehausser.")
    if lg < cible:
        lo, hi = 0.0, math.radians(70)
        res_hi, lg_hi = construire(hi)
        while res_hi is None and hi > math.radians(5):      # trop ecarte : la tete passerait le milieu
            hi *= 0.85
            res_hi, lg_hi = construire(hi)
        if res_hi is None or lg_hi < cible:
            raise TransformationImpossible("L'ampleur demandée pour la tête de manche est trop grande pour cette manche : la réduire.")
        for _ in range(40):
            mid = (lo + hi) / 2
            r_mid, l_mid = construire(mid)
            if r_mid is None or l_mid > cible:
                hi = mid
            else:
                lo = mid
        theta = lo
        res, lg = construire(theta)
    a, b = res
    entier = np.vstack([a, b[::-1][1:]])            # de l'aisselle d'un cote a l'aisselle de l'autre, par le sommet
    n_a = len(a)
    premiere, seconde = entier[:n_a], entier[n_a - 1:]
    premiere_arete = next(e for e in m.aretes if any(e is t for t in tete))
    deuxieme_arete = next(e for e in m.aretes if any(e is t for t in tete) and e is not premiere_arete)
    if np.linalg.norm(premiere_arete.pts[0] - premiere[0]) > 0.05:      # la chaine etait dans l'autre sens
        premiere, seconde = seconde[::-1], premiere[::-1]
    premiere_arete.pts, premiere_arete.courbe = premiere.copy(), True
    deuxieme_arete.pts, deuxieme_arete.courbe = seconde.copy(), True
    m.coupe = ligne_de_coupe(m, 1.0)
    return haut_av, haut_av + rehaut, math.degrees(theta)


def _deformer_manche(m: Piece, f) -> None:
    """Applique la deformation aux bords ET aux reperes (la ligne du milieu de manche doit suivre la tete)."""
    blocs.deformer(m, list(m.aretes), f)
    m.reperes = [(f(np.asarray(pts, dtype=float)), txt) for pts, txt in m.reperes]


def _chaine_tete(m: Piece, tete: list) -> np.ndarray:
    """Points de la tete de manche (bords montes a l'emmanchure), dans l'ordre du contour."""
    pts = None
    for e in m.aretes:
        if any(e is t for t in tete):
            pts = e.pts if pts is None else np.vstack([pts, e.pts[1:]])
    return pts


def _sous_ligne(pts: np.ndarray, f0: float, f1: float) -> np.ndarray:
    """Partie de la polyligne comprise entre les fractions f0 et f1 de sa longueur."""
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    a, b = f0 * cum[-1], f1 * cum[-1]
    xs = np.linspace(a, b, 24)
    return np.column_stack([np.interp(xs, cum, pts[:, 0]), np.interp(xs, cum, pts[:, 1])])


# --- Poignets de la base (chemise) --------------------------------------------------------------


def _poignets_de_base(ctx) -> list:
    return [p for p in ctx.pieces if p.nom.startswith("Poignet") and p.nom != "Poignet de manche"]


def _retirer_poignets(ctx) -> bool:
    """Le bas de manche change : le poignet de la base n'a plus de bord ou se coudre. On le retire, avec sa consigne."""
    ps = _poignets_de_base(ctx)
    if not ps:
        return False
    noms = {p.nom for p in ps}
    ctx.pieces[:] = [p for p in ctx.pieces if not any(p is q for q in ps)]
    ctx.coutures[:] = [c for c in ctx.coutures if not ({c["piece_1"], c["piece_2"]} & noms)]
    ctx.remarques[:] = [t for t in ctx.remarques if not t.startswith("Poignet :")]
    return True


def _froncer_sur_poignet(ctx, m: Piece) -> tuple[float, float] | None:
    """Bas de manche froncé sur le poignet de la base : declare la couture (froncee) et rend (bas de manche, poignet)."""
    ps = _poignets_de_base(ctx)
    bas = _bas_de_manche(m)
    if not ps or not bas:
        return None
    pg = ps[0]
    e = max(pg.aretes, key=lambda a: a.longueur)
    larg = sum(a.longueur for a in bas)
    lettre = blocs.couture(ctx.coutures, m.nom, bas, pg.nom, [e], montage=True, longueur_2=e.longueur)
    for cc in ctx.coutures:
        if cc["lettre"] == lettre:
            cc["longueur_1"], cc["longueur_2"] = round(larg, 1), round(e.longueur, 1)
            cc["froncee"] = True
    ctx.remarques[:] = [t for t in ctx.remarques if not t.startswith("Poignet :")]
    return larg, e.longueur


def _bas_de_manche(m):
    return [e for e in m.aretes if not e.lettre and e.pts[:, 1].max() - e.pts[:, 1].min() < 0.5]


AMPLEUR_TETE = {"bouffante_tete": 12.0, "ballon": 6.0}   # cm de tete en plus de l'emmanchure (provisoire)


def pose_manche(ctx, variante: str, r: dict) -> None:
    m, tete, y_bas, y_haut, y_bras, centre, demi = _analyse_manche(ctx)
    avant_tete = _longueurs_tete(m, tete)
    hors_bras = y_bras - y_bas
    if variante == "evasee":
        if not blocs.evaser_manche(ctx.pieces, ctx.coutures, r["evasement"]):
            raise TransformationImpossible("La manche est trop courte (moins de 3 cm sous l'aisselle) pour être évasée.")
        sans = _retirer_poignets(ctx)
        _remarque(ctx, f"Manches évasées : bas élargi {_fmt(r['evasement'])} fois, tête inchangée ; arrondir le bas et ourler fin."
                       + (" Pas de poignet : le poignet de la chemise est retiré." if sans else ""))
        return
    if variante in ("volant", "poignet_fronce"):
        _manche_avec_bande(ctx, variante, r, m, tete, y_bas, y_bras, centre)
        return
    tete_cm, k_bas, k_mil = PRESETS_MANCHE[variante]
    if r["tete_cm"] >= 0:
        tete_cm = r["tete_cm"]
    if r["largeur_bas"] >= 1:
        k_bas = r["largeur_bas"]
    if r["largeur_milieu"] >= 1:
        k_mil = r["largeur_milieu"]
    ampleur = r["ampleur_tete_cm"] if r["ampleur_tete_cm"] >= 0 else AMPLEUR_TETE.get(variante, 0.0)
    if variante == "papillon":
        L = r["longueur_cm"]
        cible = y_haut - L
        if cible > y_bras - 2.0:
            raise TransformationImpossible(f"Manche papillon de {_fmt(L)} cm : la manche demandée est déjà plus courte que cela, ou le papillon descendrait sous l'aisselle de moins de 2 cm.")
        if cible > y_bas + 0.5:
            m_new, _ = to.retirer(m, box(-1000, -1000, 1000, cible))
            i = next(k for k, x in enumerate(ctx.pieces) if x is m)
            m_new.nom, m_new.cle = m.nom, m.cle
            ctx.pieces[i] = m_new
            m = m_new
            y_bas = cible
            tete = [a for a in m.aretes if a.lettre in {c["lettre"] for c in ctx.coutures if c.get("manche") and c["piece_1"] != c["piece_2"]}]
            hors_bras = y_bras - y_bas
    if variante == "ballon" and hors_bras < 15:
        raise TransformationImpossible("Manche ballon : la manche est trop courte (il faut au moins 15 cm sous l'aisselle, donc une manche au coude ou plus longue) : "
                                       "sur une manche plus courte le bas élargi forme une aile au lieu d'un ballon. Choisir une manche plus longue, ou la forme « bouffante (tête) ».")
    if variante == "cloche":
        debut = min(r["debut_cm"], max(hors_bras - 3.0, 0.0))
        if hors_bras < 15:
            raise TransformationImpossible("Manche cloche : la manche est trop courte (il faut au moins 15 cm sous l'aisselle).")
    else:
        debut = 0.0
    if hors_bras < 3 and (k_bas > 1 or k_mil > 1):
        k_bas = k_mil = 1.0
    # tete bouffante : on ajoute l'ampleur au milieu de la tete (coupe et ecarte), le bas de la tete garde sa courbe
    ecartee = ampleur > 0 and tete_cm > 0.05
    f = _deformation_manche(centre, demi, y_bas, y_bras, y_haut, 0.0 if ecartee else tete_cm, k_bas, k_mil, debut,
                            lisse=(variante == "papillon"))
    _deformer_manche(m, f)
    theta = 0.0
    if ecartee:
        haut_av, haut_ap, theta = _tete_ecartee(m, tete, y_bras, centre, tete_cm, ampleur)
        # les reperes de la tete (ligne du milieu) suivent le sommet
        m.reperes = [(np.column_stack([q[:, 0], np.where(q[:, 1] > y_bras, q[:, 1] + (haut_ap - haut_av) * (q[:, 1] - y_bras) / max(haut_av - y_bras, 1.0), q[:, 1])]), t)
                     for q, t in ((np.asarray(q, dtype=float), t) for q, t in m.reperes)]
    if variante in ("papillon", "cloche"):
        # le bas s'evase : l'angle qui se formait a la ligne d'aisselle est adouci (le bas du dessous de bras est lisse)
        lettres_dessous = {c["lettre"] for c in ctx.coutures if c.get("manche") and c["piece_1"] == c["piece_2"] == m.nom}
        for e in m.aretes:
            if e.lettre in lettres_dessous:
                e.pts, e.courbe = _lisser(e.pts), True
    blocs.recalculer_coutures(ctx.pieces, ctx.coutures, ("Manche",))
    apres_tete = _longueurs_tete(m, tete)
    larg_bas = sum(e.longueur for e in _bas_de_manche(m))
    notes = []
    if tete_cm > 0.05:
        ex = apres_tete - avant_tete
        chaine = _chaine_tete(m, tete)
        if chaine is not None and len(chaine) >= 2:
            to.repere(m, _sous_ligne(chaine, 0.17, 0.83), f"froncer la tête ici (+{_fmt(round(ex, 1))} cm d'ampleur)")
        notes.append(f"tête rehaussée de {_fmt(tete_cm)} cm" + (f" et écartée (le bas de la tête garde sa courbe, tournée de {_fmt(round(theta))}°)" if theta > 0.5 else "")
                     + f" : froncer {_fmt(round(apres_tete, 1))} cm de tête de manche pour les coudre sur "
                     f"{_fmt(round(avant_tete, 1))} cm d'emmanchure (ampleur {_fmt(round(ex, 1))} cm répartie entre les repères du haut)")
    if k_bas > 1.05 or k_mil > 1.05:
        notes.append(f"largeur du bas ×{_fmt(k_bas)}" + (f", milieu ×{_fmt(k_mil)}" if k_mil > 1.05 else ""))
    nom = {"bouffante_tete": "bouffante (tête)", "bouffante_bas": "bouffante (bas)", "ballon": "ballon", "papillon": "papillon", "cloche": "cloche"}[variante]
    texte = f"Manches {nom} : " + " ; ".join(notes) if notes else f"Manches {nom}."
    if variante in ("bouffante_bas", "ballon"):
        sur = _froncer_sur_poignet(ctx, m)
        if sur is not None:
            texte += (f". Bas de manche froncé ({_fmt(round(sur[0], 1))} cm) sur le poignet de la chemise ({_fmt(round(sur[1], 1))} cm, 4 pièces : "
                      "dessus et dessous de 2 poignets) ; la fente de manche de la base est gardée de 10 cm au bas de la couture arrière, le froncé remplace les plis")
        else:
            texte += ". Bas froncé sur un élastique (coulisse de 2 cm) ou sur un poignet : longueur à mesurer sur la cliente (tour de bras + aisance)."
    if variante in ("papillon", "cloche"):
        sans = _retirer_poignets(ctx)
        texte += ". Arrondir le bas de la manche, ourler fin (1 cm)." + (" Pas de poignet : le poignet de la chemise est retiré." if sans else "")
    _remarque(ctx, texte)


def _manche_avec_bande(ctx, variante, r, m, tete, y_bas, y_bras, centre):
    """Volant (bande froncee, ourlet fin) ou poignet froncé : on raccourcit la manche de la hauteur de la bande et
    on lui coud une bande dont la longueur depend du bas de manche."""
    h = r["hauteur_poignet_cm"] if variante == "poignet_fronce" else r["hauteur_cm"]
    if y_bras - y_bas - h < 3:
        raise TransformationImpossible("La manche est trop courte pour recevoir cette bande (il reste moins de 3 cm sous l'aisselle).")
    y_cut = y_bas + h
    m_new, _ = to.retirer(m, box(-1000, -1000, 1000, y_cut))
    i = next(k for k, x in enumerate(ctx.pieces) if x is m)
    ctx.pieces[i] = m_new
    m = m_new
    # largeur elargie du bas de la manche raccourcie
    if variante == "poignet_fronce" and r["largeur_bas"] >= 1:
        f = _deformation_manche(centre, 1.0, y_cut, y_bras, y_cut + 100, 0.0, r["largeur_bas"], 1.0)
        # la tete ne bouge pas : seul le bas (sous l'aisselle) est elargi
        _deformer_manche(m, f)
    nouveau = next((e for e in m.aretes if not e.lettre and abs(e.pts[:, 1].mean() - y_cut) < 0.3 and e.role != "pli"), None)
    if nouveau is None:
        raise TransformationImpossible("Impossible de reconnaître le nouveau bord de la manche après coupe.")
    larg = nouveau.longueur
    if variante == "volant":
        L = larg * r["ampleur"]
        bande = blocs.piece_depuis("volant_manche", "Volant de manche", [
            blocs.droite((0, 0), (L, 0), role="ourlet_fin"), blocs.droite((L, 0), (L, h)), blocs.droite((L, h), (0, h)),
            blocs.droite((0, h), (0, 0))], 2, "Couper 2 (une bande par manche)")
        lettre_haut = blocs.couture(ctx.coutures, m.nom, [nouveau], bande.nom, [bande.aretes[2]], montage=True, longueur_2=L)
        blocs.couture(ctx.coutures, bande.nom, [bande.aretes[1]], bande.nom, [bande.aretes[3]])
        for cc in ctx.coutures:
            if cc["lettre"] == lettre_haut:
                cc["longueur_1"], cc["longueur_2"] = round(larg, 1), round(L, 1)
        nom, txt = "à volant", (f"Volant de {_fmt(h)} cm de haut sur {_fmt(round(L, 1))} cm de long (ampleur ×{_fmt(r['ampleur'])}) : coudre les petits côtés, "
                                f"ourler fin, froncer le haut sur {_fmt(round(larg, 1))} cm et le coudre au bas de la manche. La manche est raccourcie de {_fmt(h)} cm.")
    else:
        L = max(r["tour_main_cm"], 8.0)
        bande = blocs.piece_depuis("poignet_manche", "Poignet de manche", [
            blocs.droite((0, 0), (L, 0)), blocs.droite((L, 0), (L, 2 * h)), blocs.droite((L, 2 * h), (0, 2 * h)),
            blocs.droite((0, 2 * h), (0, 0))], 2, "Couper 2 (plier en 2 dans la hauteur)")
        lettre_haut = blocs.couture(ctx.coutures, m.nom, [nouveau], bande.nom, [bande.aretes[0]], montage=True, longueur_2=L)
        for cc in ctx.coutures:
            if cc["lettre"] == lettre_haut:
                cc["longueur_1"], cc["longueur_2"] = round(larg, 1), round(L, 1)
        nom, txt = "à poignet froncé", (f"Poignet de {_fmt(h)} cm fini sur {_fmt(L)} cm (tour de main : valeur provisoire) : froncer le bas de manche "
                                        f"({_fmt(round(larg, 1))} cm) sur le poignet. Fermeture par bouton ou ouverture de 8 cm si le poignet est étroit.")
    ctx.pieces.append(bande)
    blocs.recalculer_coutures(ctx.pieces, ctx.coutures, ("Manche",))
    for cc in ctx.coutures:
        if cc["lettre"] == lettre_haut:
            cc["longueur_1"], cc["longueur_2"] = round(larg, 1), round(L, 1)
            cc["froncee"] = True
    if _retirer_poignets(ctx):
        txt += " Le poignet de la chemise est retiré : il est remplacé par " + ("le volant." if variante == "volant" else "ce poignet.")
    _remarque(ctx, f"Manches {nom} : " + txt)


# --- Pinces deplacees ------------------------------------------------------------------------


def _scinder_arete_en(arete: Arete, p: np.ndarray) -> tuple[Arete, Arete]:
    """Deux aretes (meme lettre, meme role) qui se rejoignent au point de `arete` le plus proche de p."""
    pts = arete.pts
    meilleur, i_m, foot = 1e18, 0, pts[0]
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        d = b - a
        n2 = float(d @ d)
        t = 0.0 if n2 < 1e-12 else min(max(float((p - a) @ d) / n2, 0.0), 1.0)
        m = a + t * d
        dist = float(np.linalg.norm(p - m))
        if dist < meilleur:
            meilleur, i_m, foot = dist, i, m
    p1 = np.vstack([pts[:i_m + 1], foot]) if np.linalg.norm(pts[i_m] - foot) > 1e-6 else pts[:i_m + 1]
    p2 = np.vstack([foot, pts[i_m + 1:]]) if np.linalg.norm(pts[i_m + 1] - foot) > 1e-6 else pts[i_m + 1:]
    if len(p1) < 2 or len(p2) < 2:
        raise TransformationImpossible("Le point visé est trop près d'un coin pour y poser une pince.")
    c = lambda q: Arete(q, arete.courbe and len(q) > 2, arete.src, arete.role, arete.lettre, arete.marge, arete.nom_bord)  # noqa: E731
    return c(p1), c(p2)


def _rot(pts, centre, ang):
    c, s = math.cos(ang), math.sin(ang)
    r = np.array([[c, -s], [s, c]])
    return (np.asarray(pts) - centre) @ r.T + centre


def _pince_poitrine(host: Piece):
    for d in host.pinces:
        corde = d["b"] - d["a"]
        if abs(corde[1]) > abs(corde[0]):
            return d
    return None


def _cible(ctx, host: Piece, c: to.Cadre, aretes: list[Arete], variante: str, r: dict, apex: np.ndarray):
    """(arete visee, point P) pour chaque variante."""
    montees = {cc["lettre"] for cc in ctx.coutures if cc.get("manche") and host.nom in (cc["piece_1"], cc["piece_2"]) and cc["piece_1"] != cc["piece_2"]}
    def sur(e, frac, depuis_fin=False):
        pts = e.pts
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        cum = np.concatenate([[0], np.cumsum(seg)])
        t = (1 - frac if depuis_fin else frac) * cum[-1]
        k = int(np.searchsorted(cum, t, side="right") - 1)
        k = min(max(k, 0), len(pts) - 2)
        u = (t - cum[k]) / max(seg[k], 1e-9)
        return pts[k] + u * (pts[k + 1] - pts[k])
    libres = [e for e in aretes if e.role not in ("corde",)]
    if variante == "taille":
        enc = to.encoches_de_taille(host)
        if enc:
            raise TransformationImpossible(to.texte_encoche(host, enc[0]) + " : y déplacer la pince de poitrine donnerait deux creux "
                                           "côte à côte. Choisir une autre position (côté, épaule, emmanchure, encolure).")
        e = min((e for e in libres if e.role != "pli" and abs(e.pts[-1, 1] - e.pts[0, 1]) < 0.3 * max(e.longueur, 1) and e.pts[:, 1].mean() < c.bas + 2),
                key=lambda e: -e.longueur, default=None)
        if e is None:
            raise TransformationImpossible("Bord de taille introuvable sur le devant.")
        x = float(np.clip(apex[0], e.pts[:, 0].min() + 2, e.pts[:, 0].max() - 2))
        return e, np.array([x, float(e.pts[:, 1].mean())])
    if variante == "cote":
        e = c.arete_de_cote()
        if e is None:
            raise TransformationImpossible("Couture de côté introuvable.")
        y = apex[1] - r["hauteur_cm"]
        x = None
        for ee in libres:
            if ee.lettre == e.lettre and ee.pts[:, 1].min() <= y <= ee.pts[:, 1].max():
                e = ee
        pts = e.pts
        for i in range(len(pts) - 1):
            if (pts[i, 1] - y) * (pts[i + 1, 1] - y) <= 0 and pts[i, 1] != pts[i + 1, 1]:
                t = (y - pts[i, 1]) / (pts[i + 1, 1] - pts[i, 1])
                x = pts[i, 0] + t * (pts[i + 1, 0] - pts[i, 0])
                break
        if x is None:
            raise TransformationImpossible("Pas de couture de côté à cette hauteur : changer la hauteur de la pince.")
        return e, np.array([x, y])
    if variante == "emmanchure":
        e = next((e for e in libres if e.lettre in montees), None)
        if e is None:
            raise TransformationImpossible("Emmanchure introuvable sur le devant.")
        # on part du bas de l'emmanchure (cote de la couture de cote)
        ext = c.x_cote(float(e.pts[:, 1].min()))
        depuis_fin = abs(e.pts[-1, 0] - ext) < abs(e.pts[0, 0] - ext)
        return e, sur(e, r["position"], depuis_fin)
    if variante == "epaule":
        cand = [e for e in libres if e.lettre and e.lettre not in montees and e.pts[:, 1].mean() > c.haut - 8 and e.role != "pli"]
        e = max(cand, key=lambda e: e.pts[:, 1].mean(), default=None)
        if e is None:
            raise TransformationImpossible("Couture d'épaule introuvable sur le devant.")
        col = e.pts[np.argmin(np.abs(e.pts[:, 0] - c.x_mil))] if c.x_mil is not None else e.pts[0]
        depuis_fin = bool(np.linalg.norm(e.pts[-1] - col) < np.linalg.norm(e.pts[0] - col))
        return e, sur(e, r["position"], depuis_fin)
    if variante == "encolure":
        e = next((e for e in libres if not e.lettre and c.pli is not None and e.pts[:, 1].max() >= c.haut - 0.5
                  and (np.linalg.norm(e.pts[0] - c.pli.pts[:, :][np.argmax(c.pli.pts[:, 1])]) < 0.5
                       or np.linalg.norm(e.pts[-1] - c.pli.pts[:, :][np.argmax(c.pli.pts[:, 1])]) < 0.5) and e.role != "pli"), None)
        if e is None:
            e = next((e for e in libres if not e.lettre and e.courbe and e.pts[:, 1].mean() > c.haut - 15), None)
        if e is None:
            raise TransformationImpossible("Encolure introuvable sur le devant.")
        haut_cf = e.pts[np.argmin(np.abs(e.pts[:, 0] - (c.x_mil if c.x_mil is not None else e.pts[0, 0])))]
        depuis_fin = bool(np.linalg.norm(e.pts[-1] - haut_cf) < np.linalg.norm(e.pts[0] - haut_cf))
        return e, sur(e, r["position"], depuis_fin)
    if variante == "milieu_devant":
        e = c.pli
        if e is None:
            raise TransformationImpossible("Le devant n'est pas coupé au pli : pince de milieu devant impossible.")
        y = apex[1] + r["hauteur_cm"]
        return e, np.array([c.x_pli, y])
    raise TransformationImpossible(f"Variante de pince inconnue : {variante}.")


def pose_pince(ctx, variante: str, r: dict) -> None:
    host = to.trouver(ctx.pieces, "Devant")
    if host is None:
        raise TransformationImpossible(f"Pas de devant sur « {ctx.base.label} ».")
    if variante == "fronces":
        d = _pince_poitrine(host)
        if d is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de pince de poitrine à déplacer (le devant est droit, sans pince de côté).")
        k = next((i for i, e in enumerate(host.aretes) if e.role == "corde" and
                  {tuple(np.round(e.pts[0], 3)), tuple(np.round(e.pts[-1], 3))} == {tuple(np.round(d["a"], 3)), tuple(np.round(d["b"], 3))}), None)
        if k is None:
            raise TransformationImpossible("Bord de la pince introuvable sur le devant.")
        _pince_en_fronces(ctx, host, d, host.aretes[k], r)
        return
    nd = _pivoter_pince(ctx, host, variante, r)
    noms = {"taille": "à la taille", "cote": f"sur la couture de côté ({_fmt(r['hauteur_cm'])} cm sous la pointe)", "emmanchure": "dans l'emmanchure",
            "epaule": "à l'épaule", "encolure": "à l'encolure", "milieu_devant": "au milieu devant (le devant se coupe en 2, couture au milieu)"}
    _remarque(ctx, f"Pince de poitrine déplacée {noms[variante]} : ouverture {_fmt(round(nd['largeur'], 1))} cm, pointe au même endroit que l'ancienne (rotation autour de la pointe de l'ancienne pince, angle conservé). "
                   "L'ancienne ouverture est fermée : la couture de côté se prolonge.")
    if variante == "milieu_devant":
        host.quantite = 2
        host.consigne = "Couper 2 (en vis-à-vis)"


def _pivoter_pince(ctx, host: Piece, variante: str, r: dict) -> dict:
    d = _pince_poitrine(host)
    if d is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de pince de poitrine à déplacer (le devant est droit, sans pince de côté).")
    c = to.Cadre(host)
    apex = np.asarray(d["sommet"], dtype=float)
    # corde de la pince
    k = next((i for i, e in enumerate(host.aretes) if e.role == "corde" and
              {tuple(np.round(e.pts[0], 3)), tuple(np.round(e.pts[-1], 3))} == {tuple(np.round(d["a"], 3)), tuple(np.round(d["b"], 3))}), None)
    if k is None:
        raise TransformationImpossible("Bord de la pince introuvable sur le devant.")
    n0 = len(host.aretes)
    ring = host.aretes[k + 1:] + host.aretes[:k + 1]
    corde = ring.pop()          # le dernier est la corde
    A, B = corde.pts[0].copy(), corde.pts[-1].copy()
    if variante == "milieu_devant":
        # le milieu devant devient une couture : plus de pliure
        pli = c.pli
        if pli is None:
            raise TransformationImpossible("Le devant n'est pas coupé au pli : pince de milieu devant impossible.")
    e_t, P = _cible(ctx, host, c, ring, variante, r, apex)
    ia = next(i for i, e in enumerate(ring) if e is e_t)
    e1, e2 = _scinder_arete_en(e_t, P)
    P = e1.pts[-1].copy()
    ring[ia:ia + 1] = [e1, e2]
    X, Y = ring[:ia + 1], ring[ia + 1:]               # X : de B a P ; Y : de P a A
    # angle qui ferme la pince : B -> A
    ang_B = math.atan2(*(B - apex)[::-1])
    ang_A = math.atan2(*(A - apex)[::-1])
    phi = (ang_A - ang_B + math.pi) % (2 * math.pi) - math.pi
    pli_dans = lambda arc: any(e.role == "pli" for e in arc)  # noqa: E731
    long_ = lambda arc: sum(e.longueur for e in arc)  # noqa: E731
    pivoter_X = (not pli_dans(X)) if (pli_dans(X) != pli_dans(Y)) else (long_(X) <= long_(Y))
    arc = X if pivoter_X else Y
    ang = phi if pivoter_X else -phi
    arc_rot = [Arete(_rot(e.pts, apex, ang), e.courbe, e.src, e.role, e.lettre, e.marge, e.nom_bord) for e in arc]
    if pivoter_X:
        P2 = arc_rot[-1].pts[-1]
        chord = Arete(np.array([P2, P]), False, None, "corde", "", 1.0, "")
        nouveau = Y + arc_rot + [chord]
        a_pt, b_pt = P2, P
    else:
        P2 = arc_rot[0].pts[0]
        chord = Arete(np.array([P, P2]), False, None, "corde", "", 1.0, "")
        nouveau = X + [chord] + arc_rot
        a_pt, b_pt = P, P2
    if variante == "milieu_devant":
        # la pliure est coupee en deux par la pince : le devant se coupe en 2 avec une couture de milieu
        plis = [e for e in nouveau if e.role == "pli"]
        for e in plis:
            e.role = ""
        lettre = blocs.couture(ctx.coutures, host.nom, plis, host.nom, [], longueur_2=0.0)
        for cc in ctx.coutures:
            if cc["lettre"] == lettre:
                cc["longueur_1"] = cc["longueur_2"] = round(sum(e.longueur for e in plis), 1)
                cc["bords"] = 2
    ancien = list(host.aretes)
    host.aretes = nouveau
    poly = host.polygone()
    if not poly.is_valid or poly.area < 1:
        host.aretes = ancien
        raise TransformationImpossible("Le déplacement de la pince fait chevaucher le contour (angle trop grand pour cette position) : choisir une autre position.")
    # pinces : on retire la pince de poitrine, on pivote celles qui sont sur l'arc tourne
    autres = []
    ids_arc = {id(e) for e in arc}
    for dd in host.pinces:
        if dd is d:
            continue
        dd2 = {**dd}
        sur_arc = any(e.role == "corde" and (np.linalg.norm(e.pts[0] - dd["a"]) < 0.01 or np.linalg.norm(e.pts[0] - dd["b"]) < 0.01)
                      for e in arc)
        if sur_arc:
            for kk in ("a", "sommet", "b"):
                dd2[kk] = _rot(dd[kk][None, :], apex, ang)[0]
        autres.append(dd2)
    milieu = (a_pt + b_pt) / 2
    u = (milieu - apex) / max(np.linalg.norm(milieu - apex), 1e-9)
    ret = r["retrait_cm"]
    dist = float(np.linalg.norm(milieu - apex))
    nd = {"a": a_pt, "sommet": apex + u * min(ret, dist * 0.6), "b": b_pt, "largeur": float(np.linalg.norm(a_pt - b_pt)),
          "profondeur": dist - min(ret, dist * 0.6), "type": "pince"}
    host.pinces = autres + [nd]
    from .geometrie import ligne_de_coupe
    host.coupe = ligne_de_coupe(host, 1.0)
    return nd


def _pince_en_fronces(ctx, host: Piece, d: dict, corde: Arete, r: dict) -> None:
    """La pince n'est plus cousue : son ouverture devient du bord de couture, a froncer sur la piece voisine."""
    voisines = [e for e in host.aretes if e is not corde and e.lettre]
    precedent = next((host.aretes[(i - 1) % len(host.aretes)] for i, e in enumerate(host.aretes) if e is corde), None)
    suivant = next((host.aretes[(i + 1) % len(host.aretes)] for i, e in enumerate(host.aretes) if e is corde), None)
    if not precedent or not suivant or precedent.lettre != suivant.lettre or not precedent.lettre:
        raise TransformationImpossible("La pince n'est pas sur une couture continue : on ne peut pas la transformer en fronces.")
    corde.role, corde.lettre, corde.nom_bord = "", precedent.lettre, ""
    corde.marge = precedent.marge
    host.pinces = [x for x in host.pinces if x is not d]
    to.recalculer(ctx.pieces, [cc for cc in ctx.coutures if cc["lettre"] == precedent.lettre])
    for cc in ctx.coutures:
        if cc["lettre"] == precedent.lettre:
            cc["froncee"] = True
    ext = round(corde.longueur, 1)
    milieu = corde.pts.mean(axis=0)
    to.repere(host, np.array([precedent.pts[len(precedent.pts) // 2], milieu, suivant.pts[len(suivant.pts) // 2]]),
              f"froncer ici : ampleur {_fmt(ext)} cm")
    for q, t in ((corde.pts[0], "début des fronces"), (corde.pts[-1], "fin des fronces")):
        dedans = 1.0 if float(host.anneau()[:, 0].mean()) > float(q[0]) else -1.0      # trait horizontal vers l'interieur
        to.repere(host, np.array([q, q + np.array([dedans * 14.0, 0.0])]), t)
    _remarque(ctx, f"Pince de poitrine remplacée par des fronces : {_fmt(ext)} cm d'ampleur sur la couture de côté du devant, à froncer pour "
                   "l'ajuster à la longueur du dos (couture {0}). Plus de pince à coudre.".replace("{0}", precedent.lettre))

# --- Enregistrement -------------------------------------------------------------------

_BAS_ET_FRONT = trf.seulement(programmes=BAS | HAUTS_AVEC_DEVANT, pourquoi="il n'a pas de devant sur lequel poser une poche")
_BAS_SEUL = trf.seulement(programmes=BAS, pourquoi="la poche italienne se pose sur une jupe ou un pantalon")
_HAUTS_SEUL = trf.seulement(programmes=HAUTS_AVEC_DEVANT, pourquoi="la poche de poitrine se pose sur le devant d'un haut ou d'une robe")


def _ajout_ids() -> None:
    trf.enregistrer(Transformation(
        "pince_poitrine", "Pince de poitrine déplacée", 1, 10, ("taille", "cote", "emmanchure", "epaule", "encolure", "milieu_devant", "fronces"), (
            Reglage("retrait_cm", "Raccourcir la pince de N cm par rapport a l'ancienne pointe", 0.0, "cm", 0.0, 5.0, sources=("pivot a la pointe de l'ancienne pince",), provisoire=True),
            Reglage("hauteur_cm", "Côté : distance sous la pointe de poitrine ; milieu devant : au-dessus", 5.0, "cm", -10.0, 15.0, sources=(), provisoire=True),
            Reglage("position", "Emmanchure, épaule, encolure : position (0 = côté du corps ou du cou, 1 = bout)", 0.45, "", 0.1, 0.9, sources=(), provisoire=True)),
        pose_pince, trf.seulement(programmes={"haut_ajuste", "haut_basque", "robe_ajustee", "robe_cloche"},
                                  pourquoi="il n'a pas de pince de poitrine"),
        sources=("méthode classique de transfert de pince (pivot à la pointe de poitrine)",)))
    trf.enregistrer(Transformation(
        "manche", "Forme de manche", 1, 30, ("evasee", "bouffante_tete", "bouffante_bas", "ballon", "papillon", "cloche", "volant", "poignet_fronce"), (
            Reglage("evasement", "Evasee : le bas est elargi N fois", 1.6, "x", 1.1, 3.0, sources=("moteur Sur-MeZur (1,6)",), provisoire=True),
            Reglage("tete_cm", "Rehaussement de la tete (-1 : selon la forme)", -1.0, "cm", -1.0, 10.0, sources=(), provisoire=True),
            Reglage("ampleur_tete_cm", "Tête bouffante/ballon : cm de tête en plus de l'emmanchure (-1 : selon la forme)", -1.0, "cm", -1.0, 30.0,
                    sources=("dresspatternmaking.com (5 coupures x 4,5 cm, tete rehaussee d'autant)", "kehindeoni.substack.com (hauteur = ecartement)"), provisoire=True),
            Reglage("largeur_bas", "Largeur du bas (facteur, -1 : selon la forme)", -1.0, "x", -1.0, 3.5, sources=(), provisoire=True),
            Reglage("largeur_milieu", "Largeur du milieu (facteur, -1 : selon la forme)", -1.0, "x", -1.0, 2.0, sources=(), provisoire=True),
            Reglage("longueur_cm", "Papillon : longueur depuis l'epaule", 20.0, "cm", 10.0, 35.0, sources=(), provisoire=True),
            Reglage("debut_cm", "Cloche : le bas s'evase a partir de N cm sous l'aisselle", 22.0, "cm", 8.0, 45.0, sources=(), provisoire=True),
            Reglage("hauteur_cm", "Volant : hauteur", 8.0, "cm", 3.0, 25.0, sources=(), provisoire=True),
            Reglage("ampleur", "Volant : ampleur (longueur de bande / bas de manche)", 1.8, "x", 1.2, 3.0, sources=(), provisoire=True),
            Reglage("hauteur_poignet_cm", "Poignet froncé : hauteur finie", 4.0, "cm", 2.0, 8.0, sources=(), provisoire=True),
            Reglage("tour_main_cm", "Poignet froncé : longueur du poignet (tour de main)", 21.0, "cm", 14.0, 30.0, sources=(), provisoire=True)),
        pose_manche, trf.seulement(programmes={"haut_ajuste", "haut_basque", "chemise", "ample", "senator", "veste", "robe_ajustee", "robe_cloche"},
                                   pourquoi="il n'a pas de manche montee a l'emmanchure"),
        sources=("moteur Sur-MeZur (manches evasees)",)))
    trf.enregistrer(Transformation(
        "fente", "Fente", 1, 55, ("cote", "dos", "dos_sous_patte", "devant", "portefeuille"), (
            Reglage("hauteur_cm", "Hauteur de la fente (depuis l'ourlet)", 22.0, "cm", 8.0, 45.0,
                    sources=("DK jupe crayon (fente 22,5)", "moteur (18 a 30)"), provisoire=True),
            Reglage("sous_patte_cm", "Largeur de la sous-patte", 4.7, "cm", 3.0, 8.0, sources=("DK jupe crayon (4,7)",), provisoire=True),
            Reglage("croisure_cm", "Portefeuille : debord de chaque moitie au-dela du milieu", 10.0, "cm", 4.0, 25.0, sources=(), provisoire=True),
            Reglage("lien_cm", "Portefeuille : longueur d'un lien", 80.0, "cm", 40.0, 150.0, sources=(), provisoire=True)),
        pose_fente, trf.seulement(programmes=BAS | HAUTS_AVEC_DEVANT, pourquoi="il n'a pas de couture ou ouvrir"),
        sources=("DK jupe crayon (fente)", "moteur Sur-MeZur (fentes de cote)")))
    trf.enregistrer(Transformation(
        "poche_plaquee", "Poche plaquée", 1, 60, ("hanche", "dos"), _regl_plaquee(True), pose_plaquee, _BAS_ET_FRONT,
        sources=("DK Tailoring Book (blazer, gilet)", "moteur veste Sur-MeZur", "recettes/PARTICULARITES.md P1")))
    trf.enregistrer(Transformation(
        "poche_poitrine", "Poche de poitrine", 1, 61, ("plaquee",), (
            Reglage("largeur_cm", "Largeur de la poche finie", 11.5, "cm", 7.0, 16.0, sources=("moteur veste",), provisoire=True),
            Reglage("hauteur_cm", "Hauteur de la poche finie", 12.5, "cm", 7.0, 18.0, sources=("moteur veste",), provisoire=True),
            Reglage("au_dessus_poitrine_cm", "Haut de la poche au-dessus de la ligne de poitrine", 4.0, "cm", -2.0, 12.0,
                    sources=("moteur veste",), provisoire=True),
            Reglage("ecart_milieu_cm", "Ecart entre le milieu devant et la poche", 8.0, "cm", 3.0, 20.0, sources=("moteur veste",), provisoire=True),
            Reglage("rabat_cm", "Rabat du haut", 3.0, "cm", 1.0, 6.0, sources=("DK blazer rabat",), provisoire=True),
            Reglage("forme", "Forme du bas", "arrondie", "", choix=("arrondie", "carree", "pointue"), provisoire=False)),
        pose_poitrine, _HAUTS_SEUL, sources=("moteur veste Sur-MeZur", "DK blazer (poche poitrine)")))
    trf.enregistrer(Transformation(
        "poche_cote", "Poche dans la couture de côté", 1, 62, ("standard",), (
            Reglage("ouverture_cm", "Longueur de l'ouverture", 16.0, "cm", 10.0, 24.0, sources=("DK jupe crayon (bouche 14,4)",), provisoire=True),
            Reglage("descente_cm", "Haut de l'ouverture sous la ligne de taille", 4.0, "cm", 0.0, 30.0, sources=("usage courant",), provisoire=True),
            Reglage("largeur_sac_cm", "Largeur du sac", 18.0, "cm", 12.0, 30.0, sources=("DK jupe crayon (18,8)",), provisoire=True),
            Reglage("hauteur_sac_cm", "Hauteur du sac", 22.0, "cm", 14.0, 40.0, sources=("DK jupe crayon (20,0)", "DK pantalon (29)"), provisoire=True)),
        pose_cote, _BAS_ET_FRONT, sources=("DK jupe crayon", "DK pantalon droit femme")))
    trf.enregistrer(Transformation(
        "poche_italienne", "Poche italienne (en biais)", 1, 63, ("standard",), (
            Reglage("ecart_taille_cm", "Ouverture : distance de la couture de côté, à la taille", 9.0, "cm", 5.0, 14.0, sources=("DK jupe crayon (12)",), provisoire=True),
            Reglage("descente_cote_cm", "Ouverture : descente sur la couture de côté", 12.0, "cm", 7.0, 20.0, sources=("DK jupe crayon (8)",), provisoire=True),
            Reglage("parement_cm", "Largeur du parement le long de l'ouverture", 6.0, "cm", 3.0, 11.0, sources=("DK jupe crayon (parement 10,8 x 17,4)",), provisoire=True),
            Reglage("sac_largeur_cm", "Largeur du sac et du côté devant (au bas)", 19.4, "cm", 12.0, 30.0, sources=("DK jupe crayon (côté devant 19,4 ; sac 18,8)",), provisoire=True),
            Reglage("sac_hauteur_cm", "Hauteur du sac et du côté devant, depuis la taille", 20.5, "cm", 14.0, 35.0, sources=("DK jupe crayon (côté devant 20,5 ; sac 20,0)",), provisoire=True)),
        pose_italienne, _BAS_SEUL, sources=("DK jupe crayon", "DK pantalon droit femme")))
    trf.enregistrer(Transformation(
        "poche_passepoilee", "Poche passepoilée", 1, 64, ("hanche", "poitrine", "dos"), (
            Reglage("bouche_cm", "Longueur de la bouche", 13.0, "cm", 8.0, 20.0, sources=("DK gilet (15-2)", "DK pantalon dos (15-2)"), provisoire=False),
            Reglage("descente_cm", "Haut de la bouche sous la ligne de taille", 8.0, "cm", 2.0, 30.0, sources=("usage courant",), provisoire=True),
            Reglage("ecart_cote_cm", "Ecart entre la couture de côté et la bouche", 7.0, "cm", 2.0, 20.0, sources=("usage courant",), provisoire=True),
            Reglage("au_dessus_poitrine_cm", "Poitrine : haut de la bouche au-dessus de la ligne de poitrine", 3.0, "cm", -2.0, 12.0, sources=("usage courant",), provisoire=True),
            Reglage("ecart_milieu_cm", "Poitrine : écart du milieu devant", 9.0, "cm", 3.0, 20.0, sources=("usage courant",), provisoire=True),
            Reglage("inclinaison_cm", "Hanche : inclinaison de la bouche", 0.0, "cm", 0.0, 4.0, sources=(), provisoire=True),
            Reglage("sac_hauteur_cm", "Hauteur du sac", 15.0, "cm", 10.0, 30.0, sources=("DK pantalon (15)",), provisoire=True),
            Reglage("nombre", "Nombre de poches", 2, "", choix=(1, 2), provisoire=False)),
        pose_passepoilee, _BAS_ET_FRONT, sources=("DK blazer", "DK gilet", "DK pantalon droit femme")))


_ajout_ids()


from . import transformations_manches  # noqa: F401,E402  (manche kimono et raglan, 22/12)
