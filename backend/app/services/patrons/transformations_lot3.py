"""Lot 3 — modeles de ceremonie : bustier, epaules, asymetrie, sirene et traine, surjupe, drapes calculables.

Chaque transformation part d'un patron de base fitte (robe ou haut) et ne touche jamais au patron de base :
elle coupe, ajoute des pieces et des reperes, declare les coutures, et dit clairement ce qui reste a faire
au mannequin quand le drapé ne se calcule pas a plat.
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Polygon, box

from . import blocs
from . import transf_outils as to
from . import transf_outils_lot3 as t3
from . import transformations as trf
from .geometrie import Arete, Piece
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import HAUTS_AVEC_DEVANT, BAS, _fmt, _remarque, _pince_poitrine


# --- Bustier et corset ---------------------------------------------------------------

def _hauteur_poitrine(ctx) -> float:
    h = ctx.mes.get("hauteur_poitrine") or ctx.corps.get("bust_line")
    if not h:
        raise TransformationImpossible("Hauteur de poitrine inconnue : impossible de placer le bord du bustier.")
    return float(h)


def pose_bustier(ctx, variante: str, r: dict) -> None:
    devant = to.trouver(ctx.pieces, "Devant")
    dos = to.trouver(ctx.pieces, "Dos")
    if devant is None or dos is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de devant et de dos : bustier impossible.")
    h_poit = _hauteur_poitrine(ctx)
    y_arm_dev = t3.y_emmanchure(ctx, devant)
    y_arm_dos = t3.y_emmanchure(ctx, dos)
    t3.retirer_manches(ctx, devant, dos)
    let_d = t3.lettre_epaule(ctx, devant, dos)
    if let_d:
        t3.retirer_pieces_et_coutures(ctx, (), {let_d})
    # Hauteur de la ligne de poitrine, comptee depuis la taille de chaque piece (les pieces sont posees dans leur
    # propre repere, la taille est au bas de chacune : le bord du bustier se mesure donc depuis la taille).
    cd0 = to.Cadre(devant)
    base_au_dessus_taille = (t3.y_sommet(devant) - cd0.bas) - h_poit
    y_bust_dev = cd0.bas + base_au_dessus_taille
    y_bust_dos = to.Cadre(dos).bas + base_au_dessus_taille
    delta = r["sous_aisselle_cm"]
    y_side_dev = y_arm_dev - delta
    y_side_dos = y_arm_dos - delta
    if y_side_dev < y_bust_dev + 2.0:
        raise TransformationImpossible("Bustier : le bord passe trop près de la ligne de poitrine ou sous elle. "
                                       "Réduire « descente sous l'aisselle » ou vérifier la hauteur de poitrine.")
    # --- Devant : bord droit (horizontal) ou en coeur ---
    dev = to.trouver(ctx.pieces, "Devant")
    c = to.Cadre(dev)
    xmin, xmax = c.xmin - 2.0, c.xmax + 2.0
    if variante == "coeur":
        x_side = c.x_cote(y_side_dev)
        x_mil = c.x_mil if c.x_mil is not None else c.x_pli
        if x_mil is None:
            raise TransformationImpossible("Milieu devant introuvable sur « Devant » : bustier impossible.")
        pince = _pince_poitrine(dev)
        x_apex = float(pince["sommet"][0]) if pince is not None else (x_side + x_mil) / 2
        # bonnets : toujours au moins 1,5 cm au-dessus du bord de cote, milieu au moins 2 cm sous le bonnet
        y_peak = max(y_bust_dev + r["couverture_cm"] + r["coeur_hauteur_cm"], y_side_dev + 1.5)
        y_cf = min(y_bust_dev + r["couverture_cm"], y_peak - 2.0)
        span = x_mil - x_side
        ta = (x_apex - x_side) / span if abs(span) > 1e-6 else 0.5
        ta = min(max(ta, 0.2), 0.85)

        def f(x):
            t = (x - x_side) / span if abs(span) > 1e-6 else 0.5
            t = min(max(t, 0.0), 1.0)
            if t <= ta:
                return y_side_dev + (y_peak - y_side_dev) * (1 - math.cos(math.pi * t / ta)) / 2
            return y_peak + (y_cf - y_peak) * (1 - math.cos(math.pi * (t - ta) / (1 - ta))) / 2

        region = t3.region_au_dessus(xmin, xmax, f, c.haut + 10.0)
    else:
        # Bord droit : une horizontale sous l'aisselle, qui couvre toute la poitrine.
        region = box(c.xmin - 5.0, y_side_dev, c.xmax + 5.0, c.haut + 10.0)
    dev2, _ = t3.couper_au_dessus(dev, region, ctx)
    # --- Dos : bord droit, a la meme descente sous l'aisselle (la couture de cote perd la meme longueur) ---
    dos = to.trouver(ctx.pieces, "Dos")
    cd = to.Cadre(dos)
    region_dos = box(cd.xmin - 5, y_side_dos, cd.xmax + 5, cd.haut + 10)
    dos2, _ = t3.couper_au_dessus(dos, region_dos, ctx)
    # --- Baleines (reperes, pas de motif) ---
    for piece, c_p in ((dev2, to.Cadre(dev2)), (dos2, to.Cadre(dos2))):
        poly = piece.polygone().buffer(-0.15)
        if r["baleines"] in ("pinces", "pinces_et_cotes"):
            for d in piece.pinces:
                if abs(d["b"][0] - d["a"][0]) < abs(d["b"][1] - d["a"][1]):
                    continue  # pince de cote (poitrine) : pas de baleine verticale
                x = float(d["sommet"][0])
                try:
                    bord = t3.bord_encolure(piece)
                    if bord is None:
                        continue
                    # hauteur EXACTE du bord superieur a l'abscisse de la pince (bord droit ou courbe en coeur)
                    haut = float(t3.point_sur_bord_x(bord, x)[1])
                except Exception:  # noqa: BLE001
                    continue
                y0 = float(d["sommet"][1]) + 0.5
                if haut - y0 < 2.0:
                    continue
                ligne = np.array([[x, y0], [x, haut - 0.4]])
                if poly.contains(LineString(ligne)):
                    to.repere(piece, ligne, "gaine de baleine (pince)")
        if r["baleines"] == "pinces_et_cotes":
            cotes = [e for e in piece.aretes if e.lettre and abs(e.pts[-1, 1] - e.pts[0, 1]) > 6.0 and not e.courbe]
            if cotes:
                e = max(cotes, key=lambda x: x.longueur)
                y_haut_e = float(e.pts[:, 1].max())
                y_bas_e = float(e.pts[:, 1].min())
                xs_e = float(e.pts[:, 0].mean())
                dx = 0.8 * (1.0 if c_p.x_mil is not None and c_p.x_mil > xs_e else -1.0)
                ligne = np.array([[xs_e + dx, y_bas_e + 1.0], [xs_e + dx, y_haut_e - 0.5]])
                if poly.contains(LineString(ligne)):
                    to.repere(piece, ligne, "gaine de baleine (côté)")
    # --- Bretelles : bande droite de largeur reglable, droit-fil parallele a la longueur ---
    if r["bretelles"] != "aucune":
        largeur = r["largeur_fine_cm"] if r["bretelles"] == "fines" else r["largeur_large_cm"]
        ecart = r["ecart_bretelle_cm"]
        L = r["longueur_bretelle_cm"]
        segments = {}
        for nom, piece in (("devant", dev2), ("dos", dos2)):
            cp = to.Cadre(piece)
            bord = t3.bord_encolure(piece)
            if bord is None or cp.x_mil is None:
                raise TransformationImpossible(f"Bord supérieur introuvable sur « {piece.nom} » pour poser une bretelle.")
            x_att = cp.x_mil + cp.sens * ecart
            seg = t3.scinder_bord_longueur(piece, bord, x_att, largeur)
            segments[nom] = seg
        w = largeur
        pts = [(0.0, 0.0), (w, 0.0), (w, L), (0.0, L)]
        bretelle = to.polygone_en_piece("bretelle", "Bretelle", pts, 2, "Couper 2 (une par épaule)")
        to.repere(bretelle, np.array([[w / 2.0, 0.0], [w / 2.0, L]]), "droit-fil")
        ctx.pieces.append(bretelle)
        blocs.couture(ctx.coutures, dev2.nom, [segments["devant"]], bretelle.nom, [bretelle.aretes[0]], montage=True)
        blocs.couture(ctx.coutures, dos2.nom, [segments["dos"]], bretelle.nom, [bretelle.aretes[2]], montage=True)
    # Le bord superieur d'un bustier est fini par une parementure : une seule valeur de couture (1 cm) sur TOUT le
    # bord, y compris sous les bretelles (sinon la ligne de coupe fait un decrochement de chaque cote de la bretelle).
    for piece in (dev2, dos2):
        for e in piece.aretes:
            if e.role == "" and e.src is None and float(e.pts[:, 1].mean()) > y_bust_dev - 1.0:
                e.role = "parementure"
    txt = ("Bustier droit" if variante == "droit" else "Bustier en cœur") + " : bord supérieur " + (
        "horizontal coupé sous l'aisselle" if variante == "droit" else "en cœur, coupé sous l'aisselle")
    txt += f" ({_fmt(delta)} cm) ; ligne de poitrine à {_fmt(h_poit)} cm de l'épaule, poitrine couverte."
    txt += (" Baleines : " + {"pinces": "une gaine dans chaque pince verticale.",
                              "pinces_et_cotes": "une gaine dans chaque pince verticale et le long de chaque couture de côté.",
                              "aucune": "aucune."}[r["baleines"]])
    if r["bretelles"] != "aucune":
        txt += (f" Bretelles {'fines' if r['bretelles'] == 'fines' else 'larges'} en bande droite de {_fmt(r['longueur_bretelle_cm'])} cm "
                f"sur {_fmt(r['largeur_fine_cm'] if r['bretelles'] == 'fines' else r['largeur_large_cm'])} cm de large "
                "(droit-fil dans la longueur), cousues sur le bord supérieur, devant et dos, à égale distance du milieu.")
    txt += (" Sans manches. Bord supérieur fini par une parementure (même valeur de couture sur tout le bord, "
            "bretelles comprises). Doubler le bustier jusqu'à la taille, entoiler le bord supérieur et poser les baleines "
            "dans les gaines repérées pour qu'il tienne sans bretelles. Fermeture éclair au milieu dos (ou au côté). "
            "Essai en toile obligatoire : un bustier se règle sur la personne. Valeurs provisoires, à confirmer par la styliste.")
    _remarque(ctx, txt)


# --- Epaule : une epaule, epaules denudees, dos nu, cape attachee -------------------------

def pose_epaule(ctx, variante: str, r: dict) -> None:
    if variante == "cape":
        _pose_cape(ctx, r)
        return
    devant = to.trouver(ctx.pieces, "Devant")
    dos = to.trouver(ctx.pieces, "Dos")
    if devant is None or dos is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de devant et de dos : transformation impossible.")
    if variante == "dos_nu":
        let_d = t3.lettre_epaule(ctx, devant, dos)
        t3.retirer_manches(ctx, devant, dos)
        dos = to.trouver(ctx.pieces, "Dos")
        cd = to.Cadre(dos)
        darts = [d for d in dos.pinces if abs(d["b"][0] - d["a"][0]) >= abs(d["b"][1] - d["a"][1])]
        y_darts = max((float(d["sommet"][1]) for d in darts), default=cd.bas)
        y_cut = max(cd.bas + r["bande_dos_cm"], y_darts + 1.5)
        if y_cut > cd.haut - 8.0:
            raise TransformationImpossible("Dos nu : la bande du dos demandée laisserait le dos entier. Réduire « hauteur de la bande ».")
        # largeur gardee dans le haut du dos : toute la largeur du dossier (des emmanchures au bord du cou)
        ep = next((e for e in dos.aretes if let_d and e.lettre == let_d), None)
        if ep is not None:
            x_neck = float(max(ep.pts[:, 0].max(), ep.pts[:, 0].min()))
        else:
            x_neck = cd.xmin + 0.45 * (cd.xmax - cd.xmin)
        region = box(x_neck, y_cut, cd.xmax + 5.0, cd.haut + 10.0)
        # coin du dos nu arrondi : rayon assez grand (7 cm) pour que la courbe ne soit pas lue comme un coin
        # rentrant (sur une fenetre de 1,2 cm, l'arc tourne de moins de 25 degres).
        r_coin = min(7.0, 0.8 * (cd.xmax - x_neck), 0.5 * (cd.haut - y_cut))
        if r_coin < 5.5:
            raise TransformationImpossible("Dos nu : le dossier est trop étroit ou la bande trop haute pour arrondir "
                                           "la découpe. Réduire « hauteur de la bande ».")
        coin = box(x_neck, y_cut, x_neck + r_coin, y_cut + r_coin)
        fillet = coin.difference(Polygon([(x_neck + r_coin + r_coin * math.cos(a), y_cut + r_coin + r_coin * math.sin(a))
                                          for a in np.linspace(math.pi, 1.5 * math.pi, 20)] + [(x_neck + r_coin, y_cut + r_coin)]))
        region = region.difference(fillet)
        dos2, _ = t3.couper_au_dessus(dos, region, ctx)
        to.repere(dos2, np.array([[x_neck, y_cut - 1.0], [cd.xmax - 1.0, y_cut - 1.0]]), "bas du dos nu")
        _remarque(ctx, f"Dos nu : le milieu du dos est ouvert jusqu'à {_fmt(r['bande_dos_cm'])} cm au-dessus de la taille "
                       f"(bande de dos conservée sous les pinces, largeur du dossier conservée près des emmanchures). "
                       "Sans manches : emmanchures et bord du dos finis au biais ou par une parementure. "
                       "Prévoir un lien, un laçage ou un boutonnage dans le dos (le devant tient par les épaules). "
                       "Essai en toile obligatoire. Hauteur provisoire.")
        return
    if variante == "epaules_denudees":
        y_arm_dev = t3.y_emmanchure(ctx, devant)
        y_arm_dos = t3.y_emmanchure(ctx, dos)
        let_d = t3.lettre_epaule(ctx, devant, dos)
        t3.retirer_manches(ctx, devant, dos)
        delta = r["descente_cm"]
        for nom, y_arm in (("Devant", y_arm_dev), ("Dos", y_arm_dos)):
            piece = to.trouver(ctx.pieces, nom)
            c = to.Cadre(piece)
            y_cut = y_arm - delta
            if y_cut < c.bas + 8.0:
                raise TransformationImpossible(f"Épaules dénudées : le bord tomberait trop bas sur « {nom} ».")
            region = box(c.xmin - 5.0, y_cut, c.xmax + 5.0, c.haut + 10.0)
            piece2, _ = t3.couper_au_dessus(piece, region, ctx)
            to.repere(piece2, np.array([[c.xmin + 1.0, y_cut - 1.0], [c.xmax - 1.0, y_cut - 1.0]]), "bord supérieur (élastique ou biais)")
        if let_d:
            t3.retirer_pieces_et_coutures(ctx, (), {let_d})
        _remarque(ctx, f"Épaules dénudées : bord supérieur droit coupé à {_fmt(delta)} cm sous le bas de l'emmanchure, "
                       "devant et dos (les épaules, l'encolure et les manches disparaissent). "
                       "Poser un élastique dans une coulisse ou finir au biais pour que le bord tienne sur les bras ; "
                       "doubler le haut. Essai en toile obligatoire. Valeurs provisoires.")
        return
    if variante == "une_epaule":
        _pose_une_epaule(ctx)
        return
    raise TransformationImpossible(f"Variante d'épaule inconnue : {variante}.")


def _scinder_en_deux_miroirs(ctx, piece: Piece, nom_a: str, nom_b: str) -> tuple[Piece, Piece]:
    """Coupe une piece au pli en deux moities physiques : A = la moitie d'origine, B = son miroir. Le bord de pli
    de chacune devient un bord de couture (le milieu devient une couture). Rend (A, B) poses dans ctx.pieces."""
    c = to.Cadre(piece)
    pli = c.pli
    if pli is None:
        raise TransformationImpossible(f"« {piece.nom} » n'est pas coupé au pli : une épaule impossible.")
    x_pli = float(pli.pts[:, 0].mean())
    ancien = piece.nom
    a = piece
    b = t3.miroir(piece, x_pli, nom_b, piece.cle + "_b")
    a.nom, a.cle = nom_a, piece.cle + "_a"
    for p in (a, b):
        p.quantite, p.consigne = 1, "Couper 1"
        for e in p.aretes:
            if e.role == "pli":
                e.role = ""
    e_a = next(e for e in a.aretes if all(abs(q[0] - x_pli) < 0.05 for q in e.pts))
    e_b = next(e for e in b.aretes if all(abs(q[0] - x_pli) < 0.05 for q in e.pts))
    i = next(k for k, x in enumerate(ctx.pieces) if x is piece)
    ctx.pieces[i:i + 1] = [a, b]
    to.remplacer_nom(ctx.coutures, ancien, [a.nom, b.nom], ctx.pieces)
    blocs.couture(ctx.coutures, a.nom, [e_a], b.nom, [e_b])
    return a, b


def _pose_une_epaule(ctx) -> None:
    devant = to.trouver(ctx.pieces, "Devant")
    dos = to.trouver(ctx.pieces, "Dos")
    if devant is None or dos is None:
        raise TransformationImpossible("Une épaule : il faut un devant et un dos.")
    manche_lettres = {c["lettre"] for c in ctx.coutures if c.get("manche")}
    # repere des bords avant de retirer les manches : emmanchure, pliure et couture de cote de chaque piece
    repere = {}
    for p in (devant, dos):
        bord = [e for e in p.aretes if e.lettre in manche_lettres and e.lettre]
        pli = next((e for e in p.aretes if e.role == "pli"), None)
        if not bord or pli is None:
            raise TransformationImpossible(f"Emmanchure ou pliure introuvable sur « {p.nom} » : une épaule impossible.")
        e_arm = min(bord, key=lambda a: float(a.pts[:, 1].min()))
        q_arm = e_arm.pts[0] if e_arm.pts[0, 1] < e_arm.pts[-1, 1] else e_arm.pts[-1]
        cote = next((e for e in p.aretes if e is not e_arm and e.src != e_arm.src and e.role != "pli"
                     and min(float(np.linalg.norm(e.pts[0] - q_arm)), float(np.linalg.norm(e.pts[-1] - q_arm))) < 0.05), None)
        if cote is None:
            raise TransformationImpossible(f"Couture de côté introuvable sur « {p.nom} » : une épaule impossible.")
        repere[p.nom] = (e_arm.src, pli.src, cote.src)
    t3.retirer_manches(ctx, devant, dos)
    infos = []
    for nom, nom_a, nom_b in (("Devant", "Devant côté épaule", "Devant côté dénudé"),
                              ("Dos", "Dos côté épaule", "Dos côté dénudé")):
        piece = to.trouver(ctx.pieces, nom)
        src_arm, src_pli, src_cote = repere[nom]
        a, b = _scinder_en_deux_miroirs(ctx, piece, nom_a, nom_b)
        cb = to.Cadre(b)
        # p0 : haut du milieu de b (la pliure devenue couture)
        bord_mil = next((q for q in b.aretes if q.src == src_pli and abs(q.pts[:, 0].mean() - cb.xmin) < 0.1), None)
        if bord_mil is None:
            raise TransformationImpossible(f"Milieu introuvable sur « {nom_b} » : une épaule impossible.")
        q0 = bord_mil.pts[0] if bord_mil.pts[0, 1] > bord_mil.pts[-1, 1] else bord_mil.pts[-1]
        p0 = np.array([float(q0[0]), float(q0[1])])
        bord_arm = next((q for q in b.aretes if q.src == src_arm), None)
        bord_cote = next((q for q in b.aretes if q.src == src_cote), None)
        if bord_arm is None or bord_cote is None:
            raise TransformationImpossible(f"Emmanchure ou côté introuvable sur « {nom_b} » : une épaule impossible.")
        q_arm = bord_arm.pts[0] if bord_arm.pts[0, 1] < bord_arm.pts[-1, 1] else bord_arm.pts[-1]
        # bord de cote oriente du bas d'emmanchure vers le bas
        pts_cote = bord_cote.pts if np.linalg.norm(bord_cote.pts[0] - q_arm) <= np.linalg.norm(bord_cote.pts[-1] - q_arm) else bord_cote.pts[::-1]
        infos.append({"nom": nom, "nom_b": nom_b, "b": b, "cb": cb, "p0": p0, "bord_arm": bord_arm, "pts_cote": pts_cote,
                      "y_arm": float(q_arm[1])})

    def f_ligne(p0, p1_, x):
        return float(p0[1] + (x - p0[0]) * (p1_[1] - p0[1]) / (p1_[0] - p0[0]))

    def long_jusqua(pts, q):
        d = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        cum = np.concatenate([[0.0], np.cumsum(d)])
        best, bs = 1e18, 0.0
        for i in range(len(pts) - 1):
            a, b2_ = pts[i], pts[i + 1]
            ab = b2_ - a
            l2 = float(ab @ ab)
            t = 0.0 if l2 < 1e-12 else float(np.clip(((q - a) @ ab) / l2, 0.0, 1.0))
            p = a + t * ab
            dd = float(np.linalg.norm(p - q))
            if dd < best:
                best, bs = dd, float(cum[i] + t * np.sqrt(l2))
        return bs

    # 1) longueur minimale de couture de cote a retirer sur chaque cote pour enlever TOUT le bord d'emmanchure
    #    (sinon il reste un petit bout d'emmanchure sous le biais et un decrochement pres du cote)
    for inf in infos:
        pts_cote = inf["pts_cote"]
        besoin = None
        for drop in (1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 7.5):
            yt = inf["y_arm"] - drop
            if yt < float(pts_cote[:, 1].min()) + 0.8:
                continue
            q = t3.point_sur_bord_y(Arete(pts_cote, False), yt)
            if q is None or abs(float(q[0]) - float(inf["p0"][0])) < 1e-6:
                continue
            if min(float(pt[1]) - f_ligne(inf["p0"], q, float(pt[0])) for pt in inf["bord_arm"].pts) > 0.3:
                besoin = long_jusqua(pts_cote, q)
                break
        if besoin is None:
            raise TransformationImpossible(f"Une épaule : impossible de couper le côté dénudé de « {inf['nom']} » sans laisser "
                                           "un bout d'emmanchure. Réduire l'emmanchure ou choisir une autre variante.")
        inf["besoin"] = besoin
    # 2) meme longueur de couture de cote retiree devant et dos : la couture de cote reste equilibree (meme ecart)
    delta_cote = max(inf["besoin"] for inf in infos) + 0.1
    for inf in infos:
        pts_cote = inf["pts_cote"]
        if delta_cote > float(np.linalg.norm(np.diff(pts_cote, axis=0), axis=1).sum()) - 0.5:
            raise TransformationImpossible(f"Une épaule : la couture de côté de « {inf['nom']} » est trop courte pour équilibrer le biais.")
        p1 = t3._point_a_longueur(pts_cote, delta_cote)
        p0 = inf["p0"]
        u = (p1 - p0) / max(float(np.linalg.norm(p1 - p0)), 1e-9)
        p1_ext = p1 + 0.6 * u      # traverse franchement la couture de cote
        b, cb = inf["b"], inf["cb"]
        b2, _ = t3.couper_sous_ligne(b, p0, p1_ext, cb.xmin - 2.0, cb.xmax + 2.0, cb.haut + 10.0)
        i = next(k for k, x in enumerate(ctx.pieces) if x is b)
        ctx.pieces[i] = b2
        to.repere(b2, np.array([p0, p1]), "bord supérieur en biais (côté épaule dénudée)")
    # la couture d'epaule ne vise plus que le cote qui garde l'epaule
    t3.retirer_pieces_et_coutures(ctx)
    # les jupes au pli (robe) suivent : le milieu devient une couture pour que les moities se cousent aux deux moities du haut
    for nom in ("Jupe devant", "Jupe dos"):
        jupe = to.trouver(ctx.pieces, nom)
        if jupe is not None and any(e.role == "pli" for e in jupe.aretes):
            _scinder_en_deux_miroirs(ctx, jupe, nom + " gauche", nom + " droite")
    to.recalculer(ctx.pieces, ctx.coutures)
    for c in ctx.coutures:
        if c["piece_1"] == c["piece_2"]:
            c["longueur_1"] = c["longueur_2"] = round(c["longueur_1"] / 2, 1)
    _remarque(ctx, "Une épaule : le devant et le dos sont coupés en deux moitiés (le milieu devient une couture) ; "
                   "sur le côté « épaule dénudé », le bord supérieur descend en biais du milieu du cou jusqu'au bas de "
                   "l'emmanchure opposée, l'épaule et l'encolure de ce côté disparaissent. L'autre côté garde son "
                   "épaule et son encolure. Sans manches. Finir le biais au biais ou par une parementure, essai en "
                   "toile obligatoire. Côté choisi : celui de la pièce d'origine.")
    if ctx.base.programme in ("robe_ajustee", "robe_cloche"):
        _remarque(ctx, "Robe : le milieu devant et le milieu dos deviennent des coutures (les moitiés du haut se cousent "
                       "aux moitiés de la jupe) ; une fermeture éclair au milieu dos ou au côté reste nécessaire.")


def _contour_cape(sa, n0, dirx: float, y_hem: float, demi_bas: float, r_coin: float = 6.0):
    """Contour libre d'une moitie de cape : bord exterieur REGULIER (meme courbe que le devant, sans bombe) de
    l'epaule au coin du bas (arrondi de rayon r_coin) puis bord du bas droit jusqu'au milieu. Rend
    (pts_bord_exterieur, pts_ourlet)."""
    sa = np.asarray(sa, dtype=float)
    n0 = np.asarray(n0, dtype=float)
    b = np.array([float(n0[0]) + dirx * demi_bas, y_hem])
    ctrl = np.array([float(sa[0]) + dirx * (0.35 * demi_bas), float(sa[1]) - 0.55 * (float(sa[1]) - y_hem)])
    ts = np.linspace(0.0, 1.0, 80)[:, None]
    courbe = (1 - ts) ** 2 * sa + 2 * ts * (1 - ts) * ctrl + ts ** 2 * b
    courbe[0], courbe[-1] = sa, b
    d = np.linalg.norm(np.diff(courbe, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(d)])
    L = float(cum[-1])
    u_in = (b - ctrl) / max(float(np.linalg.norm(b - ctrl)), 1e-9)
    u_out = np.array([-dirx, 0.0])
    theta = math.acos(float(np.clip((-u_in) @ u_out, -1.0, 1.0)))
    if theta < 1e-3 or theta > math.pi - 1e-3:
        raise TransformationImpossible("Cape : coin du bas impossible à arrondir.")
    R = min(r_coin, 0.35 * L, 0.35 * max(demi_bas, 1.0))
    t_len = R / math.tan(theta / 2.0)
    c1 = b - u_in * t_len
    c2 = b + u_out * t_len
    bis = (-u_in) + u_out
    bis = bis / max(float(np.linalg.norm(bis)), 1e-9)
    o = b + bis * (R / math.sin(theta / 2.0))
    a1 = math.atan2(c1[1] - o[1], c1[0] - o[0])
    a2 = math.atan2(c2[1] - o[1], c2[0] - o[0])
    da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
    arcs = np.array([[o[0] + R * math.cos(a1 + t * da), o[1] + R * math.sin(a1 + t * da)]
                     for t in np.linspace(0.0, 1.0, 10)])
    arcs[0], arcs[-1] = c1, c2
    cible = L - t_len
    i = int(np.searchsorted(cum, cible, side="right") - 1)
    i = min(max(i, 0), len(d) - 1)
    tt = (cible - cum[i]) / max(float(d[i]), 1e-12)
    pc = courbe[i] + tt * (courbe[i + 1] - courbe[i])
    pts_cote = np.vstack([courbe[:i + 1], pc, arcs[1:]])
    pts_ourlet = np.array([c2, np.array([float(n0[0]), y_hem])])
    return pts_cote, pts_ourlet


def _longueur(pts) -> float:
    return float(np.linalg.norm(np.diff(np.asarray(pts, dtype=float), axis=0), axis=1).sum())


def _pose_cape(ctx, r: dict) -> None:
    """Cape attachee a l'encolure : chaque moitie (devant, dos) reprend EXACTEMENT le bord d'encolure et le bord
    d'epaule du corsage, puis s'evase vers le bas jusqu'a une ligne de bas commune. Les bords libres (cotes de la
    cape) ont la meme longueur devant et dos, et le coin du bas est arrondi."""
    h = r["longueur_cm"]
    amp = r["ampleur"]
    devant = to.trouver(ctx.pieces, "Devant")
    dos = to.trouver(ctx.pieces, "Dos")
    if devant is None or dos is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de devant et de dos : cape impossible.")
    let_d = t3.lettre_epaule(ctx, devant, dos)
    if not let_d:
        raise TransformationImpossible("Couture d'épaule introuvable : cape impossible sur ce corsage.")
    sides = []
    for nom, cnom, cle in (("Devant", "Cape devant", "cape_devant"), ("Dos", "Cape dos", "cape_dos")):
        host = to.trouver(ctx.pieces, nom)
        if host is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de pièce « {nom} » : cape impossible.")
        enc = t3.bord_encolure(host)
        if enc is None:
            raise TransformationImpossible(f"Encolure introuvable sur « {nom} » : cape impossible.")
        ep = next((e for e in host.aretes if e.lettre == let_d and not e.courbe), None)
        if ep is None:
            raise TransformationImpossible(f"Bord d'épaule introuvable sur « {nom} » : cape impossible.")
        if float(enc.longueur) < 4.0:
            raise TransformationImpossible(f"Encolure trop courte sur « {nom} » pour y attacher une cape.")
        # encolure : du haut de la pliure vers le point d'encolure ; epaule : du point d'encolure vers l'emmanchure
        pts_enc = enc.pts if (np.linalg.norm(enc.pts[-1] - ep.pts[0]) < 0.05 or np.linalg.norm(enc.pts[-1] - ep.pts[-1]) < 0.05) else enc.pts[::-1]
        sn = pts_enc[-1]
        pts_ep = ep.pts if np.linalg.norm(ep.pts[0] - sn) <= np.linalg.norm(ep.pts[-1] - sn) else ep.pts[::-1]
        n0 = pts_enc[0]
        sa = pts_ep[-1]
        dirx = 1.0 if float(sa[0]) >= float(n0[0]) else -1.0
        demi_haut = abs(float(sa[0]) - float(n0[0]))
        sides.append({"nom": nom, "cnom": cnom, "cle": cle, "host": host, "enc": enc, "ep": ep,
                      "pts_enc": pts_enc, "pts_ep": pts_ep, "n0": n0, "sa": sa, "dirx": dirx,
                      "demi_bas": amp * max(demi_haut, 4.0)})
    # ligne de bas commune aux deux moities (la plus profonde des deux, depuis le haut de chaque milieu)
    y_hem = min(float(s["n0"][1]) for s in sides) - h
    for s in sides:
        s["pc"], s["po"] = _contour_cape(s["sa"], s["n0"], s["dirx"], y_hem, s["demi_bas"])
        s["cible"] = _longueur(s["pc"])
    T = max(s["cible"] for s in sides)
    # bord exterieur identique (meme courbe) devant et dos : on egalise par la LONGUEUR DU BAS (demi_bas plus grand
    # du cote ou la pente d'epaule donne un bord plus court), sans bomber le bord.
    for s in sides:
        if abs(s["cible"] - T) > 0.05:
            lo, hi = s["demi_bas"], s["demi_bas"] * 3.0 + 20.0
            for _ in range(50):
                mid = (lo + hi) / 2.0
                pm, _ = _contour_cape(s["sa"], s["n0"], s["dirx"], y_hem, mid)
                if _longueur(pm) < T:
                    lo = mid
                else:
                    hi = mid
            s["demi_bas"] = (lo + hi) / 2.0
            s["pc"], s["po"] = _contour_cape(s["sa"], s["n0"], s["dirx"], y_hem, s["demi_bas"])
    coutures_cape = []
    for s in sides:
        n0, y0 = s["n0"], s["n0"]
        aretes = [
            blocs.droite((float(n0[0]), y_hem), (float(n0[0]), float(n0[1])), role="pli"),
            Arete(s["pts_enc"].copy(), s["enc"].courbe, None, "", "", 1.0, "couture"),
            Arete(s["pts_ep"].copy(), s["ep"].courbe, None, "", "", 1.0, "couture"),
            # bord libre (cote + coin arrondi + bas) ourle d'un seul tenant : meme valeur de couture partout
            Arete(s["pc"], True, None, "ouvert", "", 2.0, "ourlet"),
            blocs.droite(s["po"][0], s["po"][1]),
        ]
        cap = blocs.piece_depuis(s["cle"], s["cnom"], aretes, 1, "Couper 1 au pli")
        to.repere(cap, np.array([[float(n0[0]) + s["dirx"] * 2.0, y_hem + 2.0],
                                 [float(n0[0]) + s["dirx"] * 2.0, float(n0[1]) - 2.0]]), "droit-fil")
        ctx.pieces.append(cap)
        blocs.couture(ctx.coutures, cap.nom, [aretes[1]], s["host"].nom, [s["enc"]], montage=True)
        coutures_cape.append((cap, aretes[2]))
    (cap_d, ep_d), (cap_b, ep_b) = coutures_cape
    blocs.couture(ctx.coutures, cap_d.nom, [ep_d], cap_b.nom, [ep_b], montage=True)
    _remarque(ctx, f"Cape attachée à l'encolure : deux pièces au pli (« Cape devant », « Cape dos ») de {_fmt(h)} cm de long ; "
                   "leur bord d'encolure et leur bord d'épaule suivent exactement ceux du corsage (même longueur d'encolure, "
                   "même couture d'épaule entre devant et dos) ; la ligne de bas est commune, le bord extérieur est régulier "
                   f"et le coin du bas arrondi (rayon 6 cm) ; les deux bords extérieurs mesurent la même longueur ({_fmt(T)} cm) "
                   f"(égalisée par la longueur du bas), ampleur ×{_fmt(amp)} ; ourlet de 2 cm tout autour du bord libre. "
                   "Les épaules et les manches de la base restent en place : la cape se pose par-dessus. "
                   "Ourler fin le bas (biais), entoiler le bord d'encolure. Longueur et ampleur provisoires.")


# --- Asymetrie : ourlet asymetrique, encolure asymetrique -------------------------------

def _couper_demi_plan(piece: Piece, A, P, nom: str | None = None, cle: str | None = None) -> Piece:
    """Garde la partie de `piece` du cote de son centre par rapport a la droite (A, P)."""
    A = np.asarray(A, dtype=float)
    P = np.asarray(P, dtype=float)
    poly = piece.polygone()
    u = (P - A) / max(float(np.linalg.norm(P - A)), 1e-9)
    n = np.array([-u[1], u[0]])
    centre = np.array(poly.centroid.coords[0])
    s = 1.0 if float((centre - A) @ n) >= 0 else -1.0
    c = 5000.0
    hp = Polygon([A - u * c, P + u * c, P + u * c + s * n * c * 2.0, A - u * c + s * n * c * 2.0])
    reste = poly.intersection(hp)
    if reste.geom_type != "Polygon":
        reste = max(reste.geoms, key=lambda g: g.area)
    out = to._piece_de(reste, piece, nom or piece.nom, cle or piece.cle)
    out.quantite, out.consigne = piece.quantite, piece.consigne
    return out


def _point_sur_arete_depuis(arete: Arete, depuis, s: float) -> np.ndarray:
    pts = arete.pts if float(np.linalg.norm(arete.pts[0] - depuis)) <= float(np.linalg.norm(arete.pts[-1] - depuis)) else arete.pts[::-1]
    return t3._point_a_longueur(pts, s)


def _pose_ourlet_asym(ctx, r: dict) -> None:
    """Ourlet asymetrique (jupe ou robe) : le bas est en biais, un cote plus long que l'autre.
    Les moities sont coupees au pli en pieces gauche et droite distinctes (le milieu devient une couture) :
    les deux cotes ne sont jamais la meme piece."""
    noms = ("Jupe devant", "Jupe dos")
    if any(to.trouver(ctx.pieces, n) is None for n in noms):
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe (Jupe devant et Jupe dos) : ourlet asymétrique impossible.")
    delta = float(r["difference_cm"])
    long_cote = r["cote_long"]          # "gauche" ou "droite" : le cote qui descend (plus long)
    if delta <= 0:
        raise TransformationImpossible("Ourlet asymétrique : la différence doit être supérieure à 0 cm.")
    for nom in noms:
        piece = to.trouver(ctx.pieces, nom)
        x_mil = float(to.Cadre(piece).x_pli) if to.Cadre(piece).x_pli is not None else None
        if x_mil is None:
            raise TransformationImpossible(f"« {nom} » n'est pas coupé au pli : ourlet asymétrique impossible.")
        _scinder_en_deux_miroirs(ctx, piece, nom + " gauche", nom + " droite")
        for cote in ("gauche", "droite"):
            p = to.trouver(ctx.pieces, f"{nom} {cote}")
            libres = [e for e in p.aretes if not e.lettre and e.role not in ("pli", "corde") and e.longueur > 3.0]
            if not libres:
                raise TransformationImpossible(f"Ourlet introuvable sur « {nom} {cote} » : ourlet asymétrique impossible.")
            hem = min(libres, key=lambda e: float(e.pts[:, 1].mean()))
            a0, a1 = hem.pts[0], hem.pts[-1]
            if abs(float(a0[0]) - x_mil) <= abs(float(a1[0]) - x_mil):
                centre_pt, cote_pt = a0, a1
            else:
                centre_pt, cote_pt = a1, a0
            y0 = float(centre_pt[1])
            y_cote0 = float(cote_pt[1])
            # cote long : le bas descend de delta/2 ; cote court : il monte de delta/2
            y_cote = y_cote0 + (-delta / 2.0 if cote == long_cote else +delta / 2.0)
            # hauteur restante du cote (du bas jusqu'au haut de la couture de cote)
            y_haut_cote = y_cote0
            for e in p.aretes:
                if e is hem:
                    continue
                for q in (e.pts[0], e.pts[-1]):
                    if float(np.linalg.norm(q - cote_pt)) < 0.05:
                        y_haut_cote = max(y_haut_cote, float(e.pts[:, 1].max()))
            if y_haut_cote - y_cote < 12.0:
                raise TransformationImpossible(
                    f"Ourlet asymétrique : la jupe deviendrait trop courte d'un côté (il ne resterait que "
                    f"{_fmt(max(y_haut_cote - y_cote, 0.0))} cm de côté sur « {nom} {cote} »). "
                    "Réduire la différence ou rallonger la jupe.")
            i = next(k for k, x in enumerate(ctx.pieces) if x is p)
            ctx.pieces[i] = _couper_demi_plan(p, centre_pt, np.array([float(cote_pt[0]), y_cote]))
    to.recalculer(ctx.pieces, ctx.coutures)
    _remarque(ctx, f"Ourlet asymétrique : le bas est en biais droit, côté {'gauche' if long_cote == 'gauche' else 'droit'} plus long "
                   f"de {_fmt(delta)} cm (le côté opposé remonte d'autant). Les moitiés de la jupe sont coupées au pli en pièces "
                   "gauche et droite DISTINCTES (« Jupe devant gauche », « Jupe devant droite », « Jupe dos gauche », "
                   "« Jupe dos droite ») : le milieu devant et le milieu dos deviennent des coutures. Ne pas couper au pli, "
                   "ne pas superposer les deux côtés, ne pas retourner une pièce pour couper l'autre. Coudre les milieux, "
                   "puis les coutures de côté ; l'ourlet suit le biais (repasser le biais avant d'ourler). "
                   "Valeur de différence provisoire, à confirmer par la styliste. Essai en toile conseillé.")


def _pose_encolure_asym(ctx, r: dict) -> None:
    """Encolure asymetrique (haut ou robe) : une epaule plus degagee. Le devant et le dos sont coupes au pli
    en pieces gauche et droite distinctes ; sur le cote choisi, l'encolure descend en ligne droite jusqu'a un point
    de la couture d'epaule situe a `avance_cm` du point d'encolure, la MEME longueur retires devant et dos."""
    devant = to.trouver(ctx.pieces, "Devant")
    dos = to.trouver(ctx.pieces, "Dos")
    if devant is None or dos is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de devant et de dos : encolure asymétrique impossible.")
    let_d = t3.lettre_epaule(ctx, devant, dos)
    if not let_d:
        raise TransformationImpossible("Couture d'épaule introuvable : encolure asymétrique impossible sur ce patron.")
    cote = r["cote"]
    avance = float(r["avance_cm"])
    infos = {}
    for nom in ("Devant", "Dos"):
        piece = to.trouver(ctx.pieces, nom)
        c = to.Cadre(piece)
        if c.x_pli is None:
            raise TransformationImpossible(f"« {nom} » n'est pas coupé au pli : encolure asymétrique impossible.")
        infos[nom] = float(c.x_pli)
        _scinder_en_deux_miroirs(ctx, piece, nom + " gauche", nom + " droite")
    for nom in ("Devant", "Dos"):
        x_mil = infos[nom]
        p = to.trouver(ctx.pieces, f"{nom} {cote}")
        # bord du milieu (ancienne pliure devenue couture) : sommet A
        mil = [e for e in p.aretes if e.lettre and float(np.abs(e.pts[:, 0] - x_mil).max()) < 0.08]
        if not mil:
            raise TransformationImpossible(f"Milieu introuvable sur « {nom} {cote} » : encolure asymétrique impossible.")
        em = max(mil, key=lambda e: float(e.pts[:, 1].max()))
        A = em.pts[0] if em.pts[0, 1] > em.pts[-1, 1] else em.pts[-1]
        ep = next((e for e in p.aretes if e.lettre == let_d), None)
        if ep is None:
            raise TransformationImpossible(f"Couture d'épaule introuvable sur « {nom} {cote} » : encolure asymétrique impossible.")
        # point d'encolure N : l'extremite de l'epaule la plus proche du milieu
        N = ep.pts[0] if abs(float(ep.pts[0][0]) - x_mil) <= abs(float(ep.pts[-1][0]) - x_mil) else ep.pts[-1]
        if ep.longueur - avance < 1.5:
            raise TransformationImpossible(
                f"Encolure asymétrique : l'épaule de « {nom} {cote} » mesure {_fmt(ep.longueur)} cm ; retirer {_fmt(avance)} cm "
                "laisserait moins de 1,5 cm d'épaule. Réduire l'avancée.")
        P = _point_sur_arete_depuis(ep, N, avance)
        i = next(k for k, x in enumerate(ctx.pieces) if x is p)
        p2 = _couper_demi_plan(p, A, P)
        to.repere(p2, np.array([A, P]), "encolure asymétrique (côté épaule dégagée)")
        ctx.pieces[i] = p2
    to.recalculer(ctx.pieces, ctx.coutures)
    _remarque(ctx, f"Encolure asymétrique : côté {'droit' if cote == 'droite' else 'gauche'} de l'épaule plus dégagé ; "
                   f"l'encolure descend en ligne droite du milieu (devant et dos) jusqu'à un point de la couture d'épaule situé "
                   f"à {_fmt(avance)} cm du point d'encolure. La même longueur d'épaule est retirée devant et dos : la couture "
                   "d'épaule reste de même longueur de chaque côté du vêtement. Le devant et le dos sont coupés au pli en "
                   "pièces gauche et droite DISTINCTES (« Devant gauche », « Devant droite », « Dos gauche », « Dos droite ») : "
                   "le milieu devant et le milieu dos deviennent des coutures. Ne pas couper au pli, ne pas superposer les deux "
                   "côtés. Finir l'encolure au biais ou par une parementure. Valeur d'avancée provisoire, à confirmer par la "
                   "styliste. Essai en toile conseillé.")
    if ctx.base.programme in ("robe_ajustee", "robe_cloche"):
        _remarque(ctx, "Robe : les moitiés du corsage se cousent aux moitiés de la jupe (les coutures de taille et de côté "
                       "sont reprises de chaque côté).")


# --- Asymetrie : panneau rapporte (devant ou cote) ---------------------------------------

def _bord_libre_a_y(piece: Piece, y: float, tol: float = 0.35) -> list[Arete]:
    return [e for e in piece.aretes if not e.lettre and e.role in ("", "ouvert") and abs(float(e.pts[:, 1].mean()) - y) <= tol]


def _piece_coupee(poly, origine: Piece, nom: str, cle: str) -> Piece:
    p = to._piece_de(poly, origine, nom, cle)
    p.quantite = 1
    p.consigne = "Couper 1 au pli" if any(e.role == "pli" for e in p.aretes) else "Couper 1"
    return p


def _pose_panneau(ctx, r: dict) -> None:
    """Panneau rapporte sur une jupe ou une robe : pose « devant » (bande en travers du devant, coupee dans la
    jupe devant et cousue entre le haut et le bas) ou « cote » (panneau en pointe insere dans la couture de cote,
    du point de depart jusqu'a l'ourlet). Piece ajoutee, cotee et reperee."""
    pose = r["pose"]
    noms = ("Jupe devant", "Jupe dos")
    if any(to.trouver(ctx.pieces, n) is None for n in noms):
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe (Jupe devant et Jupe dos) : panneau rapporté impossible.")
    depuis = float(r["depuis_taille_cm"])
    hauteur = float(r["hauteur_cm"])
    if pose == "devant":
        piece = to.trouver(ctx.pieces, "Jupe devant")
        c = to.Cadre(piece)
        y1 = c.haut - depuis
        y2 = y1 - hauteur
        if y2 < c.bas + 2.0:
            raise TransformationImpossible(
                f"Panneau devant : placé à {_fmt(depuis)} cm sous la taille sur {_fmt(hauteur)} cm de haut, il "
                "descendrait trop près de l'ourlet. Réduire la hauteur ou la descente.")
        poly = piece.polygone()
        b_haut = box(c.xmin - 5, y1, c.xmax + 5, c.haut + 10)
        b_bande = box(c.xmin - 5, y2, c.xmax + 5, y1)
        b_bas = box(c.xmin - 5, c.bas - 10, c.xmax + 5, y2)
        p_haut = _piece_coupee(poly.intersection(b_haut), piece, "Jupe devant haut", "jupe_devant_haut")
        panneau = _piece_coupee(poly.intersection(b_bande), piece, "Panneau devant", "panneau_devant")
        p_bas = _piece_coupee(poly.intersection(b_bas), piece, "Jupe devant bas", "jupe_devant_bas")
        to.repere(panneau, np.array([[c.x_mil, y2 + 1.0], [c.x_mil, y1 - 1.0]]), "droit-fil")
        to.repere(panneau, np.array([[c.xmin + 2.0, y2 - 0.8], [c.xmax - 2.0, y2 - 0.8]]), "panneau rapporté (devant)")
        i = next(k for k, x in enumerate(ctx.pieces) if x is piece)
        ctx.pieces[i:i + 1] = [p_haut, panneau, p_bas]
        to.remplacer_nom(ctx.coutures, "Jupe devant", [p_haut.nom, panneau.nom, p_bas.nom], ctx.pieces)
        e_hb = _bord_libre_a_y(p_haut, y1)
        e_pt = _bord_libre_a_y(panneau, y1)
        e_pb = _bord_libre_a_y(panneau, y2)
        e_bt = _bord_libre_a_y(p_bas, y2)
        if not (e_hb and e_pt and e_pb and e_bt):
            raise TransformationImpossible("Panneau devant : bord de couture introuvable après découpe.")
        blocs.couture(ctx.coutures, p_haut.nom, e_hb, panneau.nom, e_pt)
        blocs.couture(ctx.coutures, panneau.nom, e_pb, p_bas.nom, e_bt)
        to.recalculer(ctx.pieces, ctx.coutures)
        _remarque(ctx, f"Panneau rapporté devant : bande de {_fmt(hauteur)} cm de haut, placée à {_fmt(depuis)} cm sous la "
                       "taille, découpée dans la jupe devant ; le haut de la jupe et le bas sont devenus deux pièces "
                       "(« Jupe devant haut », « Jupe devant bas ») et le panneau est une pièce ajoutée (« Panneau devant », "
                       "coupée au pli) cousue entre les deux, de même longueur de chaque côté (coutures repérées). "
                       "Droit-fil au milieu devant (repère). Finir les coutures en les repassant ouvertes. "
                       "Hauteur et descente provisoires, à confirmer par la styliste.")
        return
    if pose == "cote":
        cote_lettre = None
        for c_ in ctx.coutures:
            if {c_["piece_1"], c_["piece_2"]} == {"Jupe devant", "Jupe dos"}:
                cote_lettre = c_["lettre"]
                break
        if cote_lettre is None:
            raise TransformationImpossible("Couture de côté introuvable sur la jupe : panneau côté impossible.")
        infos = {}
        for nom in noms:
            p = to.trouver(ctx.pieces, nom)
            c = to.Cadre(p)
            y_top = c.haut - depuis
            y_hem = c.bas
            if y_top <= y_hem + 4.0:
                raise TransformationImpossible(
                    f"Panneau côté : placé à {_fmt(depuis)} cm sous la taille, il ne resterait pas assez de couture de côté. "
                    "Réduire la descente.")
            longueur = 0.0
            bas_aretes = []
            for e in [a for a in p.aretes if a.lettre == cote_lettre]:
                ymax, ymin = float(e.pts[:, 1].max()), float(e.pts[:, 1].min())
                if ymax <= y_top + 1e-6:
                    e.lettre = ""
                    bas_aretes.append(e)
                    longueur += e.longueur
                elif ymin < y_top < ymax:
                    _h, b = to.couper_arete(p, e, y_top)
                    b.lettre = ""
                    bas_aretes.append(b)
                    longueur += b.longueur
            if not bas_aretes or longueur < 3.0:
                raise TransformationImpossible(f"Panneau côté : couture de côté trop courte sous {_fmt(depuis)} cm sur « {nom} ».")
            infos[nom] = {"piece": p, "y_top": y_top, "y_hem": y_hem, "L": longueur, "bas": bas_aretes}
        y_top = infos["Jupe devant"]["y_top"]
        Lf, Lb = infos["Jupe devant"]["L"], infos["Jupe dos"]["L"]
        B = float(r["ampleur_cm"])
        if B > Lf + Lb - 1.0 or B < abs(Lf - Lb) + 0.5:
            raise TransformationImpossible(
                f"Panneau côté : largeur de bas {_fmt(B)} cm incompatible avec les côtés à coudre ({_fmt(Lf)} cm devant, "
                f"{_fmt(Lb)} cm dos). Choisir une largeur entre {_fmt(abs(Lf - Lb) + 0.5)} et {_fmt(Lf + Lb - 1.0)} cm.")
        xa = (Lf * Lf - Lb * Lb + B * B) / (2.0 * B)
        ya = math.sqrt(max(Lf * Lf - xa * xa, 1.0))
        y_bas = y_top - ya
        P1 = np.array([-xa, y_bas])
        P2 = np.array([B - xa, y_bas])
        pts = [(0.0, y_top), (float(P1[0]), float(P1[1])), (float(P2[0]), float(P2[1]))]
        panneau = to.polygone_en_piece("panneau_cote", "Panneau côté", pts, 2, "Couper 2 (un panneau dans chaque couture de côté, gauche et droite)")
        to.repere(panneau, np.array([[0.0, y_bas + 1.0], [0.0, y_top - 1.0]]), "droit-fil")
        to.repere(panneau, np.array([[float(P1[0]) + 1.0, y_bas - 0.6], [float(P2[0]) - 1.0, y_bas - 0.6]]), "panneau rapporté (côté)")
        ctx.pieces.append(panneau)
        apex = np.array([0.0, y_top])

        def _arete_panneau(signe: int):
            for e in panneau.aretes:
                bouts = (e.pts[0], e.pts[-1])
                if not any(float(np.linalg.norm(q - apex)) < 0.05 for q in bouts):
                    continue
                autre = bouts[1] if float(np.linalg.norm(bouts[0] - apex)) < 0.05 else bouts[0]
                if (float(autre[0]) < 0) == (signe < 0) and abs(float(autre[1]) - y_bas) < 0.2:
                    return e
            return None
        e_f, e_b = _arete_panneau(-1), _arete_panneau(1)
        if e_f is None or e_b is None:
            raise TransformationImpossible("Panneau côté : côtés du panneau introuvables après création.")
        blocs.couture(ctx.coutures, "Jupe devant", infos["Jupe devant"]["bas"], panneau.nom, [e_f])
        blocs.couture(ctx.coutures, "Jupe dos", infos["Jupe dos"]["bas"], panneau.nom, [e_b])
        to.recalculer(ctx.pieces, ctx.coutures)
        _remarque(ctx, f"Panneau rapporté côté : pièce ajoutée « Panneau côté » (à couper 2 fois : un dans chaque couture de côté, gauche et droite) en pointe, insérée dans la couture de côté "
                       f"à partir de {_fmt(depuis)} cm sous la taille jusqu'à l'ourlet ; ses deux grands côtés se cousent aux "
                       f"bas de la couture de côté de la jupe devant et de la jupe dos (même longueur, repères de montage), "
                       f"le bas forme un godet de {_fmt(B)} cm de large, dont les pointes arrivent à {_fmt(max(y_bas - infos['Jupe devant']['y_hem'], 0.0))} cm de l'ourlet. Droit-fil au milieu "
                       "(repère). Coudre les coutures de côté puis le panneau ; ourler le bas du panneau avec la jupe. "
                       "Descente provisoire, à confirmer par la styliste.")
        return
    raise TransformationImpossible(f"Panneau : pose inconnue « {pose} » (devant ou cote).")


# --- Surjupe amovible ----------------------------------------------------------------------

def _pose_surjupe(ctx, r: dict) -> None:
    """Surjupe amovible posee par-dessus une jupe ou une robe : piece ajoutee (non coupee dans la base),
    longueur et ampleur reglables, finie par une ceinture ou une parementure, avec reperes de fermeture."""
    tour = ctx.mes.get("tour_taille") or ctx.corps.get("waist")
    if not tour:
        raise TransformationImpossible("Tour de taille inconnu : impossible de calculer la largeur de la surjupe.")
    L = float(r["longueur_cm"])
    amp = float(r["ampleur"])
    h_fin = float(r["hauteur_finition_cm"])
    finition = r["finition"]
    w_top = round(float(tour) + 6.0, 1)          # tour de taille + aisances et croisement de fermeture
    w_bas = round(w_top * amp, 1)
    if w_bas <= w_top:
        raise TransformationImpossible("Surjupe : l'ampleur doit être supérieure à 1 pour évaser le bas.")
    aretes = [
        blocs.droite((0.0, 0.0), (0.0, -L), role="fente"),          # bord de fermeture (gauche)
        blocs.droite((0.0, -L), (w_bas, -L)),                         # ourlet du bas
        blocs.droite((w_bas, -L), (w_top, 0.0)),                      # côté droit
        blocs.droite((w_top, 0.0), (0.0, 0.0)),                       # haut (cousu a la finition)
    ]
    surjupe = blocs.piece_depuis("surjupe", "Surjupe", aretes, 1, "Couper 1")
    to.repere(surjupe, np.array([[w_top / 2.0, -2.0], [w_top / 2.0, -L + 2.0]]), "droit-fil")
    to.repere(surjupe, np.array([[3.0, -2.0], [3.0, -L + 2.0]]), "fermeture (boutons ou pression) à 3 cm du bord")
    to.repere(surjupe, np.array([[w_top / 2.0, -1.0], [w_top / 2.0, -L + 1.0]]), "milieu devant")
    nom_fin = "Ceinture de surjupe" if finition == "ceinture" else "Parementure de surjupe"
    pts_fin = [(0.0, 0.0), (w_top, 0.0), (w_top, h_fin), (0.0, h_fin)]
    fin = to.polygone_en_piece("finition_surjupe", nom_fin, pts_fin, 1, "Couper 1")
    to.repere(fin, np.array([[2.0, 0.8], [w_top - 2.0, 0.8]]),
              "plier la ceinture en deux" if finition == "ceinture" else "replier la parementure à l'intérieur")
    to.repere(fin, np.array([[3.0, 0.6], [3.0, h_fin - 0.6]]), "boutonnière (fermeture)")
    ctx.pieces.append(surjupe)
    ctx.pieces.append(fin)
    e_haut = next(e for e in surjupe.aretes if abs(float(e.pts[:, 1].mean())) < 0.05 and e.longueur > w_top - 0.2)
    e_bas_fin = next(e for e in fin.aretes if abs(float(e.pts[:, 1].mean())) < 0.05 and e.longueur > w_top - 0.2)
    blocs.couture(ctx.coutures, surjupe.nom, [e_haut], fin.nom, [e_bas_fin])
    to.recalculer(ctx.pieces, ctx.coutures)
    _remarque(ctx, f"Surjupe amovible : pièce ajoutée « Surjupe » (couper 1, {_fmt(L)} cm de long, bas de {_fmt(w_bas)} cm "
                   f"contre {_fmt(w_top)} cm en haut sur un tour de taille de {_fmt(float(tour))} cm) posée PAR-DESSUS la jupe "
                   f"ou la robe, sans modifier la base. Finition « {nom_fin} » de {_fmt(h_fin)} cm cousue sur le haut ; "
                   "fermeture : boutons, pressions ou fermeture éclair sur le bord gauche repéré à 3 cm du bord "
                   "(boutonnière sur la ceinture au même endroit). Ourler le bas. La surjupe se retire à volonté : "
                   "aucune couture sur la jupe de base. Longueur, ampleur et finition provisoires, à confirmer par la styliste.")


# --- Sirene : jupe ajustee jusqu'au depart, puis volant (cercle, demi-cercle ou godets) ---------

CM_POUCE = 2.54
DEPART_MIN_AU_DESSUS_GENOU = 2.5      # cm : 1 pouce (Remi's Fashion : « si le depart est sur le genou, c'est difficile a marcher »)
DEPART_MIN_SOUS_HANCHE = 12.0         # cm : en dessous, le volant demarre dans la hanche (provisoire)


def _arc(R: float, a0: float, a1: float, n: int = 28) -> np.ndarray:
    """Points d'un arc de rayon R centre sur l'origine, angles comptes depuis la verticale descendante."""
    t = np.linspace(a0, a1, n)
    return np.column_stack([R * np.sin(t), -R * np.cos(t)])


def _piece_secteur(cle: str, nom: str, R: float, L: float, a0: float, a1: float, quantite: int, consigne: str,
                   pli: bool, decaler: float = 0.0) -> tuple[Piece, dict]:
    """Secteur de couronne (volant) de rayon interieur R, hauteur L, entre les angles a0 et a1 (radians, depuis la
    verticale). `decaler` tourne la piece (pour mettre la bissectrice du godet a la verticale). Rend la piece et ses
    quatre bords : interieur (a coudre au bord du depart), cote 0, bas, cote 1."""
    a0, a1 = a0 - decaler, a1 - decaler
    interieur = _arc(R, a1, a0)               # de a1 vers a0 (contour direct)
    bas = _arc(R + L, a0, a1)
    p_in = lambda a: np.array([R * math.sin(a), -R * math.cos(a)])          # noqa: E731
    p_out = lambda a: np.array([(R + L) * math.sin(a), -(R + L) * math.cos(a)])  # noqa: E731
    e_in = blocs.courbe(interieur)
    e_c0 = blocs.droite(p_in(a0), p_out(a0), role="pli" if pli else "")
    e_bas = Arete(bas, True, None, "ourlet_fin", "", 1.0, "ourlet")
    e_c1 = blocs.droite(p_out(a1), p_in(a1))
    piece = blocs.piece_depuis(cle, nom, [e_in, e_c0, e_bas, e_c1], quantite, consigne)
    piece.meta_volant = {"decaler": decaler, "R": R, "L": L}
    return piece, {"in": e_in, "c0": e_c0, "bas": e_bas, "c1": e_c1}


def _depart_jupe(piece: Piece, y_dep: float) -> Arete:
    libres = [e for e in piece.aretes if not e.lettre and e.role == "" and abs(float(e.pts[:, 1].mean()) - y_dep) < 0.05
              and float(np.ptp(e.pts[:, 1])) < 0.05]
    if not libres:
        raise TransformationImpossible(f"Sirène : bord de départ introuvable sur « {piece.nom} » après la coupe.")
    return max(libres, key=lambda e: e.longueur)


def _niveaux_jupe(ctx) -> dict:
    """Hauteurs (repere de la jupe devant) : hanche (haut de la couture de cote), genou, bas."""
    devant = to.trouver(ctx.pieces, "Jupe devant")
    c = to.Cadre(devant)
    e = c.arete_de_cote()
    if e is None:
        raise TransformationImpossible("Couture de côté introuvable sur la jupe : sirène impossible.")
    y_hanche = float(max(e.pts[0, 1], e.pts[-1, 1]))
    h_b, l_j = ctx.mes.get("hauteur_bassin"), ctx.mes.get("longueur_jupe")
    y_genou = c.haut - float(h_b + l_j) if (h_b and l_j) else c.bas
    return {"hanche": y_hanche, "genou": y_genou, "bas": c.bas, "taille": c.haut}


def _scinder_droit(piece: Piece, arete: Arete, xs: list[float]) -> list[Arete]:
    """Coupe un bord droit horizontal aux abscisses `xs` ; les morceaux restent dans l'ordre du contour."""
    p0, p1 = arete.pts[0], arete.pts[-1]
    y = float(p0[1])
    sens = 1.0 if float(p1[0]) >= float(p0[0]) else -1.0
    jalons = [float(p0[0])] + sorted(xs, key=lambda x: sens * x) + [float(p1[0])]
    out = [Arete(np.array([[jalons[i], y], [jalons[i + 1], y]]), False, arete.src, arete.role, arete.lettre, arete.marge, arete.nom_bord)
           for i in range(len(jalons) - 1)]
    i = next(k for k, x in enumerate(piece.aretes) if x is arete)
    piece.aretes[i:i + 1] = out
    return out


def _pose_sirene_ajustement(ctx, nom: str, y_dep_ref: float, ref_bas: float, reduction_cm: float) -> tuple[Piece, Arete]:
    """Ajuste une moitie de jupe (devant ou dos) jusqu'au depart puis coupe en dessous. Rend la piece et son bord de depart."""
    piece = to.trouver(ctx.pieces, nom)
    c = to.Cadre(piece)
    if c.x_pli is None:
        raise TransformationImpossible(f"« {nom} » n'est pas coupé au pli : sirène impossible.")
    y_dep = y_dep_ref + (c.bas - ref_bas)
    e = c.arete_de_cote()
    if e is None:
        raise TransformationImpossible(f"Couture de côté introuvable sur « {nom} » : sirène impossible.")
    haut = e.pts[0] if e.pts[0, 1] > e.pts[-1, 1] else e.pts[-1]
    x_h, y_h = float(haut[0]), float(haut[1])
    part = reduction_cm / 4.0                          # un quart du tour retire par moitie de jupe

    def f(pts):
        pts = np.asarray(pts, dtype=float).copy()
        t = np.clip((y_h - pts[:, 1]) / max(y_h - y_dep, 1e-6), 0.0, 1.0)
        s = t * t * (3.0 - 2.0 * t)                    # sortie douce a la hanche, depart franc
        pts[:, 0] = np.where(pts[:, 1] < y_h - 1e-9, x_h - c.sens * part * s, pts[:, 0])
        return pts
    blocs.deformer(piece, [e], f)
    region = box(c.xmin - 5, c.bas - 10, c.xmax + 5, y_dep)
    reste, _ = to.retirer(piece, region)
    i = next(k for k, x in enumerate(ctx.pieces) if x is piece)
    ctx.pieces[i] = reste
    return reste, _depart_jupe(reste, y_dep)


def _pose_sirene(ctx, variante: str, r: dict) -> None:
    noms = ("Jupe devant", "Jupe dos")
    if any(to.trouver(ctx.pieces, n) is None for n in noms):
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe (Jupe devant et Jupe dos) : sirène impossible.")
    niv = _niveaux_jupe(ctx)
    depart = float(r["depart_cm"])
    if r["depart_repere"] == "genou":
        y_dep = niv["genou"] + depart
        au_dessus_genou = depart
    else:
        y_dep = niv["hanche"] - depart
        au_dessus_genou = y_dep - niv["genou"]
    if au_dessus_genou < DEPART_MIN_AU_DESSUS_GENOU:
        raise TransformationImpossible(
            f"Sirène : le départ du volant serait à {_fmt(max(au_dessus_genou, 0.0))} cm au-dessus du genou (minimum "
            f"{_fmt(DEPART_MIN_AU_DESSUS_GENOU)} cm) : la jupe serrée couvrirait le genou et on ne pourrait pas marcher. "
            "Remonter le départ du volant.")
    sous_hanche = niv["hanche"] - y_dep
    if sous_hanche < DEPART_MIN_SOUS_HANCHE:
        raise TransformationImpossible(
            f"Sirène : le départ du volant serait à {_fmt(max(sous_hanche, 0.0))} cm sous la hanche (minimum "
            f"{_fmt(DEPART_MIN_SOUS_HANCHE)} cm) : le volant commencerait dans la hanche et la jupe ne serait plus ajustée "
            "sur la cuisse. Descendre le départ du volant.")
    if y_dep < niv["bas"] + 1.0:
        raise TransformationImpossible("Sirène : la jupe de base est plus courte que le départ du volant demandé. Rallonger la jupe ou remonter le départ.")
    L = float(r["longueur_volant_cm"])
    taille_y = niv["taille"]
    total = (taille_y - y_dep) + L
    sol = ctx.mes.get("longueur_pantalon")
    if sol and total > float(sol) + 2.0:
        raise TransformationImpossible(
            f"Sirène : la robe ferait {_fmt(total)} cm de la taille à l'ourlet, plus que la taille au sol ({_fmt(float(sol))} cm) : "
            f"elle traînerait par terre. Réduire la longueur du volant à {_fmt(max(float(sol) - (taille_y - y_dep), 0.0))} cm au plus "
            "(pour une traîne, voir la transformation « traîne »).")
    pf, ef = _pose_sirene_ajustement(ctx, "Jupe devant", y_dep, niv["bas"], float(r["reduction_cm"]))
    pb, eb = _pose_sirene_ajustement(ctx, "Jupe dos", y_dep, niv["bas"], float(r["reduction_cm"]))
    Wf, Wb = float(ef.longueur), float(eb.longueur)
    T = 2.0 * (Wf + Wb)                                  # tour au depart (couture)
    if variante == "cercle":
        angle = 2.0 * math.pi
    elif variante == "demi_cercle":
        angle = math.pi
    else:
        angle = math.radians(float(r["angle_godets"]))
    R = T / angle
    k = int(r["godets_par_moitie"]) if variante == "godets" else 1
    lettre_cote = None
    if variante in ("cercle", "demi_cercle"):
        sf = [("Volant devant", "volant_devant", Wf, ef, pf, "Couper 1 au pli"), ("Volant dos", "volant_dos", Wb, eb, pb, "Couper 1 au pli")]
        vols = []
        for nom, cle, W, e_dep, jupe, cons in sf:
            v, es = _piece_secteur(cle, nom, R, L, 0.0, W / R, 1, cons, pli=True)
            to.repere(v, np.array([[1.5, -R - 2.0], [1.5, -R - L + 2.0]]), "droit-fil (parallèle à la pliure)")
            v.meta_volant.update({"cote": "dos" if nom.endswith("dos") else "devant", "theta": W / R})
            ctx.pieces.append(v)
            blocs.couture(ctx.coutures, jupe.nom, [e_dep], v.nom, [es["in"]])
            vols.append((v, es))
        blocs.couture(ctx.coutures, vols[0][0].nom, [vols[0][1]["c1"]], vols[1][0].nom, [vols[1][1]["c1"]])
        n_pieces = "2 pièces au pli (« Volant devant », « Volant dos »)"
    else:
        goret = {}
        for nom, W, e_dep, jupe, tag in (("devant", Wf, ef, pf, "Jupe devant"), ("dos", Wb, eb, pb, "Jupe dos")):
            a = W / (k - 0.5)                                    # largeur de chaque godet (le premier est au pli : demi-largeur)
            bornes = [0.0] + [a / 2.0 + j * a for j in range(k)]     # longueurs d'arc : 0, a/2, 3a/2 ...
            x_p = float(to.Cadre(jupe).x_pli)
            sens_j = to.Cadre(jupe).sens
            xs = [x_p + sens_j * b for b in bornes[1:-1]]
            segs = _scinder_droit(jupe, e_dep, xs) if xs else [e_dep]
            segs = sorted(segs, key=lambda s: abs(float(s.pts[:, 0].mean()) - x_p))
            if len(segs) != k:
                raise TransformationImpossible("Sirène : le bord de départ n'a pas pu être partagé en godets.")
            lst = []
            for j in range(k):
                a0, a1 = bornes[j] / R, bornes[j + 1] / R
                pli = (j == 0)
                cons = "Couper 1 au pli" if pli else "Couper 2 (en vis-à-vis)"
                v, es = _piece_secteur(f"volant_godet_{nom}_{j + 1}", f"Godet de volant {nom} {j + 1}", R, L, a0, a1,
                                       1 if pli else 2, cons, pli=pli, decaler=0.0 if pli else (a0 + a1) / 2.0)
                to.repere(v, np.array([[0.0, -R - 2.0], [0.0, -R - L + 2.0]]) if not pli else np.array([[1.5, -R - 2.0], [1.5, -R - L + 2.0]]),
                          "droit-fil (parallèle à la pliure)" if pli else "droit-fil (milieu du godet)")
                v.meta_volant.update({"cote": nom if nom == "dos" else "devant", "theta": W / R})
                ctx.pieces.append(v)
                blocs.couture(ctx.coutures, jupe.nom, [segs[j]], v.nom, [es["in"]])
                lst.append((v, es))
            for j in range(k - 1):
                blocs.couture(ctx.coutures, lst[j][0].nom, [lst[j][1]["c1"]], lst[j + 1][0].nom, [lst[j + 1][1]["c0"]])
            goret[nom] = lst
        blocs.couture(ctx.coutures, goret["devant"][-1][0].nom, [goret["devant"][-1][1]["c1"]],
                      goret["dos"][-1][0].nom, [goret["dos"][-1][1]["c1"]])
        n_pieces = f"{2 * k - 1} godets devant et {2 * k - 1} godets dos (pièces « Godet de volant devant 1 à {k} » et « Godet de volant dos 1 à {k} », le premier au pli)"
    to.recalculer(ctx.pieces, ctx.coutures)
    forme = {"cercle": "un cercle entier", "demi_cercle": "un demi-cercle", "godets": f"godets assemblés (angle total {_fmt(float(r['angle_godets']))}°)"}[variante]
    _remarque(ctx, f"Sirène : la jupe est ajustée de la hanche au départ du volant ({_fmt(sous_hanche)} cm sous la hanche, "
                   f"{_fmt(au_dessus_genou)} cm au-dessus du genou) : le tour est réduit de {_fmt(float(r['reduction_cm']))} cm entre la hanche et "
                   f"le départ (tour au départ {_fmt(T)} cm, ligne de couture), la jupe de base est coupée sous le départ. Le volant, haut de "
                   f"{_fmt(L)} cm, est taillé dans {forme} : {n_pieces}, rayon intérieur {_fmt(R)} cm, cousu au bord du départ de la jupe "
                   f"(même longueur, repères de montage) ; les deux côtés du volant se cousent entre eux de la même longueur. Robe de la taille à "
                   f"l'ourlet : {_fmt(total)} cm. Ourlet fin de 1 cm sur le volant (le biais du cercle se repose 24 h, suspendu, avant d'ourler). "
                   "Prévoir une fente ou une fermeture éclair jusqu'au départ. Le départ du volant (2 à 3 pouces au-dessus du genou) suit les "
                   "tailleurs de sirène ; l'ajustement entre hanche et départ et la longueur du volant sont provisoires. Essai en toile conseillé.")


# --- Godets : triangles a bas arrondi inseres dans les coutures de cote ou dans des fentes ---------

GODET_ANGLE_MAX = math.radians(75.0)      # au-dela, le godet est plus large que haut : bas a plat impossible (provisoire)
GODET_DISTANCE_HANCHE = 3.0               # cm : le sommet du godet reste au moins a cette distance sous la hanche
GODET_DISTANCE_PINCE = 1.5                # cm : une coupe verticale ne passe pas a moins de ceci d'une pince


def _piece_godet(cle: str, nom: str, h_g: float, h_d: float, largeur: float, quantite: int, consigne: str) -> tuple[Piece, dict]:
    """Godet : sommet en (0, 0), deux cotes de longueur h_g (gauche) et h_d (droite), bas en arc dont la distance au
    sommet passe de h_g a h_d (bas de niveau une fois pose, comme le patron de godet de The Design Diary)."""
    h = (h_g + h_d) / 2.0
    alpha = largeur / h
    if alpha > GODET_ANGLE_MAX:
        raise TransformationImpossible(
            f"Godet : {_fmt(largeur)} cm de large pour {_fmt(h)} cm de haut, c'est trop large ({_fmt(math.degrees(alpha))}°, maximum "
            f"{_fmt(math.degrees(GODET_ANGLE_MAX))}°). Réduire la largeur ou augmenter la hauteur.")
    ts = np.linspace(-alpha / 2.0, alpha / 2.0, 24)
    rayons = np.linspace(h_g, h_d, 24)
    hem = np.column_stack([rayons * np.sin(ts), -rayons * np.cos(ts)])
    e_g = blocs.droite((0.0, 0.0), hem[0])
    e_bas = Arete(hem, True, None, "ouvert", "", 1.0, "ourlet")
    e_d = blocs.droite(hem[-1], (0.0, 0.0))
    piece = blocs.piece_depuis(cle, nom, [e_g, e_bas, e_d], quantite, consigne)
    to.repere(piece, np.array([[0.0, -2.0], [0.0, -h + 2.0]]), "droit-fil (milieu du godet)")
    return piece, {"g": e_g, "bas": e_bas, "d": e_d}


def _y_hanche_jupe(piece: Piece) -> float:
    e = to.Cadre(piece).arete_de_cote()
    if e is None:
        raise TransformationImpossible(f"Couture de côté introuvable sur « {piece.nom} » : godets impossibles.")
    return float(max(e.pts[0, 1], e.pts[-1, 1]))


def _pose_godets_cotes(ctx, h: float, w: float) -> None:
    noms = ("Jupe devant", "Jupe dos")
    lettre = next((c["lettre"] for c in ctx.coutures if {c["piece_1"], c["piece_2"]} == set(noms)), None)
    if lettre is None:
        raise TransformationImpossible("Couture de côté introuvable entre la jupe devant et la jupe dos : godets impossibles.")
    infos = {}
    for nom in noms:
        p = to.trouver(ctx.pieces, nom)
        c = to.Cadre(p)
        y_top = c.bas + h
        if y_top > _y_hanche_jupe(p) - GODET_DISTANCE_HANCHE:
            raise TransformationImpossible(
                f"Godets : à {_fmt(h)} cm de haut, le godet monterait jusqu'à la hanche. Réduire la hauteur "
                f"({_fmt(max(_y_hanche_jupe(p) - GODET_DISTANCE_HANCHE - c.bas, 0.0))} cm au plus).")
        bas_aretes, longueur = [], 0.0
        for e in [a for a in p.aretes if a.lettre == lettre]:
            ymax, ymin = float(e.pts[:, 1].max()), float(e.pts[:, 1].min())
            if ymax <= y_top + 1e-6:
                e.lettre = ""
                bas_aretes.append(e)
                longueur += e.longueur
            elif ymin < y_top < ymax:
                _h, b = to.couper_arete(p, e, y_top)
                b.lettre = ""
                bas_aretes.append(b)
                longueur += b.longueur
        if not bas_aretes:
            raise TransformationImpossible(f"Godets : couture de côté trop courte sur « {nom} ».")
        infos[nom] = (bas_aretes, longueur)
    (bf, lf), (bd, ld) = infos["Jupe devant"], infos["Jupe dos"]
    godet, es = _piece_godet("godet_cote", "Godet de côté", lf, ld, w, 2, "Couper 2 (en vis-à-vis)")
    ctx.pieces.append(godet)
    blocs.couture(ctx.coutures, "Jupe devant", bf, godet.nom, [es["g"]])
    blocs.couture(ctx.coutures, "Jupe dos", bd, godet.nom, [es["d"]])
    to.recalculer(ctx.pieces, ctx.coutures)
    _remarque(ctx, f"Godets de côté : un godet dans chaque couture de côté (pièce « Godet de côté », couper 2 en vis-à-vis), "
                   f"haut de {_fmt(h)} cm et large de {_fmt(w)} cm à l'ourlet. Chaque côté du godet se coud au bas de la couture de côté "
                   f"de la jupe devant ({_fmt(lf)} cm) et de la jupe dos ({_fmt(ld)} cm) ; la couture de côté reste cousue normalement au-dessus. "
                   "Bas du godet arrondi (la distance au sommet est la même partout : le bas est de niveau une fois posé) ; ourlet comme la jupe. "
                   "Largeur et hauteur provisoires, à confirmer par la styliste. Essai en toile conseillé.")


def _x_coupe_libre(piece: Piece, x: float, sens: float) -> float:
    """Decale la coupe verticale a x si elle passe trop pres d'une pince."""
    for d in piece.pinces:
        xa, xb = sorted((float(d["a"][0]), float(d["b"][0])))
        xa, xb = xa - GODET_DISTANCE_PINCE, xb + GODET_DISTANCE_PINCE
        if xa <= x <= xb:
            x = xa if abs(x - xa) <= abs(x - xb) else xb
    return x


def _pose_godets_fentes(ctx, h: float, w: float, n: int) -> None:
    """Fentes : chaque godet est pose dans une fente verticale partant de l'ourlet. Sur le patron, la fente est tracee
    comme une decoupe droite (la jupe est coupee en n + 1 morceaux par moitie) : cousue jusqu'au sommet du godet, ce
    dessin donne exactement la meme robe qu'une fente."""
    nouvelles = []
    pieces_cut = {}
    for nom in ("Jupe devant", "Jupe dos"):
        p = to.trouver(ctx.pieces, nom)
        if p is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe (Jupe devant et Jupe dos) : godets impossibles.")
        c = to.Cadre(p)
        if c.x_pli is None:
            raise TransformationImpossible(f"« {nom} » n'est pas coupé au pli : godets en fentes impossibles.")
        y_top = c.bas + h
        if y_top > _y_hanche_jupe(p) - GODET_DISTANCE_HANCHE:
            raise TransformationImpossible(
                f"Godets : à {_fmt(h)} cm de haut, le godet monterait jusqu'à la hanche. Réduire la hauteur "
                f"({_fmt(max(_y_hanche_jupe(p) - GODET_DISTANCE_HANCHE - c.bas, 0.0))} cm au plus).")
        W = abs(c.x_cote(c.bas + 0.5) - c.x_pli)
        xs = [_x_coupe_libre(p, c.x_pli + c.sens * W * j / (n + 1), c.sens) for j in range(1, n + 1)]
        dist = [abs(x - c.x_pli) for x in xs]
        if any(b - a < 4.0 for a, b in zip([0.0] + dist[:-1], dist)) or dist[-1] > W - 2.0 or dist[0] < 2.0:
            raise TransformationImpossible(
                f"Godets : {n} godets dans une demi-jupe ({_fmt(W)} cm à l'ourlet) seraient à moins de 4 cm les uns des autres, du pli ou de la couture de côté. Réduire le nombre de godets.")
        pieces_cut[nom] = (p, c, xs, y_top)
    for nom, (p, c, xs, y_top) in pieces_cut.items():
        courant = p
        dehors = []
        for xc in sorted(xs, key=lambda x: -abs(x - c.x_pli)):
            ligne = np.array([[xc, c.bas - 2.0], [xc, c.haut + 2.0]])
            dedans, dehors_j = to.scinder(courant, ligne, courant.nom, courant.nom + " _ext")
            dehors.insert(0, dehors_j)
            courant = dedans
        morceaux = [courant] + dehors
        xs_tri = sorted(xs, key=lambda x: abs(x - c.x_pli))
        noms = [f"{nom} {i + 1}" for i in range(len(morceaux))]
        for m, nm, k in zip(morceaux, noms, range(len(morceaux))):
            m.nom, m.cle = nm, f"{p.cle}_{k + 1}"
            m.quantite, m.consigne = p.quantite, "Couper 1 au pli" if k == 0 else "Couper 2 (en vis-à-vis)"
            if k > 0:
                m.quantite = 2
        i = next(k for k, x in enumerate(ctx.pieces) if x is p)
        ctx.pieces[i:i + 1] = morceaux
        to.remplacer_nom(ctx.coutures, nom, noms, ctx.pieces)
        for j in range(len(xs)):
            gauche, droite_ = morceaux[j], morceaux[j + 1]
            xc = xs_tri[j]
            aretes = []
            for m in (gauche, droite_):
                cand = [e for e in m.aretes if not e.lettre and e.role == "" and float(np.ptp(e.pts[:, 0])) < 0.05
                        and abs(float(e.pts[:, 0].mean()) - xc) < 0.05 and e.longueur > 1.0]
                if not cand:
                    raise TransformationImpossible(f"Godets : bord de la fente introuvable sur « {m.nom} ».")
                e = max(cand, key=lambda q: q.longueur)
                haut, bas = to.couper_arete(m, e, y_top)
                aretes.append((haut, bas))
            godet, es = _piece_godet(f"godet_{'devant' if nom.endswith('devant') else 'dos'}_{j + 1}",
                                     f"Godet {'devant' if nom.endswith('devant') else 'dos'} {j + 1}",
                                     aretes[0][1].longueur, aretes[1][1].longueur, w, 2, "Couper 2 (en vis-à-vis)")
            ctx.pieces.append(godet)
            nouvelles.append(godet.nom)
            blocs.couture(ctx.coutures, gauche.nom, [aretes[0][0]], droite_.nom, [aretes[1][0]])
            blocs.couture(ctx.coutures, gauche.nom, [aretes[0][1]], godet.nom, [es["g"]])
            blocs.couture(ctx.coutures, droite_.nom, [aretes[1][1]], godet.nom, [es["d"]])
    to.recalculer(ctx.pieces, ctx.coutures)
    _remarque(ctx, f"Godets en fentes : {n} godet(s) par moitié de jupe, devant et dos (pièces « Godet devant 1… » et « Godet dos 1… », "
                   f"couper 2 en vis-à-vis chacune), hauts de {_fmt(h)} cm et larges de {_fmt(w)} cm à l'ourlet. Sur le patron chaque fente est "
                   f"tracée comme une coupe droite de l'ourlet à la taille : la jupe devant et la jupe dos sont en {n + 1} morceaux par moitié "
                   f"(« Jupe devant 1 » au pli… ). Coudre chaque coupe de la taille jusqu'au sommet du godet (même longueur des deux côtés), "
                   "puis coudre le godet dans la fente ouverte. Bas des godets arrondi, ourlet comme la jupe. Largeur, hauteur et "
                   "position provisoires, à confirmer par la styliste. Essai en toile conseillé.")


def _pose_godets(ctx, variante: str, r: dict) -> None:
    h, w = float(r["hauteur_cm"]), float(r["largeur_cm"])
    if variante == "coutures":
        _pose_godets_cotes(ctx, h, w)
    else:
        _pose_godets_fentes(ctx, h, w, int(r["nombre"]))


# --- Traine : le bas du dos s'allonge, l'ourlet reste regulier avec le devant ---------------------

TRAINES = {"courte": 20.0, "moyenne": 40.0, "longue": 80.0}


def _lisse(u: float) -> float:
    u = min(max(u, 0.0), 1.0)
    return u * u * (3.0 - 2.0 * u)


def _longueur_ajoutee(phi: float, theta: float, T: float) -> float:
    """Longueur ajoutee a l'angle phi (0 au milieu dos, theta a la couture de cote) : T au milieu dos, 0 au cote,
    avec une pente nulle aux deux bouts (pas de pointe au milieu dos, raccord tangent avec l'ourlet du devant)."""
    return T * (1.0 - _lisse(phi / theta))


def _deplacer_bouts(piece: Piece, hem: Arete, avant: tuple, apres: tuple) -> None:
    """Les bords voisins de l'ourlet suivent ses extremites."""
    for e in piece.aretes:
        if e is hem:
            continue
        for k in (0, -1):
            for a, b in zip(avant, apres):
                if float(np.linalg.norm(e.pts[k] - a)) < 1e-6:
                    e.pts[k] = b
                    break


def _trainee_volant(ctx, T: float) -> str:
    cibles = [p for p in ctx.pieces if getattr(p, "meta_volant", None) and p.meta_volant.get("cote") == "dos"]
    if not cibles:
        raise TransformationImpossible("Traîne : pas de volant de sirène à allonger.")
    for p in cibles:
        m = p.meta_volant
        hem = next(e for e in p.aretes if e.role == "ourlet_fin")
        blocs.densifier(hem, 1.0)
        a_ = hem.pts[0].copy(), hem.pts[-1].copy()
        nouveaux = []
        for q in hem.pts:
            r = float(np.hypot(q[0], q[1]))
            a_loc = math.atan2(float(q[0]), -float(q[1]))
            phi = a_loc + m["decaler"]
            r2 = r + _longueur_ajoutee(phi, m["theta"], T)
            nouveaux.append((r2 / r * q[0], r2 / r * q[1]))
        hem.pts = np.array(nouveaux)
        hem.courbe = True
        _deplacer_bouts(p, hem, a_, (hem.pts[0], hem.pts[-1]))
        p.coupe = None
        from .geometrie import ligne_de_coupe
        p.coupe = ligne_de_coupe(p, 1.0)
    return "volant"


def _trainee_cloche(ctx, T: float) -> str:
    p = to.trouver(ctx.pieces, "Jupe dos")
    if p is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe dos : traîne impossible.")
    pli = next((e for e in p.aretes if e.role == "pli"), None)
    cotes = [e for e in p.aretes if e.lettre and not e.courbe and e.role == "" and e.longueur > 20.0
             and any(c["lettre"] == e.lettre and {c["piece_1"], c["piece_2"]} == {"Jupe devant", "Jupe dos"} for c in ctx.coutures)]
    hem = [e for e in p.aretes if not e.lettre and e.role == "" and e.courbe and e.longueur > 20.0]
    if pli is None or len(cotes) != 1 or len(hem) != 1:
        raise TransformationImpossible("Traîne : la jupe dos n'a pas la forme d'un secteur de cercle (pli, côté, ourlet courbe) : traîne impossible.")
    cote, hem = cotes[0], hem[0]
    # centre du cercle : intersection du pli et du côté (droites)
    P1, d1 = pli.pts[0], pli.pts[-1] - pli.pts[0]
    P2, d2 = cote.pts[0], cote.pts[-1] - cote.pts[0]
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-9:
        raise TransformationImpossible("Traîne : le pli et le côté de la jupe dos sont parallèles : traîne impossible.")
    t = ((P2 - P1)[0] * d2[1] - (P2 - P1)[1] * d2[0]) / den
    O = P1 + t * d1
    # extremite du pli sur l'ourlet = celle qui est la plus eloignee du centre
    bout_pli = pli.pts[0] if np.linalg.norm(pli.pts[0] - O) > np.linalg.norm(pli.pts[-1] - O) else pli.pts[-1]
    bout_cote = cote.pts[0] if np.linalg.norm(cote.pts[0] - O) > np.linalg.norm(cote.pts[-1] - O) else cote.pts[-1]
    u0 = (bout_pli - O) / np.linalg.norm(bout_pli - O)
    u1 = (bout_cote - O) / np.linalg.norm(bout_cote - O)
    theta = math.acos(float(np.clip(u0 @ u1, -1, 1)))
    blocs.densifier(hem, 1.0)
    a_ = hem.pts[0].copy(), hem.pts[-1].copy()
    nouveaux = []
    for q in hem.pts:
        v = q - O
        r = float(np.linalg.norm(v))
        phi = math.acos(float(np.clip((v / r) @ u0, -1, 1)))
        r2 = r + _longueur_ajoutee(phi, theta, T)
        nouveaux.append(O + v / r * r2)
    hem.pts = np.array(nouveaux)
    _deplacer_bouts(p, hem, a_, (hem.pts[0], hem.pts[-1]))
    from .geometrie import ligne_de_coupe
    p.coupe = ligne_de_coupe(p, 1.0)
    return "cloche"


def _pose_trainee(ctx, variante: str, r: dict) -> None:
    T = float(r["longueur_cm"]) or TRAINES[variante]
    if any(getattr(p, "meta_volant", None) for p in ctx.pieces):
        _trainee_volant(ctx, T)
        sur = "le volant de la sirène (côté dos)"
    elif ctx.base.programme in ("jupe_cloche", "robe_cloche"):
        _trainee_cloche(ctx, T)
        sur = "la jupe dos (cercle)"
    else:
        raise TransformationImpossible(
            "Traîne : sur une jupe ou une robe droite ou évasée, le dos n'a pas assez de largeur pour une traîne. "
            "Demander aussi la « sirène » (le volant porte la traîne) ou choisir une jupe cloche.")
    to.recalculer(ctx.pieces, ctx.coutures)
    sol = ctx.mes.get("longueur_pantalon")
    _remarque(ctx, f"Traîne {variante} : l'ourlet du dos descend de {_fmt(T)} cm au milieu dos de plus que l'ourlet du devant, sur {sur} ; "
                   "la longueur ajoutée diminue régulièrement jusqu'à 0 à la couture de côté, avec une pente nulle aux deux bouts : "
                   "l'ourlet se raccorde à celui du devant sans décrochement et n'a pas de pointe au milieu dos. Les coutures de côté gardent leur "
                   "longueur ; le milieu dos (pli ou couture) est allongé de la longueur de la traîne. "
                   + (f"Les {_fmt(T)} cm sont comptés à partir de l'ourlet du devant : la traîne ne traîne vraiment sur le sol que si l'ourlet devant touche "
                      f"le sol (taille-sol mesurée {_fmt(float(sol))} cm). " if sol else "")
                   + "Prévoir une boucle ou un ruban cousu au milieu dos pour relever la traîne ; ourlet fin ou biais. Longueurs provisoires "
                     "(courte 20 cm : au moins 7 pouces, SewstyleGB ; moyenne 40 cm : 16 pouces, JB's Stitches ; longue 80 cm : traîne de 30 à 31 pouces, "
                     "Stylebyreme), à confirmer par la styliste. Essai en toile conseillé.")


# --- Effet portefeuille : deux moities de devant distinctes (dessus et dessous) qui se croisent -----

def _bord_croisure(piece: Piece) -> Arete:
    return next(e for e in piece.aretes if e.role == "croisure")


def _pose_portefeuille(ctx, r: dict) -> None:
    from .geometrie import ouvrir_pli
    from .transformations_lot1 import _prolonger_au_bord
    host = to.trouver(ctx.pieces, "Jupe devant")
    ceinture = to.trouver(ctx.pieces, "Ceinture devant")
    dos = to.trouver(ctx.pieces, "Jupe dos")
    if host is None or dos is None or ceinture is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de jupe devant avec ceinture : effet portefeuille impossible.")
    X = float(r["croisement_cm"])
    demi = X / 2.0
    ch = to.Cadre(host)
    if ch.pli is None or to.Cadre(ceinture).pli is None:
        raise TransformationImpossible("« Jupe devant » ou « Ceinture devant » n'est pas coupée au pli : effet portefeuille impossible.")
    largeur_taille = float(np.ptp(ch.a[:, 0]))
    if demi > 0.45 * largeur_taille:
        raise TransformationImpossible(
            f"Effet portefeuille : un croisement de {_fmt(X)} cm déborde de {_fmt(demi)} cm de chaque côté du milieu, trop pour une moitié de "
            f"devant de {_fmt(largeur_taille)} cm : les deux moitiés se recouvriraient jusqu'aux côtés. Réduire le croisement "
            f"({_fmt(round(0.9 * largeur_taille, 1))} cm au plus).")
    lettre_taille = next((c["lettre"] for c in ctx.coutures if {c["piece_1"], c["piece_2"]} == {ceinture.nom, host.nom}), None)
    if lettre_taille is None:
        raise TransformationImpossible("Couture de taille entre la jupe devant et la ceinture introuvable : effet portefeuille impossible.")
    dessus = r["cote_dessus"]
    biais = float(r["biais_cm"])
    nouvelles = {}
    for piece, haut in ((host, True), (ceinture, False)):
        ancien = piece.nom
        milieu = ouvrir_pli(piece, demi, 1.0, role_bord="croisure")
        if milieu is None:
            raise TransformationImpossible(f"« {ancien} » n'est pas coupée au pli : effet portefeuille impossible.")
        _prolonger_au_bord(piece, lettre_taille, haut=haut)
        x_axe = float(np.mean(milieu[:, 0]))
        a = piece
        b = t3.miroir(piece, x_axe, None, piece.cle + "_b")
        base = ancien
        a.nom, a.cle = f"{base} gauche", piece.cle + "_a"
        b.nom = f"{base} droite"
        for p in (a, b):
            p.quantite, p.consigne = 1, "Couper 1"
            to.repere(p, milieu if p is a else np.column_stack([2 * x_axe - milieu[:, 0], milieu[:, 1]]), "milieu devant")
        i = next(k for k, x in enumerate(ctx.pieces) if x is piece)
        ctx.pieces[i:i + 1] = [a, b]
        to.remplacer_nom(ctx.coutures, ancien, [a.nom, b.nom], ctx.pieces)
        nouvelles[ancien] = (a, b, x_axe)
    ga, da, x_axe = nouvelles["Jupe devant"]
    # bord de croisure du dessus en biais : le bas s'ecarte de `biais` cm vers l'exterieur (dessous : bord droit, cache)
    top = ga if dessus == "gauche" else da
    e = _bord_croisure(top)
    bas_i = 0 if e.pts[0, 1] < e.pts[-1, 1] else -1
    dehors = 1.0 if float(e.pts[bas_i, 0]) >= x_axe else -1.0
    ancien_pt = e.pts[bas_i].copy()
    nouveau = ancien_pt + np.array([dehors * biais, 0.0])
    e.pts[bas_i] = nouveau
    for v in top.aretes:
        if v is e:
            continue
        for k in (0, -1):
            if float(np.linalg.norm(v.pts[k] - ancien_pt)) < 1e-6:
                v.pts[k] = nouveau
    top.coupe = None
    from .geometrie import ligne_de_coupe
    top.coupe = ligne_de_coupe(top, 1.0)
    # liens (un a chaque bout de ceinture)
    cg, cd, _ = nouvelles["Ceinture devant"]
    for cp in (cg, cd):
        bout = _bord_croisure(cp)
        lien = blocs.rectangle_nomme(f"lien_portefeuille_{'g' if cp is cg else 'd'}", f"Lien de portefeuille {'gauche' if cp is cg else 'droite'}",
                                     round(bout.longueur, 1), float(r["lien_cm"]), 1, "Couper 1 (plier en 2 dans la longueur)")
        ctx.pieces.append(lien)
        blocs.couture(ctx.coutures, cp.nom, [bout], lien.nom, [lien.aretes[0]], montage=True)
    to.recalculer(ctx.pieces, ctx.coutures)
    _remarque(ctx, f"Effet portefeuille : la jupe devant est coupée en deux moitiés DISTINCTES, « Jupe devant gauche » et « Jupe devant droite » "
                   f"(plus de pli : le milieu devant devient un repère), chacune débordant de {_fmt(demi)} cm au-delà du milieu : le croisement total "
                   f"est de {_fmt(X)} cm. La moitié {dessus} passe PAR-DESSUS : son bord de croisure descend en biais, il s'écarte de {_fmt(biais)} cm "
                   "du milieu à l'ourlet ; l'autre moitié passe dessous (bord droit, caché). Aucune couture au milieu devant : les deux bords de croisure "
                   "restent libres (ourler à 1 cm). La ceinture est aussi en deux pièces, une par moitié, cousues chacune à leur moitié de jupe "
                   f"(même longueur) ; un lien de {_fmt(float(r['lien_cm']))} cm est cousu au bout de chaque ceinture, côté croisure. Les coutures "
                   "de côté et la jupe dos ne changent pas. Fermer en nouant les liens (ou boutons-pression sous le dessus). Croisement, biais et "
                   "liens provisoires, à confirmer par la styliste. Essai en toile conseillé.")


# --- Asymetrie : basque asymetrique (haut a basque) -----------------------------------------------

BASQUE_MINI_COTE = 6.0     # cm : hauteur minimale de la basque du cote court (provisoire)


def _hem_basque(p: Piece, x_mil: float, delta_cote: float, nom: str) -> float:
    """Allonge (delta > 0) ou raccourcit (delta < 0) l'ourlet de la basque `p` (secteur de cercle) proportionnellement a
    l'angle compte depuis le milieu : 0 au milieu, `delta_cote` a la couture de cote. Rend la hauteur de la basque au cote."""
    milieu = next((e for e in p.aretes if e.lettre and not e.courbe and float(np.abs(e.pts[:, 0] - x_mil).max()) < 0.08), None)
    cote = next((e for e in p.aretes if e.lettre and not e.courbe and e is not milieu and e.longueur > 8.0), None)
    hem = [e for e in p.aretes if not e.lettre and e.courbe and e.longueur > 10.0]
    if milieu is None or cote is None or len(hem) != 1:
        raise TransformationImpossible(f"« {nom} » n'a pas la forme d'une basque en secteur de cercle : basque asymétrique impossible.")
    hem = hem[0]
    P1, d1 = milieu.pts[0], milieu.pts[-1] - milieu.pts[0]
    P2, d2 = cote.pts[0], cote.pts[-1] - cote.pts[0]
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-9:
        raise TransformationImpossible(f"« {nom} » : milieu et côté parallèles, basque asymétrique impossible.")
    t = ((P2 - P1)[0] * d2[1] - (P2 - P1)[1] * d2[0]) / den
    O = P1 + t * d1
    bout_m = milieu.pts[0] if np.linalg.norm(milieu.pts[0] - O) > np.linalg.norm(milieu.pts[-1] - O) else milieu.pts[-1]
    bout_c = cote.pts[0] if np.linalg.norm(cote.pts[0] - O) > np.linalg.norm(cote.pts[-1] - O) else cote.pts[-1]
    u0 = (bout_m - O) / np.linalg.norm(bout_m - O)
    u1 = (bout_c - O) / np.linalg.norm(bout_c - O)
    theta = math.acos(float(np.clip(u0 @ u1, -1, 1)))
    haut_cote = float(cote.longueur) + delta_cote
    if haut_cote < BASQUE_MINI_COTE:
        raise TransformationImpossible(
            f"Basque asymétrique : la basque deviendrait trop courte d'un côté (il ne resterait que {_fmt(max(haut_cote, 0.0))} cm de côté "
            f"sur « {nom} », minimum {_fmt(BASQUE_MINI_COTE)} cm). Réduire la différence ou allonger la basque.")
    blocs.densifier(hem, 1.0)
    a_ = hem.pts[0].copy(), hem.pts[-1].copy()
    nouveaux = []
    for q in hem.pts:
        v = q - O
        r = float(np.linalg.norm(v))
        phi = math.acos(float(np.clip((v / r) @ u0, -1, 1)))
        nouveaux.append(O + v / r * (r + delta_cote * phi / theta))
    hem.pts = np.array(nouveaux)
    hem.courbe = True
    _deplacer_bouts(p, hem, a_, (hem.pts[0], hem.pts[-1]))
    from .geometrie import ligne_de_coupe
    p.coupe = ligne_de_coupe(p, 1.0)
    return haut_cote


def _pose_basque_asym(ctx, r: dict) -> None:
    """Basque asymetrique : un cote plus long que l'autre. La basque devant et la basque dos sont coupees au pli en pieces
    gauche et droite distinctes (le milieu devient une couture) ; la longueur ajoutee croit regulierement du milieu (0) a la
    couture de cote (+/- difference/2), meme valeur devant et dos au cote : les coutures de cote restent egales."""
    noms = ("Basque devant", "Basque dos")
    if any(to.trouver(ctx.pieces, n) is None for n in noms):
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de basque (Basque devant et Basque dos) : basque asymétrique impossible.")
    delta = float(r["difference_cm"])
    long_cote = r["cote_long"]
    x_mil = {}
    for nom in noms:
        piece = to.trouver(ctx.pieces, nom)
        c = to.Cadre(piece)
        if c.x_pli is None:
            raise TransformationImpossible(f"« {nom} » n'est pas coupée au pli : basque asymétrique impossible.")
        x_mil[nom] = float(c.x_pli)
        _scinder_en_deux_miroirs(ctx, piece, nom + " gauche", nom + " droite")
    hauteurs = {}
    for nom in noms:
        for cote in ("gauche", "droite"):
            p = to.trouver(ctx.pieces, f"{nom} {cote}")
            # le milieu de la moitie miroir est a la meme abscisse que l'axe de miroir
            hauteurs[(nom, cote)] = _hem_basque(p, x_mil[nom], (delta / 2.0) if cote == long_cote else -(delta / 2.0), p.nom)
    to.recalculer(ctx.pieces, ctx.coutures)
    _remarque(ctx, f"Basque asymétrique : le bas de la basque est en biais, côté {long_cote} plus long de {_fmt(delta)} cm que l'autre (le côté "
                   f"long descend de {_fmt(delta / 2.0)} cm, le côté court remonte d'autant ; au milieu devant et au milieu dos la basque garde sa "
                   "hauteur de base). La longueur ajoutée croît régulièrement du milieu à la couture de côté, donc l'ourlet n'a ni marche ni pointe. "
                   "La basque devant et la basque dos sont coupées au pli en pièces gauche et droite DISTINCTES (« Basque devant gauche », "
                   "« Basque devant droite », « Basque dos gauche », « Basque dos droite ») : le milieu devant et le milieu dos deviennent des "
                   "coutures. Ne pas couper au pli, ne pas retourner une pièce pour couper l'autre. Coudre les milieux, puis la couture de côté "
                   "(même longueur devant et dos). Valeur de différence provisoire, à confirmer par la styliste. Essai en toile conseillé.")


def _enregistrer() -> None:
    trf.enregistrer(Transformation(
        "bustier", "Bustier et corset", 3, 70, ("droit", "coeur"), (
            Reglage("couverture_cm", "Hauteur du bord au-dessus de la ligne de poitrine (milieu devant, cœur)", 3.0, "cm", 0.0, 8.0,
                    sources=("robe sirène bustier du moteur (blocs.py)",), provisoire=True),
            Reglage("coeur_hauteur_cm", "Cœur : hauteur des bonnets au-dessus du bord du milieu", 6.0, "cm", 2.0, 10.0,
                    sources=(), provisoire=True),
            Reglage("sous_aisselle_cm", "Descente du bord sous le bas de l'emmanchure (côté)", 2.0, "cm", 0.0, 8.0,
                    sources=(), provisoire=True),
            Reglage("baleines", "Baleines : emplacements repérés", "pinces_et_cotes", "", choix=("aucune", "pinces", "pinces_et_cotes"),
                    provisoire=False),
            Reglage("bretelles", "Bretelles", "aucune", "", choix=("aucune", "fines", "larges"), provisoire=False),
            Reglage("longueur_bretelle_cm", "Longueur d'une bretelle (devant vers dos, au-dessus de l'épaule)", 40.0, "cm", 15.0, 70.0,
                    sources=(), provisoire=True),
            Reglage("ecart_bretelle_cm", "Distance du milieu (devant et dos) au milieu de la bretelle", 9.0, "cm", 3.0, 16.0,
                    sources=(), provisoire=True),
            Reglage("largeur_fine_cm", "Largeur d'une bretelle fine", 1.0, "cm", 0.5, 1.5,
                    sources=("Atelier Charlotte Auzou, patron Caraco : bretelles fines de 1 cm de largeur finie",
                             "Simply Sewing, How to make spaghetti straps : 1 cm (3/8 in) de largeur finie"), provisoire=False),
            Reglage("largeur_large_cm", "Largeur d'une bretelle large", 3.0, "cm", 1.5, 5.0,
                    sources=("Hecklinger (1884), The American Garment Cutter : strap on shoulder 1 or 2 inches (2,5 à 5 cm)",
                             "Fashiondot, Shoulder Straps : flat strap 1 à 1,5 in (2,5 à 3,8 cm)"), provisoire=False),
        ), pose_bustier,
        trf.seulement(programmes={"haut_ajuste", "haut_basque", "robe_ajustee", "robe_cloche"},
                      pourquoi="il n'a pas de corsage ajusté à pinces (bustier impossible)"),
        sources=("blocs.py robe sirène (bustier sans bretelles)", "méthode classique du bustier à baleines : couper au-dessus de la ligne de poitrine"),
    ))
    trf.enregistrer(Transformation(
        "epaule", "Épaules", 3, 71, ("une_epaule", "epaules_denudees", "dos_nu", "cape"), (
            Reglage("bande_dos_cm", "Dos nu : hauteur de la bande conservée au-dessus de la taille", 6.0, "cm", 2.0, 15.0,
                    sources=(), provisoire=True),
            Reglage("descente_cm", "Épaules dénudées : descente du bord sous le bas de l'emmanchure", 1.0, "cm", 0.0, 5.0,
                    sources=(), provisoire=True),
            Reglage("longueur_cm", "Cape : longueur depuis l'encolure", 45.0, "cm", 25.0, 70.0,
                    sources=(), provisoire=True),
            Reglage("ampleur", "Cape : largeur du bas par rapport au bord d'encolure", 2.2, "x", 1.5, 3.5,
                    sources=(), provisoire=True),
        ), pose_epaule,
        trf.seulement(programmes={"haut_ajuste", "haut_basque", "robe_ajustee", "robe_cloche", "chemise", "ample", "senator", "veste"},
                      pourquoi="il n'a pas de corsage sur lequel couper les épaules ou attacher une cape"),
        sources=("robe sirène (épaules dénudées) blocs.py", "usage courant des robes de soirée"),
    ))
    trf.enregistrer(Transformation(
        "asymetrie", "Asymétrie", 3, 72, ("ourlet", "encolure", "panneau", "basque"), (
            Reglage("difference_cm", "Ourlet ou basque asymétrique : différence de longueur entre le côté long et le côté court", 10.0, "cm", 2.0, 80.0,
                    sources=(), provisoire=True),
            Reglage("cote_long", "Côté le plus long (ourlet asymétrique) ou côté dégagé (encolure)", "droite", "",
                    choix=("gauche", "droite"), provisoire=False),
            Reglage("avance_cm", "Encolure asymétrique : longueur d'épaule retirée sur le côté dégagé", 4.0, "cm", 1.5, 12.0,
                    sources=(), provisoire=True),
            Reglage("cote", "Encolure asymétrique : côté de l'épaule dégagée", "droite", "",
                    choix=("gauche", "droite"), provisoire=False),
            Reglage("pose", "Panneau rapporté : placé devant ou sur le côté", "devant", "",
                    choix=("devant", "cote"), provisoire=False),
            Reglage("depuis_taille_cm", "Panneau : distance de la taille (haut du panneau ou départ de la couture de côté)", 22.0, "cm", 8.0, 60.0,
                    sources=(), provisoire=True),
            Reglage("hauteur_cm", "Panneau devant : hauteur de la bande", 12.0, "cm", 4.0, 30.0,
                    sources=(), provisoire=True),
            Reglage("ampleur_cm", "Panneau côté : largeur du bas (godet)", 12.0, "cm", 3.0, 40.0,
                    sources=(), provisoire=True),
        ),
        lambda ctx, variante, r: (_pose_ourlet_asym(ctx, r) if variante == "ourlet"
                                  else _pose_encolure_asym(ctx, r) if variante == "encolure"
                                  else _pose_basque_asym(ctx, r) if variante == "basque"
                                  else _pose_panneau(ctx, r)),
        trf.seulement(programmes={"jupe_ajustee", "jupe_cloche", "robe_ajustee", "robe_cloche", "haut_ajuste", "haut_basque"},
                      pourquoi="l'asymétrie du bas demande une jupe, celle de l'encolure un corsage ajusté"),
        sources=("ourlet asymétrique : usage courant des robes de soirée (bas en biais)",
                 "encolure asymétrique : une épaule dégagée, usage courant des robes de cérémonie"),
    ))
    trf.enregistrer(Transformation(
        "surjupe", "Surjupe amovible", 3, 73, ("amovible",), (
            Reglage("longueur_cm", "Longueur de la surjupe", 45.0, "cm", 20.0, 75.0,
                    sources=(), provisoire=True),
            Reglage("ampleur", "Largeur du bas par rapport au haut", 1.35, "x", 1.05, 2.5,
                    sources=(), provisoire=True),
            Reglage("finition", "Finition du haut : ceinture ou parementure", "ceinture", "",
                    choix=("ceinture", "parementure"), provisoire=False),
            Reglage("hauteur_finition_cm", "Hauteur de la ceinture ou de la parementure", 3.5, "cm", 2.0, 6.0,
                    sources=(), provisoire=True),
        ), lambda ctx, variante, r: _pose_surjupe(ctx, r),
        trf.seulement(programmes={"jupe_ajustee", "jupe_cloche", "robe_ajustee", "robe_cloche"},
                      pourquoi="la surjupe se pose sur une jupe ou une robe"),
        sources=("surjupe portefeuille amovible : usage courant en couture (jupe de dessus attachée à la taille)",
                 "ceinture ou parementure : montage classique d'une jupe"),
    ))
    trf.enregistrer(Transformation(
        "sirene", "Sirène (jupe ajustée et volant)", 3, 74, ("cercle", "demi_cercle", "godets"), (
            Reglage("depart_repere", "Départ du volant : mesuré depuis le genou (au-dessus) ou depuis la hanche (en dessous)", "genou", "",
                    choix=("genou", "hanche"), provisoire=False),
            Reglage("depart_cm", "Départ du volant : distance au genou (au-dessus) ou à la hanche (en dessous)", 6.0, "cm", 0.0, 45.0,
                    sources=("Kemafrik Sews (-cYaZvpD7v4) : 2 à 3 pouces au-dessus du genou",
                             "SewstyleGB (8INDtJOS0rs) : 2 à 3 pouces au-dessus du genou ; JB's Stitches (PTgz9rlJZ4Y) : 2 pouces ; "
                             "Remi's Fashion (ih-P8tpemJ0) : 1 à 1,5 pouce"), provisoire=False),
            Reglage("reduction_cm", "Ajustement : tour retiré entre la hanche et le départ du volant", 8.0, "cm", 0.0, 20.0,
                    sources=("JB's Stitches (PTgz9rlJZ4Y, vGjSkbvqADE) : (hanche − 3 pouces) / 4 au départ, soit 7,6 cm",
                             "Remi's Fashion : hanche/4 − 1 à 1,5 pouce par quart, soit 10 à 15 cm (valeurs différentes)"), provisoire=True),
            Reglage("longueur_volant_cm", "Hauteur du volant (du départ à l'ourlet)", 45.0, "cm", 15.0, 95.0,
                    sources=(), provisoire=True),
            Reglage("angle_godets", "Godets : angle total du volant (360° = cercle entier)", 360.0, "°", 180.0, 360.0,
                    sources=("The Design Diary (COyDC1n6hm4) : patron de godet, bas arrondi",), provisoire=True),
            Reglage("godets_par_moitie", "Godets : nombre de godets par moitié de volant (le premier est au pli)", 3, "", 2, 5,
                    sources=(), provisoire=True),
        ),
        lambda ctx, variante, r: _pose_sirene(ctx, variante, r),
        trf.seulement(programmes={"jupe_ajustee", "robe_ajustee"},
                      pourquoi="la sirène part d'une jupe ou d'une robe ajustée (une jupe cloche est déjà évasée)"),
        sources=("Kemafrik Sews, SewstyleGB, JB's Stitches, Remi's Fashion : tutoriels de jupe sirène (départ du volant, ajout à l'ourlet)",
                 "blocs.py robe sirène du moteur (départ du volant sous le fessier)"),
    ))
    trf.enregistrer(Transformation(
        "godets", "Godets", 3, 75, ("coutures", "fentes"), (
            Reglage("hauteur_cm", "Hauteur du godet (de l'ourlet au sommet)", 25.0, "cm", 10.0, 60.0,
                    sources=(), provisoire=True),
            Reglage("largeur_cm", "Largeur du godet à l'ourlet", 10.0, "cm", 4.0, 40.0,
                    sources=("The Design Diary (COyDC1n6hm4) : godet de 10 cm de large en bas, bas arrondi, pour une jupe de 60 cm",),
                    provisoire=True),
            Reglage("nombre", "Fentes : nombre de godets par moitié de jupe (devant, dos) ; sans effet pour les coutures de côté", 2, "", 1, 6,
                    sources=(), provisoire=True),
        ), lambda ctx, variante, r: _pose_godets(ctx, variante, r),
        trf.seulement(programmes={"jupe_ajustee", "robe_ajustee"},
                      pourquoi="les godets se posent sur une jupe ou une robe ajustée (une jupe cloche est déjà évasée)"),
        sources=("The Design Diary : patron de jupe à godets (godet inséré dans une couture, bas arrondi)",
                 "méthode classique du godet : sommet à la fin de la fente, côtés de la longueur de la fente"),
    ))
    trf.enregistrer(Transformation(
        "trainee", "Traîne", 3, 76, ("courte", "moyenne", "longue"), (
            Reglage("longueur_cm", "Traîne : longueur ajoutée au milieu dos par rapport à l'ourlet du devant (0 = valeur de la variante : courte 20, moyenne 40, longue 80)",
                    0.0, "cm", 0.0, 150.0,
                    sources=("SewstyleGB (8INDtJOS0rs) : au moins 7 pouces (18 cm) pour une traîne",
                             "JB's Stitches (vGjSkbvqADE) : traîne de 16 pouces (40 cm) ; Stylebyreme (nLZkLdIflQU) : traîne détachable de 30 à 31 pouces (76 à 79 cm)"),
                    provisoire=True),
        ), lambda ctx, variante, r: _pose_trainee(ctx, variante, r),
        trf.seulement(programmes={"jupe_ajustee", "robe_ajustee", "jupe_cloche", "robe_cloche"},
                      pourquoi="la traîne se pose sur une jupe ou une robe (volant de sirène ou jupe cloche)"),
        sources=("SewstyleGB, JB's Stitches, Kemafrik Sews : sirène avec traîne", "The Sewist (9_f-f--_ZBQ) : traîne d'une jupe cercle"),
    ))
    trf.enregistrer(Transformation(
        "portefeuille", "Effet portefeuille", 3, 77, ("croise",), (
            Reglage("croisement_cm", "Croisement total des deux moitiés de devant (recouvrement)", 16.0, "cm", 6.0, 40.0,
                    sources=(), provisoire=True),
            Reglage("cote_dessus", "Moitié qui passe par-dessus", "gauche", "", choix=("gauche", "droite"), provisoire=False),
            Reglage("biais_cm", "Bord du dessus : écart au milieu à l'ourlet (bord en biais)", 5.0, "cm", 0.0, 15.0,
                    sources=(), provisoire=True),
            Reglage("lien_cm", "Longueur d'un lien", 80.0, "cm", 40.0, 150.0, sources=(), provisoire=True),
        ), lambda ctx, variante, r: _pose_portefeuille(ctx, r),
        trf.seulement(programmes={"jupe_ajustee"}, pourquoi="l'effet portefeuille se pose sur une jupe droite ou évasée avec ceinture"),
        sources=("jupe portefeuille : deux moitiés de devant qui se croisent (fente « portefeuille » du lot 1)", "gGFm6sL2Y-E (OLIVS) : robe portefeuille à ourlet asymétrique"),
    ))
    trf.incompatible("bustier", "manche", "un bustier est sans manches")
    trf.incompatible("bustier", "epaule", "le bustier coupe déjà tout le haut du corsage")
    trf.incompatible("epaule", "manche", "les épaules transformées (une épaule, épaules dénudées, dos nu) retiennent ou retirent les manches")
    trf.incompatible("bustier", "pince_poitrine", "le bustier coupe le haut du corsage sur les pinces de la base")
    trf.incompatible("epaule", "pince_poitrine", "les épaules transformées coupent le haut du corsage sur les pinces de la base")
    trf.incompatible("sirene", "asymetrie", "l'ourlet asymétrique et le panneau se posent sur le bas de la jupe, que la sirène remplace par un volant")
    trf.incompatible("sirene", "fente", "la fente se pose sur le bas de la jupe de base, que la sirène remplace par un volant")
    trf.incompatible("godets", "sirene", "la sirène remplace le bas de la jupe par un volant : les godets n'ont plus de bas à recevoir")
    trf.incompatible("godets", "asymetrie", "l'ourlet asymétrique et le panneau se posent sur le bas de la jupe où les godets sont insérés")
    trf.incompatible("godets", "fente", "la fente et les godets se posent sur le bas de la jupe : choisir l'un ou l'autre")
    trf.incompatible("trainee", "asymetrie", "l'ourlet asymétrique et la traîne changent tous deux la ligne du bas")
    trf.incompatible("trainee", "fente", "la fente du dos et la traîne se posent sur le milieu dos")
    trf.incompatible("trainee", "godets", "la traîne se pose sur un volant de sirène ou une jupe cloche, pas sur une jupe à godets de côté")
    trf.incompatible("portefeuille", "fente", "la fente portefeuille du lot 1 fait déjà croiser le devant")
    trf.incompatible("portefeuille", "asymetrie", "l'asymétrie coupe aussi la jupe devant en deux moitiés")
    trf.incompatible("portefeuille", "sirene", "la sirène ajuste la jupe au corps : pas de croisement possible")
    trf.incompatible("portefeuille", "godets", "les godets de côté et le croisement du devant se gênent")
    trf.incompatible("portefeuille", "poche_cote", "la poche de côté se pose sur le devant d'une seule pièce")
    trf.incompatible("asymetrie", "pince_poitrine", "l'encolure asymétrique coupe le haut du corsage sur les pinces de la base")


_enregistrer()


# Drapes calculables (col benitier, plis, drapes de hanche et de buste, jupe drapee, drape libre) : module a part.
from . import transformations_drapes  # noqa: E402,F401
from . import transformations_africain  # noqa: E402,F401  (senator et kaba, 24/12)
from . import transformations_boubou  # noqa: E402,F401  (boubou et agbada, 24/12)
