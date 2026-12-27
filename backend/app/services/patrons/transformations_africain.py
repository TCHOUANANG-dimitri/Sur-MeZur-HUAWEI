"""Specificites africaines du lot 3 : senator (panneau, patte, revers de manche, col rond ou mao) et kaba camerounais
(empiecement arrondi fronce, bas a volants). 24/12/2026.

Principes :
- on COMPOSE l'existant : la poche de poitrine (lot 1), les formes de manche papillon et volant (lot 1) et la poche dans la couture de cote
  (lot 1) se posent sur le senator et le kaba tels quels (voir tests/test_transformations_africain.py) ; ici on ne code que ce qui manque ;
- aucun patron de base n'est modifie : tout se fait sur la ligne de COUTURE, apres le trace de base ;
- les valeurs en cm sont PROVISOIRES tant qu'il n'y a pas deux sources concordantes (le champ `provisoire` le dit).

Le kaba reutilise les fonctions generales (24/12) : la decoupe de l'empiecement vient de transformations_empiecements (`_decouper`)
et le volant du bas de transformations_volants (`pose_volant`, variante droit fronce). Ne restent ici que les regles propres au kaba
(profondeur automatique, limite sous l'aisselle, fronces de l'empiecement, texte pour le tailleur).
"""

from __future__ import annotations

import math

import numpy as np
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box

from . import blocs
from . import transf_outils as to
from . import transf_outils_lot3 as t3
from . import transformations as trf
from .geometrie import Arete, Piece, ligne_de_coupe
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import _analyse_manche, _fmt, _remarque, _bas_de_manche

SENATOR = trf.seulement(programmes={"senator"}, pourquoi="elle se pose sur la tunique senator (col mao, patte, empiècement)")


# --- Outils --------------------------------------------------------------------------------------------------------


def _aretes_sur(piece: Piece, geom, tol: float = 0.02) -> list[Arete]:
    """Bords de `piece` qui reposent entierement sur la ligne `geom` (bords neufs d'une decoupe)."""
    out = []
    for e in piece.aretes:
        if all(geom.distance(Point(p)) < tol for p in e.pts):
            out.append(e)
    return out


def _repere_fente(piece: Piece):
    """Repere « fente de patte » du devant du senator : (points, longueur) ou None."""
    for pts, t in piece.reperes:
        if t.startswith("fente de patte"):
            p = np.asarray(pts, dtype=float)
            return p, float(np.linalg.norm(p[-1] - p[0]))
    return None


def _retirer_remarque(ctx, debut: str) -> None:
    ctx.remarques[:] = [t for t in ctx.remarques if not t.startswith(debut)]


def _remplacer(ctx, ancien: Piece, nouveau: Piece) -> None:
    i = next(k for k, x in enumerate(ctx.pieces) if x is ancien)
    ctx.pieces[i] = nouveau


def _repere_dans_piece(piece: Piece, y: float, texte: str, marge: float = 0.4) -> None:
    """Trait horizontal a la hauteur `y`, arrete aux bords de la piece (moins `marge`) : il ne depasse pas sur le dessin."""
    a = piece.anneau()
    inter = piece.polygone().intersection(LineString([(float(a[:, 0].min()) - 5, y), (float(a[:, 0].max()) + 5, y)]))
    x0, _, x1, _ = inter.bounds
    piece.reperes.append((np.array([[x0 + marge, y], [x1 - marge, y]]), texte))


# --- Senator : panneau contraste -----------------------------------------------------------------------------------


def pose_senator_panneau(ctx, variante: str, r: dict) -> None:
    devant = to.trouver(ctx.pieces, "Devant")
    if devant is None or to.trouver(ctx.pieces, "Panneau devant") is not None:
        raise TransformationImpossible("Pas de devant entier sur ce senator : le panneau contrasté se pose sur le devant.")
    if to.trouver(ctx.pieces, "Empiècement devant") is not None:
        raise TransformationImpossible("Le devant de ce senator est coupé par un empiècement : le panneau contrasté se pose sur un devant entier "
                                       "(choisir l'empiècement « dos » ou « aucun »).")
    c = to.Cadre(devant)
    if c.pli is None:
        raise TransformationImpossible("Milieu devant introuvable sur le devant : panneau contrasté non posé.")
    L = float(r["largeur_cm"])
    demi = L / 2.0
    s = c.sens
    x_pli = c.x_pli
    x_cut = x_pli + s * demi
    pointe = r["forme_bas"] == "pointe"
    y_P = float(max(c.pli.pts[:, 1]))                                    # point de cou devant (haut de la pliure)
    fente = _repere_fente(devant)
    plein = variante == "plein"
    haut = float(r["hauteur_cm"])
    if plein:
        y_b = c.bas - 3.0
        pointe = False
    else:
        y_b = y_P - haut
        if y_b < c.bas + 12.0:
            raise TransformationImpossible(f"Le plastron de {_fmt(haut)} cm descend à moins de 12 cm de l'ourlet : choisir « plein » (jusqu'à l'ourlet) "
                                           "ou un plastron plus court.")
        if fente is not None and haut < fente[1] + 4.0 + (L * 0.9 if pointe else 0.0):
            raise TransformationImpossible(f"Le plastron ({_fmt(haut)} cm) doit descendre au moins {_fmt(round(fente[1] + 4.0 + (L * 0.9 if pointe else 0.0), 1))} cm "
                                           f"sous le point de cou pour couvrir la fente de patte ({_fmt(round(fente[1], 1))} cm) : l'allonger.")
    g, d = c.largeur_a(y_P - 20.0)
    reste = (d - x_cut) if s > 0 else (x_cut - g)
    if reste < 9.0:
        raise TransformationImpossible(f"Le panneau de {_fmt(L)} cm de large laisse moins de 9 cm de devant jusqu'à la couture de côté "
                                       f"({_fmt(round(reste, 1))} cm) : réduire la largeur.")
    for pts, t in devant.reperes:
        if t.startswith("poche"):
            xs = np.asarray(pts, dtype=float)[:, 0]
            if (float(xs.min()) < x_cut) if s > 0 else (float(xs.max()) > x_cut):
                raise TransformationImpossible("Le panneau recouvre la poche de poitrine : réduire la largeur du panneau ou éloigner la poche du milieu devant.")
    x_lo, x_hi = x_pli - s * 4.0, x_cut
    y_h = c.haut + 6.0
    if pointe:
        prof = L * 0.9
        pts = [(x_lo, y_h), (x_cut, y_h), (x_cut, y_b), (x_pli, y_b - prof), (x_lo, y_b - prof)]
    else:
        pts = [(x_lo, y_h), (x_cut, y_h), (x_cut, y_b), (x_lo, y_b)]
    zone = Polygon(pts)
    if not zone.is_valid:
        zone = zone.buffer(0)
    reste_p, retire = to.retirer(devant, zone)
    panneau = to._piece_de(retire, devant, "Panneau devant", "panneau_devant")
    panneau.quantite, panneau.consigne = 1, "Couper 1 au pli dans le tissu contrasté (+ 1 en entoilage)"
    reste_p.nom, reste_p.cle = "Devant", devant.cle
    cut = zone.exterior
    a_pan, a_dev = _aretes_sur(panneau, cut), _aretes_sur(reste_p, cut)
    # le bord du haut (zone au-dessus de la piece) ne compte pas : on ne garde que les bords qui sont vraiment neufs
    a_pan = [e for e in a_pan if e.role != "pli" and not e.lettre]
    a_dev = [e for e in a_dev if e.role != "pli" and not e.lettre]
    if not a_pan or not a_dev:
        raise TransformationImpossible("Impossible de découper le panneau proprement sur ce devant.")
    pli_reste = any(e.role == "pli" for e in reste_p.aretes)
    if not pli_reste:
        reste_p.quantite, reste_p.consigne = 2, "Couper 2 (en vis-à-vis : une moitié de chaque côté)"
    _remplacer(ctx, devant, reste_p)
    i = next(k for k, x in enumerate(ctx.pieces) if x is reste_p)
    ctx.pieces.insert(i + 1, panneau)
    lettre = blocs.couture(ctx.coutures, panneau.nom, a_pan, reste_p.nom, a_dev)
    to.recalculer(ctx.pieces, [cc for cc in ctx.coutures if cc["lettre"] == lettre])
    panneau.reperes.append((np.array([[x_pli + s * demi * 0.75, y_P - 33.0], [x_pli + s * demi * 0.75, y_P - 36.0]]),
                            "contraste"))
    long_txt = "jusqu'à l'ourlet" if plein else f"sur {_fmt(haut)} cm depuis le point de cou, bas en {'pointe' if pointe else 'ligne droite'}"
    _remarque(ctx, f"Panneau contrasté ({_fmt(L)} cm de large au milieu devant, {long_txt}) : le devant est coupé en deux pièces, le panneau (dans le tissu "
                   f"contrasté, au pli) et le devant (couture {lettre}). Coudre le panneau au devant avant de poser la patte, le col et la poche. "
                   "Le droit-fil du panneau est le même que celui du devant (même sens du motif).")


# --- Senator : patte decorative ------------------------------------------------------------------------------------


def _patte_forme(l: float, h: float, forme: str, pointe: float) -> list[Arete]:
    """Patte finie l x h (origine en bas a gauche, le haut est le bord cousu sous le col) ; bas droit, arrondi ou en pointe."""
    if forme == "pointe":
        return [blocs.droite((0, pointe), (l / 2, 0)), blocs.droite((l / 2, 0), (l, pointe)), blocs.droite((l, pointe), (l, h)),
                blocs.droite((l, h), (0, h)), blocs.droite((0, h), (0, pointe))]
    if forme == "arrondie":
        r = min(l / 2.0, 3.0)
        t = np.linspace(0, math.pi / 2, 10)
        gauche = np.column_stack([r - r * np.cos(t), r - r * np.sin(t)])
        droit = np.column_stack([l - r + r * np.sin(t), r - r * np.cos(t)])
        return [blocs.courbe(gauche), blocs.droite((r, 0), (l / 2, 0)), blocs.droite((l / 2, 0), (l - r, 0)), blocs.courbe(droit), blocs.droite((l, r), (l, h)),
                blocs.droite((l, h), (0, h)), blocs.droite((0, h), (0, r))]
    return [blocs.droite((0, 0), (l / 2, 0)), blocs.droite((l / 2, 0), (l, 0)), blocs.droite((l, 0), (l, h)), blocs.droite((l, h), (0, h)), blocs.droite((0, h), (0, 0))]


def pose_senator_patte(ctx, variante: str, r: dict) -> None:
    devant = to.trouver(ctx.pieces, "Devant")
    base = to.trouver(ctx.pieces, "Patte de boutonnage")
    if base is None:
        raise TransformationImpossible("Pas de patte de boutonnage à remplacer sur ce modèle.")
    fente = None
    for p in ctx.pieces:
        if p.nom in ("Devant", "Panneau devant"):
            fente = _repere_fente(p) or fente
    if fente is None:
        raise TransformationImpossible("Fente de patte introuvable sur le devant : la patte décorative ne peut pas être calée.")
    long_fente = fente[1]
    l = float(r["largeur_cm"])
    h = float(r["longueur_cm"]) if float(r["longueur_cm"]) > 0 else long_fente + 3.0
    if h < long_fente + 1.5:
        raise TransformationImpossible(f"La patte ({_fmt(round(h, 1))} cm) doit dépasser la fente de patte ({_fmt(round(long_fente, 1))} cm) d'au moins 1,5 cm.")
    pointe = min(l * 0.8, 4.0) if variante == "pointe" else 0.0
    aretes = _patte_forme(l, h, variante, pointe)
    nb = int(r["boutons"]) if int(r["boutons"]) > 0 else max(3, round(long_fente / 8))
    cons = "Couper 2 dans le tissu (+ 2 en doublure)"   # le montage est dit dans la remarque : une consigne longue debordait du dessin
    p = blocs.piece_depuis("patte_decorative", "Patte décorative", aretes, 2, cons)
    ys = np.linspace(h - 3.0, (pointe + 3.0) if pointe else 3.0, nb) if nb > 1 else np.array([h / 2])
    # surpiqure et boutons
    s = 0.6
    surp = np.array([[s, h - s], [s, pointe + s * 1.5 if variante == "pointe" else s], [l / 2, s if variante != "pointe" else 0.0 + s * 0.4], [l - s, pointe + s * 1.5 if variante == "pointe" else s], [l - s, h - s]])
    if variante == "droite" or variante == "arrondie":
        surp = np.array([[s, h - s], [s, s], [l - s, s], [l - s, h - s]])
    p.reperes.append((surp, ""))   # surpiqure a 0,6 cm : dite dans la consigne (une etiquette se tassait sur les boutons)
    for k, y in enumerate(ys):
        p.reperes.append((np.array([[l / 2 - 0.5, y], [l / 2 + 0.5, y]]), "bouton" if k == 0 else "•"))
    for e in p.aretes:
        e.nom_bord = ""
    _remplacer(ctx, base, p)
    contour = [e for e in p.aretes if not (abs(float(e.pts[0, 1]) - h) < 1e-6 and abs(float(e.pts[-1, 1]) - h) < 1e-6)]
    gauche = [e for e in contour if float(e.pts[:, 0].mean()) < l / 2]
    droit = [e for e in contour if float(e.pts[:, 0].mean()) > l / 2]
    # dessus et doublure se cousent sur tout le contour sauf le haut : moitie gauche et moitie droite (de meme longueur, la patte est symetrique)
    blocs.couture(ctx.coutures, p.nom, gauche, p.nom, droit, montage=True)
    _retirer_remarque(ctx, "Patte : fendre")
    forme_txt = {"pointe": "en pointe", "arrondie": "à bout arrondi", "droite": "à bout droit"}[variante]
    _remarque(ctx, f"Patte décorative {forme_txt} : {_fmt(l)} cm de large finis sur {_fmt(round(h, 1))} cm (fente de {_fmt(round(long_fente, 1))} cm, la patte la dépasse de "
                   f"{_fmt(round(h - long_fente, 1))} cm). Fendre le devant sur {_fmt(round(long_fente, 1))} cm au milieu, coudre chaque patte (dessus + doublure) "
                   f"endroit contre endroit sauf en haut, retourner, la poser sur la fente (la droite sur la gauche), surpiquer à 0,6 cm du bord (trait en pointillé) ; {nb} boutons repérés. "
                   "Si le panneau contrasté est demandé, couper la patte dans le même tissu que lui.")


# --- Senator : manches a revers ------------------------------------------------------------------------------------


def _lettre_dessous(ctx, m: Piece) -> str | None:
    s = {c["lettre"] for c in ctx.coutures if c.get("manche") and c["piece_1"] == c["piece_2"] == m.nom}
    return sorted(s)[0] if s else None


def pose_senator_revers(ctx, variante: str, r: dict) -> None:
    if any(p.nom in ("Revers de manche", "Volant de manche", "Poignet de manche") for p in ctx.pieces):
        raise TransformationImpossible("Le bas de manche est déjà occupé (volant, poignet ou revers) : un seul bas de manche à la fois.")
    m, tete, y_bas, y_haut, y_bras, centre, demi = _analyse_manche(ctx)
    h = float(r["hauteur_cm"])
    bas_aretes = _bas_de_manche(m)
    if not bas_aretes:
        raise TransformationImpossible("Bas de manche introuvable : le revers ne peut pas être posé.")
    if y_bras - y_bas < h + 8.0:
        raise TransformationImpossible(f"La manche est trop courte pour un revers de {_fmt(h)} cm : il faut au moins {_fmt(h + 8)} cm sous l'aisselle "
                                       f"(il y en a {_fmt(round(y_bras - y_bas, 1))}). Choisir une manche plus longue ou un revers plus bas.")
    poly = m.polygone()
    if not poly.is_valid:
        poly = poly.buffer(0)
    bande = poly.intersection(box(-1000.0, y_bas, 1000.0, y_bas + h))
    ext = affinity.scale(bande, xfact=1.0, yfact=-1.0, origin=(0.0, y_bas))
    lettre_a = _lettre_dessous(ctx, m)
    if variante == "meme_tissu":
        nouveau = poly.union(ext).buffer(1e-3, join_style=2).buffer(-1e-3, join_style=2)
        if nouveau.geom_type != "Polygon":
            raise TransformationImpossible("Le revers ne se raccorde pas proprement à la manche.")
        m_new = to._piece_de(nouveau, m, m.nom, m.cle)
        m_new.quantite, m_new.consigne, m_new.miroirs = m.quantite, m.consigne, m.miroirs
        m_new.droit_fil = m.droit_fil
        libres = [e for e in m_new.aretes if not e.lettre and e.role == "" and float(e.pts[:, 1].max()) < y_bas + 1e-3]
        cotes = [e for e in libres if abs(e.pts[-1, 1] - e.pts[0, 1]) > 0.5 * max(e.longueur, 1e-9)]
        fond = [e for e in libres if not any(e is x for x in cotes)]
        if len(cotes) < 2 or not fond:
            raise TransformationImpossible("Impossible de reconnaître les bords du revers après la coupe.")
        for e in cotes:
            e.lettre = lettre_a or ""
        for e in fond:
            e.role = "ourlet_fin"
        _remplacer(ctx, m, m_new)
        if lettre_a:
            to.recalculer(ctx.pieces, [c for c in ctx.coutures if c["lettre"] == lettre_a])
        blocs.recalculer_coutures(ctx.pieces, ctx.coutures, ("Manche",))
        _repere_dans_piece(m_new, y_bas, "pli du revers (rabattre vers l'extérieur)")
        txt = (f"Revers de manche de {_fmt(h)} cm, coupé d'un seul tenant avec la manche : le bas de la manche est prolongé de {_fmt(h)} cm "
               f"(en miroir de la manche, donc plus large vers le bas). Coudre le dessous de manche en entier (couture {lettre_a}), "
               f"ourler fin (1 cm) le bord du revers, rabattre le revers vers l'extérieur sur le pli et le fixer à la couture par quelques points. "
               f"La longueur de manche finie reste celle de la base.")
    else:
        cle = "revers_manche"
        piece = to._piece_de(ext, m, "Revers de manche", cle)
        piece.quantite, piece.consigne, piece.miroirs, piece.reperes = 2, "Couper 2 dans le tissu contrasté (+ 2 en entoilage)", {}, []
        piece.droit_fil = m.droit_fil
        def dans(e, liste):
            return any(e is x for x in liste)
        libres = [e for e in piece.aretes if not e.lettre]
        verticaux = [e for e in libres if abs(e.pts[-1, 1] - e.pts[0, 1]) > 0.5 * max(e.longueur, 1e-9)]
        horiz = [e for e in libres if not dans(e, verticaux)]
        haut_e = [e for e in horiz if float(e.pts[:, 1].min()) > y_bas - 1e-3]
        fond = [e for e in horiz if not dans(e, haut_e)]
        cotes = verticaux
        if not haut_e or len(cotes) != 2 or not fond:
            raise TransformationImpossible("Impossible de découper le revers proprement sur cette manche.")
        for e in fond:
            e.role = "ourlet_fin"
        lt = blocs.couture(ctx.coutures, m.nom, bas_aretes, piece.nom, haut_e, montage=True)
        blocs.couture(ctx.coutures, piece.nom, [cotes[0]], piece.nom, [cotes[1]])
        _repere_dans_piece(piece, y_bas - 1.2, "couture au bas de manche")
        ctx.pieces.append(piece)
        txt = (f"Revers de manche contrasté de {_fmt(h)} cm : bande rapportée (2 pièces, une par manche, tissu contrasté), plus large vers le bas pour couvrir la "
               f"manche une fois rabattue. Fermer chaque revers (couture des côtés), le coudre au bas de la manche (couture {lt}), ourler fin le bord libre (1 cm), "
               f"rabattre vers l'extérieur et fixer par quelques points à la couture de la manche.")
    _retirer_remarque(ctx, "Poignet :")
    _remarque(ctx, txt)


# --- Senator : col rond ou mao ------------------------------------------------------------------------------------------


def pose_senator_col(ctx, variante: str, r: dict) -> None:
    col = to.trouver(ctx.pieces, "Col mao")
    if col is None:
        raise TransformationImpossible("Pas de col mao sur ce modèle : rien à remplacer.")
    g = next((e for e in col.aretes if e.lettre), None)
    if g is None:
        raise TransformationImpossible("Couture du col introuvable sur ce modèle.")
    lettre = g.lettre
    couture = next(c for c in ctx.coutures if c["lettre"] == lettre)
    demi = float(g.longueur)
    if variante == "mao":
        h = float(r["hauteur_cm"])
        nouveau = blocs.col_mao(demi, h, float(r["releve_cm"]))
        for e in nouveau.aretes:
            if e.nom_bord == "":
                e.nom_bord = ""
        nouveau.aretes[0].lettre = lettre
        _remplacer(ctx, col, nouveau)
        couture["longueur_1"] = round(float(nouveau.aretes[0].longueur), 1)
        _retirer_remarque(ctx, "Col mao :")
        _remarque(ctx, f"Col mao : {_fmt(round(2 * demi, 1))} cm de tour d'encolure tracé ; col de {_fmt(h)} cm de haut (relevé de {_fmt(float(r['releve_cm']))} cm vers le devant), "
                       "milieu dos au pli, coins du devant arrondis. Entoiler un des deux cols.")
        return
    # col rond : pas de col ; l'encolure du senator (tracee au ras du cou) est finie au biais
    devants = [p for p in ctx.pieces if p.nom in ("Devant", "Panneau devant")]
    arriere = to.trouver(ctx.pieces, "Empiècement dos") or to.trouver(ctx.pieces, "Dos")
    if not devants or arriere is None:
        raise TransformationImpossible("Devant ou dos introuvable : le biais d'encolure ne peut pas être posé.")
    haut_dev = max(float(p.anneau()[:, 1].max()) for p in devants)

    def libres_du_cou(p, haut):
        return [e for e in p.aretes if not e.lettre and e.role == "" and e.courbe and float(e.pts[:, 1].mean()) > haut - 14.0]
    aretes_cou = [(p, libres_du_cou(p, haut_dev)) for p in devants] + [(arriere, libres_du_cou(arriere, float(arriere.anneau()[:, 1].max())))]
    ef = [e for p, l in aretes_cou[:-1] for e in l]
    ed = aretes_cou[-1][1]
    if not ef or not ed:
        raise TransformationImpossible("Bord d'encolure introuvable sur le devant ou le dos : le biais ne peut pas être posé.")
    ctx.pieces[:] = [p for p in ctx.pieces if p is not col]
    _retirer_remarque(ctx, "Col mao :")
    L = float(sum(e.longueur for e in ef) + sum(e.longueur for e in ed))
    w = float(r["largeur_biais_cm"])
    bande = blocs.rectangle_nomme("biais_enc_senator", "Biais d'encolure", round(L, 2), w, 2,
                                  "Couper 2 dans le biais du tissu (une bande par côté, jointes au milieu dos)")
    bande.droit_fil = 45.0
    ctx.pieces.append(bande)
    noms = " + ".join([p.nom for p in devants] + [arriere.nom])
    blocs.couture(ctx.coutures, bande.nom, [bande.aretes[0]], noms, ef + ed, montage=True)   # lettre neuve : G n'est pas encore libre
    ctx.coutures[:] = [c for c in ctx.coutures if c["lettre"] != lettre]
    _remarque(ctx, f"Col rond (sans col) : l'encolure du senator, tracée au ras du cou ({_fmt(round(2 * L, 1))} cm de tour), est finie par un biais de {_fmt(w)} cm "
                   f"de large coupé dans le biais (2 bandes de {_fmt(round(L, 1))} cm). Coudre les épaules, poser le biais endroit contre endroit sur l'encolure, "
                   "retourner à l'intérieur et surpiquer. La tête passe par la fente de patte (fermée par les boutons).")


# --- Kaba : outils --------------------------------------------------------------------------------------------------------

KABA = trf.seulement(ids={"kaba_simple"}, pourquoi="elle coupe un kaba d'un seul tenant (le kaba à empiècement a déjà le sien, le kaba à étages ses étages)")
KABA_VOLANT = trf.seulement(ids={"kaba_simple", "kaba_empiece"}, pourquoi="le volant se pose au bas d'un kaba simple ou à empiècement (le kaba à étages a déjà ses étages)")
FRONCES_KABA = {"legeres": 1.3, "moyennes": 1.6, "fortes": 2.0}


def _epurer(piece: Piece) -> None:
    """Enleve les points doubles et les bouts de segment de moins de 0,5 mm que la découpe laisse aux extrémités des bords
    (ils faisaient croire à un bord continu avec une marche de ligne de coupe). Les extrémités des bords ne bougent pas."""
    for e in piece.aretes:
        pts = [np.asarray(q, dtype=float) for q in e.pts]
        sortie = [pts[0]]
        for q in pts[1:-1]:
            if float(np.linalg.norm(q - sortie[-1])) > 0.05:
                sortie.append(q)
        while len(sortie) > 1 and float(np.linalg.norm(pts[-1] - sortie[-1])) <= 0.05:
            sortie.pop()
        sortie.append(pts[-1])
        if len(sortie) != len(pts):
            e.pts = np.array(sortie)
    piece.coupe = ligne_de_coupe(piece, 1.0)


def _elargir_pli(piece: Piece, ajout: float) -> Arete:
    """Elargit la piece a la pliure de `ajout` cm (bande ajoutee). Rend le bord horizontal du HAUT de la bande."""
    avant = {id(e) for e in piece.aretes}
    blocs._elargir_au_pli(piece, ajout)
    nouveaux = [e for e in piece.aretes if id(e) not in avant and e.role != "pli"]
    return max(nouveaux, key=lambda e: float(e.pts[:, 1].mean()))


# --- Kaba : empiecement arrondi fronce --------------------------------------------------------------------------------------


def pose_kaba_empiecement(ctx, variante: str, r: dict) -> None:
    from .transformations_empiecements import _decouper   # import tardif (meme raison que les volants)

    devant, dos = to.trouver(ctx.pieces, "Devant"), to.trouver(ctx.pieces, "Dos")
    if devant is None or dos is None or to.trouver(ctx.pieces, "Empiècement devant") or to.trouver(ctx.pieces, "Empiècement dos"):
        raise TransformationImpossible("Ce kaba a déjà un empiècement : l'empiècement arrondi remplace celui du kaba simple.")
    h_poitrine = float(ctx.mes.get("hauteur_poitrine") or ctx.corps.get("bust_line") or 0.0)
    creux = float(r["creux_cm"])
    facteur = FRONCES_KABA[r["fronces"]]
    noms = ("Devant", "Dos") if variante == "devant_et_dos" else ("Devant",)
    # pièces concernées : cadre et profondeur d'emmanchure de chacune (le dos sert aussi en variante « devant »)
    pre = []
    for nom in noms + (("Dos",) if variante == "devant" else ()):
        piece = to.trouver(ctx.pieces, nom)
        c = to.Cadre(piece)
        if c.pli is None:
            raise TransformationImpossible(f"« {nom} » n'est pas une pièce au pli : empiècement arrondi impossible.")
        try:
            y_arm = t3.y_emmanchure(ctx, piece)
        except TransformationImpossible:
            y_arm = c.haut - float(ctx.corps.get("armscye_depth") or 20.0)
        pre.append((nom, piece, c, y_arm))
    # le bord du bas, au côté, doit rester à 3 cm au moins sous l'aisselle : D - creux >= profondeur d'aisselle + 3
    D_mini_aisselle = max(float(c.haut - y_arm) for _, _, c, y_arm in pre) + 3.0 + creux
    if float(r["profondeur_cm"]) > 0:
        D = float(r["profondeur_cm"])
        if not 14.0 <= D <= 34.0:
            raise TransformationImpossible(f"Profondeur d'empiècement de {_fmt(round(D, 1))} cm hors limites (14 à 34 cm sous le haut de l'épaule ; 0 = automatique).")
    else:
        # automatique : hauteur de poitrine, descendue si besoin pour rester sous l'aisselle, plafonnée à 34 cm
        D = min(max(h_poitrine, D_mini_aisselle, 14.0), 34.0)
    infos = []
    for nom, piece, c, y_arm in pre:
        droit = nom == "Dos" and variante == "devant"
        y_centre = c.haut - D
        y_cote = y_centre + creux
        if y_cote > y_arm - 3.0 + 1e-6:
            raise TransformationImpossible(
                f"Sur « {nom} », l'empiècement arrondi remonte jusqu'à {_fmt(round(c.haut - y_cote, 1))} cm sous l'épaule au côté, alors que l'aisselle est à "
                f"{_fmt(round(c.haut - y_arm, 1))} cm : il couperait l'emmanchure. Descendre l'empiècement ou réduire le creux (au moins 3 cm sous l'aisselle).")
        infos.append((piece, c, y_centre, y_cote, droit))
    # la decoupe (ligne arrondie ou droite, couture, crans) est celle de l'empiecement general ; les fronces sont propres au kaba
    resultats = []
    for piece, c, y_centre, y_cote, droit in infos:
        nom = piece.nom
        forme = "droit" if droit else "arrondi"
        coupe = _decouper(ctx, nom, forme, {"profondeur_cm": c.haut - y_cote, "creux_cm": 0.0 if droit else creux, "largeur_cm": 18.0})
        haut, bas = to.trouver(ctx.pieces, coupe["haut"]), to.trouver(ctx.pieces, nom)
        lettre = coupe["lettre"]
        _epurer(haut)
        _epurer(bas)
        L = sum(e.longueur for e in bas.aretes if e.lettre == lettre)
        x_pli = to.Cadre(bas).x_pli
        horiz = _elargir_pli(bas, L * (facteur - 1.0))
        horiz.lettre = lettre
        decale = to.Cadre(bas).x_pli - x_pli          # le cran de milieu suit la nouvelle pliure
        bas.reperes = [(pts + np.array([decale, 0.0]) if t == "cran de milieu" else pts, t) for pts, t in bas.reperes]
        _repere_dans_piece(bas, float(y_centre) - 2.5, "froncer jusqu'à la longueur de l'empiècement")
        haut.consigne = haut.consigne + " (+ 1 en doublure)"
        bas.decalage = piece.decalage + D
        cc = next(x for x in ctx.coutures if x["lettre"] == lettre)
        cc["longueur_1"], cc["longueur_2"] = round(L, 1), round(L * facteur, 1)
        cc["bords"], cc["froncee"] = cc["bords"] + 1, True
        resultats.append((nom, round(L, 1), round(L * facteur, 1), lettre))
    txt = "; ".join(f"{n} : le bas est froncé de {_fmt(L1)} cm (empiècement) à {_fmt(L2)} cm, couture {let}" for n, L1, L2, let in resultats)
    _remarque(ctx, f"Empiècement arrondi froncé : le bord du bas de l'empiècement descend de {_fmt(round(D, 1))} cm sous l'épaule au milieu devant et remonte de "
                   f"{_fmt(creux)} cm vers le côté ({'dos droit à la hauteur du côté' if variante == 'devant' else 'même forme au dos'}). "
                   f"Fronces : le bas du kaba est élargi ×{_fmt(facteur)} ; {txt}. Passer deux fils de fronce, froncer sur l'empiècement, coudre. "
                   "Couper l'empiècement en double (doublure).")


# --- Kaba : bas a volants ------------------------------------------------------------------------------------------------------


def pose_kaba_volants(ctx, variante: str, r: dict) -> None:
    """Le volant du kaba est le volant general « droit fronce » (transformations_volants) pose sur le devant et le dos du kaba ;
    seuls les limites propres au kaba et le texte pour le tailleur restent ici."""
    from .transformations_volants import pose_volant   # import tardif : volants depend de lot3, qui importe ce module

    h = float(r["hauteur_cm"])
    amp = float(r["ampleur"])
    for nom in ("Devant", "Dos"):
        piece = to.trouver(ctx.pieces, nom)
        if piece is None:
            raise TransformationImpossible("Pas de devant et de dos entiers sur ce modèle : bas à volants impossible.")
        c = to.Cadre(piece)
        if h > 0.6 * (c.haut - c.bas) or (c.haut - c.bas) - h < 40.0:
            raise TransformationImpossible(f"Le volant de {_fmt(h)} cm est trop haut pour « {nom} » (il resterait moins de 40 cm au-dessus) : réduire sa hauteur.")
    # la fonction generale relit toutes les coutures a partir des bords lettres ; sur le kaba a empiecement, certaines visent « Devant » alors que
    # le bord est sur l'empiecement (elles tombaient a 0) : on ne garde la relecture que pour les cotes (devant/dos), le reste est remis
    longueurs = {cc["lettre"]: (cc["longueur_1"], cc["longueur_2"]) for cc in ctx.coutures}
    pose_volant(ctx, "droit_fronce", {"hauteur_cm": h, "ampleur": amp}, jupes=("Devant", "Dos"))
    for cc in ctx.coutures:
        noms = set(cc["piece_1"].split(" + ")) | set(cc["piece_2"].split(" + "))
        cote = noms <= {"Devant", "Dos", "Empiècement devant", "Empiècement dos"} and cc["piece_1"] != cc["piece_2"]
        if cc["lettre"] in longueurs and not (cote and noms & {"Devant", "Dos"} and 0 not in (cc["longueur_1"], cc["longueur_2"])):
            cc["longueur_1"], cc["longueur_2"] = longueurs[cc["lettre"]]
    ctx.remarques.pop()   # la remarque generale parle d'une jupe : remplacee ci-dessous
    vd, vb = to.trouver(ctx.pieces, "Volant devant"), to.trouver(ctx.pieces, "Volant dos")
    for v in (vd, vb):
        v.reperes = [(pts, t.replace("bord de la jupe", "bas du kaba")) for pts, t in v.reperes]
    lettre_cote = next(cc["lettre"] for cc in ctx.coutures if {cc["piece_1"], cc["piece_2"]} == {vd.nom, vb.nom})
    _retirer_remarque(ctx, "Longueur ")
    _remarque(ctx, f"Bas à volants : le bas du kaba est coupé à {_fmt(h)} cm de l'ourlet et remplacé par un volant de même hauteur (la longueur finie ne change pas). "
                   f"Volants devant ({_fmt(round(vd.aretes[0].longueur, 1))} cm) et dos ({_fmt(round(vb.aretes[0].longueur, 1))} cm), "
                   f"ampleur ×{_fmt(amp)} : fermer le côté des volants (couture {lettre_cote}), froncer le haut sur le bas du devant et du dos, coudre, ourler fin (1 cm). "
                   "Ne pas oublier : les côtés du kaba se ferment jusqu'au haut du volant.")


# --- Enregistrement ------------------------------------------------------------------------------------------------------


def _ajout_ids() -> None:
    src_panneau = ("usage courant des senators (panneau de devant dans un autre tissu)",)
    trf.enregistrer(Transformation(
        "senator_panneau", "Senator : panneau contrasté", 3, 91, ("plein", "plastron"), (
            Reglage("largeur_cm", "Largeur du panneau au milieu devant (total)", 10.0, "cm", 7.0, 24.0, sources=src_panneau, provisoire=True),
            Reglage("hauteur_cm", "Plastron : hauteur depuis le point de cou", 50.0, "cm", 25.0, 90.0, sources=(), provisoire=True),
            Reglage("forme_bas", "Plastron : bas du panneau", "droit", "", choix=("droit", "pointe"), provisoire=False)),
        pose_senator_panneau, SENATOR, sources=src_panneau))
    src_patte = ("RJLNQe77UGA (patte 1,5 po de large, 14 po de haut, pointe, fente 7 po + 1)", "RRpjnWCywME (petite patte 8 x 2 po)")
    trf.enregistrer(Transformation(
        "senator_patte", "Senator : patte décorative", 3, 92, ("pointe", "arrondie", "droite"), (
            Reglage("largeur_cm", "Largeur finie de la patte", 3.8, "cm", 2.5, 6.0, sources=src_patte, provisoire=True),
            Reglage("longueur_cm", "Longueur finie de la patte (-1 : fente + 3 cm)", -1.0, "cm", -1.0, 45.0, sources=src_patte[:1], provisoire=True),
            Reglage("boutons", "Nombre de boutons (0 : un tous les 8 cm)", 0, "", 0, 9, sources=("moteur Sur-MeZur (un bouton tous les 8 cm)",), provisoire=True)),
        pose_senator_patte, SENATOR, sources=src_patte))
    src_rev = ("revers de manche : bas prolongé en miroir de la manche (méthode classique du revers rabattu)",)
    trf.enregistrer(Transformation(
        "senator_revers", "Senator : manches à revers", 3, 93, ("meme_tissu", "contraste"), (
            Reglage("hauteur_cm", "Hauteur du revers (une fois rabattu)", 6.0, "cm", 3.0, 12.0, sources=src_rev, provisoire=True),),
        pose_senator_revers, SENATOR, sources=src_rev))
    src_col = ("moteur Sur-MeZur (col mao 4 cm)", "RRpjnWCywME@03:20 (biais d'encolure 1 po de large)", "4WrWRQ3BgKY@34:12 (biais 2,5 po)")
    trf.enregistrer(Transformation(
        "senator_col", "Senator : col rond ou mao", 3, 94, ("mao", "rond"), (
            Reglage("hauteur_cm", "Mao : hauteur du col", 4.0, "cm", 2.5, 7.0, sources=src_col[:1], provisoire=True),
            Reglage("releve_cm", "Mao : relevé du col vers le devant", 1.2, "cm", 0.0, 3.0, sources=src_col[:1], provisoire=True),
            Reglage("largeur_biais_cm", "Rond : largeur du biais d'encolure (coupé)", 3.0, "cm", 2.0, 5.0, sources=src_col[1:], provisoire=True)),
        pose_senator_col, SENATOR, sources=src_col))

    trf.enregistrer(Transformation(
        "kaba_empiecement", "Kaba : empiècement arrondi froncé", 3, 95, ("devant", "devant_et_dos"), (
            Reglage("profondeur_cm", "Profondeur de l'empiècement au milieu devant, sous l'épaule (0 : automatique = hauteur de poitrine, jamais au-dessus de l'aisselle)", 0.0, "cm", 0.0, 34.0,
                    sources=("gLwxBZuWWrc@04:45 (30 cm = hauteur de poitrine)", "moteur Sur-MeZur (kaba à empiècement)"), provisoire=True),
            Reglage("creux_cm", "Arrondi : de combien le bord du bas remonte du milieu vers le côté", 5.0, "cm", 0.0, 12.0, sources=(), provisoire=True),
            Reglage("fronces", "Fronces du bas du kaba", "moyennes", "", choix=("legeres", "moyennes", "fortes"), provisoire=False)),
        pose_kaba_empiecement, KABA,
        sources=("gLwxBZuWWrc (empiècement 30 cm, bas = tour de poitrine x 2)", "j6nmD1gADg4@06:46 (bas = 2 à 2,5 fois le haut)", "8Ofqs1L_3fk@03:10 (x 2)")))
    trf.enregistrer(Transformation(
        "kaba_volants", "Kaba : bas à volants", 3, 96, ("volant",), (
            Reglage("hauteur_cm", "Hauteur du volant (remplace le bas du kaba)", 25.0, "cm", 10.0, 50.0, sources=(), provisoire=True),
            Reglage("ampleur", "Ampleur du volant (longueur du volant / longueur du bas du kaba)", 2.0, "x", 1.3, 3.0,
                    sources=("gLwxBZuWWrc@06:19 et 8Ofqs1L_3fk@03:10 (bas froncé x 2)", "j6nmD1gADg4@06:46 (2 à 2,5)", "D0bVWiP1_vU, _2jkfq9GLcs (deux fils de fronce)"), provisoire=False)),
        pose_kaba_volants, KABA_VOLANT,
        sources=("fronces 1,5 à 2,5 fois dans les vidéos de kaba (voir SYNTHESE_kaba.md, section c)",)))
    trf.incompatible("kaba_empiecement", "kaba_volants", "le volant remplace le bas du kaba tel que l'empiècement vient de le froncer : choisir l'un ou l'autre pour cette première version")


_ajout_ids()
