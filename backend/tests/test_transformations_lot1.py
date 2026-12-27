"""Tests des transformations (lot 1 et suivants) : contours valides, coutures qui s'assemblent, coutures de la base
inchangees, pieces ajoutees presentes, refus clairs.

Le calcul de la base (GarmentCode) est long : l'etat d'un patron de base est range dans un cache (pickle) et
chaque transformation est ensuite rejouee avec `moteur.generer_depuis`.

Usage (depuis backend/) :
    python -m tests.test_transformations_lot1                 # 4 corps (poches)
    python -m tests.test_transformations_lot1 poche_plaquee   # une transformation
    ... --images dossier   # ecrit l'image avant/apres du 1er corps
"""
import copy
import json
import pickle
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from shapely.geometry import Polygon  # noqa: E402

from app.services import patrons  # noqa: E402
from app.services.patrons import moteur  # noqa: E402
from app.services.patrons import catalogue as cat  # noqa: E402
from tests.test_patrons_justesse import CORPS, echantillon  # noqa: E402

CACHE = Path(__file__).resolve().parents[3] / "_tmp" / "M2" / "etats"


def corps_par_id(i: str) -> dict:
    return next(c for c in CORPS if c["id"] == i)


def etat_de(base_id: str, corps: dict) -> dict:
    """Etat de la base avant `terminer` (pickle en cache)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{base_id}__{corps['id']}.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    etat: dict = {}
    patrons.generer(base_id, corps["mesures"], None, _etat=etat)
    f.write_bytes(pickle.dumps(etat))
    return etat


def lettres(p) -> dict:
    out: dict = {}
    for x in p.pieces:
        for a in x.aretes:
            if a.lettre:
                out[a.lettre] = out.get(a.lettre, 0.0) + a.longueur
    return out


def fautes_de(avant, apres, tolerance: float = 0.6, nouvelles_pieces: tuple = (), sauf_lettres: tuple = ()) -> list[str]:
    fautes = []
    for x in apres.pieces:
        poly = x.polygone()
        if not poly.is_valid:
            fautes.append(f"{x.nom} : contour de couture qui se recoupe")
            continue
        coupe = Polygon(x.coupe)
        if not coupe.is_valid:
            fautes.append(f"{x.nom} : ligne de coupe qui se recoupe")
        elif poly.difference(coupe.buffer(0.05)).area > 0.5:
            fautes.append(f"{x.nom} : la coupe ne contient pas la couture")
        if poly.area < 1.0:
            fautes.append(f"{x.nom} : piece vide")
        for a in x.aretes:
            if a.role != "pli" and a.marge <= 0:
                fautes.append(f"{x.nom} : bord sans valeur de couture")
    noms = [x.nom for x in apres.pieces]
    for n in nouvelles_pieces:
        if n not in noms:
            fautes.append(f"piece attendue absente : {n}")
    # coutures de la base : meme longueur totale par lettre (hors lettres que la transformation modifie voulument)
    la, lb = lettres(avant), lettres(apres)
    manche_l = {c["lettre"] for c in avant.coutures if c.get("manche")} if "manche" in sauf_lettres else set()
    for k in manche_l:
        la.pop(k, None)
    for k, v in la.items():
        if "**" in sauf_lettres:
            continue
        if "*" in sauf_lettres:
            if lb.get(k, 0.0) > v + tolerance:
                fautes.append(f"couture {k} : plus longue apres ({v:.1f} -> {lb.get(k, 0.0):.1f} cm)")
            continue
        if k in sauf_lettres:
            continue
        if abs(lb.get(k, 0.0) - v) > tolerance:
            fautes.append(f"couture {k} : {v:.1f} cm avant, {lb.get(k, 0.0):.1f} cm apres")
    # coutures declarees : les deux cotes s'assemblent (les lettres nouvelles, a 0,5 cm)
    for c in apres.coutures:
        if c["lettre"] in la or c["lettre"] in manche_l or c.get("froncee"):
            continue
        if abs(c["longueur_1"] - c["longueur_2"]) > 0.6:
            fautes.append(f"nouvelle couture {c['lettre']} : {c['piece_1']} {c['longueur_1']} / {c['piece_2']} {c['longueur_2']}")
    return fautes


POSEES = ("Poche plaquée", "Poche poitrine")      # cousues a plat sur un repere : pas de bord a coudre
SENS_POIGNET_RETIRE = ("evasee", "papillon", "cloche", "volant", "poignet_fronce")


def _longueur_par_noms(p, noms: list[str], lettre: str) -> float:
    return sum(a.longueur for x in p.pieces if x.nom in noms for a in x.aretes if a.lettre == lettre)


def fautes_assemblage(avant, apres, demandes: list) -> list[str]:
    """Regles communes : tout ce qui se coud sur un bord modifie est ajuste ou retire ; une piece ajoutee a un bord ou se
    coudre ; une poche forme un sac ferme ; la ceinture fait le tour de taille des pieces transformees.
    Question posee a chaque image : « un tailleur peut-il monter ce vetement avec ces seules pieces ? »"""
    fautes = []
    noms_avant = {x.nom for x in avant.pieces}
    en_couture = set()
    for c in apres.coutures:
        en_couture.update(c["piece_1"].split(" + "))
        en_couture.update(c["piece_2"].split(" + "))
    for x in apres.pieces:
        if x.nom not in noms_avant and x.nom not in en_couture and x.nom not in POSEES:
            fautes.append(f"{x.nom} : piece ajoutee sans bord a coudre (aucune couture ne la cite)")
        if x.nom.startswith(("Sac", "Côté devant de poche")) and x.nom not in noms_avant:
            libres = [a for a in x.aretes if not a.lettre and a.role not in ("pli",)]
            if libres:
                fautes.append(f"{x.nom} : {len(libres)} bord(s) sans couture, le sac ne se ferme pas")
    # une lettre doit se trouver sur au moins deux bords (sinon le bord n'a rien en face)
    def seules(p):
        n: dict = {}
        for x in p.pieces:
            for a in x.aretes:
                if a.lettre:
                    n[a.lettre] = n.get(a.lettre, 0) + max(x.quantite, 1)
        return {k for k, v in n.items() if v < 2}
    for k in sorted(seules(apres) - seules(avant)):
        fautes.append(f"couture {k} : un seul bord porte cette lettre")
    # chaque couture : ecart entre les deux cotes, mesure sur les bords, pas plus grand qu'avant
    par_avant = {c["lettre"]: c for c in avant.coutures}
    for c in apres.coutures:
        if c.get("froncee") or c["piece_1"] == c["piece_2"]:
            continue
        if c.get("manche") and c["lettre"] in par_avant:
            continue
        e1 = _longueur_par_noms(apres, c["piece_1"].split(" + "), c["lettre"])
        e2 = _longueur_par_noms(apres, c["piece_2"].split(" + "), c["lettre"])
        e0 = 0.0
        if c["lettre"] in par_avant:
            o = par_avant[c["lettre"]]
            e0 = _longueur_par_noms(avant, o["piece_1"].split(" + "), c["lettre"]) - _longueur_par_noms(avant, o["piece_2"].split(" + "), c["lettre"])
        if abs((e1 - e2) - e0) > 0.6:
            fautes.append(f"couture {c['lettre']} ({c['piece_1']} / {c['piece_2']}) : {e1:.1f} cm d'un cote, {e2:.1f} cm de l'autre")
    # controles : ce qui etait ok l'est toujours (tour de taille, couture de taille, contours...)
    ok_avant = {c["controle"] for c in avant.controles if c["statut"] == "ok" and not c["controle"].startswith("couture ")}
    for c in apres.controles:
        if c["controle"] in ok_avant and c["statut"] != "ok":
            fautes.append(f"controle « {c['controle']} » : {c['statut']} apres ({c['detail']})")
    # poignets : ni double poignet, ni poignet orphelin, ni consigne de poignet sans poignet
    poignets = sorted({x.nom for x in apres.pieces if x.nom.startswith("Poignet")})
    if len(poignets) > 1:
        fautes.append(f"deux poignets : {', '.join(poignets)}")
    if not poignets and any(t.startswith("Poignet :") for t in apres.remarques):
        fautes.append("consigne de poignet alors qu'il n'y a plus de poignet")
    for d in demandes:
        if d.get("id") != "manche" or "Poignet" not in noms_avant:
            continue
        if d.get("variante") in SENS_POIGNET_RETIRE and "Poignet" in poignets:
            fautes.append(f"manche {d['variante']} : le poignet de la base n'est pas retire")
        if d.get("variante") in ("ballon", "bouffante_bas") and "Poignet" in poignets and "Poignet" not in en_couture:
            fautes.append(f"manche {d['variante']} : le poignet n'est pas cousu au bas de la manche")
    return fautes


def profondeur_creux(poly) -> float:
    """Plus grand creux du contour : distance maximale entre le contour et son enveloppe convexe."""
    from shapely.geometry import Point
    hull = poly.convex_hull
    poches = hull.difference(poly)
    prof = 0.0
    for g in getattr(poches, "geoms", [poches]):
        if g.is_empty or g.area < 0.05:
            continue
        prof = max(prof, max(hull.exterior.distance(Point(q)) for q in g.exterior.coords))
    return prof


def angles_rentrants(poly, seuil_deg: float = 25.0, fenetre_cm: float = 1.2) -> int:
    """Nombre de coins rentrants (le contour tourne du mauvais cote d'au moins `seuil_deg` sur `fenetre_cm`)."""
    import math
    pts = np.asarray(poly.exterior.coords)[:-1]
    if not poly.exterior.is_ccw:
        pts = pts[::-1]
    n = len(pts)
    seg = np.linalg.norm(np.roll(pts, -1, axis=0) - pts, axis=1)
    nb, dernier = 0, -10
    for i in range(n):
        # point a ~fenetre_cm avant et apres, le long du contour
        def decaler(sens):
            j, d = i, 0.0
            while d < fenetre_cm:
                j2 = (j + sens) % n
                d += float(np.linalg.norm(pts[j2] - pts[j]))
                j = j2
                if j == i:
                    break
            return pts[j]
        a, b = decaler(-1), decaler(+1)
        u, v = pts[i] - a, b - pts[i]
        if np.linalg.norm(u) < 1e-6 or np.linalg.norm(v) < 1e-6:
            continue
        ang = math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], u @ v))
        if ang < -seuil_deg and i - dernier > 3:
            nb += 1
            dernier = i
    return nb


def coins_rentrants_brusques(poly, seuil_deg: float = 30.0) -> int:
    """Coins rentrants brusques : un seul sommet ou le contour tourne du mauvais cote de plus de `seuil_deg`."""
    import math
    pts = np.asarray(poly.exterior.coords)[:-1]
    if not poly.exterior.is_ccw:
        pts = pts[::-1]
    n = len(pts)
    nb = 0
    for i in range(n):
        p, a, b = pts[i], pts[(i - 1) % n], pts[(i + 1) % n]
        u, v = p - a, b - p
        if np.linalg.norm(u) < 1e-6 or np.linalg.norm(v) < 1e-6:
            continue
        ang = math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], float(u @ v)))
        if ang < -seuil_deg:
            nb += 1
    return nb


def fautes_creux(avant, apres, marge_cm: float = 0.5, demandes: list | None = None) -> list[str]:
    """Une piece modifiee ne doit pas gagner de creux ni de coin rentrant (encoche, bourrelet).
    Exception documentee : le bas d'une manche cloche ou papillon est concave par construction (le dessous de bras
    s'evase en courbe), la regle de profondeur n'y est pas appliquee ; la regle des coins rentrants, si.
    Seconde exception : la pince de poitrine ouverte dans l'emmanchure (l'ouverture de la pince coupe la courbe rentrante
    de l'emmanchure : un coin rentrant de l'angle de la pince est le dessin meme de la pince)."""
    fautes = []
    pince = any(d.get("id") == "pince_poitrine" and d.get("variante") == "emmanchure" for d in (demandes or []))
    # Pince de poitrine ouverte a l'encolure : l'ouverture coupe une courbe, ce qui donne UN coin rentrant en plus (le bout de
    # la pince). Un seul est admis sur le devant ; le test de profondeur reste appliquee, et la pince est controlee par fautes_pince.
    pince_encolure = any(d.get("id") == "pince_poitrine" and d.get("variante") == "encolure" for d in (demandes or []))
    cloche = any(d.get("id") == "manche" and d.get("variante") in ("cloche", "papillon") for d in (demandes or []))
    # Manche kimono : la manche et le corsage sont une seule piece en L ; le creux sous le bras (entre le dessous de
    # manche et le cote du corsage) existe par construction. La regle de profondeur n'est pas appliquee a Devant/Dos ;
    # la regle des coins rentrants est remplacee par : aucun coin rentrant BRUSQUE (virage > 30 deg sur un seul sommet),
    # ce qui verifie que le dessous de bras est arrondi.
    kimono = any(d.get("id") == "manche_kimono" for d in (demandes or []))
    par_nom = {x.nom: x for x in avant.pieces}
    for x in apres.pieces:
        o = par_nom.get(x.nom)
        if o is None:
            continue
        pa, pb = o.polygone(), x.polygone()
        if not pb.is_valid or not pa.is_valid:
            continue
        da, db = profondeur_creux(pa), profondeur_creux(pb)
        if pince and x.nom == "Devant":
            continue
        if kimono and x.nom in ("Devant", "Dos"):
            # les encoches de taille de la base (corps a poitrine tres basse) restent comptees telles quelles :
            # on exige seulement qu'il n'y ait pas de coin rentrant brusque de PLUS qu'avant la transformation.
            if coins_rentrants_brusques(pb) > coins_rentrants_brusques(pa):
                fautes.append(f"{x.nom} : coin rentrant brusque en plus (aisselle non arrondie)")
            continue
        if db > da + marge_cm and not (cloche and x.nom.startswith("Manche")):
            fautes.append(f"{x.nom} : creux de {db:.1f} cm au lieu de {da:.1f} cm")
        ra, rb = angles_rentrants(pa), angles_rentrants(pb)
        if rb > ra + (1 if (pince_encolure and x.nom == "Devant") else 0):
            fautes.append(f"{x.nom} : {rb} coin(s) rentrant(s) au lieu de {ra}")
    return fautes


MOTS_RETRAIT = ("retir", "réunie", "reunie", "remplac", "supprim")


def fautes_pieces_perdues(avant, apres) -> list[str]:
    """Une piece de la base ne disparait pas en silence : si elle est absente apres la transformation, une remarque du
    patron doit la nommer et dire qu'elle est retiree, reunie ou remplacee (declaration explicite)."""
    noms_apres = {x.nom for x in apres.pieces}
    fautes = []
    for x in avant.pieces:
        if x.nom in noms_apres:
            continue
        declare = any(x.nom.lower() in t.lower() and any(m in t.lower() for m in MOTS_RETRAIT) for t in apres.remarques)
        if not declare:
            fautes.append(f"piece de la base disparue sans declaration : {x.nom}")
    return fautes


def essayer(base_id: str, corps: dict, demandes: list, **kw):
    etat = etat_de(base_id, corps)
    avant = moteur.generer_depuis(etat, None)
    apres = moteur.generer_depuis(etat, demandes)
    return (avant, apres, fautes_de(avant, apres, **kw) + fautes_assemblage(avant, apres, demandes) + fautes_creux(avant, apres, demandes=demandes)
            + fautes_pieces_perdues(avant, apres))


def _darts(p):
    x = next((q for q in p.pieces if q.nom == "Devant"), None)
    return [] if x is None else x.pinces


def angle_pince(d) -> float:
    import math
    u, v = np.asarray(d["a"]) - np.asarray(d["sommet"]), np.asarray(d["b"]) - np.asarray(d["sommet"])
    return math.degrees(math.acos(float(u @ v) / (np.linalg.norm(u) * np.linalg.norm(v))))


def fautes_pince(avant, apres) -> list[str]:
    """La pince de poitrine garde son angle (donc sa quantite de tissu) et le nombre de pinces ne change pas."""
    da = [d for d in _darts(avant) if abs((d["b"] - d["a"])[1]) > abs((d["b"] - d["a"])[0])]
    if not da:
        return ["pas de pince de poitrine avant"]
    a0 = angle_pince(da[0])
    angles = [angle_pince(d) for d in _darts(apres)]
    fautes = []
    if len(angles) != len(_darts(avant)):
        fautes.append(f"nombre de pinces {len(_darts(avant))} -> {len(angles)}")
    if not any(abs(x - a0) <= 1.0 for x in angles):
        fautes.append(f"angle de la pince de poitrine {a0:.1f} degres : apres {', '.join(f'{x:.1f}' for x in angles)}")
    return fautes


def longueur_encolure(p) -> float:
    """Encolure totale : bords libres courbes du devant, du dos (et de l'empiecement du dos) et des pieces de manche raglan."""
    tot = 0.0
    for x in p.pieces:
        if x.nom not in ("Devant", "Dos", "Empiècement dos") and not x.nom.startswith("Manche raglan"):
            continue
        for a in x.aretes:
            if a.lettre or a.role in ("pli", "corde") or not a.courbe or "ourlet" in a.nom_bord:
                continue
            tot += a.longueur
    return tot


def fautes_raglan(avant, apres) -> list[str]:
    """Manche raglan : couture raglan de meme longueur sur le corps et sur la manche (ecart < 0,2 cm), devant et dos ;
    encolure totale inchangee (0,3 cm) ; les deux coutures raglan existent."""
    fautes = []
    avant_l = {c["lettre"] for c in avant.coutures}
    def noms(c):
        return c["piece_1"].split(" + ") + c["piece_2"].split(" + ")
    neuves = [c for c in apres.coutures if c["lettre"] not in avant_l and {"Devant", "Dos"} & set(noms(c))
              and any(n.startswith("Manche raglan") for n in noms(c))]
    if {n for c in neuves for n in noms(c) if n in ("Devant", "Dos")} != {"Devant", "Dos"}:
        fautes.append("coutures raglan devant et dos : il en manque")
    for c in neuves:
        l1 = _longueur_par_noms(apres, c["piece_1"].split(" + "), c["lettre"])
        l2 = _longueur_par_noms(apres, c["piece_2"].split(" + "), c["lettre"])
        if abs(l1 - l2) >= 0.2:
            fautes.append(f"couture raglan {c['lettre']} ({c['piece_1']} / {c['piece_2']}) : {l1:.2f} cm / {l2:.2f} cm")
    d = longueur_encolure(apres) - longueur_encolure(avant)
    if abs(d) > 0.3:
        fautes.append(f"encolure totale : {longueur_encolure(avant):.1f} cm avant, {longueur_encolure(apres):.1f} cm apres")
    return fautes


def pieces_ajoutees(avant, apres) -> list[str]:
    a = {x.nom for x in avant.pieces}
    return [x.nom for x in apres.pieces if x.nom not in a]


# Cas du lot 1 (poches) : (base, demande, pieces attendues, lettres modifiees voulues)
CAS_POCHES = [
    ("jupe_droite", {"id": "poche_plaquee", "variante": "hanche"}, ("Poche plaquée",)),
    ("jupe_droite", {"id": "poche_plaquee", "variante": "dos"}, ("Poche plaquée",)),
    ("pantalon_femme", {"id": "poche_plaquee", "variante": "hanche"}, ("Poche plaquée",)),
    ("kaba_simple", {"id": "poche_plaquee", "variante": "hanche"}, ("Poche plaquée",)),
    ("jupe_droite", {"id": "poche_cote"}, ("Sac de poche de côté devant", "Sac de poche de côté dos")),
    ("pantalon_femme", {"id": "poche_cote"}, ("Sac de poche de côté devant", "Sac de poche de côté dos")),
    ("kaba_simple", {"id": "poche_cote"}, ("Sac de poche de côté devant", "Sac de poche de côté dos")),
    ("jupe_droite", {"id": "poche_italienne"}, ("Côté devant de poche", "Sac de poche")),
    ("pantalon_femme", {"id": "poche_italienne"}, ("Côté devant de poche", "Sac de poche")),
    ("robe_droite", {"id": "poche_poitrine"}, ("Poche poitrine",)),
    ("chemise_classique", {"id": "poche_poitrine"}, ("Poche poitrine",)),
    ("tunique_senator", {"id": "poche_poitrine"}, ("Poche poitrine",)),
    ("jupe_droite", {"id": "poche_passepoilee", "variante": "hanche"}, ("Passepoil de poche", "Sac de poche passepoilée")),
    ("pantalon_femme", {"id": "poche_passepoilee", "variante": "dos"}, ("Passepoil de poche", "Sac de poche passepoilée")),
    ("robe_droite", {"id": "poche_passepoilee", "variante": "poitrine"}, ("Passepoil de poche", "Sac de poche passepoilée")),
]

CAS_FENTES = [
    ("jupe_droite", {"id": "fente", "variante": "cote"}, ()),
    ("pantalon_femme", {"id": "fente", "variante": "cote"}, ()),
    ("kaba_simple", {"id": "fente", "variante": "cote"}, ()),
    ("jupe_droite", {"id": "fente", "variante": "dos"}, ()),
    ("jupe_droite", {"id": "fente", "variante": "dos_sous_patte"}, ("Sous-patte de fente",)),
    ("jupe_droite", {"id": "fente", "variante": "devant"}, ()),
    ("jupe_droite", {"id": "fente", "variante": "portefeuille"}, ("Lien de portefeuille",)),
]
CAS_MANCHES = [("robe_droite", {"id": "manche", "variante": v}, ()) for v in ("evasee", "bouffante_tete", "bouffante_bas", "poignet_fronce")]
CAS_MANCHES += [("robe_droite", {"id": "manche", "variante": "volant", "reglages": {"hauteur_cm": 6}}, ("Volant de manche",))]
CAS_MANCHES += [("chemise_classique", {"id": "manche", "variante": v}, ()) for v in ("evasee", "papillon", "cloche", "volant", "poignet_fronce", "ballon", "bouffante_bas", "bouffante_tete")]
CAS_MANCHES = [(b, {**d, "marque": "manche"}, p) for b, d, p in CAS_MANCHES]
# Manche kimono (22/12) : une piece avec le corsage, avec ou sans gousset
CAS_KIMONO = [
    ("robe_droite", {"id": "manche_kimono", "variante": "classique"}, ()),
    ("robe_droite", {"id": "manche_kimono", "variante": "gousset"}, ("Gousset",)),
    ("chemise_classique", {"id": "manche_kimono", "variante": "classique"}, ()),
    ("haut_ajuste", {"id": "manche_kimono", "variante": "gousset"}, ("Gousset",)),
]
CAS_MANCHES = CAS_MANCHES + CAS_KIMONO
# Manche raglan (22/12) : triangle d'epaule du corsage reporte sur la manche ; une piece (pince d'epaule) ou deux pieces
CAS_RAGLAN = [(b, {"id": "manche_raglan", "variante": v}, ("Manche raglan",) if v == "une_piece" else ("Manche raglan devant", "Manche raglan dos"))
              for b in ("robe_droite", "chemise_classique") for v in ("une_piece", "deux_pieces") if (b, v) != ("chemise_classique", "une_piece")]
CAS_MANCHES = CAS_MANCHES + CAS_RAGLAN
CAS_PINCES = [("robe_droite", {"id": "pince_poitrine", "variante": v}, ())
              for v in ("taille", "cote", "emmanchure", "epaule", "encolure", "milieu_devant", "fronces")]
CAS_PINCES += [("haut_ajuste", {"id": "pince_poitrine", "variante": v}, ()) for v in ("taille", "epaule", "emmanchure")]
CAS_DECOUPES = [(b, {"id": "decoupe_princesse", "variante": v}, ("Devant centre", "Devant côté", "Dos centre", "Dos côté"))
                for b in ("haut_ajuste", "robe_droite") for v in ("epaule", "emmanchure")]
CAS_DECOUPES += [(b, {"id": "decoupe_princesse", "variante": "epaule", "reglages": {"piece": "devant"}}, ("Devant centre", "Devant côté"))
                 for b in ("haut_ajuste", "robe_droite")]
CAS_DECOUPES += [(b, {"id": "decoupe_verticale", "variante": v}, (n + " centre", n + " côté"))
                 for b, v, n in (("jupe_droite", "devant", "Jupe devant"), ("jupe_droite", "dos", "Jupe dos"),
                                 ("pantalon_femme", "devant", "Pantalon devant"), ("pantalon_femme", "dos", "Pantalon dos"),
                                 ("kaba_simple", "devant", "Devant"), ("haut_ajuste", "devant", "Devant"), ("haut_ajuste", "dos", "Dos"))]
CAS_DECOUPES += [(b, {"id": "decoupe_horizontale", "variante": v}, (n + " haut", n + " bas"))
                 for b, v, n in (("jupe_droite", "devant", "Jupe devant"), ("jupe_droite", "dos", "Jupe dos"),
                                 ("pantalon_femme", "devant", "Pantalon devant"), ("kaba_simple", "devant", "Devant"),
                                 ("haut_ajuste", "devant", "Devant"), ("robe_droite", "devant", "Devant"))]
CAS_POCHES = CAS_POCHES + CAS_FENTES + CAS_MANCHES + CAS_PINCES + CAS_DECOUPES

# Refus attendus : (base, demande, morceau du message)
REFUS_POCHES = [
    ("pantalon_femme", {"id": "fente", "variante": "dos"}, "pantalon"),
    ("jupe_droite", {"id": "fente", "variante": "dos", "reglages": {"hauteur_cm": 44}}, "trop haute"),
    ("jupe_droite", {"id": "inconnue"}, "inconnue"),
    ("robe_droite", {"id": "manche", "variante": "cloche"}, "trop courte"),
    ("robe_droite", {"id": "manche", "variante": "ballon"}, "trop courte"),
    ("jupe_droite", {"id": "pince_poitrine", "variante": "cote"}, "ne s'applique pas"),
    ("kaba_simple", {"id": "pince_poitrine", "variante": "cote"}, "ne s'applique pas"),
    ("jupe_droite", {"id": "manche", "variante": "ballon"}, "ne s'applique pas"),
    ("robe_droite", {"id": "poche_italienne"}, "ne s'applique pas"),
    ("kaba_simple", {"id": "poche_passepoilee", "variante": "dos"}, "jupe ou un pantalon"),
    ("jupe_droite", {"id": "poche_plaquee", "reglages": {"largeur_cm": 80}}, "limites"),
    ("jupe_droite", {"id": "poche_plaquee", "reglages": {"hauteur_cm": 30, "descente_cm": 38}}, "trop courte"),
    ("jupe_droite", {"id": "poche_italienne", "reglages": {"ecart_taille_cm": 12}}, "pince du devant est coupée"),
    ("jupe_droite", {"id": "decoupe_princesse", "variante": "epaule"}, "ne s'applique pas"),
    ("jupe_droite", {"id": "decoupe_verticale", "variante": "devant", "reglages": {"position": 3}}, "limites"),
    ("haut_ajuste", [{"id": "decoupe_princesse", "variante": "epaule"}, {"id": "pince_poitrine", "variante": "cote"}], "ne vont pas ensemble"),
    ("haut_ajuste", {"id": "decoupe_horizontale", "variante": "devant", "reglages": {"hauteur_cm": 30}}, "pince"),
    ("jupe_droite", {"id": "manche_kimono", "variante": "classique"}, "ne s'applique pas"),
    ("robe_droite", {"id": "manche_kimono", "variante": "classique", "reglages": {"longueur_cm": 20, "pente_deg": 60}}, "aisance"),
    ("robe_droite", {"id": "manche_kimono", "variante": "inconnue"}, "inconnue"),
    ("jupe_droite", {"id": "manche_raglan", "variante": "deux_pieces"}, "ne s'applique pas"),
    ("robe_droite", {"id": "manche_raglan", "variante": "inconnue"}, "inconnue"),
    ("robe_droite", {"id": "manche_raglan", "variante": "deux_pieces", "reglages": {"profondeur_aisselle_cm": 0}}, "relever la fin de la couture"),
    ("chemise_classique", {"id": "manche_raglan", "variante": "une_piece"}, "deux pièces"),
    ("robe_droite", [{"id": "manche_raglan", "variante": "deux_pieces"}, {"id": "manche_kimono", "variante": "classique"}], "ne vont pas ensemble"),
]

# Refus attendus SELON LE CORPS (le meme cas reussit sur les autres) : (corps, base, transformation, variante) -> morceau du message.
# S0369 : poitrine tres basse (hauteur de poitrine 36,2 cm > longueur de dos 35,0 cm). Le patron de base y trace la pince de taille
# en encoche ouverte (non reconnue comme pince : angle > 40 degres) et la pointe de poitrine tombe sous le bas du devant.
# Le test exige ce refus precis : ni une reussite (fausse), ni un autre message.
REFUS_PAR_CORPS = {("S0369", "robe_droite", "poche_poitrine", None): "trop court"}
# Manche raglan en une piece (22/12) : la pince d'epaule ne peut s'ouvrir que si l'epaule n'est pas trop penchee (pivot du triangle
# <= 12 degres par cote) et si l'ecart avec la tete reste <= 2 cm ; sur S0369 (epaule tres penchee) et S0574 (emmanchure plus creuse)
# la variante en deux pieces reussit, celle-ci est refusee avec une phrase claire.
REFUS_PAR_CORPS[("S0369", "robe_droite", "manche_raglan", "une_piece")] = "deux pièces"
REFUS_PAR_CORPS[("S0574", "robe_droite", "manche_raglan", "une_piece")] = "s'écartent"
for _b in ("haut_ajuste", "robe_droite"):
    REFUS_PAR_CORPS[("S0369", _b, "pince_poitrine", "taille")] = "encoche ouverte"
    for _v in ("epaule", "emmanchure"):
        REFUS_PAR_CORPS[("S0369", _b, "decoupe_princesse", _v)] = "encoche ouverte"


def main(args: list[str]) -> int:
    dossier = None
    if "--images" in args:
        i = args.index("--images")
        dossier = Path(args[i + 1])
        args = args[:i] + args[i + 2:]
    cibles = [a for a in args if not a.startswith("--")]
    corps_liste = echantillon(False) if "--un" not in args else echantillon(False)[:1]
    total = 0
    echecs = 0
    for base_id, demande, attendues in CAS_POCHES:
        if cibles and demande["id"] not in cibles:
            continue
        for k, c in enumerate(corps_liste):
            t = time.time()
            try:
                dem = {k: v for k, v in demande.items() if k != "marque"}
                if (demande.get("variante") == "cote" and demande["id"] == "fente") or demande["id"] == "poche_cote":
                    sauf = ("*",)
                elif demande["id"] in ("manche_kimono", "manche_raglan"):
                    # ces deux transformations refont le contour du corsage (epaule, emmanchure, cote) :
                    # les longueurs de base ne servent plus de reference ; les nouvelles coutures sont controlees
                    # par fautes_assemblage (deux cotes de meme longueur).
                    sauf = ("*",)
                elif demande["id"] == "manche":
                    sauf = ("manche",)
                elif demande["id"].startswith("decoupe"):
                    sauf = ()
                elif demande.get("variante") in ("fronces", "milieu_devant", "portefeuille"):
                    sauf = ("**",)
                else:
                    sauf = ()
                avant, apres, f = essayer(base_id, c, [dem], nouvelles_pieces=attendues, sauf_lettres=sauf)
            except Exception as e:  # noqa: BLE001
                f = [f"erreur : {type(e).__name__} : {e}"]
                avant = apres = None
                refus = REFUS_PAR_CORPS.get((c["id"], base_id, demande["id"], demande.get("variante")))
                if refus and type(e).__name__ == "PatronImpossible" and refus in str(e):
                    total += 1
                    print("ok    refus attendu", base_id, demande["id"] + "/" + str(demande.get("variante", "-")), c["id"], "->", str(e)[:100])
                    continue
            if not f and (c["id"], base_id, demande["id"], demande.get("variante")) in REFUS_PAR_CORPS:
                f = ["refus attendu non obtenu (fausse reussite) : " + REFUS_PAR_CORPS[(c["id"], base_id, demande["id"], demande.get("variante"))]]
            if not f and demande["id"] == "pince_poitrine" and demande.get("variante") != "fronces" and avant is not None:
                f = fautes_pince(avant, apres)
            if not f and demande["id"] == "manche_raglan" and avant is not None:
                f = fautes_raglan(avant, apres)
            total += 1
            etiquette = f"{base_id} {demande['id']}/{demande.get('variante', '-')} {c['id']}"
            if f:
                echecs += 1
                print("ECHEC", etiquette, "|", " ; ".join(f[:5]))
            else:
                print("ok   ", etiquette, f"({time.time() - t:.0f}s)")
            if dossier is not None and k == 0 and avant is not None:
                sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "Marketing" / "recherche" / "patrons" / "transformations" / "_outils"))
                from avant_apres import planche
                dossier.mkdir(parents=True, exist_ok=True)
                planche(avant, apres, str(dossier / f"{demande['id']}_{demande.get('variante', 'standard')}_{base_id}.png"),
                        f"{demande['id']} ({demande.get('variante', 'standard')}) sur {base_id} — corps {c['id']}",
                        "; ".join(apres.remarques[-1:]))
    for base_id, demande, morceau in REFUS_POCHES:
        if cibles and (demande[0] if isinstance(demande, list) else demande)["id"] not in cibles:
            continue
        total += 1
        c = corps_liste[0]
        try:
            essayer(base_id, c, demande if isinstance(demande, list) else [demande])
            echecs += 1
            print("ECHEC refus attendu non obtenu :", base_id, demande)
        except Exception as e:  # noqa: BLE001
            if morceau in str(e) and type(e).__name__ == "PatronImpossible":
                print("ok    refus :", base_id, (demande[0] if isinstance(demande, list) else demande)["id"], "->", str(e)[:90])
            else:
                echecs += 1
                print("ECHEC refus mal formule :", base_id, demande, type(e).__name__, str(e)[:120])
    print(f"{total - echecs}/{total} ok")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
