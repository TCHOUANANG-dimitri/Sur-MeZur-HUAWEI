"""Lot 2 (fin) : bas et ourlets (25/12/2026) : bas arrondi, plus long derrière. L'asymétrique et les godets existent déjà (lot 3).

- « arrondi » : le bas remonte de `remontee_cm` aux côtés, en courbe, devant et dos pareil (les côtés restent égaux) ;
- « plus_long_derriere » : le dos descend au milieu de `difference_cm` (en option le devant remonte), courbe jusqu'au côté, qui ne
  change pas.
Sources : jJRxKtXhf6k@05:08 (remonter d'environ 2 cm aux coins et arrondir), KqlXQXYBRpw@17:36 (dos 5 cm plus long, bas relevé de 3 cm
au côté puis courbe), 0DVcixz9_tk et 4WrWRQ3BgKY (dos plus long de 4 pouces). Un bord courbe ne se replie pas comme un bord droit :
ourlet de 1,5 cm (modepourlol « Les valeurs de couture » : circulaire 1,5 cm, modeles/jupe.md). Valeurs provisoires.
"""

from __future__ import annotations

import numpy as np

from . import blocs
from . import transf_outils as to
from . import transformations as trf
from .geometrie import ligne_de_coupe
from .transformations import Reglage, Transformation, TransformationImpossible
from .transformations_lot1 import _fmt, _remarque

VARIANTES = ("arrondi", "plus_long_derriere")


def _bases(b) -> str | None:
    if b.programme in ("jupe_ajustee", "robe_ajustee", "ample"):
        return None
    return (f"Cette transformation ne s'applique pas à « {b.label} » : le bas arrondi ou plus long derrière se trace sur une jupe, une robe "
            "droite ou un kaba.")


def _noms(ctx) -> tuple:
    return ("Devant", "Dos") if ctx.base.programme == "ample" else ("Jupe devant", "Jupe dos")


def _courber(ctx, nom: str, cote_dy: float, milieu_dy: float) -> float:
    """Remplace le bas droit de « nom » par une courbe : au milieu le bas bouge de milieu_dy, au côté de cote_dy (cm, + = remonte).
    Rend la longueur du nouveau bord."""
    piece = to.trouver(ctx.pieces, nom)
    if piece is None:
        raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de « {nom} » : bas non modifiable.")
    c = to.Cadre(piece)
    if c.pli is None:
        raise TransformationImpossible(f"« {nom} » n'est pas coupée au pli : bas non modifiable.")
    idx = [i for i, e in enumerate(piece.aretes) if not e.lettre and e.role == "" and abs(float(e.pts[:, 1].mean()) - c.bas) < 0.3
           and float(np.ptp(e.pts[:, 1])) < 0.3]
    if len(idx) != 1:
        raise TransformationImpossible(f"Le bas de « {nom} » n'est pas un bord droit : bas non modifiable sur ce modèle.")
    i = idx[0]
    e = piece.aretes[i]
    n = len(piece.aretes)
    a, b = e.pts[0].copy(), e.pts[-1].copy()
    cote_en_a = abs(a[0] - c.x_pli) > abs(b[0] - c.x_pli)
    k_cote = (i - 1) % n if cote_en_a else (i + 1) % n
    voisin = piece.aretes[k_cote]
    pt_cote = a if cote_en_a else b
    pt_mil = b if cote_en_a else a
    if cote_dy > 0:
        # raccourcir la couture de côté de cote_dy (en suivant son tracé)
        haut_voisin = float(voisin.pts[:, 1].max())
        y_new = float(pt_cote[1]) + cote_dy
        if haut_voisin - y_new < 3.0:
            raise TransformationImpossible(f"Bas arrondi : la couture de côté de « {nom} » est trop courte pour remonter de {_fmt(cote_dy)} cm.")
        pts = voisin.pts if voisin.pts[0][1] < voisin.pts[-1][1] else voisin.pts[::-1]       # du bas vers le haut
        j = next(j for j in range(1, len(pts)) if pts[j][1] >= y_new)
        t = (y_new - pts[j - 1][1]) / (pts[j][1] - pts[j - 1][1])
        q = pts[j - 1] + t * (pts[j] - pts[j - 1])
        garde = np.vstack([q, pts[j:]])
        voisin.pts = garde if voisin.pts[0][1] < voisin.pts[-1][1] else garde[::-1]
        pt_cote = q
    x0, y0 = float(c.x_pli), float(pt_mil[1]) + milieu_dy
    x1, y1 = float(pt_cote[0]), float(pt_cote[1])
    t = np.linspace(0.0, 1.0, 40)
    courbe = np.column_stack([x0 + (x1 - x0) * t, y0 + (y1 - y0) * t ** 2])      # tangente horizontale au milieu
    pli = c.pli
    k_pli = 0 if np.linalg.norm(pli.pts[0] - pt_mil) < 0.05 else -1
    pli.pts = pli.pts.copy()
    pli.pts[k_pli] = [x0, y0]
    pts = courbe[::-1] if cote_en_a else courbe
    piece.aretes[i] = blocs.courbe(pts, role="ourlet_courbe")
    piece.coupe = ligne_de_coupe(piece, 1.0)
    if not piece.polygone().is_valid:
        raise TransformationImpossible(f"Ce bas fait se croiser le contour de « {nom} » : réduire la valeur.")
    return piece.aretes[i].longueur


def pose_bas(ctx, variante: str, r: dict) -> None:
    devant, dos = _noms(ctx)
    if variante == "arrondi":
        m = float(r["remontee_cm"])
        _courber(ctx, devant, m, 0.0)
        _courber(ctx, dos, m, 0.0)
        txt = f"Bas arrondi : le bas remonte de {_fmt(m)} cm aux côtés, en courbe depuis le milieu (devant et dos pareils, les coutures de côté restent égales)."
    else:
        d, m = float(r["difference_cm"]), float(r["devant_remonte_cm"])
        p_dos, p_dev = to.trouver(ctx.pieces, dos), to.trouver(ctx.pieces, devant)
        if p_dos is None or p_dev is None:
            raise TransformationImpossible(f"« {ctx.base.label} » n'a pas de devant et de dos à allonger.")
        c = to.Cadre(p_dos)
        sol = ctx.mes.get("taille_sol")
        if sol and ctx.base.programme != "ample" and c.haut - c.bas + d > float(sol):
            raise TransformationImpossible(f"Le dos ferait {_fmt(round(c.haut - c.bas + d, 1))} cm sous la taille, plus que la taille au sol "
                                           f"({_fmt(round(float(sol), 1))} cm) : réduire la différence.")
        cd = to.Cadre(p_dev)
        if m > 0 and (cd.haut - cd.bas) - m < 30.0:
            raise TransformationImpossible("Le devant remonté serait trop court (moins de 30 cm) : réduire la valeur.")
        _courber(ctx, dos, 0.0, -d)
        if m > 0:
            _courber(ctx, devant, 0.0, m)
        txt = (f"Plus long derrière : le dos descend de {_fmt(d)} cm au milieu"
               + (f", le devant remonte de {_fmt(m)} cm au milieu" if m > 0 else "")
               + " ; les coutures de côté ne changent pas, la courbe rejoint le côté.")
    to.recalculer(ctx.pieces, ctx.coutures)
    _remarque(ctx, txt + " Ourlet : un bord courbe ne se replie pas comme un bord droit : 1,5 cm, replié deux fois (0,75 cm) ou fini au biais, "
                         "après avoir laissé pendre le vêtement. Valeurs provisoires, à confirmer par la styliste.")


def _enregistrer() -> None:
    trf.enregistrer(Transformation(
        "bas", "Bas arrondi ou plus long derrière", 2, 59, VARIANTES, (
            Reglage("remontee_cm", "Arrondi : remontée du bas aux côtés", 4.0, "cm", 1.0, 15.0,
                    sources=("jJRxKtXhf6k@05:08 (2 cm)", "KqlXQXYBRpw@17:36 (3 cm)"), provisoire=True),
            Reglage("difference_cm", "Plus long derrière : allongement au milieu dos", 10.0, "cm", 3.0, 40.0,
                    sources=("KqlXQXYBRpw@17:36 (5 cm)", "0DVcixz9_tk (4 pouces)"), provisoire=True),
            Reglage("devant_remonte_cm", "Plus long derrière : le devant remonte au milieu", 0.0, "cm", 0.0, 25.0, sources=(), provisoire=True)),
        pose_bas, _bases, sources=("jJRxKtXhf6k@05:08", "KqlXQXYBRpw@17:36", "modepourlol, valeurs de couture")))
    for autre, raison in (("volant", "le volant remplace le bas droit"), ("etages", "les étages remplacent le bas droit"),
                          ("sirene", "la sirène remplace le bas de la jupe par son volant"), ("godets", "les godets se posent jusqu'au bas droit"),
                          ("trainee", "la traîne change déjà la ligne du bas"), ("asymetrie", "l'ourlet asymétrique change déjà la ligne du bas"),
                          ("surjupe", "la surjupe se pose sur le bas de la jupe"), ("fente", "la fente se pose sur le bas droit"),
                          ("portefeuille", "le croisement du devant n'est pas tracé avec un bas courbe"),
                          ("plis_couture", "les plis de couture descendent jusqu'au bas droit"), ("jupe_drapee", "les plis du drapé descendent jusqu'au bas droit"),
                          ("kaba_volants", "le volant du kaba remplace le bas droit")):
        trf.incompatible("bas", autre, raison)


_enregistrer()
