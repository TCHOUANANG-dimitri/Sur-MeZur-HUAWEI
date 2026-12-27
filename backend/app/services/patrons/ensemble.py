"""Vue d'ensemble d'un patron sur une seule page (A3 paysage, lisible en A4).

Toutes les pieces a la meme echelle reduite, avec pour chacune son numero, son
nom, le nombre a couper, sa largeur et sa hauteur, les largeurs aux niveaux
mesures, les lettres des coutures et le droit-fil ; a droite, les mensurations
utilisees et les deux facons de couper a l'echelle 1:1.

Les textes ont une taille fixe sur le papier : ils restent lisibles quelle que
soit la reduction. Unites : millimetres, y vers le haut.
"""

from __future__ import annotations

import io
import math

import numpy as np
from shapely.geometry import LineString

from .blocs import largeur_a
from .export import cotes_piece, horodatage

A3 = (420.0, 297.0)
ZONE_X, ZONE_Y, ZONE_L, ZONE_H = 8.0, 8.0, 296.0, 260.0
PANNEAU_X, PANNEAU_L = 312.0, 100.0
REDUCTIONS = (2.5, 3, 3.5, 4, 4.5, 5, 5.5, 6, 6.5, 7, 7.5, 8, 9, 10, 11, 12, 14, 16, 18, 20)
ROULEAUX = (610.0, 914.0, 1067.0)  # largeurs courantes de traceur (mm)
ROULEAU_DEFAUT = 914.0
MARGE_ROULEAU = 15.0


def rouleau(pieces) -> float:
    """Largeur de rouleau retenue pour la grande feuille (mm)."""
    large = max(float(p.coupe[:, 0].max()) * 10 for p in pieces) + 2 * MARGE_ROULEAU
    if large <= ROULEAU_DEFAUT:
        return ROULEAU_DEFAUT
    return next((r for r in ROULEAUX if r >= large), math.ceil(large / 10) * 10)


def grande_feuille(pieces) -> tuple[list, float, float]:
    """Placement des pieces sur le rouleau : (poses, largeur mm, longueur mm)."""
    from .fiche import placer

    r = rouleau(pieces)
    poses, h = placer(pieces, r - 2 * MARGE_ROULEAU)
    return poses, r, h + 2 * MARGE_ROULEAU + 30.0


def _consigne_courte(p) -> str:
    c = p.consigne.replace("Couper", "couper").replace(" (en vis-à-vis)", " en vis-à-vis")
    return c.replace(" (+ ", " + ").replace(")", "")


def _boites(pieces, t, s: float) -> list[tuple[float, float]]:
    """Encombrement (mm sur le papier) de chaque piece a l'echelle s."""
    from .fiche import FORT, TEXTE, TITRE

    out = []
    for i, p in enumerate(pieces, start=1):
        w, h = p.coupe.max(axis=0) * 10 * s
        titre = t.largeur(f"{i}. {p.nom}", 3.8, TITRE)
        sous = t.largeur(_consigne_courte(p), 3.2, TEXTE)
        cote = t.largeur("largeur 000,0 cm", 3.2, FORT)
        out.append((max(w + 8.0, min(titre, 70) + 1, min(sous, 64) + 1, cote + 2), h + 18.0))
    return out


def _ranger(boites, largeur: float, ecart: float = 3.0):
    """Placement « au plus haut puis au plus a gauche » ; rend (positions
    (x, y depuis le haut) dans l'ordre des boites, hauteur totale)."""
    ordre = sorted(range(len(boites)), key=lambda i: (-boites[i][1], -boites[i][0]))
    poses: dict[int, tuple[float, float]] = {}
    for i in ordre:
        l, h = boites[i]
        if l > largeur:
            return None, 1e9
        xs = sorted({0.0, *(poses[j][0] + boites[j][0] + ecart for j in poses)})
        meilleur = None
        for x in xs:
            if x + l > largeur + 0.01:
                continue
            y = 0.0
            for j in sorted(poses, key=lambda j: poses[j][1]):
                px, py = poses[j]
                pl, ph = boites[j]
                if x < px + pl + ecart and px < x + l + ecart and y < py + ph + ecart and py < y + h + ecart:
                    y = py + ph + ecart
            if meilleur is None or (y, x) < (meilleur[1], meilleur[0]):
                meilleur = (x, y)
        if meilleur is None:
            return None, 1e9
        poses[i] = meilleur
    return [poses[i] for i in range(len(boites))], max(poses[i][1] + boites[i][1] for i in poses)


def choisir_echelle(pieces, t) -> tuple[float, list, list]:
    """Plus grande echelle « ronde » qui fait tenir toutes les pieces."""
    for r in REDUCTIONS:
        boites = _boites(pieces, t, 1 / r)
        poses, h = _ranger(boites, ZONE_L)
        if h <= ZONE_H:
            return r, boites, poses
    r = REDUCTIONS[-1]
    boites = _boites(pieces, t, 1 / r)
    return r, boites, _ranger(boites, ZONE_L)[0]


_NIVEAUX = (("tour de poitrine", "poitrine"), ("tour de taille", "taille"), ("tour de bassin", "bassin"),
            ("tour de biceps", "biceps"), ("tour de poignet", "poignet"), ("tour de cou", "cou"),
            ("taille", "taille"), ("bassin", "bassin"), ("entrejambe", "entrejambe"), ("genou", "genou"),
            ("cheville", "cheville"), ("ligne de poitrine", "poitrine"), ("ligne de taille", "taille"),
            ("ligne de bassin", "bassin"))


def niveaux_courts(patron, p) -> list[tuple[float, str, float]]:
    """(y, nom court, largeur tracee en cm)."""
    from .fiche import SUR_LE_BORD, couture_de_taille, niveaux_mesures

    out = []
    for y, texte in niveaux_mesures(patron, p):
        bas = texte.lower()
        if SUR_LE_BORD in texte:
            out.append((y, "bord de taille", couture_de_taille(patron, p)))
            continue
        nom = next((c for cle, c in _NIVEAUX if bas.startswith(cle)), None)
        if nom:
            out.append((y, nom, largeur_a(p, y)))
    for r, texte in p.reperes:
        nom = {"ligne de poitrine": "poitrine", "ligne de taille": "taille", "ligne de bassin": "bassin",
               "départ du volant": "volant"}.get(texte)
        if nom and patron.base.programme in ("sirene", "boubou_femme") and np.ptp(r[:, 1]) < 0.01:
            y = float(r[0][1])
            large = float(np.ptp(r[:, 0])) if patron.base.programme == "boubou_femme" else largeur_a(p, y)
            out.append((y, nom, large))
    return sorted(out, reverse=True)


def _piece(t, patron, p, numero: int, x: float, y_haut: float, boite, s: float):
    from .fiche import BLANC, ENCRE, FORT, GRIS, MESURE, TEINTE, TEXTE, TITRE, VIOLET, VIOLET_F, _milieu, n

    bl, bh = boite
    k = 10.0 * s
    a = p.anneau()
    mn, mx = a.min(axis=0), a.max(axis=0)
    hc = float(p.coupe[:, 1].max()) * k
    wc = float(p.coupe[:, 0].max()) * k
    ox, oy = x + 6.0 + max((bl - 8.0 - wc) / 2, 0), y_haut - 10.5 - hc

    def X(pts):
        return np.atleast_2d(pts) * k + [ox, oy]

    t.texte(x + 1, y_haut - 3.8, f"{numero}. {p.nom}", 3.8, VIOLET_F, TITRE, maxi=bl - 1)
    t.texte(x + 1, y_haut - 8.2, _consigne_courte(p), 3.2, ENCRE, TEXTE, maxi=bl - 1)
    t.ligne(X(p.coupe), ep=0.35, coul=ENCRE, fond=TEINTE, ferme=True)
    for ar in p.aretes:
        if ar.role == "pli":
            t.ligne(X(ar.pts), ep=0.7, coul=VIOLET_F, tirets=(4, 1, 0.8, 1))
        else:
            t.ligne(X(ar.pts), ep=0.18, coul=VIOLET, tirets=(1.4, 0.9))
    for pc in p.pinces:
        t.ligne(X([pc["a"], pc["sommet"], pc["b"]]), ep=0.25, coul=ENCRE)

    occupes: list[tuple[float, float, float, float]] = []  # boites de texte (x0, y0, x1, y1)

    def libre(bx):
        return all(bx[2] < o[0] or bx[0] > o[2] or bx[3] < o[1] or bx[1] > o[3] for o in occupes)

    # Niveaux mesures : trait pointille et largeur tracee.
    for yy, nom, large in niveaux_courts(patron, p):
        inter = LineString([(mn[0] - 5, yy), (mx[0] + 5, yy)]).intersection(p.polygone())
        morceaux = [g for g in getattr(inter, "geoms", [inter]) if g.geom_type == "LineString" and not g.is_empty]
        if not morceaux:
            continue
        seg = max(morceaux, key=lambda g: g.length)
        xs = sorted(c[0] for c in seg.coords)
        if patron.base.programme == "boubou_femme":
            xs = [mn[0], mn[0] + large]
        if nom != "bord de taille":
            t.ligne(X([[xs[0], yy], [xs[-1], yy]]), ep=0.22, coul=MESURE, tirets=(0.7, 0.8))
        txt = f"{nom} {n(large)}"
        lg = t.largeur(txt, 3.2, FORT)
        (cx, cy), = X([(xs[0] + xs[-1]) / 2, yy])
        bx = (cx - lg / 2 - 0.5, cy + 0.4, cx + lg / 2 + 0.5, cy + 3.8)
        if (xs[-1] - xs[0]) * k >= lg * 0.8 and libre(bx) and cy + 3.8 < oy + hc:
            t.texte(cx, cy + 0.8, txt, 3.2, MESURE, FORT, ancre="milieu", fond=BLANC)
            occupes.append(bx)

    # Lettres des coutures : pastille au milieu du bord, vers l'interieur.
    lettres: dict[str, object] = {}
    for ar in p.aretes:
        if ar.lettre and ar.role != "corde" and (ar.lettre not in lettres or ar.longueur > lettres[ar.lettre].longueur):
            lettres[ar.lettre] = ar
    for lettre, ar in sorted(lettres.items()):
        if ar.longueur * k < 3.5:
            continue
        m, d = _milieu(ar.pts)
        nrm = np.array([-d[1], d[0]])
        for decal, long_ in ((3.0, 0.0), (3.0, 0.22), (3.0, -0.22), (-3.2, 0.0), (6.4, 0.0), (-3.2, 0.25)):
            (cx, cy), = X(m + d * long_ * ar.longueur + nrm * decal / k)
            bx = (cx - 2.4, cy - 2.4, cx + 2.4, cy + 2.4)
            if libre(bx):
                break
        t.c.saveState()
        from reportlab.lib.colors import HexColor

        t.c.setFillColor(HexColor(BLANC))
        t.c.setStrokeColor(HexColor(VIOLET_F))
        t.c.setLineWidth(0.25)
        t.c.setDash([])
        t.c.circle(cx, cy, 2.3, stroke=1, fill=1)
        t.c.restoreState()
        t.texte(cx, cy - 1.2, lettre, 3.3, VIOLET_F, FORT, ancre="milieu")
        occupes.append((cx - 2.4, cy - 2.4, cx + 2.4, cy + 2.4))

    # Droit-fil et pliure.
    rp = p.polygone().representative_point()
    hauteur = (mx[1] - mn[1]) * k
    if hauteur > 14 and (mx[0] - mn[0]) * k > 9:
        fx = mn[0] + (mx[0] - mn[0]) * 0.72
        for essai in (0.72, 0.28, 0.5, 0.86, 0.14):
            fx = mn[0] + (mx[0] - mn[0]) * essai
            (px, y0), = X([fx, mn[1] + 0.12 * (mx[1] - mn[1])])
            long_ = min(22.0, hauteur * 0.45)
            if p.polygone().contains(LineString([(fx, mn[1] + 0.12 * (mx[1] - mn[1])),
                                                 (fx, mn[1] + 0.12 * (mx[1] - mn[1]) + long_ / k)])) \
                    and libre((px - 2, y0, px + 2, y0 + long_)):
                t.ligne([(px, y0), (px, y0 + long_)], ep=0.35, coul=ENCRE)
                for yb, sens in ((y0 + long_, 1), (y0, -1)):
                    t.ligne([(px, yb), (px - 1, yb - sens * 2.4), (px + 1, yb - sens * 2.4)], ep=0.15,
                            coul=ENCRE, fond=ENCRE, ferme=True)
                if long_ > 15:
                    t.texte(px - 0.8, y0 + long_ / 2, "droit-fil", 2.9, ENCRE, angle=90, ancre="milieu")
                break
    pli = next((ar for ar in p.aretes if ar.role == "pli"), None)
    if pli is not None and pli.longueur * k > 16:
        (px, py), = X(pli.pts.mean(axis=0))
        cote = 1.0 if rp.x > pli.pts[:, 0].mean() else -1.0
        t.texte(px + cote * (3.4 if cote > 0 else 0.9), py, "pliure", 3.2, VIOLET_F, FORT, angle=90, ancre="milieu")

    # Cotes de la piece (ligne de couture) : largeur dessous, hauteur a gauche.
    cot = cotes_piece(p)
    (x0, y0), (x1, y1) = X([mn, mx])
    base = oy - 2.0
    t.ligne([(x0, base), (x1, base)], ep=0.2, coul=ENCRE)
    for xx in (x0, x1):
        t.ligne([(xx, base - 1.1), (xx, base + 1.1)], ep=0.2, coul=ENCRE)
    t.texte((x0 + x1) / 2, base - 4.0, f"largeur {n(cot['largeur_cm'])} cm", 3.2, ENCRE, FORT, ancre="milieu", maxi=bl - 1)
    bord = ox - 2.4
    t.ligne([(bord, y0), (bord, y1)], ep=0.2, coul=ENCRE)
    for yy in (y0, y1):
        t.ligne([(bord - 1.1, yy), (bord + 1.1, yy)], ep=0.2, coul=ENCRE)
    txt = f"hauteur {n(cot['hauteur_cm'])} cm"
    if t.largeur(txt, 3.2, FORT) > (y1 - y0):
        txt = f"{n(cot['hauteur_cm'])}"
    t.texte(bord - 1.2, (y0 + y1) / 2, txt, 3.2, ENCRE, FORT, angle=90, ancre="milieu")


def _panneau(t, patron, code: str, reduction: float, feuilles: int, grand):
    from .fiche import ENCRE, FORT, GRIS, MESURE, TEINTE, TEXTE, TITRE, VIOLET, VIOLET_F, _mensurations_utilisees, metrage, n
    from .export import _couper

    x, l = PANNEAU_X, PANNEAU_L
    y = A3[1] - 34

    def titre(s):
        nonlocal y
        t.texte(x, y, s, 4.4, VIOLET_F, TITRE, maxi=l)
        t.ligne([(x, y - 1.8), (x + l, y - 1.8)], 0.25, "#D9D4E8")
        y -= 6.8

    def para(s, coul=ENCRE, police=TEXTE, taille=3.3, large=58):
        nonlocal y
        for m in _couper(s, large):
            t.texte(x, y, m, taille, coul, police, maxi=l)
            y -= taille * 1.32

    titre("Échelle de cette page")
    para(f"1/{n(reduction)} en A3  ·  1/{n(reduction * math.sqrt(2))} si imprimée en A4", ENCRE, FORT)
    barre = 500.0 / reduction  # 50 cm reels
    barre_cm = 50
    if barre > l - 20:
        barre, barre_cm = 200.0 / reduction, 20
    y -= 1
    t.ligne([(x, y), (x + barre, y)], 0.6, ENCRE)
    for i in range(6):
        t.ligne([(x + barre * i / 5, y - 1.3), (x + barre * i / 5, y + 1.3)], 0.25, ENCRE)
    t.texte(x + barre + 2, y - 1.2, f"{barre_cm} cm réels", 3.2, ENCRE)
    y -= 5.5
    para("Cotes en cm sur la ligne de couture. Ne pas mesurer sur cette page.", GRIS, taille=3.1, large=62)
    y -= 3

    titre("Couper à la taille réelle (1:1)")
    _, r, longueur = grand
    para("1. Grande feuille chez un imprimeur", ENCRE, FORT)
    para(f"Traceur, rouleau de {n(r / 10)} cm de large, longueur {n(math.ceil(longueur / 10))} cm. "
         "Fichier « grand format », imprimé à 100 %.", ENCRE, taille=3.2, large=60)
    para("2. À la maison, en A4 à coller", ENCRE, FORT)
    para(f"{feuilles} feuilles A4 : pages suivantes de la fiche, à 100 % (carré de contrôle de 10 cm au plan "
         "d'assemblage).", ENCRE, taille=3.2, large=60)
    m115, _d = metrage(patron.pieces, 115)
    m150, _d = metrage(patron.pieces, 150)
    para(f"Tissu : environ {n(m115)} m en 115 cm, {n(m150)} m en 150 cm.", ENCRE, taille=3.2, large=60)
    y -= 3

    titre("Mensurations utilisées (cm)")
    mes = _mensurations_utilisees(patron)
    place = max(y - 40, 20)
    pas = min(4.7, place / max(len(mes), 1))
    colonnes = 1
    if pas < 4.1:
        colonnes, pas = 2, min(4.7, place / math.ceil(len(mes) / 2))
    par_col = math.ceil(len(mes) / colonnes)
    for i, (lib, val) in enumerate(mes):
        col, lig = divmod(i, par_col)
        xx, yy, la = x + col * (l / colonnes), y - lig * pas, l / colonnes - 2
        if lig % 2 == 0:
            t.rect(xx - 0.8, yy - 1.2, la + 1.2, pas, coul=None, fond=TEINTE)
        valeur = val.replace(" cm", "")
        t.texte(xx, yy, lib, 3.2, ENCRE, maxi=la - t.largeur(valeur, 3.3, FORT) - 2)
        t.texte(xx + la, yy, valeur, 3.3, ENCRE, FORT, ancre="fin")
    y -= par_col * pas + 3

    titre("Lire le dessin")
    para("Trait plein : coupe (valeurs de couture comprises). Tirets : couture. Même lettre : bords à coudre "
         "ensemble. Orange : largeur de la pièce à ce niveau du corps.", ENCRE, taille=3.2, large=60)
    if patron.base.statut == "experimental":
        para("Modèle expérimental : faire une toile avant le tissu.", MESURE, FORT, 3.2, 60)


def page_ensemble(c, patron, code: str, feuilles: int) -> float:
    """Dessine la vue d'ensemble sur la page courante (A3 paysage deja a
    l'echelle mm). Rend la reduction employee."""
    from .fiche import ENCRE, GRIS, TEINTE, TITRE, VIOLET_F, Toile

    t = Toile(c)
    t.rect(0, A3[1] - 24, A3[0], 24, coul=None, fond=TEINTE)
    t.logo(8, A3[1] - 21.5, 19)
    t.texte(31, A3[1] - 12.5, "Sur-MeZur", 7.5, VIOLET_F, TITRE)
    t.texte(31, A3[1] - 19, "Vue d'ensemble du patron", 3.5, ENCRE)
    t.texte(A3[0] / 2 - 4, A3[1] - 13, patron.base.label, 7, ENCRE, TITRE, ancre="milieu", maxi=170)
    t.texte(A3[0] / 2 - 4, A3[1] - 19.5, patron.base.description, 3.2, GRIS, ancre="milieu", maxi=200)
    t.texte(A3[0] - 8, A3[1] - 12.5, f"Client {code}", 4, ENCRE, ancre="fin", maxi=90)
    t.texte(A3[0] - 8, A3[1] - 19, f"{patron.base.genre} · {horodatage()}", 3.4, ENCRE, ancre="fin")
    reduction, boites, poses = choisir_echelle(patron.pieces, t)
    haut = ZONE_Y + ZONE_H
    utile_l = max(px + b[0] for (px, _), b in zip(poses, boites))
    decal = max((ZONE_L - utile_l) / 2, 0)
    for i, (p, b, (px, py)) in enumerate(zip(patron.pieces, boites, poses), start=1):
        _piece(t, patron, p, i, ZONE_X + decal + px, haut - py, b, 1 / reduction)
    t.ligne([(PANNEAU_X - 4, 6), (PANNEAU_X - 4, A3[1] - 28)], 0.25, "#D9D4E8")
    _panneau(t, patron, code, reduction, feuilles, grande_feuille(patron.pieces))
    t.texte(A3[0] / 2, 2.6, "Cette page : imprimer en A3, ou en A4 avec « ajuster à la page ». "
            "Toutes les autres pages et la grande feuille : à 100 %.", 2.9, GRIS, ancre="milieu")
    return reduction


def ensemble_pdf(patron, client: dict | None = None) -> tuple[bytes, dict]:
    """La vue d'ensemble seule (une page A3 paysage)."""
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    from .fiche import _polices, planche_a4

    _polices()
    patron.client = dict(client or {})
    code = str(patron.client.get("code") or "sans code")[:32]
    patron.client["code"] = code
    feuilles = planche_a4(patron.pieces)[3]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(A3[0] * mm, A3[1] * mm), pageCompression=1)
    c.setTitle(f"Vue d'ensemble Sur-MeZur - {patron.base.label}")
    c.setCreator("Sur-MeZur")
    c.scale(mm, mm)
    reduction = page_ensemble(c, patron, code, len(feuilles))
    c.showPage()
    c.save()
    return buf.getvalue(), {"reduction": reduction, "feuilles_a4": len(feuilles)}
