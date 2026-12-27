"""Traces Sur-MeZur : ce que GarmentCode ne fait pas, ou pas comme un atelier.

- operations sur des pieces deja tracees : decoupe horizontale (empiecement),
  fronces, parementure, bande de devant ;
- pieces rapportees : col mao, patte de boutonnage, poches, parementures
  d'encolure ;
- modeles traces entierement : boubou femme (coupe en panneaux) et robe sirene
  a decoupes (« les »), a partir de nos mesures.

Unites : centimetres, y vers le haut. Les methodes sont decrites pas a pas dans
la documentation par modele.
"""

from __future__ import annotations

import math

import numpy as np

from .geometrie import Arete, Piece, _lettre, _moitie, ligne_de_coupe

# --- Outils ------------------------------------------------------------------


def piece_depuis(cle: str, nom: str, aretes: list[Arete], quantite: int = 1,
                 consigne: str = "Couper 1") -> Piece:
    piece = Piece(cle, nom, aretes, quantite, consigne)
    piece.coupe = ligne_de_coupe(piece, 1.0)  # provisoire : voir marges.py
    return piece


def droite(a, b, **kw) -> Arete:
    return Arete(np.array([a, b], dtype=float), False, **kw)


def courbe(pts, **kw) -> Arete:
    return Arete(np.asarray(pts, dtype=float), True, **kw)


def lettre_libre(coutures: list[dict]) -> str:
    prises = {c["lettre"] for c in coutures}
    n = 0
    while _lettre(n) in prises:
        n += 1
    return _lettre(n)


def couture(coutures: list[dict], p1: str, aretes1: list[Arete], p2: str, aretes2: list[Arete],
            montage: bool = False, longueur_2: float | None = None) -> str:
    """Declare une couture entre deux groupes de bords et leur donne une lettre."""
    lettre = lettre_libre(coutures)
    for a in [*aretes1, *aretes2]:
        a.lettre = lettre
    coutures.append({
        "lettre": lettre, "piece_1": p1, "longueur_1": round(sum(a.longueur for a in aretes1), 1),
        "piece_2": p2,
        "longueur_2": round(longueur_2 if longueur_2 is not None else sum(a.longueur for a in aretes2), 1),
        "manche": False, "bords": len(aretes1) + len(aretes2), "montage": montage,
    })
    return lettre


def sommet(piece: Piece) -> float:
    return float(piece.anneau()[:, 1].max())


def largeur_a(piece: Piece, y: float) -> float:
    """Largeur de la piece (ligne de couture) a la hauteur y, pinces retirees."""
    from shapely.geometry import LineString

    anneau = piece.anneau()
    ligne = LineString([(anneau[:, 0].min() - 5, y), (anneau[:, 0].max() + 5, y)])
    inter = ligne.intersection(piece.polygone())
    total = float(inter.length)
    for p in piece.pinces:
        corde = p["b"] - p["a"]
        if abs(corde[1]) > abs(corde[0]):
            continue  # pince de cote (poitrine) : elle prend de la hauteur, pas de la largeur
        pts = np.array([p["a"], p["sommet"], p["b"]])
        bas, haut = pts[:, 1].min(), pts[:, 1].max()
        if not bas < y < haut:
            continue
        v = LineString([(anneau[:, 0].min() - 5, y), (anneau[:, 0].max() + 5, y)]).intersection(
            LineString(np.vstack([pts, pts[:1]])))
        xs = sorted(g.x for g in getattr(v, "geoms", [v]) if g.geom_type == "Point")
        if len(xs) >= 2:
            total -= xs[-1] - xs[0]
    return total


def longueur_hors_coin(piece: Piece) -> float:
    return float(sum(a.longueur for a in piece.aretes if a.role != "pli"))


# --- Deformations d'un trace (genou, cintrage, manche evasee) ----------------


def densifier(arete: Arete, pas: float = 1.0) -> None:
    """Ajoute des points sur le bord pour pouvoir le courber."""
    pts = [arete.pts[0]]
    for a, b in zip(arete.pts[:-1], arete.pts[1:]):
        n = max(1, int(math.ceil(np.linalg.norm(b - a) / pas)))
        pts += [a + (b - a) * (i / n) for i in range(1, n + 1)]
    arete.pts = np.array(pts)


def deformer(piece: Piece, aretes: list[Arete], f) -> None:
    """Applique `f(points) -> points` aux bords donnes, sans ouvrir le contour."""
    for a in aretes:
        densifier(a)
        avant = a.pts
        a.pts = f(avant)
        if not np.allclose(avant, a.pts):
            a.courbe = True
    piece.coupe = ligne_de_coupe(piece, 1.0)


def recalculer_coutures(pieces: list[Piece], coutures: list[dict], noms: tuple[str, ...]) -> None:
    """Relit les longueurs des coutures des pieces `noms` apres une deformation."""
    par_nom = {p.nom: p for p in pieces}
    for c in coutures:
        un, deux = c["piece_1"], c["piece_2"]
        if not ({un, deux} & set(noms)) or un not in par_nom or deux not in par_nom:
            continue
        longueurs = [sum(a.longueur for a in par_nom[n].aretes if a.lettre == c["lettre"]) for n in (un, deux)]
        if un == deux:  # les deux bords sont sur la meme piece (dessous de manche)
            longueurs = [longueurs[0] / 2, longueurs[0] / 2]
        c["longueur_1"], c["longueur_2"] = round(longueurs[0], 1), round(longueurs[1], 1)


# Le dos du pantalon monte au-dessus de la ligne de taille, de cette part de la
# hauteur de bassin (hipline_ext = 1,1 dans le programme Pants de GarmentCode) :
# ses niveaux se comptent donc depuis la taille, pas depuis le haut de la piece.
MONTEE_DOS = 0.1


def affiner_genou(pieces: list[Piece], coutures: list[dict], hauteur_fourche: float, hauteur_genou: float,
                  tour_mini: float, montee_dos: float = 0.0) -> tuple[float, float] | None:
    """Pantalon : ramene le genou a « bas de jambe + 4,5 cm » (jambe droite),
    sans toucher a la fourche ni au bas. Rend (tour avant, tour apres)."""
    jambes = [p for p in pieces if p.nom in ("Pantalon devant", "Pantalon dos")]
    if len(jambes) != 2:
        return None
    reperes = []
    for p in jambes:
        a = p.anneau()
        haut, bas = float(a[:, 1].max()), float(a[:, 1].min())
        if p.nom.endswith("dos"):
            haut -= montee_dos  # le haut du dos est au-dessus de la ligne de taille
        y_f, y_g = haut - hauteur_fourche, haut - hauteur_genou
        if not bas + 10 < y_g < y_f - 5:
            y_g = y_f - 0.42 * (y_f - bas)
        reperes.append((p, bas, y_f, y_g, largeur_a(p, y_g), largeur_a(p, bas + 0.3)))
    genou = sum(r[4] for r in reperes)
    vise = max(sum(r[5] for r in reperes) + 4.5, tour_mini)
    if genou <= vise + 0.5:
        return None
    for p, bas, y_f, y_g, large, _ in reperes:
        a = p.anneau()
        from shapely.geometry import LineString

        seg = LineString([(a[:, 0].min() - 5, y_g), (a[:, 0].max() + 5, y_g)]).intersection(p.polygone())
        centre = float(np.mean(seg.bounds[::2]))
        rapport = vise / genou

        def f(pts, bas=bas, y_f=y_f, y_g=y_g, centre=centre, rapport=rapport):
            y = pts[:, 1]
            t = np.where(y >= y_g, (y_f - y) / (y_f - y_g), (y - bas) / (y_g - bas))
            t = np.clip(t, 0.0, 1.0)
            k = 1.0 + (rapport - 1.0) * (1 - np.cos(t * math.pi)) / 2
            k = np.where(y >= y_f, 1.0, k)
            out = pts.copy()
            out[:, 0] = centre + (pts[:, 0] - centre) * k
            return out

        deformer(p, p.aretes, f)
    recalculer_coutures(pieces, coutures, ("Pantalon devant", "Pantalon dos"))
    return genou, vise


def evaser_manche(pieces: list[Piece], coutures: list[dict], facteur: float) -> bool:
    """Manche evasee : le bas est elargi `facteur` fois, a partir du dessous de
    bras ; la tete de manche (montee a l'emmanchure) ne change pas."""
    manche = next((p for p in pieces if p.nom == "Manche"), None)
    if manche is None:
        return False
    # tete de manche : cousue a une autre piece (le dessous de bras, lui, joint la manche a elle-meme)
    montees = {c["lettre"] for c in coutures if c.get("manche") and c["piece_1"] != c["piece_2"]}
    tete = [a for a in manche.aretes if a.lettre in montees]
    anneau = manche.anneau()
    bas = float(anneau[:, 1].min())
    if not tete:
        return False
    y_bras = min(float(a.pts[:, 1].min()) for a in tete)
    if y_bras - bas < 3:
        return False
    xs = np.concatenate([a.pts[a.pts[:, 1] < y_bras + 0.5][:, 0] for a in tete])
    centre = float((xs.min() + xs.max()) / 2)

    def f(pts):
        t = np.clip((y_bras - pts[:, 1]) / (y_bras - bas), 0.0, 1.0)
        out = pts.copy()
        out[:, 0] = centre + (pts[:, 0] - centre) * (1 + (facteur - 1) * t)
        return out

    deformer(manche, [a for a in manche.aretes if not any(a is t for t in tete)], f)
    recalculer_coutures(pieces, coutures, ("Manche",))
    return True


def cintrer(pieces: list[Piece], coutures: list[dict], niveaux: dict[str, float], tour_vise: float,
            maxi: float = 4.0, poitrines: dict[str, float] | None = None) -> float:
    """Creuse les cotes du devant et du dos a la taille, de la meme valeur, pour
    approcher `tour_vise` ; `niveaux` : hauteur de taille de chaque piece ;
    `poitrines` : hauteur de la ligne de poitrine, que le cintrage ne touche pas.
    Rend la profondeur du cintrage (cm par couture de cote)."""
    paire = [next((p for p in pieces if p.nom == n), None) for n in ("Devant", "Dos")]
    if any(p is None for p in paire):
        return 0.0
    large = sum(largeur_a(p, niveaux[p.nom]) for p in paire)  # demi-vetement
    creux = min(max((large - tour_vise / 2) / 2, 0.0), maxi)
    if creux < 0.3:
        return 0.0
    lettres = {c["lettre"] for c in coutures if {c["piece_1"], c["piece_2"]} == {"Devant", "Dos"}}
    for p in paire:
        anneau = p.anneau()
        pli = next((a for a in p.aretes if a.role == "pli"), None)
        if pli is None:
            return 0.0
        x_pli = float(pli.pts[:, 0].mean())
        cotes = [a for a in p.aretes if a.lettre in lettres and np.ptp(a.pts[:, 1]) > 10]
        if not cotes:
            return 0.0
        y_w = niveaux[p.nom]
        y_haut = max(float(a.pts[:, 1].max()) for a in cotes)  # dessous de bras
        if poitrines and p.nom in poitrines:
            y_haut = min(y_haut, max(poitrines[p.nom] - 0.5, y_w + 4.0))
        y_bas = max(y_w - 28.0, float(anneau[:, 1].min()))

        def f(pts, y_w=y_w, y_haut=y_haut, y_bas=y_bas, x_pli=x_pli):
            y = pts[:, 1]
            t = np.where(y >= y_w, (y_haut - y) / max(y_haut - y_w, 1), (y - y_bas) / max(y_w - y_bas, 1))
            profil = (1 - np.cos(np.clip(t, 0, 1) * math.pi)) / 2
            out = pts.copy()
            out[:, 0] = pts[:, 0] + np.sign(x_pli - pts[:, 0]) * creux * profil
            return out

        deformer(p, cotes, f)
    recalculer_coutures(pieces, coutures, ("Devant", "Dos"))
    return creux


# --- Decoupe horizontale (empiecement) ---------------------------------------


def _tourner(piece: Piece, sens: int) -> Piece:
    """Rotation d'un quart de tour (sens = 1 : (x, y) -> (y, -x))."""
    r = np.array([[0.0, 1.0], [-1.0, 0.0]]) if sens == 1 else np.array([[0.0, -1.0], [1.0, 0.0]])
    f = lambda pts: pts @ r.T  # noqa: E731
    copie = Piece(piece.cle, piece.nom,
                  [Arete(f(a.pts), a.courbe, a.src, a.role, a.lettre) for a in piece.aretes],
                  piece.quantite, piece.consigne,
                  pinces=[{**p, **{k: f(p[k][None, :])[0] for k in ("a", "sommet", "b")}} for p in piece.pinces])
    return copie


def couper_a_hauteur(piece: Piece, y: float) -> tuple[Piece, Piece] | None:
    """Coupe la piece par une horizontale : rend (haut, bas) ou None si la
    coupe n'est pas nette. Le bord cree a un role vide (a lettrer)."""
    t = _tourner(piece, 1)  # x' = y, y' = -x
    morceaux = []
    for cote in (1, -1):
        aretes = _moitie(t, y, cote)
        if aretes is None:
            return None
        coupe = aretes[-1]
        coupe.role = ""
        coupe.marge = 1.0
        p = Piece(piece.cle, piece.nom, aretes, piece.quantite, piece.consigne)
        p.pinces = [d for d in t.pinces if (d["sommet"][0] - y) * cote > 0]
        p = _tourner(p, -1)
        p.coupe = ligne_de_coupe(p, 1.0)
        morceaux.append(p)
    haut, bas = morceaux
    return haut, bas


def arete_de_coupe(piece: Piece, y: float) -> Arete:
    return next(a for a in piece.aretes if np.allclose(a.pts[:, 1], y, atol=1e-3) and a.role != "pli")


def empiecement(pieces: list[Piece], coutures: list[dict], nom: str, profondeur: float,
                fronces: float = 1.0) -> bool:
    """Decoupe la piece `nom` a `profondeur` cm sous son point le plus haut :
    « Empiecement <nom> » + « <nom> » ; le bas peut etre fronce (la largeur
    ajoutee passe a la pliure du milieu)."""
    piece = next((p for p in pieces if p.nom == nom), None)
    if piece is None:
        return False
    y = sommet(piece) - profondeur
    res = couper_a_hauteur(piece, y)
    if res is None:
        return False
    haut, bas = res
    joint_haut, joint_bas = arete_de_coupe(haut, y), arete_de_coupe(bas, y)
    if fronces > 1.001:
        _elargir_au_pli(bas, joint_bas.longueur * (fronces - 1))
        joint_bas_aretes = [a for a in bas.aretes if np.allclose(a.pts[:, 1], y, atol=1e-3) and a.role != "pli"]
    else:
        joint_bas_aretes = [joint_bas]
    haut.nom = f"Empiècement {nom.lower()}"
    haut.cle = piece.cle + "_haut"
    bas.nom = nom
    haut.decalage = piece.decalage
    bas.decalage = piece.decalage + profondeur
    couture(coutures, haut.nom, [joint_haut], bas.nom, joint_bas_aretes, montage=True)
    if fronces > 1.001:
        # assez bas pour ne pas chevaucher la cote ecrite le long de la couture
        pts = np.array([[bas.anneau()[:, 0].min(), y - 2.0], [bas.anneau()[:, 0].max(), y - 2.0]])
        bas.reperes.append((pts, "froncer jusqu'à la longueur de l'empiècement"))
    i = pieces.index(piece)
    pieces[i:i + 1] = [haut, bas]
    return True


def _elargir_au_pli(piece: Piece, ajout: float) -> None:
    i = next((k for k, a in enumerate(piece.aretes) if a.role == "pli"), None)
    if i is None:
        return
    pli = piece.aretes[i]
    p, q = pli.pts[0].copy(), pli.pts[-1].copy()
    d = (q - p) / np.linalg.norm(q - p)
    dehors = np.array([d[1], -d[0]])
    p2, q2 = p + dehors * ajout, q + dehors * ajout
    piece.aretes[i:i + 1] = [droite(p, p2), droite(p2, q2, role="pli"), droite(q2, q)]
    piece.coupe = ligne_de_coupe(piece, 1.0)


def bande_de_devant(piece: Piece, largeur: float, nom: str) -> Piece | None:
    """Parementure droite : la bande de `largeur` cm le long du bord ouvert du
    devant (apres ouverture du pli), a couper dans le meme sens."""
    anneau = piece.anneau()
    cx = anneau[:, 0].max() - largeur
    cote = 1
    # Le bord de devant est le cote qui porte le plus long bord vertical libre.
    verticales = [a for a in piece.aretes if not a.courbe and not a.lettre
                  and abs(a.pts[-1][1] - a.pts[0][1]) > 0.5 * (anneau[:, 1].max() - anneau[:, 1].min())]
    if not verticales:
        return None
    x_bord = float(verticales[0].pts[:, 0].mean())
    if x_bord < anneau[:, 0].mean():
        cx, cote = x_bord + largeur, -1
    else:
        cx = x_bord - largeur
    aretes = _moitie(Piece("x", "x", [Arete(a.pts.copy(), a.courbe, None, "", "") for a in piece.aretes]), cx, cote)
    if aretes is None:
        return None
    aretes[-1].role = ""
    out = piece_depuis(piece.cle + "_parement", nom, aretes, 2, "Couper 2 (+ 2 en entoilage)")
    return out


# --- Pieces rapportees ---------------------------------------------------------


def col_mao(demi_encolure: float, hauteur: float = 4.0, releve: float = 1.2) -> Piece:
    """Col officier (col mao) au pli milieu dos : le bord du bas fait
    exactement la demi-encolure ; il remonte de `releve` vers le devant et le
    coin du devant est arrondi."""
    def bas(longueur_x: float) -> np.ndarray:
        t = np.linspace(0, 1, 40)
        x = t * longueur_x
        y = releve * np.clip((t - 0.45) / 0.55, 0, 1) ** 2
        return np.column_stack([x, y])

    lx = demi_encolure
    for _ in range(30):
        lg = np.linalg.norm(np.diff(bas(lx), axis=0), axis=1).sum()
        lx *= demi_encolure / lg
    b = bas(lx)
    bout = b[-1]
    rayon = min(2.0, hauteur * 0.6)
    pente = math.atan2(b[-1][1] - b[-2][1], b[-1][0] - b[-2][0])
    n = np.array([-math.sin(pente), math.cos(pente)])
    t_dir = np.array([math.cos(pente), math.sin(pente)])
    devant_haut = bout + n * (hauteur - rayon)
    centre = devant_haut - t_dir * rayon
    arc = np.array([centre + rayon * (math.cos(a) * t_dir + math.sin(a) * n) for a in np.linspace(0, math.pi / 2, 12)])
    haut = b + np.array([0.0, hauteur])
    haut = haut[haut[:, 0] < arc[-1][0] - 0.5]
    chemin_haut = np.vstack([arc[-1], haut[::-1]])
    chemin_haut[-1] = [0.0, hauteur]
    aretes = [
        courbe(b),
        droite(bout, devant_haut),
        courbe(arc),
        courbe(chemin_haut),
        droite((0.0, hauteur), (0.0, 0.0), role="pli"),
    ]
    return piece_depuis("col_mao", "Col mao", aretes, 2, "Couper 2 au pli (+ 1 en entoilage)")


def rectangle_nomme(cle: str, nom: str, l: float, h: float, quantite: int, consigne: str) -> Piece:
    return piece_depuis(cle, nom, [droite((0, 0), (l, 0)), droite((l, 0), (l, h)),
                                   droite((l, h), (0, h)), droite((0, h), (0, 0))], quantite, consigne)


def poche_plaquee(cle: str, nom: str, l: float, h: float, quantite: int = 1) -> Piece:
    """Poche plaquee a bas arrondi."""
    r = min(2.5, l / 4)
    t = np.linspace(0, math.pi / 2, 8)
    coin_g = np.column_stack([r - r * np.cos(t), r - r * np.sin(t)])  # (0, r) -> (r, 0)
    coin_d = np.column_stack([l - r + r * np.sin(t), r - r * np.cos(t)])  # (l-r, 0) -> (l, r)
    aretes = [courbe(coin_g), droite((r, 0), (l - r, 0)), courbe(coin_d), droite((l, r), (l, h)),
              droite((l, h), (0, h)), droite((0, h), (0, r))]
    p = piece_depuis(cle, nom, aretes, quantite, f"Couper {quantite}")
    p.reperes.append((np.array([[0.0, h - 2.5], [l, h - 2.5]]), "rabattre le haut"))
    return p


def parementure_encolure(piece: Piece, largeur: float = 5.0, nom: str | None = None) -> Piece | None:
    """Parementure d'encolure d'une piece au pli : la bande de `largeur` cm
    sous le bord d'encolure."""
    from shapely.geometry import LineString

    pli = next((a for a in piece.aretes if a.role == "pli"), None)
    if pli is None:
        return None
    haut = pli.pts[0] if pli.pts[0][1] > pli.pts[-1][1] else pli.pts[-1]
    enc = next((a for a in piece.aretes if a is not pli and (np.allclose(a.pts[0], haut, atol=0.05)
                                                            or np.allclose(a.pts[-1], haut, atol=0.05))), None)
    if enc is None:
        return None
    bande = LineString(enc.pts).buffer(largeur, cap_style=1).intersection(piece.polygone())
    if bande.geom_type != "Polygon":
        bande = max(bande.geoms, key=lambda g: g.area)
    bande = bande.simplify(0.05)
    anneau = np.asarray(bande.exterior.coords)[:-1]
    if bande.exterior.is_ccw is False:
        anneau = anneau[::-1]
    x_pli = float(pli.pts[:, 0].mean())
    aretes = []
    for i in range(len(anneau)):
        a, b = anneau[i], anneau[(i + 1) % len(anneau)]
        role = "pli" if abs(a[0] - x_pli) < 0.05 and abs(b[0] - x_pli) < 0.05 else ""
        aretes.append(droite(a, b, role=role))
    aretes = _fusionner(aretes)
    return piece_depuis(piece.cle + "_enc", nom or f"Parementure {piece.nom.lower()}", aretes, 1,
                        "Couper 1 au pli (+ entoilage)")


def _fusionner(aretes: list[Arete]) -> list[Arete]:
    """Regroupe les petits segments en bords : une nouvelle arete a chaque angle
    net ou changement de role."""
    k = 0
    n = len(aretes)
    def angle(a, b):
        u, v = a.pts[-1] - a.pts[0], b.pts[-1] - b.pts[0]
        c = float(u @ v) / ((np.linalg.norm(u) * np.linalg.norm(v)) or 1)
        return math.degrees(math.acos(max(-1, min(1, c))))
    for i in range(n):
        if aretes[i - 1].role != aretes[i].role or angle(aretes[i - 1], aretes[i]) > 30:
            k = i
            break
    aretes = aretes[k:] + aretes[:k]
    groupes = [[aretes[0]]]
    for a in aretes[1:]:
        prec = groupes[-1][-1]
        if a.role == prec.role and angle(prec, a) <= 30:
            groupes[-1].append(a)
        else:
            groupes.append([a])
    out = []
    for g in groupes:
        pts = np.vstack([g[0].pts] + [x.pts[1:] for x in g[1:]])
        out.append(Arete(pts, len(g) > 2 and g[0].role == "", None, g[0].role))
    return out


# --- Boubou femme (coupe en panneaux) -----------------------------------------


def _quart(a: float, b: float, n: int = 24) -> np.ndarray:
    """Quart d'ellipse d'encolure : du milieu (0, -b) au point de cou (a, 0)."""
    t = np.linspace(0, math.pi / 2, n)
    return np.column_stack([a * np.sin(t), -b * np.cos(t)])


def boubou_femme(m: dict, corps: dict, style: dict) -> tuple[list[Piece], list[dict], list[str]]:
    """Boubou / bubu : devant et dos au pli, d'une piece avec la « manche » ;
    couture d'epaule jusqu'au bout du bras, piqure de cote tracee a
    l'interieur du panneau, ouverture pour la main."""
    largeur_ep = corps["shoulder_w"]
    cou = corps["neck_w"] / 0.52
    bras = corps["arm_length"]
    fraction = {"courtes": 0.25, "coude": 0.5, "trois_quarts": 0.75, "longues": 1.0}.get(style.get("manches"), 0.5)
    biceps = m.get("tour_biceps") or 0.31 * float(m.get("tour_poitrine") or corps["bust"])
    poitrine = float(m.get("tour_poitrine") or corps["bust"])
    taille = float(m.get("tour_taille") or corps["waist"])
    bassin = float(m.get("tour_bassin") or corps["hips"])
    # Piqure du corps : quart du tour + 3 cm (methode Pretty Iro), plus selon l'ampleur.
    marge = {"peu": 3.0, "moyenne": 6.0, "forte": 10.0}.get(style.get("ampleur"), 6.0)
    evasement = {"peu": 5.0, "moyenne": 10.0, "forte": 15.0}.get(style.get("ampleur"), 10.0)
    x_p, x_t, x_b = poitrine / 4 + marge, max(taille / 4 + marge, poitrine / 4 + marge - 6.0), bassin / 4 + marge
    W = max(largeur_ep / 2 + fraction * bras, max(x_p, x_b) + evasement + 4.0)
    L = float(style.get("longueur_cm") or 135)
    descente = 3.0  # pente d'epaule douce sur toute la largeur
    demi_enc = cou / 6 + 2.0
    ouverture = max(biceps / 2 + 8.0, 22.0)  # hauteur ouverte au bout du panneau

    encolure = style.get("encolure", "ronde")
    prof_devant = {"ronde": cou / 6 + 3.0, "v": 18.0, "carree": cou / 6 + 4.0, "bateau": 6.0}[encolure]
    largeur_enc = demi_enc + (3.0 if encolure == "bateau" else 0.0)
    pieces, coutures, remarques = [], [], []
    bords = {}
    for cle, nom, prof in (("boubou_f", "Devant", prof_devant), ("boubou_b", "Dos", 2.5)):
        enc_y = L
        if encolure == "v" and nom == "Devant":
            pts = np.array([[largeur_enc, enc_y], [0.0, enc_y - prof]])
            enc = Arete(pts, False)
        elif encolure == "carree" and nom == "Devant":
            enc = Arete(np.array([[largeur_enc, enc_y], [largeur_enc, enc_y - prof], [0.0, enc_y - prof]]), False)
        else:
            q = _quart(largeur_enc, prof)
            enc = courbe((q + [0.0, enc_y])[::-1])
        y_bout = L - descente
        aretes = [
            droite((0.0, 0.0), (W, 0.0)),  # ourlet
            droite((W, 0.0), (W, y_bout - ouverture)),  # bord exterieur cousu
            droite((W, y_bout - ouverture), (W, y_bout), role="ourlet_manche"),  # ouverture de la main : ourlet de manche
            droite((W, y_bout), (largeur_enc, L)),  # epaule + dessus de bras
            enc,
            droite((0.0, L - prof), (0.0, 0.0), role="pli"),
        ]
        piece = piece_depuis(cle, nom, aretes, 1, "Couper 1 au pli")
        # Piqure de cote : du bout du bras au dessous de bras, puis le corps.
        y_bras = L - min(max(poitrine / 4 + 3.0, biceps / 2 + 10.0), 31.0)  # dessous de bras
        y_taille = L - corps["waist_line"] - 1.0
        y_bassin = y_taille - corps["hips_line"]
        piqure = np.array([[W, L - descente - ouverture], [x_p + 3.0, y_bras - 1.0], [x_p, y_bras - 5.0],
                           [x_t, y_taille], [x_b, y_bassin], [x_b + evasement, 0.0]])
        piece.reperes.append((piqure, "piqûre de côté (ne pas couper)"))
        for yy, texte in ((y_bras - 5.0, "ligne de poitrine"), (y_taille, "ligne de taille"),
                          (y_bassin, "ligne de bassin")):
            if yy > 5:
                piece.reperes.append((np.array([[0.0, yy], [{"ligne de poitrine": x_p, "ligne de taille": x_t,
                                                             "ligne de bassin": x_b}[texte], yy]]), texte))
        bords[nom] = aretes
        pieces.append(piece)
    d, b = bords["Devant"], bords["Dos"]
    couture(coutures, "Devant", [d[3]], "Dos", [b[3]])
    couture(coutures, "Devant", [d[1]], "Dos", [b[1]])
    for p in list(pieces):
        par = parementure_encolure(p, 5.0)
        if par is not None:
            pieces.append(par)
    remarques.append(
        f"Panneaux de {_fmt(2 * W)} cm de large : coudre les épaules du cou au bout du bras, puis les bords "
        f"extérieurs en laissant {_fmt(ouverture)} cm ouverts en haut pour la main."
    )
    remarques.append(
        "Piqûre de côté : tracer la ligne sur les deux épaisseurs et piquer ; elle donne la ligne du corps, "
        "le tissu au-delà retombe en drapé. Laisser 25 cm de fente en bas si la longueur gêne la marche."
    )
    if 2 * W > 112:
        remarques.append(f"Laize : le panneau au pli fait {_fmt(2 * W)} cm de large ; sur un pagne de 115 cm, "
                         "couper le panneau dans la longueur du tissu ou ajouter une couture au bout du bras.")
    return pieces, coutures, remarques


def _fmt(v: float) -> str:
    return f"{round(float(v), 1):g}".replace(".", ",")


# --- Robe sirene a decoupes (les) ---------------------------------------------


def _pchip(ys: np.ndarray, vs: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Interpolation cubique monotone (Fritsch-Carlson), ys croissants."""
    h = np.diff(ys)
    d = np.diff(vs) / h
    m = np.zeros_like(vs)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(vs) - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    out = np.empty_like(y)
    for k, v in enumerate(y):
        i = int(np.clip(np.searchsorted(ys, v) - 1, 0, len(h) - 1))
        t = (v - ys[i]) / h[i]
        out[k] = ((2 * t ** 3 - 3 * t ** 2 + 1) * vs[i] + (t ** 3 - 2 * t ** 2 + t) * h[i] * m[i]
                  + (-2 * t ** 3 + 3 * t ** 2) * vs[i + 1] + (t ** 3 - t ** 2) * h[i] * m[i + 1])
    return out


def niveaux_sirene(m: dict, corps: dict, longueur: float, aisance: float, volant: float) -> dict:
    """Hauteurs (cm au-dessus de l'ourlet) et tours de la robe sirene a chaque
    niveau."""
    poitrine = float(m.get("tour_poitrine") or corps["bust"])
    taille = float(m.get("tour_taille") or corps["waist"])
    bassin = float(m.get("tour_bassin") or corps["hips"])
    dessus = float(m.get("tour_dessus_poitrine") or 0.91 * poitrine)
    dessous = float(m.get("tour_dessous_poitrine") or 0.84 * poitrine)
    h_poitrine = float(m.get("hauteur_poitrine") or corps["bust_line"])
    devant = float(m.get("longueur_devant") or corps["waist_over_bust_line"] - 5.4)
    h_dessus = float(m.get("hauteur_dessus_poitrine") or 9.0)
    h_dessous = float(m.get("hauteur_dessous_poitrine") or 6.0)
    h_bassin = float(m.get("hauteur_bassin") or corps["hips_line"])
    fessier = float(m.get("hauteur_fessier") or h_bassin + 12.0)
    cuisse = float(m.get("tour_cuisse") or bassin * 0.5)
    jupe = float(m.get("longueur_jupe") or 36.0)

    sur_taille = max(min(devant + 5.4 - h_poitrine, 16.0), h_dessous + 3.0)  # taille -> pointe
    genou = h_bassin + jupe  # sous la taille
    depart = min(max(fessier + 0.55 * (genou - fessier), fessier + 6.0), genou)
    depart = min(depart, longueur - 20.0)
    tour_depart = max(1.86 * cuisse, 0.86 * bassin) + aisance
    H = {  # hauteur au-dessus de l'ourlet
        "dessus": longueur + sur_taille + h_dessus,
        "poitrine": longueur + sur_taille,
        "dessous": longueur + sur_taille - h_dessous,
        "taille": longueur,
        "bassin": longueur - h_bassin,
        "depart": longueur - depart,
        "ourlet": 0.0,
    }
    T = {
        "dessus": dessus + 0.0,
        "poitrine": poitrine + aisance,
        "dessous": dessous + aisance,
        "taille": taille + aisance,
        "bassin": bassin + aisance + 1.0,
        "depart": tour_depart,
        "ourlet": tour_depart * volant,
    }
    return {"hauteur": H, "tour": T}


def robe_sirene(m: dict, corps: dict, style: dict, aisance: float) -> tuple[list[Piece], list[dict], list[str], dict]:
    """Robe bustier sirene en decoupes princesse : milieu devant, cote devant,
    cote dos, milieu dos. Chaque couture a la meme forme sur ses deux pieces :
    les longueurs s'assemblent exactement."""
    longueur = float(style.get("longueur_cm") or 100.0)  # taille -> ourlet
    volant = {"peu": 1.45, "moyenne": 1.8, "forte": 2.3}.get(style.get("ampleur"), 1.8)
    niv = niveaux_sirene(m, corps, longueur, aisance, volant)
    H, T = niv["hauteur"], niv["tour"]
    ecart = float(m.get("ecart_poitrine") or corps["bust_points"])
    ordre = ["ourlet", "depart", "bassin", "taille", "dessous", "poitrine", "dessus"]
    ys = np.array([H[k] for k in ordre])
    tour = np.array([T[k] for k in ordre])
    avance = {"ourlet": 0.0, "depart": 0.0, "bassin": -1.0, "taille": 0.0, "dessous": 0.8,
              "poitrine": 1.5, "dessus": 0.8}  # devant plus large (+) ou dos plus large (-)
    dev = np.array([avance[k] for k in ordre])
    # Largeur du milieu devant (de la pliure a la decoupe), qui passe par la pointe.
    f_depart = T["depart"] / 4 * 0.42
    cf = np.array([f_depart, f_depart, ecart / 2 + 0.3, ecart / 2 - 1.0, ecart / 2 - 0.4, ecart / 2, ecart / 2 - 0.4])
    # Sous le depart, les largeurs sont constantes : le volant vient de `g`.
    tour = tour.copy()
    tour[0] = tour[1]

    y = np.unique(np.concatenate([np.linspace(0, H["dessus"], 140), ys]))
    quart = _pchip(ys, tour / 4, y)
    d = _pchip(ys, dev, y)
    # Galbe de la poitrine : ce que le tour a de plus qu'une ligne droite entre
    # dessous et dessus de poitrine. Il passe dans la decoupe (3/4 devant, 1/4
    # dos) et non dans la couture de cote, qui reste reguliere.
    entre = (y > H["dessous"]) & (y < H["dessus"])
    droit = np.interp(y, [H["dessous"], H["dessus"]], [T["dessous"] / 4, T["dessus"] / 4])
    galbe = np.where(entre, np.maximum(quart - droit, 0.0), 0.0)
    base_q = quart - galbe
    F = base_q + d / 2 + 1.5 * galbe  # demi-devant (au pli)
    B = base_q - d / 2 + 0.5 * galbe  # demi-dos
    xf_base = _pchip(ys, cf, y)
    xf = xf_base + 0.75 * galbe  # decoupe devant
    # decoupe dos : le cote dos et le cote devant ont la meme couture de cote
    xb = xf_base - d / 2 + 0.5 + 0.25 * galbe
    # Evasement sous le depart, reparti sur les 7 bords de couture du demi-vetement.
    g_fin = (T["ourlet"] - T["depart"]) / 2 / 7
    s = np.clip((H["depart"] - y) / max(H["depart"], 1.0), 0, 1)
    g = g_fin * s ** 1.35

    def arete(x, yy, monte=True, **kw):
        pts = np.column_stack([x, yy])
        return courbe(pts if monte else pts[::-1], **kw)

    haut = H["dessus"]
    coutures: list[dict] = []
    pieces: list[Piece] = []

    def milieu(cle, nom, x, quantite, consigne, couture_milieu):
        bord = x + g
        gauche = -g if couture_milieu else np.zeros(len(y))
        aretes = [droite((gauche[0], 0.0), (bord[0], 0.0)), arete(bord, y),
                  droite((bord[-1], haut), (0.0, haut))]
        aretes.append(arete(gauche, y, monte=False) if couture_milieu else droite((0.0, haut), (0.0, 0.0), role="pli"))
        return piece_depuis(cle, nom, aretes, quantite, consigne)

    def cote(cle, nom, x, demi):
        interieur = -(x - x[-1]) - g  # miroir de la decoupe : meme longueur
        largeur = demi - x
        exterieur = interieur + largeur + 2 * g
        aretes = [
            droite((interieur[0], 0.0), (exterieur[0], 0.0)),
            arete(exterieur, y),
            droite((exterieur[-1], haut), (interieur[-1], haut)),
            arete(interieur, y, monte=False),
        ]
        return piece_depuis(cle, nom, aretes, 2, "Couper 2 (en vis-à-vis)")

    mdev = milieu("sir_mdev", "Milieu devant", xf, 1, "Couper 1 au pli", False)
    cdev = cote("sir_cdev", "Côté devant", xf, F)
    cdos = cote("sir_cdos", "Côté dos", xb, B)
    mdos = milieu("sir_mdos", "Milieu dos", xb, 2, "Couper 2 (en vis-à-vis), fermeture au milieu", True)
    couture(coutures, "Milieu devant", [mdev.aretes[1]], "Côté devant", [cdev.aretes[3]])
    couture(coutures, "Côté devant", [cdev.aretes[1]], "Côté dos", [cdos.aretes[1]])
    couture(coutures, "Côté dos", [cdos.aretes[3]], "Milieu dos", [mdos.aretes[1]])
    couture(coutures, "Milieu dos", [mdos.aretes[3]], "Milieu dos", [mdos.aretes[3]])
    from shapely.geometry import LineString

    pieces = [mdev, cdev, cdos, mdos]
    for p in pieces:
        anneau = p.anneau()
        for niveau in ("poitrine", "taille", "bassin", "depart"):
            yy = H[niveau]
            inter = LineString([(anneau[:, 0].min() - 2, yy), (anneau[:, 0].max() + 2, yy)]).intersection(p.polygone())
            if inter.geom_type == "LineString" and not inter.is_empty:
                p.reperes.append((np.asarray(inter.coords),
                                  "départ du volant" if niveau == "depart" else f"ligne de {niveau}"))
    remarques = [
        "Bustier : doubler tout le haut jusqu'aux hanches, entoiler le bord supérieur et poser des baleines "
        "sur les découpes et les côtés pour qu'il tienne sans bretelles (ou ajouter des bretelles).",
        "Fermeture : fermeture éclair invisible au milieu dos, du haut jusqu'au départ du volant.",
        f"Volant : tour à l'ourlet {_fmt(T['ourlet'])} cm ; égaliser l'ourlet à l'essayage (biais).",
        "Essayage en toile obligatoire avant de couper le tissu : un bustier se règle sur la personne.",
    ]
    return pieces, coutures, remarques, niv
