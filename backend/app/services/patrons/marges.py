"""Valeurs de couture et ourlets, bord par bord.

Un atelier ne met pas la meme valeur partout : large sur les cotes (pour
retoucher), etroite a l'encolure, plus haute a l'ourlet. Les valeurs ci-dessous
sont des usages courants de la couture (recoupes avec le tableau « Les valeurs
de couture » de modepourlol.com, consultation seulement) ; elles seront
ajustees avec la styliste.
"""

from __future__ import annotations

import numpy as np
from shapely.geometry import Polygon

from .geometrie import Piece, redresser

COTE = 1.5  # cotes, epaules, entrejambe, fourche, decoupes
MONTAGE = 1.0  # emmanchure, tete de manche, taille, col, ceinture
ENCOLURE = 0.7  # encolure et emmanchure sans manche (finies au biais ou parementure)
OURLET_MANCHE = 3.0
FENTE = 1.5  # bord d'une fente laissee ouverte (ourlet etroit)
MITRE_MAX = 4.0  # au-dela de ce multiple de la valeur, le coin est coupe droit


def _roles(piece: Piece, coutures: list[dict], ourlet: float) -> list[tuple[float, str]]:
    """(valeur en cm, nom du bord) pour chaque bord de la piece."""
    anneau = piece.anneau()
    mn, mx = anneau.min(axis=0), anneau.max(axis=0)
    haut = max(mx[1] - mn[1], 1e-6)
    par_lettre = {c["lettre"]: c for c in coutures}
    petite = piece.nom.startswith(("Ceinture", "Col", "Pied de col", "Patte", "Poignet", "Parement",
                                   "Poche", "Biais", "Sac", "Passepoil", "Sous-patte", "Lien", "Coulisse"))
    manche = piece.nom.startswith("Manche")
    pli = next((a for a in piece.aretes if a.role == "pli"), None)
    out = []
    for a in piece.aretes:
        y = float(a.pts[:, 1].mean())
        d = a.pts[-1] - a.pts[0]
        couche = abs(d[0]) >= abs(d[1])
        if a.role == "pli":
            out.append((0.0, "pli"))
            continue
        if a.role == "ourlet_fin":  # volant : ourlet roule ou rabattu a 1 cm
            out.append((1.0, "ourlet fin"))
            continue
        if a.role == "ourlet_courbe":  # bas arrondi : un bord courbe ne se replie pas profondement
            out.append((FENTE, "ourlet arrondi"))
            continue
        if a.role == "fente":  # bord d'une fente (transformation) : ourlet etroit
            out.append((FENTE, "fente"))
            continue
        if a.role == "ouvert":  # bord laisse ouvert (cote d'agbada) : ourle comme le bas
            out.append((ourlet, "ourlet"))
            continue
        if a.role == "ourlet_manche":  # ouverture de la main d'un boubou : comme le bas d'une manche
            out.append((OURLET_MANCHE, "ourlet manche"))
            continue
        if a.role == "parementure":  # bord du devant sur lequel se coud la parementure
            out.append((MONTAGE, "parementure"))
            continue
        if petite:
            out.append((MONTAGE, ""))
            continue
        c = par_lettre.get(a.lettre)
        if c is not None:
            noms = (c["piece_1"], c["piece_2"])
            if c.get("manche") and not (manche and not a.courbe and not couche):
                out.append((MONTAGE, "emmanchure"))
            elif any(n.startswith(("Ceinture", "Col", "Pied de col", "Patte", "Poignet")) for n in noms) or c.get("montage"):
                out.append((MONTAGE, "montage"))
            else:
                out.append((COTE, "couture"))
            continue
        # Bord libre (non cousu a une autre piece) : ourlet, encolure, ouverture.
        bas = y < mn[1] + 0.12 * haut and couche
        if piece.nom.startswith(("Jupe", "Basque", "Étage")):
            # L'ourlet d'un arc de cercle monte tres haut sur les cotes.
            bas = (couche or a.courbe) and y < mx[1] - 0.25 * haut
        if bas:
            out.append((OURLET_MANCHE, "ourlet manche") if manche else (ourlet, "ourlet"))
        elif manche:
            out.append((MONTAGE, ""))
        elif piece.nom.startswith("Pantalon") and y > mn[1] + 0.5 * haut:
            # La fourche se coud a la jambe en vis-a-vis : c'est une couture.
            out.append((COTE, "fourche"))
        elif y > mn[1] + 0.75 * haut and (a.courbe or (pli is not None and _touche(a, pli))):
            out.append((ENCOLURE, "encolure"))
        elif y > mn[1] + 0.9 * haut and couche:
            # Haut droit d'un bustier : fini au biais ou a la parementure, comme une encolure
            # (meme valeur sur toutes les pieces, qu'elles touchent le pli ou non).
            out.append((ENCOLURE, "encolure"))
        elif a.courbe:
            out.append((ENCOLURE, "emmanchure"))
        else:
            out.append((COTE, ""))
    # L'ouverture d'une pince prend la valeur du bord qu'elle interrompt (sinon
    # la ligne de coupe fait un cran a chaque pince).
    n = len(out)
    for i, a in enumerate(piece.aretes):
        if a.role == "corde":
            for k in (i - 1, i + 1, i - 2, i + 2):
                if piece.aretes[k % n].role not in ("corde", "pli"):
                    out[i] = out[k % n]
                    break
    return out


def _touche(a, b) -> bool:
    return any(np.linalg.norm(p - q) < 0.05 for p in (a.pts[0], a.pts[-1]) for q in (b.pts[0], b.pts[-1]))


def _decalee(pts: np.ndarray, d: float) -> np.ndarray:
    """Polyligne decalee de `d` vers l'exterieur (contour direct)."""
    garde = [pts[0]]
    for p in pts[1:]:
        if np.linalg.norm(p - garde[-1]) > 1e-4:
            garde.append(p)
    pts = np.array(garde)
    if len(pts) < 2 or d == 0:
        return pts
    t = np.diff(pts, axis=0)
    t /= np.linalg.norm(t, axis=1)[:, None]
    n = np.column_stack([t[:, 1], -t[:, 0]])
    out = [pts[0] + d * n[0]]
    for i in range(1, len(pts) - 1):
        b = n[i - 1] + n[i]
        nb = np.linalg.norm(b)
        if nb < 1e-6:
            out.append(pts[i] + d * n[i])
            continue
        b /= nb
        cos = max(float(b @ n[i]), 0.35)
        out.append(pts[i] + d / cos * b)
    out.append(pts[-1] + d * n[-1])
    return np.array(out)


def _intersection(p1, p2, q1, q2):
    r, s = p2 - p1, q2 - q1
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-9:
        return None
    t = ((q1 - p1)[0] * s[1] - (q1 - p1)[1] * s[0]) / den
    return p1 + t * r


def contour_de_coupe(piece: Piece, valeurs: list[float]) -> np.ndarray:
    bandes = [_decalee(a.pts, v) for a, v in zip(piece.aretes, valeurs)]
    n = len(bandes)
    coins: list[list] = [[b for b in bande] for bande in bandes]
    for i in range(n):
        j = (i + 1) % n
        sommet = piece.aretes[i].pts[-1]
        a, b = coins[i], coins[j]
        if len(a) < 2 or len(b) < 2:
            continue
        x = _intersection(a[-2], a[-1], b[0], b[1])
        limite = MITRE_MAX * max(valeurs[i], valeurs[j], 0.5)
        if x is not None and np.linalg.norm(x - sommet) <= limite:
            a[-1] = x
            b[0] = x.copy()
        elif valeurs[i] == 0 or valeurs[j] == 0:
            # Coin sur la pliure : la coupe rejoint la pliure sans la depasser.
            pli, autre = (a, b) if valeurs[i] == 0 else (b, a)
            bout = autre[0] if autre is b else autre[-1]
            p, q = pli[0], pli[-1]
            u = (q - p) / np.linalg.norm(q - p)
            proj = p + u * float((bout - p) @ u)
            if pli is a:
                a[-1] = proj
            else:
                b[0] = proj
    anneau = np.array([p for bande in coins for p in bande])
    poly = Polygon(anneau)
    if not poly.is_valid:
        poly = poly.buffer(0)
        if poly.geom_type != "Polygon":
            poly = max(poly.geoms, key=lambda g: g.area)
    return np.asarray(poly.exterior.coords)


def appliquer_marges(pieces: list[Piece], coutures: list[dict], ourlet: float) -> None:
    """Recalcule la ligne de coupe de chaque piece avec une valeur par bord."""
    for p in pieces:
        roles = _roles(p, coutures, ourlet)
        for a, (v, nom) in zip(p.aretes, roles):
            a.marge, a.nom_bord = v, nom
        p.coupe = contour_de_coupe(p, [v for v, _ in roles])
        redresser(p)
