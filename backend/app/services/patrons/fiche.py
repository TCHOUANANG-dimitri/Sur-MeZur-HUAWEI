"""Fiche livrable pour le tailleur (PDF leger, vectoriel).

Page 1 : logo, modele, client, mensurations utilisees, pieces a couper, tissu,
carre de controle ; puis les consignes de montage, le plan d'assemblage, et le
patron a l'echelle 1:1 en feuilles A4 a coller (ou sur une seule grande
feuille pour l'imprimeur : `grand_format=True`).

Sur chaque piece : ligne de coupe et de couture, valeur de couture de chaque
bord, lettres et crans d'assemblage, droit-fil, pliure, nom, quantite, et les
mensurations de la personne aux niveaux ou elles s'appliquent, avec la largeur
tracee a cet endroit.

Unites de dessin : millimetres, y vers le haut.
"""

from __future__ import annotations

import io
import math
from pathlib import Path

import numpy as np
from shapely.geometry import LineString, Polygon, box

from .blocs import MONTEE_DOS, largeur_a
from .ensemble import A3, MARGE_ROULEAU, grande_feuille, page_ensemble
from .corps import LIBELLES
from .export import _couper, cotes_piece, horodatage

ASSETS = Path(__file__).resolve().parent / "assets"
ENCRE, VIOLET, VIOLET_F, TEINTE = "#1F2A44", "#5B21B6", "#4C1D95", "#EDE9FE"
GRIS, BORD, MESURE, BLANC = "#6B7280", "#D9D4E8", "#B45309", "#FFFFFF"
A4 = (210.0, 297.0)
ZONE = (190.0, 267.0)  # surface du patron sur une feuille
ORIGINE = (10.0, 16.0)
ECART = 8.0  # entre pieces (mm)

TITRE, TEXTE, FORT = "SmzTitre", "SmzTexte", "SmzFort"
_polices_ok = False


def _polices() -> None:
    global _polices_ok
    if _polices_ok:
        return
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for nom, fichier in ((TITRE, "PlayfairDisplay-Bold.ttf"), (TEXTE, "Inter-Regular.ttf"),
                         (FORT, "Inter-SemiBold.ttf")):
        pdfmetrics.registerFont(TTFont(nom, str(ASSETS / fichier)))
    _polices_ok = True


def n(v: float) -> str:
    return f"{round(float(v), 1):g}".replace(".", ",")


# --- Outils de dessin ---------------------------------------------------------


class Toile:
    def __init__(self, c):
        self.c = c

    def _trait(self, ep, coul, tirets):
        from reportlab.lib.colors import HexColor

        self.c.setLineWidth(ep)
        self.c.setStrokeColor(HexColor(coul))
        self.c.setDash(list(tirets) if tirets else [])
        self.c.setLineJoin(1)
        self.c.setLineCap(0)

    def ligne(self, pts, ep=0.25, coul=ENCRE, tirets=None, fond=None, ferme=False, contour=True):
        from reportlab.lib.colors import HexColor

        self._trait(ep, coul or ENCRE, tirets)
        p = self.c.beginPath()
        p.moveTo(float(pts[0][0]), float(pts[0][1]))
        for x, y in pts[1:]:
            p.lineTo(float(x), float(y))
        if ferme or fond:
            p.close()
        if fond:
            self.c.setFillColor(HexColor(fond))
        self.c.drawPath(p, stroke=1 if contour else 0, fill=1 if fond else 0)

    def rect(self, x, y, l, h, coul=BORD, fond=None, ep=0.25):
        self.ligne([(x, y), (x + l, y), (x + l, y + h), (x, y + h)], ep, coul, fond=fond, ferme=True,
                   contour=coul is not None)

    def largeur(self, s, taille, police=TEXTE) -> float:
        from reportlab.pdfbase.pdfmetrics import stringWidth

        return stringWidth(s, police, taille)

    def texte(self, x, y, s, taille=3.4, coul=ENCRE, police=TEXTE, angle=0.0, ancre="debut",
              maxi: float | None = None, fond=None):
        """Texte (taille = corps en mm) ; reduit pour tenir dans `maxi` mm."""
        from reportlab.lib.colors import HexColor

        if maxi:
            lg = self.largeur(s, taille, police)
            if lg > maxi:
                taille *= maxi / lg
        c = self.c
        c.saveState()
        c.translate(float(x), float(y))
        if angle:
            c.rotate(angle)
        lg = self.largeur(s, taille, police)
        dx = {"debut": 0.0, "milieu": -lg / 2, "fin": -lg}[ancre]
        if fond:
            c.setFillColor(HexColor(fond))
            c.rect(dx - 0.6, -0.28 * taille, lg + 1.2, 1.15 * taille, stroke=0, fill=1)
        c.setFillColor(HexColor(coul))
        c.setFont(police, taille)
        c.drawString(dx, 0, s)
        c.restoreState()

    def logo(self, x, y, h):
        self.c.drawImage(str(ASSETS / "logo.png"), x, y, width=h * 172 / 180, height=h, mask="auto")


# --- Mensurations a inscrire --------------------------------------------------


def _valeur(patron, cle: str, gc: str | None = None) -> str | None:
    if cle in patron.mesures:
        return f"{n(patron.mesures[cle])} cm"
    return None


SUR_LE_BORD = "couture de taille"  # niveau lu sur un bord (pas de trait horizontal)


def couture_de_taille(patron, p) -> float:
    """Longueur des bords de taille d'un corsage ajuste (hors pinces) : le bas
    de la piece est en biais, une largeur horizontale n'y aurait pas de sens."""
    a = p.anneau()
    bas, h = float(a[:, 1].min()), float(np.ptp(a[:, 1]))
    jupes = {c["lettre"] for c in patron.coutures
             if any(n.startswith(("Jupe", "Basque")) for n in (c["piece_1"], c["piece_2"]))}
    return float(sum(ar.longueur for ar in p.aretes
                     if ar.role != "corde" and (ar.nom_bord == "ourlet" or ar.lettre in jupes)
                     and ar.pts[:, 1].mean() < bas + 0.35 * h))


def niveaux_mesures(patron, p) -> list[tuple[float, str]]:
    """(hauteur y dans la piece, texte) pour chaque mensuration qui s'applique
    a cette piece. Texte : valeur du corps puis largeur tracee a ce niveau."""
    corps, prog = patron.corps, patron.base.programme
    a = p.anneau()
    haut, bas = float(a[:, 1].max()), float(a[:, 1].min())
    out: list[tuple[float, str]] = []

    def niveau(y: float, nom: str, cle: str | None, largeur: bool = True, marge: float = 0.4):
        if not bas - marge <= y <= haut + marge:
            return
        y = min(max(y, bas + 0.15), haut - 0.15)
        v = _valeur(patron, cle) if cle else None
        texte = f"{nom} : {v}" if v else nom
        if largeur:
            lg = largeur_a(p, y)
            if lg < 2:
                return
            texte += f"  |  pièce ici {n(lg)} cm"
        out.append((y, texte))

    if p.nom.startswith("Ceinture"):
        niveau((haut + bas) / 2, "Tour de taille", "tour_taille")
        return out
    if p.nom.startswith(("Col", "Pied de col")):
        niveau((haut + bas) / 2, "Tour de cou", "tour_cou", marge=0.1)
        return out
    if p.nom.startswith("Poignet"):
        niveau((haut + bas) / 2, "Tour de poignet", "tour_poignet")
        return out
    if p.nom.startswith("Manche"):
        tete = [x for x in p.aretes if x.lettre and x.courbe and x.pts[:, 1].mean() > bas + 0.4 * (haut - bas)]
        if tete:
            y = min(float(x.pts[:, 1].min()) for x in tete) - 1.0
            niveau(y, "Tour de biceps", "tour_biceps")
        if patron.style.get("manches") == "longues" and prog != "chemise":
            niveau(bas + 1.5, "Tour de poignet", "tour_poignet")
        return out
    if prog in ("sirene", "boubou_femme", "agbada"):
        return out
    corsage = p.nom in ("Devant", "Dos") or p.nom.startswith("Empiècement")
    if corsage:
        snp = haut + getattr(p, "decalage", 0.0)
        devant = p.nom.lower().endswith("devant")
        if prog in ("robe_ajustee", "robe_cloche", "haut_ajuste", "haut_basque"):
            niveau(snp - corps["bust_line"], "Tour de poitrine", "tour_poitrine")
            long_ = couture_de_taille(patron, p)
            v = _valeur(patron, "tour_taille")
            if long_ > 0:
                out.append((bas + 3.2, f"Tour de taille{' : ' + v if v else ''}  |  {SUR_LE_BORD} {n(long_)} cm"))
        else:
            taille = snp - (corps["waist_over_bust_line"] if devant else corps["waist_line"] + 2.0)
            niveau(snp - corps["bust_line"], "Tour de poitrine", "tour_poitrine")
            niveau(taille, "Taille", "tour_taille")
            niveau(taille - corps["hips_line"], "Bassin", "tour_bassin")
        return out
    if p.nom.startswith(("Jupe", "Pantalon", "Basque", "Étage 1")):
        taille = haut  # le haut de la piece est la ligne de taille, la ceinture se monte au-dessus
        if p.nom == "Pantalon dos":
            taille -= MONTEE_DOS * corps["hips_line"]  # le dos monte au-dessus de la taille
        if p.nom.startswith("Basque"):
            return out
        niveau(taille - corps["hips_line"], "Tour de bassin", "tour_bassin")
        if p.nom.startswith("Pantalon"):
            montant = corps["hips_line"] + corps["crotch_hip_diff"]
            niveau(taille - montant - 1.0, "Entrejambe, mi-cuisse", "tour_cuisse")
            genou = patron.mesures.get("hauteur_genou")
            if not genou and {"hauteur_bassin", "longueur_jupe"} <= set(patron.mesures):
                genou = patron.mesures["hauteur_bassin"] + patron.mesures["longueur_jupe"]
            if genou:
                niveau(taille - genou, "Genou", None)
            niveau(bas + 1.2, "Cheville (passage du pied)", "tour_cheville")
    return out


def _mensurations_utilisees(patron) -> list[tuple[str, str]]:
    prog = patron.base.programme
    haut = ["tour_cou", "largeur_epaules", "tour_poitrine", "tour_dessous_poitrine", "ecart_poitrine",
            "hauteur_poitrine", "tour_taille", "longueur_devant", "longueur_dos", "longueur_manche",
            "tour_biceps", "tour_poignet"]
    jupe = ["tour_taille", "tour_bassin", "hauteur_bassin", "longueur_jupe"]
    pantalon = ["tour_taille", "tour_bassin", "hauteur_bassin", "hauteur_braguette", "tour_cuisse",
                "hauteur_genou", "longueur_jupe", "longueur_pantalon", "tour_cheville"]
    listes = {
        "jupe_ajustee": jupe, "jupe_cloche": jupe, "pantalon": pantalon,
        "robe_ajustee": haut + jupe[1:], "robe_cloche": haut + jupe[1:],
        "haut_ajuste": haut, "haut_basque": haut + ["tour_bassin", "hauteur_bassin"],
        "ample": haut + ["tour_bassin", "hauteur_bassin", "longueur_haut", "longueur_pantalon"],
        "ample_etages": haut + ["tour_bassin", "longueur_pantalon"],
        "chemise": haut + ["tour_bassin", "hauteur_bassin"],
        "senator": haut + ["tour_bassin", "hauteur_bassin", "longueur_haut"],
        "veste": haut + ["tour_bassin", "hauteur_bassin"],
        "agbada": ["tour_cou", "largeur_epaules", "longueur_manche", "longueur_dos", "longueur_pantalon"],
        "boubou_femme": ["tour_cou", "largeur_epaules", "longueur_manche", "tour_biceps", "tour_poitrine",
                         "tour_taille", "tour_bassin", "hauteur_bassin", "longueur_dos", "longueur_pantalon"],
        "sirene": ["tour_dessus_poitrine", "tour_poitrine", "tour_dessous_poitrine", "ecart_poitrine",
                   "hauteur_poitrine", "hauteur_dessus_poitrine", "hauteur_dessous_poitrine", "longueur_devant",
                   "tour_taille", "tour_bassin", "hauteur_bassin", "hauteur_fessier", "tour_cuisse",
                   "longueur_jupe", "longueur_pantalon"],
    }
    cles = listes.get(prog, haut)
    vues, out = set(), []
    for k in ["stature", *cles]:
        if k in patron.mesures and k not in vues:
            vues.add(k)
            out.append((LIBELLES[k], f"{n(patron.mesures[k])} cm"))
    return out


NOMS_GC = {
    "bust": "tour de poitrine", "waist": "tour de taille", "hips": "tour de bassin",
    "bust_line": "hauteur de poitrine", "waist_line": "longueur dos", "hips_line": "hauteur de bassin",
    "arm_length": "longueur de manche", "shoulder_w": "largeur d'épaules", "neck_w": "largeur de cou",
    "armscye_depth": "profondeur d'emmanchure", "back_width": "largeur de dos", "bust_points": "écart de poitrine",
    "crotch_hip_diff": "fourche", "leg_circ": "tour de cuisse", "waist_over_bust_line": "longueur devant",
}


def _a_verifier(patron) -> str:
    prog = patron.base.programme
    if prog in ("agbada", "boubou_femme", "sirene"):
        return ""
    if prog in ("jupe_ajustee", "jupe_cloche"):
        utiles = ["waist", "hips", "hips_line"]
    elif prog == "pantalon":
        utiles = ["waist", "hips", "hips_line", "crotch_hip_diff", "leg_circ"]
    else:
        utiles = ["bust", "waist", "bust_line", "waist_line", "waist_over_bust_line", "shoulder_w", "neck_w",
                  "armscye_depth", "back_width", "bust_points", "arm_length"]
    estimees = [NOMS_GC[k] for k in utiles if patron.provenance.get(k) == "estimee"
                and not (k == "bust_points" and patron.base.genre == "homme")]
    return ", ".join(estimees)


# --- Dessin d'une piece -----------------------------------------------------------


def _angle_lisible(a: float) -> float:
    while a > 90:
        a -= 180
    while a <= -90:
        a += 180
    return a


def _milieu(pts: np.ndarray):
    seg = np.diff(pts, axis=0)
    lg = np.linalg.norm(seg, axis=1)
    cible, acc = lg.sum() / 2, 0.0
    for i, l in enumerate(lg):
        if l > 0 and acc + l >= cible:
            return pts[i] + seg[i] * (cible - acc) / l, seg[i] / l
        acc += l
    return pts[-1], np.array([1.0, 0.0])


def dessiner_piece(t: Toile, patron, p, numero: int, ox: float, oy: float, e: float = 1.0,
                   detail: bool = True) -> None:
    k = 10.0 * e

    def X(pts):
        return np.atleast_2d(pts) * k + [ox, oy]

    t.ligne(X(p.coupe), ep=0.45 if detail else 0.2, coul=ENCRE, ferme=True, fond=None if detail else TEINTE)
    a = p.anneau()
    mn, mx = a.min(axis=0), a.max(axis=0)
    if not detail:
        rp = p.polygone().representative_point()
        (x, y), = X([rp.x, rp.y])
        t.texte(x, y, str(numero), 4, VIOLET_F, FORT, ancre="milieu")
        return
    crans = {}
    for ar in p.aretes:
        if ar.role == "pli":
            t.ligne(X(ar.pts), ep=0.8, coul=VIOLET_F, tirets=(7, 2, 1, 2))
            m, d = _milieu(ar.pts)
            nrm = np.array([-d[1], d[0]])
            (x, y), = X(m + nrm * 0.75)
            t.texte(x, y, "PLIURE DU TISSU : ne pas couper", 4.2, VIOLET_F, FORT,
                    angle=_angle_lisible(math.degrees(math.atan2(d[1], d[0]))), ancre="milieu",
                    maxi=ar.longueur * k * 0.9)
            continue
        t.ligne(X(ar.pts), ep=0.25, coul=VIOLET, tirets=(2.4, 1.4))
        if ar.lettre and (ar.lettre not in crans or ar.longueur > crans[ar.lettre].longueur):
            crans[ar.lettre] = ar
        if ar.role == "corde" or ar.longueur < 4.0:
            continue
        m, d = _milieu(ar.pts)
        nrm = np.array([-d[1], d[0]])
        txt = (f"{ar.lettre}  " if ar.lettre else "") + f"{n(ar.longueur)} cm"
        txt += f"  ·  {'ourlet' if 'ourlet' in ar.nom_bord else 'couture'} {n(ar.marge)}"
        # Decale le long du bord pour laisser le milieu au cran.
        (x, y), = X(m + nrm * 0.55 + d * min(ar.longueur * 0.22, 6.0))
        t.texte(x, y, txt, 2.9, VIOLET if ar.lettre else GRIS, FORT if ar.lettre else TEXTE,
                angle=_angle_lisible(math.degrees(math.atan2(d[1], d[0]))), ancre="milieu",
                maxi=ar.longueur * k * 0.55 if ar.longueur < 25 else None)
    # Crans d'assemblage : au milieu de chaque bord lettre, vers l'exterieur.
    for lettre, ar in crans.items():
        if ar.longueur < 6 or ar.role == "corde":
            continue
        m, d = _milieu(ar.pts)
        nrm = np.array([d[1], -d[0]])
        pointe, dehors = m, m + nrm * max(ar.marge, 0.7)
        g, dr = dehors - d * 0.35, dehors + d * 0.35
        t.ligne(X([g, pointe, dr]), ep=0.35, coul=ENCRE, fond=ENCRE, ferme=True)
        (x, y), = X(m - nrm * 1.1)
        t.texte(x, y - 1.2, lettre, 3.6, VIOLET_F, FORT, ancre="milieu", fond=BLANC)
    for pc in p.pinces:
        t.ligne(X([pc["a"], pc["sommet"], pc["b"]]), ep=0.35, coul=ENCRE)
        (x, y), = X(pc["sommet"])
        t.texte(x, y - 4.2, f"{pc['type']} {n(pc['largeur'])} x {n(pc['profondeur'])}", 2.9, ENCRE,
                ancre="milieu", fond=BLANC)

    mesures = niveaux_mesures(patron, p)
    occupes = [y for y, _ in mesures]
    for r, txt in p.reperes:
        if txt == "ligne des hanches" and any("bassin" in m.lower() for _, m in mesures):
            continue
        t.ligne(X(r), ep=0.3, coul=MESURE if txt.startswith("ligne") else VIOLET, tirets=(1, 1.2) if txt.startswith("ligne") else (4, 1.5))
        if not txt or "droit-fil" in txt:
            continue
        lib = txt[0].upper() + txt[1:]
        cle = {"ligne de poitrine": "tour_poitrine", "ligne de taille": "tour_taille",
               "ligne de bassin": "tour_bassin"}.get(txt)
        if cle and cle in patron.mesures:
            largeur = float(abs(r[-1][0] - r[0][0])) if patron.base.programme == "boubou_femme" else largeur_a(p, float(r[0][1]))
            lib = f"{LIBELLES[cle]} : {n(patron.mesures[cle])} cm  |  {'piqûre' if patron.base.programme == 'boubou_femme' else 'pièce'} ici {n(largeur)} cm"
            occupes.append(float(r[0][1]))
        if np.ptp(r[:, 1]) < 0.01:
            occupes.append(float(r[0][1]))
            (x, y), = X([float(r[:, 0].min()) + 0.8, float(r[0][1]) + 0.35])
            t.texte(x, y, lib, 2.9, MESURE if cle else VIOLET_F, FORT if cle else TEXTE,
                    maxi=max(np.ptp(r[:, 0]) * k - 4, 18), fond=BLANC)
        else:
            m, d = _milieu(r)
            (x, y), = X(m + np.array([-d[1], d[0]]) * 0.5)
            t.texte(x, y, lib, 2.9, VIOLET_F, angle=_angle_lisible(math.degrees(math.atan2(d[1], d[0]))),
                    ancre="milieu", fond=BLANC)
    poly = p.polygone()
    for yy, texte in mesures:
        inter = LineString([(mn[0] - 5, yy), (mx[0] + 5, yy)]).intersection(poly)
        morceaux = [g for g in getattr(inter, "geoms", [inter]) if g.geom_type == "LineString" and not g.is_empty]
        if not morceaux:
            continue
        seg = max(morceaux, key=lambda g: g.length)
        xs = sorted(c[0] for c in seg.coords)
        if SUR_LE_BORD not in texte:
            t.ligne(X([[xs[0], yy], [xs[-1], yy]]), ep=0.3, coul=MESURE, tirets=(1, 1.2))
        (x, y), = X([xs[0] + min(1.2, (xs[-1] - xs[0]) * 0.05), yy + 0.35])
        t.texte(x, y, texte, 3.2, MESURE, FORT, maxi=max((xs[-1] - xs[0]) * k - 4, 12), fond=BLANC)

    # Droit-fil et cartouche de piece.
    fil = next((r for r, txt in p.reperes if "droit-fil" in txt), None)
    rp = poly.representative_point()
    hauteur, largeur = mx[1] - mn[1], mx[0] - mn[0]
    cx = float(rp.x)
    yc = float(mn[1] + 0.5 * hauteur)
    # Le cartouche se loge a l'ecart des lignes de mesure.
    for essai in (0.5, 0.36, 0.64, 0.24, 0.76, 0.44, 0.58):
        yc = float(mn[1] + essai * hauteur)
        if all(abs(yc - o) > 3.6 for o in occupes):
            break
    inter = LineString([(mn[0] - 5, yc), (mx[0] + 5, yc)]).intersection(poly)
    morceaux = [g for g in getattr(inter, "geoms", [inter]) if g.geom_type == "LineString" and not g.is_empty]
    if morceaux:
        seg = max(morceaux, key=lambda g: g.length)
        xs = sorted(c[0] for c in seg.coords)
        cx, dispo = (xs[0] + xs[-1]) / 2, (xs[-1] - xs[0]) * k - 7
    else:
        dispo = largeur * k - 7
    if fil is not None:
        f0, f1 = np.array(fil[0]), np.array(fil[-1])
        cx = float(cx + min(largeur * 0.16, 6.0))
        dispo = min(dispo, largeur * k * 0.3)
    else:
        f0, f1 = np.array([cx, mn[1] + 0.12 * hauteur]), np.array([cx, mn[1] + 0.88 * hauteur])
    petit = hauteur < 9 or largeur < 10
    if fil is None and not petit and hauteur < 20:
        # piece basse (empiecement) : la fleche passe sur le cote, loin des lettres du milieu
        x_f = float(mn[0] + 0.8 * largeur)
        f0, f1 = np.array([x_f, mn[1] + 0.25 * hauteur]), np.array([x_f, mn[1] + 0.75 * hauteur])
    elif fil is None and not petit and largeur < 30:
        # piece etroite : la fleche passe sous le cartouche, pas a travers
        f0, f1 = np.array([cx, mn[1] + 0.1 * hauteur]), np.array([cx, min(mn[1] + 0.32 * hauteur, yc - 6.0)])
    elif fil is None and not petit:
        f0, f1 = np.array([mn[0] + 0.2 * largeur, mn[1] + 0.2 * hauteur]), np.array([mn[0] + 0.2 * largeur, mn[1] + 0.8 * hauteur])
        if not poly.contains(LineString([f0, f1])):
            f0, f1 = np.array([cx, mn[1] + 0.12 * hauteur]), np.array([cx, mn[1] + 0.3 * hauteur])
    if not petit or fil is not None:
        (x0, y0), (x1, y1) = X([f0, f1])
        t.ligne([(x0, y0), (x1, y1)], ep=0.4, coul=ENCRE)
        d = np.array([x1 - x0, y1 - y0]) / (math.hypot(x1 - x0, y1 - y0) or 1)
        o = np.array([-d[1], d[0]])
        for pt, s in (((x1, y1), 1), ((x0, y0), -1)):
            pt = np.array(pt)
            t.ligne([pt, pt - s * d * 3.2 + o * 1.3, pt - s * d * 3.2 - o * 1.3], ep=0.2, coul=ENCRE, fond=ENCRE, ferme=True)
        (x, y), = X((f0 + f1) / 2)
        t.texte(x - 1.2, y, "DROIT-FIL", 2.8, ENCRE, angle=90, ancre="milieu")
    code = patron.client.get("code") or "sans code"
    lignes = [(f"{numero}. {p.nom}", 6.0, VIOLET_F, TITRE),
              (p.consigne, 3.6, ENCRE, FORT),
              (f"{patron.base.label}", 3.0, ENCRE, TEXTE),
              (f"Client {code} · {patron.base.genre} · Sur-MeZur", 2.8, GRIS, TEXTE)]
    (x, y), = X([cx, yc])
    if petit:
        vertical = hauteur > 1.6 * largeur
        pas = 0.0
        for s, taille, coul, police in lignes[:2]:
            if vertical:
                t.texte(x - 4 + pas, y, s, taille * 0.75, coul, police, angle=90, ancre="milieu", maxi=hauteur * k * 0.8)
            else:
                t.texte(x, y + 2 - pas, s, taille * 0.7, coul, police, ancre="milieu", maxi=largeur * k * 0.85)
            pas += taille * 0.85
        return
    yy = y + 4
    for s, taille, coul, police in lignes:
        t.texte(x, yy, s, taille, coul, police, ancre="milieu", maxi=max(dispo, 22), fond=BLANC)
        yy -= taille * 1.35


# --- Placement sur la planche ------------------------------------------------------


def placer(pieces, largeur: float) -> tuple[list, float]:
    """Range les pieces (debout, droit-fil vertical) dans une bande de largeur
    donnee (mm), la plus haute d'abord, au plus pres du haut. Rend
    [(index, x, y_depuis_le_haut, l, h)], hauteur."""
    tailles = [(i, float(p.coupe[:, 0].max() * 10), float(p.coupe[:, 1].max() * 10)) for i, p in enumerate(pieces)]
    poses: list = []
    for i, l, h in sorted(tailles, key=lambda t: (-t[2], -t[1])):
        xs = sorted({0.0, *(px + pl + ECART for _, px, _, pl, _ in poses)})
        meilleur = None
        for x in xs:
            if x + l > largeur + 0.1:
                continue
            y = 0.0
            for _, px, py, pl, ph in sorted(poses, key=lambda r: r[2]):
                if x < px + pl + ECART and px < x + l + ECART and y < py + ph + ECART and py < y + h + ECART:
                    y = py + ph + ECART
            if meilleur is None or (y, x) < (meilleur[1], meilleur[0]):
                meilleur = (x, y)
        if meilleur is None:
            meilleur = (0.0, max((py + ph + ECART for _, _, py, _, ph in poses), default=0.0))
        poses.append((i, meilleur[0], meilleur[1], l, h))
    return poses, max(py + ph for _, _, py, _, ph in poses)


def planche_a4(pieces):
    """Choisit la largeur de planche (en feuilles) qui demande le moins de
    feuilles. Rend (poses, colonnes, lignes, feuilles utiles, hauteur)."""
    zl, zh = ZONE
    plus_large = max(p.coupe[:, 0].max() * 10 for p in pieces)
    mini = max(1, math.ceil(plus_large / zl))
    choix = None
    for col in range(mini, mini + 6):
        poses, h = placer(pieces, col * zl)
        lig = max(1, math.ceil(h / zh))
        total = lig * zh
        formes = [Polygon(pieces[i].coupe * 10 + [x, total - y - ph]) for i, x, y, _, ph in poses]
        feuilles = [(li, co) for li in range(lig) for co in range(col)
                    if any(box(co * zl, total - (li + 1) * zh, (co + 1) * zl, total - li * zh)
                           .intersection(f).area > 20 for f in formes)]
        score = (len(feuilles), col)
        if choix is None or score < choix[0]:
            choix = (score, poses, col, lig, feuilles, total)
    return choix[1:]


# --- Tissu -------------------------------------------------------------------------


def metrage(pieces, laize: float) -> tuple[float, bool]:
    """Estimation (m) pour une laize donnee (cm), tissu plie en deux dans la
    longueur : une piece au pli ou une paire se coupe une fois. Rend (metres,
    faut-il deplier pour une grande piece)."""
    deplie = False
    etageres: list[list[float]] = []  # [largeur utilisee, hauteur]
    demi = laize / 2
    unites = []
    for p in pieces:
        l, h = p.coupe[:, 0].max(), p.coupe[:, 1].max()
        repet = max(1, p.quantite // 2) if p.quantite >= 2 else 1
        for _ in range(repet):
            if l > demi:
                deplie = True
            unites.append((float(l), float(h)))
    longueur = 0.0
    for l, h in sorted(unites, key=lambda u: -u[1]):
        if l > demi:
            longueur += h * (2 if 2 * l > laize else 1)
            continue
        e = next((e for e in etageres if e[0] + l + 1 <= demi), None)
        if e is None:
            etageres.append([l, h])
        else:
            e[0] += l + 1
    longueur += sum(h for _, h in etageres)
    return math.ceil(longueur * 1.07 / 10) / 10, deplie


# --- Pages -------------------------------------------------------------------------


def _entete(t: Toile, patron, titre: str, sous: str):
    t.rect(0, A4[1] - 30, A4[0], 30, coul=None, fond=TEINTE)
    t.logo(10, A4[1] - 26, 22)
    t.texte(36, A4[1] - 16, "Sur-MeZur", 8, VIOLET_F, TITRE)
    t.texte(36, A4[1] - 23, "Fiche patron", 3.6, ENCRE)
    t.texte(A4[0] - 10, A4[1] - 16, titre, 6, ENCRE, TITRE, ancre="fin", maxi=120)
    t.texte(A4[0] - 10, A4[1] - 23, sous, 3.4, ENCRE, ancre="fin", maxi=120)


def _titre(t, x, y, s):
    t.texte(x, y, s, 4.6, VIOLET_F, TITRE)
    t.ligne([(x, y - 2), (A4[0] - 10, y - 2)], 0.25, BORD)


def _suite(c, patron, code):
    """Nouvelle page A4 pour la suite de la fiche de coupe ; rend (toile, y)."""
    from reportlab.lib.units import mm

    c.showPage()
    c.setPageSize((A4[0] * mm, A4[1] * mm))
    c.scale(mm, mm)
    t = Toile(c)
    _entete(t, patron, "Fiche de coupe et de montage (suite)", f"{patron.base.label} · client {code}")
    return t, A4[1] - 40


def _page_coupe(c, patron, code: str, feuilles: int):
    """Mensurations, pieces, tissu, coutures, consignes et controles. Une page,
    deux si la place manque."""
    t = Toile(c)
    sous = f"Client {code} · {patron.base.genre} · {horodatage()}"
    _entete(t, patron, patron.base.label, sous)
    y = A4[1] - 37

    def place(besoin):
        nonlocal t, y
        if y - besoin < 12:
            t, y = _suite(c, patron, code)

    _titre(t, 10, y, "Mensurations de la personne (utilisées pour ce patron)")
    y -= 7.5
    mes = _mensurations_utilisees(patron)
    moitie = (len(mes) + 1) // 2
    for i, (lib, val) in enumerate(mes):
        col, lig = divmod(i, moitie)
        x, yy = 10 + col * 97, y - lig * 5.0
        if lig % 2 == 0:
            t.rect(x - 1, yy - 1.5, 94, 5.0, coul=None, fond="#F6F4FB")
        t.texte(x, yy, lib, 3.3, ENCRE, maxi=68)
        t.texte(x + 92, yy, val, 3.3, ENCRE, FORT, ancre="fin")
    y -= moitie * 5.0 + 1
    verif = _a_verifier(patron)
    if verif:
        for s in _couper(f"Valeurs non mesurées (corps moyen mis à l'échelle), à contrôler à l'essayage : {verif}.", 118):
            t.texte(10, y, s, 3.0, MESURE, maxi=190)
            y -= 4.0
    y -= 4
    place(30)
    _titre(t, 10, y, "Pièces à couper")
    y -= 7.5
    for i, p in enumerate(patron.pieces, start=1):
        place(5)
        cot = cotes_piece(p)
        t.texte(10, y, f"{i}.", 3.3, VIOLET, FORT)
        t.texte(16, y, p.nom, 3.3, ENCRE, FORT, maxi=54)
        t.texte(72, y, p.consigne, 3.0, ENCRE, maxi=96)
        t.texte(A4[0] - 10, y, f"{n(cot['largeur_cm'])} x {n(cot['hauteur_cm'])} cm", 3.0, GRIS, ancre="fin")
        y -= 4.6
    y -= 3
    place(24)
    _titre(t, 10, y, "Tissu et impression")
    y -= 7.5
    m115, d115 = metrage(patron.pieces, 115)
    m150, _ = metrage(patron.pieces, 150)
    infos = [f"Métrage estimé : {n(m115)} m en 115 cm de large · {n(m150)} m en 150 cm (hors raccord de motif).",
             "Ligne pleine = coupe ; tirets violets = couture ; mêmes lettres et crans = bords à assembler.",
             (f"Imprimer à 100 % (taille réelle) : {feuilles} feuilles A4, voir le plan d'assemblage." if feuilles
              else "Grande feuille à imprimer à 100 % (taille réelle) ; vérifier le carré de contrôle.")]
    if d115:
        infos.insert(1, "En 115 cm, au moins une pièce dépasse la demi-largeur : déplier le tissu pour elle.")
    for s in infos:
        t.texte(10, y, s, 3.2, ENCRE, maxi=190)
        y -= 4.6
    if patron.coutures:
        y -= 3
        place(22)
        _titre(t, 10, y, "Coutures à assembler")
        y -= 7.5
        for i, cc in enumerate(patron.coutures):
            col = i % 2
            if not col:
                place(5)
            t.texte(10 + col * 97, y, f"{cc['lettre']}", 3.1, VIOLET, FORT)
            t.texte(16 + col * 97, y, f"{cc['piece_1']} {n(cc['longueur_1'])} / {cc['piece_2']} {n(cc['longueur_2'])} cm",
                    2.9, ENCRE, maxi=87)
            if col or i == len(patron.coutures) - 1:
                y -= 4.4
    y -= 3
    place(22)
    _titre(t, 10, y, "Consignes")
    y -= 7.5
    for r in patron.remarques:
        morceaux = _couper(r, 114)
        place(4.4 * len(morceaux))
        for j, s in enumerate(morceaux):
            if j == 0:
                t.texte(10, y, "•", 3.2, VIOLET, FORT)
            t.texte(14, y, s, 3.1, ENCRE, maxi=186)
            y -= 4.4
        y -= 0.8
    problemes = [x for x in patron.controles if x["statut"] in ("echec", "a_verifier", "info")]
    ok = sum(1 for x in patron.controles if x["statut"] == "ok")
    y -= 3
    place(20)
    _titre(t, 10, y, "Contrôles automatiques du tracé")
    y -= 7.5
    t.texte(10, y, f"{ok} contrôles réussis" + (f", {len(problemes)} point(s) à lire :" if problemes else "."), 3.1, ENCRE, FORT)
    y -= 4.8
    for x in problemes:
        for s in _couper(f"{x['controle']} : {x['detail']}", 122):
            place(4)
            t.texte(14, y, s, 2.9, MESURE if x["statut"] != "info" else GRIS, maxi=186)
            y -= 4.0
    place(8)
    t.texte(A4[0] / 2, 6, "Patron calculé à partir des mensurations : faire un essayage (toile conseillée) avant la coupe définitive.",
            2.9, GRIS, ancre="milieu")


def _carre(t, x, y):
    t.rect(x, y, 100, 100, coul=ENCRE, ep=0.35)
    t.texte(x + 50, y + 55, "CARRÉ DE CONTRÔLE", 5, VIOLET_F, TITRE, ancre="milieu")
    t.texte(x + 50, y + 46, "il doit mesurer exactement 10 x 10 cm", 3.4, ENCRE, ancre="milieu")
    for i in range(0, 11):
        t.ligne([(x + i * 10, y), (x + i * 10, y + (4 if i % 5 == 0 else 2.2))], 0.25, ENCRE)
        t.texte(x + i * 10, y + 5.5, str(i), 2.6, GRIS, ancre="milieu")


def _page_plan(c, patron, code, poses, col, lig, feuilles, total):
    t = Toile(c)
    _entete(t, patron, "Plan d'assemblage", f"{patron.base.label} · client {code}")
    zl, zh = ZONE
    e = min(190 / (col * zl), 128 / total)
    ox, oy = (A4[0] - col * zl * e) / 2, A4[1] - 38 - total * e
    c.saveState()
    c.translate(ox, oy)
    c.scale(e, e)
    for i, x, y, l, h in poses:
        dessiner_piece(t, patron, patron.pieces[i], i + 1, x, total - y - h, detail=False)
    c.restoreState()
    for num, (li, co) in enumerate(feuilles, start=1):
        x, y = ox + co * zl * e, oy + total * e - (li + 1) * zh * e
        t.rect(x, y, zl * e, zh * e, coul=VIOLET, ep=0.2)
        t.texte(x + 1, y + 1, f"L{li + 1}C{co + 1}", min(3.0, zl * e / 6), VIOLET_F, FORT)
    _carre(t, 10, 14)
    y = 104
    for s in ["Assemblage :", "1. Vérifier le carré de contrôle.", "2. Couper chaque feuille sur le cadre.",
              "3. Coller bord à bord : même ligne (L),", "    colonnes (C) de gauche à droite.",
              "4. Les croix des coins se complètent.", "5. Couper les pièces sur la ligne pleine."]:
        t.texte(118, y, s, 3.4, ENCRE, FORT if s.endswith(":") else TEXTE, maxi=82)
        y -= 6


def _page_feuille(c, patron, code, poses, total, li, co, num, nb, feuilles, col, lig):
    zl, zh = ZONE
    ox, oy = ORIGINE
    x0, y0 = co * zl, total - (li + 1) * zh
    t = Toile(c)
    c.saveState()
    p = c.beginPath()
    p.rect(ox, oy, zl, zh)
    c.clipPath(p, stroke=0, fill=0)
    # Ne redessiner que les pieces qui touchent la feuille (PDF leger).
    zone = box(x0, y0, x0 + zl, y0 + zh)
    visibles = [r for r in poses if zone.intersects(box(r[1] - 14, total - r[2] - r[4] - 14, r[1] + r[3] + 14, total - r[2] + 14))]
    for i, x, y, l, h in visibles:
        c.saveState()
        c.translate(ox - x0 + x, oy - y0 + total - y - h)
        c.doForm(f"piece{i}")
        c.restoreState()
    c.restoreState()
    t.rect(ox, oy, zl, zh, coul=BORD, ep=0.2)
    for cx, cy in ((ox, oy), (ox + zl, oy), (ox, oy + zh), (ox + zl, oy + zh)):
        t.ligne([(cx - 4, cy), (cx + 4, cy)], 0.25, ENCRE)
        t.ligne([(cx, cy - 4), (cx, cy + 4)], 0.25, ENCRE)
    t.logo(10, A4[1] - 11.5, 8)
    t.texte(20, A4[1] - 8, f"Sur-MeZur · {patron.base.label} · client {code}", 3.2, ENCRE, FORT, maxi=125)
    t.texte(A4[0] - 10, A4[1] - 8, f"Ligne {li + 1}, colonne {co + 1}  ·  feuille {num}/{nb}", 3.4, VIOLET_F, FORT, ancre="fin")
    # Controle d'echelle : 5 cm.
    t.ligne([(10, 8), (60, 8)], 0.4, ENCRE)
    for x in (10, 20, 30, 40, 50, 60):
        t.ligne([(x, 6.5), (x, 9.5)], 0.25, ENCRE)
    t.texte(63, 7, "5 cm  ·  imprimer à 100 %", 3.0, GRIS)
    # Mini plan : position de la feuille.
    m = min(9.0 / max(lig, 1), 22.0 / max(col, 1), 3.0)
    for (a, b) in feuilles:
        t.rect(A4[0] - 10 - (col - b) * m, 5 + (lig - 1 - a) * m, m * 0.85, m * 0.85, coul=VIOLET,
               fond=VIOLET if (a, b) == (li, co) else None, ep=0.15)


def fiche_pdf(patron, client: dict | None = None, grand_format: bool = False) -> tuple[bytes, dict]:
    """Rend (pdf, informations : nombre de feuilles, taille de planche)."""
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    _polices()
    patron.client = dict(client or {})
    code = str(patron.client.get("code") or "sans code")[:32]
    patron.client["code"] = code
    poses, col, lig, feuilles, total = planche_a4(patron.pieces)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(A4[0] * mm, A4[1] * mm), pageCompression=1)
    c.setTitle(f"Patron Sur-MeZur - {patron.base.label}")
    c.setAuthor("Sur-MeZur")
    c.setCreator("Sur-MeZur")
    zl, zh = ZONE
    if not grand_format:
        # Chaque piece est dessinee une fois (forme PDF), puis posee sur les feuilles.
        for i, p in enumerate(patron.pieces):
            c.beginForm(f"piece{i}", lowerx=-30, lowery=-30, upperx=p.coupe[:, 0].max() * 10 + 30,
                        uppery=p.coupe[:, 1].max() * 10 + 30)
            dessiner_piece(Toile(c), patron, p, i + 1, 0, 0)
            c.endForm()

    def page(taille=A4):
        c.setPageSize((taille[0] * mm, taille[1] * mm))
        c.scale(mm, mm)

    page(A3)
    reduction = page_ensemble(c, patron, code, len(feuilles))
    c.showPage()
    page()
    _page_coupe(c, patron, code, 0 if grand_format else len(feuilles))
    c.showPage()
    grand = grande_feuille(patron.pieces)
    if grand_format:
        poses_g, largeur, longueur = grand
        page((largeur, longueur))
        t = Toile(c)
        t.logo(15, longueur - 28, 18)
        t.texte(38, longueur - 20, f"Sur-MeZur · {patron.base.label} · client {code} · {horodatage()} · échelle 1:1",
                7, ENCRE, FORT, maxi=largeur - 180)
        # controle d'echelle : 10 cm
        t.ligne([(largeur - 130, longueur - 20), (largeur - 30, longueur - 20)], 0.6, ENCRE)
        for i in range(11):
            t.ligne([(largeur - 130 + 10 * i, longueur - 23), (largeur - 130 + 10 * i, longueur - 17)], 0.3, ENCRE)
        t.texte(largeur - 80, longueur - 28, "ce trait doit mesurer 10 cm", 4, ENCRE, ancre="milieu")
        haut = max(py + ph for _, _, py, _, ph in poses_g)
        for i, x, y, l, h in poses_g:
            dessiner_piece(t, patron, patron.pieces[i], i + 1, MARGE_ROULEAU + x, MARGE_ROULEAU + haut - y - h)
        c.showPage()
    else:
        page()
        _page_plan(c, patron, code, poses, col, lig, feuilles, total)
        c.showPage()
        for num, (li, co) in enumerate(feuilles, start=1):
            page()
            _page_feuille(c, patron, code, poses, total, li, co, num, len(feuilles), feuilles, col, lig)
            c.showPage()
    c.save()
    return buf.getvalue(), {"feuilles_a4": len(feuilles), "colonnes": col, "lignes": lig,
                            "reduction": reduction, "grande_feuille_mm": [round(grand[1]), round(grand[2])]}
