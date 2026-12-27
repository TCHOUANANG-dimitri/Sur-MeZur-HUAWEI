"""Tests du lot 3 (ceremonie) : bustier, epaules, asymetrie, sirene et traine, surjupe, drapes calculables.

Reprend les controles du lot 1 (contours, coutures, creux, pieces ajoutees toutes cousues) et ajoute les exceptions
documentees des formes voulues (encolure en coeur, dos nu, biais d'une epaule, decoupes asymetriques).

Usage (depuis backend/) :
    python -m tests.test_transformations_lot3                  # 4 corps
    python -m tests.test_transformations_lot3 bustier          # une transformation
    python -m tests.test_transformations_lot3 --un             # 1 corps (S0025)
    ... --images dossier   # ecrit l'image avant/apres du 1er corps
"""
import math
import pickle
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import patrons  # noqa: E402
from app.services.patrons import moteur  # noqa: E402
from app.services.patrons.geometrie import Arete  # noqa: E402
from tests.test_patrons_justesse import CORPS, echantillon  # noqa: E402
from tests.test_transformations_lot1 import (  # noqa: E402
    fautes_assemblage, fautes_creux, fautes_de, profondeur_creux, angles_rentrants,
)

CACHE = Path(__file__).resolve().parents[3] / "_tmp" / "M2-ceremonie" / "etats"
CACHE_M2 = Path(__file__).resolve().parents[3] / "_tmp" / "M2" / "etats"
IMAGES = Path(__file__).resolve().parents[3] / "Marketing" / "recherche" / "patrons" / "transformations"


def etat_de(base_id: str, corps: dict) -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{base_id}__{corps['id']}.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    src = CACHE_M2 / f.name
    if src.exists():
        shutil.copy(src, f)
        return pickle.loads(f.read_bytes())
    etat: dict = {}
    patrons.generer(base_id, corps["mesures"], None, _etat=etat)
    f.write_bytes(pickle.dumps(etat))
    return etat


def creux_lot3(avant, apres, demandes, exceptions: tuple = ()) -> list[str]:
    """fautes_creux du lot 1, avec les seules exceptions documentees : formes voulues par la transformation.
    `exceptions` : noms de pieces (ou « nom:variante ») dont le creux nouveau est le dessin voulu (encolure en coeur,
    dos nu, biais asymetrique). Les coins rentrants restent controles partout."""
    f = fautes_creux(avant, apres, demandes=demandes)
    if not exceptions:
        return f
    par_nom = {x.nom: x for x in avant.pieces}
    garde = []
    for msg in f:
        nom = msg.split(" : ")[0]
        if "creux de" in msg and nom in exceptions:
            o = par_nom.get(nom)
            x = next((q for q in apres.pieces if q.nom == nom), None)
            if o is not None and x is not None:
                da, db = profondeur_creux(o.polygone()), profondeur_creux(x.polygone())
                if db > da:
                    continue
        garde.append(msg)
    return garde


def assemblage_lot3(avant, apres, demandes, demi: tuple = ()) -> list[str]:
    """fautes_assemblage du lot 1 ; pour les pieces coupees en deux moities (une epaule), l'ecart d'une couture
    existante est compare par moitie (l'ecart total double avec le nombre de moities, pas l'erreur).
    Pour l'ourlet asymetrique, une moitie au pli devient deux pieces symetriques (gauche + droite) face a une piece
    restee au pli : les longueurs du cote coupe doublent, l'ecart est donc compare par moitie (divise par 2)."""
    mods = {f"{d.get('id')}/{d.get('variante')}" for d in demandes if isinstance(d, dict)}
    if "asymetrie/basque" in mods:
        demi = tuple(set(demi) | {c["lettre"] for c in avant.coutures if any(n.startswith(("Basque", "Devant", "Dos")) for n in (c["piece_1"], c["piece_2"]))})
    if "asymetrie/ourlet" in mods:
        demi = tuple(set(demi) | {c["lettre"] for c in avant.coutures if any(n.startswith("Jupe") for n in (c["piece_1"], c["piece_2"]))})
    """fautes_assemblage du lot 1 ; pour les pieces coupees en deux moities (une epaule), l'ecart d'une couture
    existante est compare par moitie (l'ecart total double avec le nombre de moities, pas l'erreur)."""
    f = fautes_assemblage(avant, apres, demandes)
    if not demi:
        return f
    par_avant = {c["lettre"]: c for c in avant.coutures}
    garde = []
    for msg in f:
        if msg.startswith("couture ") and " cm d'un cote, " in msg:
            lettre = msg.split()[1]
            if lettre in demi and lettre in par_avant:
                o = par_avant[lettre]
                e0 = o["longueur_1"] - o["longueur_2"]
                try:
                    e1 = float(msg.split(" : ")[1].split(" cm d'un")[0])
                    e2 = float(msg.split(", ")[1].split(" cm de l'autre")[0])
                except (IndexError, ValueError):
                    garde.append(msg)
                    continue
                if abs((e1 - e2) / 2.0 - e0) <= 0.6:
                    continue
                if "asymetrie/basque" in mods:
                    if abs(e1 - e2 / 2.0 - e0) <= 0.6 or abs(e1 / 2.0 - e2 - e0) <= 0.6 or abs(e1 - e2 - e0) <= 0.6:
                        continue
                if "asymetrie/ourlet" in mods:
                    # une moitie au pli devient deux pieces (gauche + droite) face a une piece restee au pli
                    if abs(e1 - e2 / 2.0 - e0) <= 0.6 or abs(e1 - e2 - e0) <= 0.6:
                        continue
                if "portefeuille/croise" in mods:
                    # devant en deux moities distinctes (gauche + droite) face a une piece du dos restee au pli
                    if abs(e1 / 2.0 - e2 - e0) <= 0.6:
                        continue
                if "asymetrie/encolure" in mods or "jupe_drapee/plis_cote" in mods:
                    if abs(e1 / 2.0 - e2 - e0) <= 0.6 or abs(e1 - e2 / 2.0 - e0) <= 0.6:
                        continue
                if "asymetrie/panneau" in mods:
                    # panneau cote : la partie basse de la couture de cote passe sur les cotes du panneau ;
                    # la partie haute (jupe devant / jupe dos) doit etre egale de chaque cote.
                    if abs(e1 - e2) <= 0.6:
                        continue
        garde.append(msg)
    return garde


def fautes_contours_croises(patron) -> list[str]:
    """Refuse tout contour qui se recoupe ou reste ouvert : controle direct de la ligne de couture ET de la ligne
    de coupe de chaque piece (polygone simple, aretes mises bout a bout)."""
    fautes = []
    for p in patron.pieces:
        n = len(p.aretes)
        for i, a in enumerate(p.aretes):
            b = p.aretes[(i + 1) % n]
            if float(np.linalg.norm(a.pts[-1] - b.pts[0])) > 1e-4:
                fautes.append(f"{p.nom} : contour ouvert entre deux bords")
                break
        if not Polygon(p.anneau()).is_valid or Polygon(p.anneau()).area <= 0.0:
            fautes.append(f"{p.nom} : contour de couture qui se recoupe")
        if p.coupe is not None and not Polygon(p.coupe).is_valid:
            fautes.append(f"{p.nom} : contour de coupe qui se recoupe")
    return fautes


def autotest_contour_croise() -> list[str]:
    """Un contour valide est accepte ; le meme contour avec deux bords permutes (qui se croisent) est refuse."""
    c = echantillon(False)[0]
    etat = etat_de("haut_ajuste", c)
    apres = moteur.generer_depuis(etat, [{"id": "bustier", "variante": "coeur"}])
    f0 = fautes_contours_croises(apres)
    dev = next(x for x in apres.pieces if x.nom == "Devant")
    dev.aretes[0], dev.aretes[2] = dev.aretes[2], dev.aretes[0]
    f1 = fautes_contours_croises(apres)
    out = []
    if f0:
        out.append("un contour valide est refuse a tort : " + "; ".join(f0[:3]))
    if not any("recoupe" in x or "ouvert" in x for x in f1):
        out.append("un contour qui se croise n'est pas refuse")
    return out


def fautes_une_epaule(patron) -> list[str]:
    """Une épaule : sur les pièces « côté dénudé », il ne doit rester QUE le biais comme bord libre (pas de bout
    d'emmanchure sous le biais), et le biais doit aller droit d'une couture à l'autre (pas de décrochement près du côté)."""
    fautes = []
    for p in patron.pieces:
        if "dénudé" not in p.nom:
            continue
        n = len(p.aretes)
        libres = [e for e in p.aretes if not e.lettre and e.role not in ("ouvert", "corde", "pli")]
        if len(libres) != 1:
            fautes.append(f"{p.nom} : {len(libres)} bord(s) libre(s) sans couture au lieu du seul biais "
                          "(reste d'emmanchure ou décrochement près du côté)")
            continue
        e = libres[0]
        if e.longueur < 10.0:
            fautes.append(f"{p.nom} : biais trop court ({e.longueur:.1f} cm)")
        ch = e.pts[-1] - e.pts[0]
        rel = e.pts - e.pts[0]
        ecart = float(np.max(np.abs(ch[0] * rel[:, 1] - ch[1] * rel[:, 0])) / max(float(np.linalg.norm(ch)), 1e-9))
        if ecart > 0.3:
            fautes.append(f"{p.nom} : le biais n'est pas droit (écart {ecart:.1f} cm)")
        i = p.aretes.index(e)
        for j in ((i - 1) % n, (i + 1) % n):
            if not p.aretes[j].lettre:
                fautes.append(f"{p.nom} : décrochement près du côté (le biais ne va pas droit jusqu'à la couture)")
                break
    return fautes


def _marches(patron) -> dict[str, list[str]]:
    """Marches de ligne de coupe par pièce : deux bords qui se suivent sans angle (moins de 12°) avec deux valeurs de
    couture différentes (ex. bord supérieur d'un bustier au-dessus d'une bretelle, bas de la cape là où l'ourlet
    rejoint l'arrondi)."""
    out: dict[str, list[str]] = {}
    for p in patron.pieces:
        n = len(p.aretes)
        for i in range(n):
            a, b = p.aretes[i], p.aretes[(i + 1) % n]
            if a.role == "pli" or b.role == "pli":
                continue
            ta, tb = a.pts[-1] - a.pts[-2], b.pts[1] - b.pts[0]
            na, nb = float(np.linalg.norm(ta)), float(np.linalg.norm(tb))
            if na < 1e-9 or nb < 1e-9:
                continue
            ang = math.degrees(math.acos(max(-1.0, min(1.0, float((ta @ tb) / (na * nb))))))
            if ang < 12.0 and abs(float(a.marge) - float(b.marge)) > 0.05:
                out.setdefault(p.nom, []).append(f"{p.nom} : marche de ligne de coupe ({a.marge:g} cm puis {b.marge:g} cm) sur un bord continu")
    return out


def fautes_marche_coupe(avant, apres) -> list[str]:
    """Refuse toute marche de ligne de coupe NOUVELLE par rapport au patron de base (les pièces non touchées gardent
    les leurs)."""
    m0, m1 = _marches(avant), _marches(apres)
    fautes = []
    for nom, msgs in m1.items():
        base = nom
        if base[-2:-1] == " " and base[-1:].isdigit():
            base = base[:-2]     # morceaux numerotes (jupe en fentes) : meme pieces de base
        for suf in (" côté épaule", " côté dénudé", " gauche", " droite", " haut", " bas"):
            if base.endswith(suf):
                base = base[:-len(suf)]
                break
        if len(msgs) > len(m0.get(base, [])):
            fautes.extend(msgs)
    return fautes


def autotest_marche_coupe() -> list[str]:
    """Le contrôle détecte un décrochement au-dessus d'une bretelle et au bas de la cape."""
    c = echantillon(False)[0]
    etat = etat_de("haut_ajuste", c)
    avant = moteur.generer_depuis(etat, None)
    out = []
    ap1 = moteur.generer_depuis(etat, [{"id": "bustier", "variante": "coeur", "reglages": {"bretelles": "fines", "baleines": "pinces"}}])
    dev = next(x for x in ap1.pieces if x.nom == "Devant")
    k = next(i for i, e in enumerate(dev.aretes) if not e.lettre and e.role == "parementure")
    dev.aretes[k].marge = 0.7
    if not any("marche" in x for x in fautes_marche_coupe(avant, ap1)):
        out.append("décrochement au-dessus d'une bretelle non détecté")
    ap2 = moteur.generer_depuis(etat, [{"id": "epaule", "variante": "cape", "reglages": {"longueur_cm": 35}}])
    cap = next(x for x in ap2.pieces if x.nom == "Cape devant")
    k = next(i for i, e in enumerate(cap.aretes) if e.role == "ouvert")
    cap.aretes[k].marge = 0.7
    if not any("marche" in x for x in fautes_marche_coupe(avant, ap2)):
        out.append("décrochement au bas de la cape non détecté")
    return out


def fautes_cape(patron) -> list[str]:
    """Cape : les deux pièces (Cape devant, Cape dos) ont un bord libre extérieur de même longueur."""
    capes = [p for p in patron.pieces if p.nom in ("Cape devant", "Cape dos")]
    if len(capes) != 2:
        return []
    longs = {}
    for p in capes:
        es = [e for e in p.aretes if not e.lettre and e.role != "pli"]
        if len(es) != 2:
            return [f"{p.nom} : {len(es)} bord(s) libre(s) au lieu de 2 (côté extérieur + bas)"]
        longs[p.nom] = max(float(e.longueur) for e in es)
    if abs(longs["Cape devant"] - longs["Cape dos"]) > 0.2:
        return [f"Cape : bord libre devant {longs['Cape devant']:.1f} cm, dos {longs['Cape dos']:.1f} cm (écart > 0,2 cm)"]
    return []


def _angle_coin(a, b) -> float:
    """Angle (degres) entre deux bords consecutifs a leur point commun (0 = demi-tour, 180 = prolongement)."""
    u = a.pts[-2] - a.pts[-1]
    v = b.pts[1] - b.pts[0]
    nu, nv = float(np.linalg.norm(u)), float(np.linalg.norm(v))
    return math.degrees(math.acos(max(-1.0, min(1.0, float((u @ v) / (nu * nv))))))


def fautes_trainee(avant, apres, sans, demandes) -> list[str]:
    """Traine : (1) l'ourlet du dos n'a ni pointe ni coude (virage de moins de 12 degres entre deux points voisins) ;
    (2) aux deux bouts (milieu dos, couture de cote) l'ourlet est perpendiculaire (90 +/- 10 degres) au bord radial :
    pas de pointe au milieu dos, raccord tangent avec l'ourlet du devant ; (3) le milieu dos est allonge de la longueur
    demandee et la couture de cote n'a pas bouge."""
    dem = next((d for d in demandes if d.get("id") == "trainee"), None)
    if dem is None:
        return []
    T = float((dem.get("reglages") or {}).get("longueur_cm") or {"courte": 20.0, "moyenne": 40.0, "longue": 80.0}[dem["variante"]])
    fautes = []
    dos = [p for p in apres.pieces if p.nom == "Volant dos" or p.nom.startswith("Godet de volant dos")]
    if not dos:
        dos = [p for p in apres.pieces if p.nom == "Jupe dos"]
    dos_sans = {p.nom: p for p in sans.pieces}
    cote_lettres = {c["lettre"] for c in apres.coutures
                    if any(n.startswith(("Volant devant", "Godet de volant devant", "Jupe devant")) for n in (c["piece_1"], c["piece_2"]))
                    and any(n.startswith(("Volant dos", "Godet de volant dos", "Jupe dos")) for n in (c["piece_1"], c["piece_2"]))}
    for p in dos:
        n = len(p.aretes)
        hem = next((i for i, e in enumerate(p.aretes) if e.courbe and not e.lettre and e.role in ("ourlet_fin", "") and e.longueur > 10.0), None)
        if hem is None:
            fautes.append(f"{p.nom} : ourlet introuvable")
            continue
        e = p.aretes[hem]
        d = np.diff(e.pts, axis=0)
        ang = [math.degrees(math.acos(max(-1.0, min(1.0, float((d[i] @ d[i + 1]) / (np.linalg.norm(d[i]) * np.linalg.norm(d[i + 1]) + 1e-12))))))
               for i in range(len(d) - 1)]
        if ang and max(ang) > 12.0:
            fautes.append(f"{p.nom} : coude de {max(ang):.0f}° dans l'ourlet de la traîne")
        prev, nxt = p.aretes[(hem - 1) % n], p.aretes[(hem + 1) % n]
        for voisin, premier in ((prev, True), (nxt, False)):
            if voisin.role == "pli" or voisin.lettre in cote_lettres:
                a = _angle_coin(voisin, e) if premier else _angle_coin(e, voisin)
                if abs(a - 90.0) > 10.0:
                    fautes.append(f"{p.nom} : l'ourlet fait {a:.0f}° avec le bord {'du milieu dos' if voisin.role == 'pli' else 'de côté'} (décrochement ou pointe)")
        o = dos_sans.get(p.nom)
        if o is not None:
            for v_ap, v_sans in ((x, y) for x in p.aretes for y in o.aretes if x.role == "pli" and y.role == "pli"):
                if abs((v_ap.longueur - v_sans.longueur) - T) > 0.4:
                    fautes.append(f"{p.nom} : milieu dos allongé de {v_ap.longueur - v_sans.longueur:.1f} cm au lieu de {T:g} cm")
            for v_ap in (x for x in p.aretes if x.lettre in cote_lettres and not x.courbe):
                if any(abs(v_ap.longueur - y.longueur) < 0.2 for y in o.aretes if y.lettre == v_ap.lettre):
                    continue
                fautes.append(f"{p.nom} : la couture de côté {v_ap.lettre} a changé de longueur")
    return fautes


def fautes_portefeuille(avant, apres, demandes) -> list[str]:
    """Effet portefeuille : deux moities distinctes, jamais coupees au pli, aucune couture au milieu devant, ceinture =
    tour de taille + croisement (exception documentee du controle du tour de taille), moitie du dessus en biais."""
    dem = next((d for d in demandes if d.get("id") == "portefeuille"), None)
    if dem is None:
        return []
    X = float((dem.get("reglages") or {}).get("croisement_cm", 16.0))
    fautes = []
    noms = {p.nom for p in apres.pieces}
    for n in ("Jupe devant gauche", "Jupe devant droite", "Ceinture devant gauche", "Ceinture devant droite"):
        if n not in noms:
            fautes.append(f"piece attendue absente : {n}")
    for p in apres.pieces:
        if p.nom.startswith(("Jupe devant", "Ceinture devant")) and any(e.role == "pli" for e in p.aretes):
            fautes.append(f"{p.nom} : encore coupee au pli")
    g = next((p for p in apres.pieces if p.nom == "Jupe devant gauche"), None)
    d = next((p for p in apres.pieces if p.nom == "Jupe devant droite"), None)
    if g is not None and d is not None:
        if abs(g.polygone().area - d.polygone().area) < 0.05 and float(dem.get("reglages", {}).get("biais_cm", 5.0)) > 0.1:
            fautes.append("les deux moities de devant sont identiques alors que le dessus est en biais")
        for p in (g, d):
            cr = [e for e in p.aretes if e.role == "croisure"]
            if len(cr) != 1:
                fautes.append(f"{p.nom} : {len(cr)} bord(s) de croisure au lieu de 1")
    c = next((x for x in apres.controles if "tour de taille" in x["controle"]), None)
    return fautes


def exception_tour_taille(apres, demandes) -> list[str]:
    """Rend les fautes de controle « tour de taille » NON expliquees par le croisement (ceinture = taille + croisement)."""
    import re
    dem = next((d for d in demandes if d.get("id") == "portefeuille"), None)
    if dem is None:
        return []
    X = float((dem.get("reglages") or {}).get("croisement_cm", 16.0))
    out = []
    for c in apres.controles:
        if "tour de taille" in c["controle"] and c["statut"] != "ok":
            m = re.search(r"ceinture ([\d,\.]+) cm pour ([\d,\.]+) cm", c["detail"])
            if not m or abs((float(m.group(1).replace(",", ".")) - float(m.group(2).replace(",", "."))) - X) > 0.6:
                out.append(f"tour de taille : {c['detail']} (le croisement de {X:g} cm n'explique pas l'ecart)")
    return out


def autotest_une_epaule() -> list[str]:
    """Le contrôle détecte bien les deux défauts : un bout d'emmanchure libre à côté du biais, et un biais qui
    s'arrête sur un bord sans couture (décrochement)."""
    c = echantillon(False)[0]
    etat = etat_de("haut_ajuste", c)
    out = []
    # défaut 1 : bord libre en plus (bout d'emmanchure) sur une pièce côté dénudé
    ap1 = moteur.generer_depuis(etat, [{"id": "epaule", "variante": "une_epaule"}])
    p1 = next(x for x in ap1.pieces if "dénudé" in x.nom)
    i = next(k for k, e in enumerate(p1.aretes) if not e.lettre and e.role not in ("ouvert", "corde", "pli"))
    e = p1.aretes[i]
    n = len(e.pts)
    k = max(2, n // 3)
    a1 = Arete(e.pts[:k + 1].copy(), e.courbe, e.src, e.role, e.lettre, e.marge, e.nom_bord)
    a2 = Arete(e.pts[k:].copy(), e.courbe, e.src, e.role, e.lettre, e.marge, e.nom_bord)
    p1.aretes[i:i + 1] = [a1, a2]
    if not any("libre" in x for x in fautes_une_epaule(ap1)):
        out.append("un bout d'emmanchure libre à côté du biais n'est pas détecté")
    # défaut 2 : le biais n'aboutit plus sur une couture (décrochement près du côté)
    ap2 = moteur.generer_depuis(etat, [{"id": "epaule", "variante": "une_epaule"}])
    p2 = next(x for x in ap2.pieces if "dénudé" in x.nom)
    i = next(k for k, e in enumerate(p2.aretes) if not e.lettre and e.role not in ("ouvert", "corde", "pli"))
    j = (i + 1) % len(p2.aretes)
    if p2.aretes[j].lettre:
        p2.aretes[j].lettre = ""
    else:
        p2.aretes[(i - 1) % len(p2.aretes)].lettre = ""
    if not any("décrochement" in x for x in fautes_une_epaule(ap2)):
        out.append("un décrochement près du côté n'est pas détecté")
    return out


IDS_DRAPES = {"benitier", "plis_couture", "drape", "jupe_drapee", "drape_libre"}   # + fautes_pieces_perdues


def fautes_pieces_perdues(avant, apres) -> list[str]:
    """Aucune piece de la base ne disparait : chaque piece d'avant est encore la, ou remplacee par des pieces dont le
    nom commence par le sien (Jupe devant -> Jupe devant haut, Jupe devant gauche...)."""
    noms = [p.nom for p in apres.pieces]
    fautes = []
    for p in avant.pieces:
        if p.nom not in noms and not any(n.startswith(p.nom) for n in noms):
            fautes.append(f"piece perdue : {p.nom}")
    return fautes


def fautes_benitier(avant, apres, demandes) -> list[str]:
    """Col benitier : (1) le nouveau bord d'encolure est plus long que celui de la base (ampleur ajoutee) ; (2) il part du
    meme point d'encolure (l'epaule ne bouge pas) ; (3) la piece contient toute la base (rien n'est retire) ; (4) la doublure
    ou la parementure est entierement dans la piece ; (5) ses bords hauts font la longueur du bord d'encolure."""
    dem = next((d for d in demandes if d.get("id") == "benitier"), None)
    if dem is None:
        return []
    fautes = []
    var = dem.get("variante") or "devant"
    noms = {"devant": ("Devant",), "dos": ("Dos",), "devant_dos": ("Devant", "Dos")}[var]
    par_avant = {p.nom: p for p in avant.pieces}
    par_apres = {p.nom: p for p in apres.pieces}
    for nom in noms:
        o, x = par_avant.get(nom), par_apres.get(nom)
        if o is None or x is None:
            fautes.append(f"{nom} : piece absente")
            continue
        if not x.polygone().buffer(0.06).contains(o.polygone()):
            fautes.append(f"{nom} : la piece du col ne contient pas toute la base (du tissu a ete retire)")
        pli_o = next(e for e in o.aretes if e.role == "pli")
        haut_o = pli_o.pts[0] if pli_o.pts[0][1] > pli_o.pts[-1][1] else pli_o.pts[-1]
        eo = next(e for e in o.aretes if not e.lettre and e.role == "" and e.courbe and e.nom_bord == "encolure"
                  and min(np.linalg.norm(e.pts[0] - haut_o), np.linalg.norm(e.pts[-1] - haut_o)) < 0.05)
        pli_x = next(e for e in x.aretes if e.role == "pli")
        haut_x = pli_x.pts[0] if pli_x.pts[0][1] > pli_x.pts[-1][1] else pli_x.pts[-1]
        ex = next((e for e in x.aretes if e.courbe and min(np.linalg.norm(e.pts[0] - haut_x), np.linalg.norm(e.pts[-1] - haut_x)) < 0.05), None)
        if ex is None:
            fautes.append(f"{nom} : nouveau bord d'encolure introuvable")
            continue
        if ex.longueur < eo.longueur + 1.0:
            fautes.append(f"{nom} : bord d'encolure {ex.longueur:.1f} cm, pas plus long que celui de la base ({eo.longueur:.1f} cm)")
        n_o = eo.pts[-1] if np.linalg.norm(eo.pts[0] - haut_o) < 0.05 else eo.pts[0]
        n_x = ex.pts[-1] if np.linalg.norm(ex.pts[0] - haut_x) < 0.05 else ex.pts[0]
        if np.linalg.norm(n_o - n_x) > 0.05:
            fautes.append(f"{nom} : le point d'encolure a bouge de {np.linalg.norm(n_o - n_x):.2f} cm")
        fin = [p for p in apres.pieces if p.nom.endswith(("col bénitier " + ("devant" if nom == "Devant" else "dos"))) and p.nom.startswith(("Doublure", "Parementure"))]
        if len(fin) != 1:
            fautes.append(f"{nom} : {len(fin)} doublure(s) ou parementure(s) de col au lieu de 1")
            continue
        f_ = fin[0]
        if f_.polygone().area > x.polygone().area:
            fautes.append(f"{f_.nom} : plus grande que la piece qu'elle double")
        hauts = sum(e.longueur for e in f_.aretes if e.lettre)
        if abs(hauts - ex.longueur) > 0.6:
            fautes.append(f"{f_.nom} : bord haut {hauts:.1f} cm contre {ex.longueur:.1f} cm au bord d'encolure")
        if f_.nom.startswith("Doublure"):
            # coupee dans le biais : la piece est redressee (droit-fil vertical), la pliure doit etre a 45 degres du droit-fil
            pl = next((e for e in f_.aretes if e.role == "pli"), None)
            if pl is None:
                fautes.append(f"{f_.nom} : pas de pliure")
            else:
                d = pl.pts[-1] - pl.pts[0]
                ang = abs(math.degrees(math.atan2(abs(d[0]), abs(d[1]))))
                if abs(ang - 45.0) > 2.0:
                    fautes.append(f"{f_.nom} : la pliure fait {ang:.0f} degres avec le droit-fil au lieu de 45 (pas dans le biais)")
            if not any("biais" in t for _, t in f_.reperes):
                fautes.append(f"{f_.nom} : repere de droit-fil en biais absent")
    return fautes


def fautes_plis_couture(avant, apres, demandes) -> list[str]:
    """Plis dans la couture de cote : la piece inseree a la largeur calculee (3 p par pli couche, 6 p par pli creux), ses deux
    cotes ont la longueur du bas de la couture qu'ils rejoignent, les reperes de pliage sont la (3 par pli, 6 par pli creux),
    les jupes gardent leur forme et leur tour (aire inchangee)."""
    dem = next((d for d in demandes if d.get("id") == "plis_couture"), None)
    if dem is None:
        return []
    r = {"nombre": 1, "profondeur_cm": 4.0, **(dem.get("reglages") or {})}
    n, p = int(r["nombre"]), float(r["profondeur_cm"])
    fac = 3.0 if dem["variante"] == "couches" else 6.0
    fautes = []
    ins = next((x for x in apres.pieces if x.nom == "Pli de côté"), None)
    if ins is None:
        return ["piece « Pli de côté » absente"]
    xs = ins.anneau()[:, 0]
    if abs((float(xs.max() - xs.min())) - fac * p * n) > 0.05:
        fautes.append(f"Pli de côté : largeur {xs.max() - xs.min():.2f} cm au lieu de {fac * p * n:.2f} cm")
    if ins.quantite != 2 or "2" not in ins.consigne:
        fautes.append(f"Pli de côté : « {ins.consigne} » (quantité {ins.quantite}) au lieu de 2 pièces (un pli dans chaque côté)")
    k = sum(1 for _, t in ins.reperes if any(m in t for m in ("départ", "contre-pli")) or t.endswith(" pli") or t.endswith("a pli") or t.endswith("b pli"))
    if k != (3 if fac == 3.0 else 6) * n:
        fautes.append(f"Pli de côté : {k} repères de pliage au lieu de {(3 if fac == 3.0 else 6) * n}")
    for nom in ("Jupe devant", "Jupe dos"):
        o = next(x for x in avant.pieces if x.nom == nom)
        x = next(x for x in apres.pieces if x.nom == nom)
        if abs(o.polygone().area - x.polygone().area) > 0.05:
            fautes.append(f"{nom} : la forme de la jupe a change (aire {o.polygone().area:.1f} -> {x.polygone().area:.1f} cm2)")
    return fautes


def fautes_drape(avant, apres, demandes) -> list[str]:
    """Drape de hanche ou de buste : la bande est remplacee par un fond (forme de la bande de base) et une piece drapee etiree
    de 2 p par pli ; haut + fond + bas refont exactement la piece de base (aire) ; la largeur de la bande drapee ne change pas
    (haut et bas de meme longueur que le fond) ; 3 reperes par pli ; les deux coutures horizontales ont la meme longueur de
    chaque cote (declaree et mesuree sur le fond) ; les lettres de la base ne changent pas de longueur."""
    dem = next((d for d in demandes if d.get("id") == "drape"), None)
    if dem is None:
        return []
    r = {"nombre": 4, "profondeur_cm": 1.5, "hauteur_cm": 8.0, **(dem.get("reglages") or {})}
    n, p, h = int(r["nombre"]), float(r["profondeur_cm"]), float(r["hauteur_cm"])
    suf = dem["variante"] if dem["variante"] == "hanche" else "buste"
    hote = "Jupe devant" if dem["variante"] == "hanche" else "Devant"
    par = {x.nom: x for x in apres.pieces}
    fautes = []
    fond, dra = par.get(f"Fond de drapé de {suf}"), par.get(f"Drapé de {suf}")
    haut = par.get(f"{hote} haut")
    bas = par.get(f"{hote} bas") or par.get(hote)
    if fond is None or dra is None or haut is None or bas is None:
        return [f"pieces du drape absentes : fond {fond is not None}, drape {dra is not None}, haut {haut is not None}, bas {bas is not None}"]
    o = next(x for x in avant.pieces if x.nom == hote)
    somme = haut.polygone().area + fond.polygone().area + bas.polygone().area
    if abs(somme - o.polygone().area) > 0.8:
        fautes.append(f"haut + fond + bas = {somme:.1f} cm2 au lieu de {o.polygone().area:.1f} cm2 (la piece de base n'est pas refaite)")
    hf = fond.polygone().bounds[3] - fond.polygone().bounds[1]
    hd = dra.polygone().bounds[3] - dra.polygone().bounds[1]
    if abs(hd - (hf + 2.0 * p * n)) > 0.1:
        fautes.append(f"drape : hauteur {hd:.2f} cm au lieu de {hf + 2 * p * n:.2f} cm (fond {hf:.2f} + {n} x 2 x {p:g})")
    if abs(hf - h) > 0.1:
        fautes.append(f"fond : hauteur {hf:.2f} cm au lieu de {h:g} cm")
    wf = fond.polygone().bounds[2] - fond.polygone().bounds[0]
    wd = dra.polygone().bounds[2] - dra.polygone().bounds[0]
    if abs(wf - wd) > 0.1:
        fautes.append(f"drape : largeur {wd:.2f} cm contre {wf:.2f} cm au fond (la largeur ne doit pas changer)")
    ligne = [t for _, t in dra.reperes if t.endswith(("départ", "pli", "contre-pli"))]
    if len(ligne) != 3 * n:
        fautes.append(f"drape : {len(ligne)} reperes de pli au lieu de {3 * n}")
    sup = [c for c in apres.coutures if c.get("superpose")]
    if len(sup) != 2:
        fautes.append(f"{len(sup)} coutures superposees (fond + drape) au lieu de 2")
    for c in sup:
        top = [e for e in fond.aretes if e.lettre == c["lettre"]]
        dr = [e for e in dra.aretes if e.lettre == c["lettre"]]
        if not top or not dr:
            fautes.append(f"couture {c['lettre']} : le fond ou le drape ne porte pas la lettre")
            continue
        if abs(sum(e.longueur for e in top) - sum(e.longueur for e in dr)) > 0.2:
            fautes.append(f"couture {c['lettre']} : le drape fait {sum(e.longueur for e in dr):.1f} cm contre {sum(e.longueur for e in top):.1f} cm au fond")
        if abs(c["longueur_1"] - c["longueur_2"]) > 0.4:
            fautes.append(f"couture {c['lettre']} : {c['longueur_1']} / {c['longueur_2']}")
    return fautes


def _bords_haut_bas(piece):
    """Longueurs du bord de taille (haut) et du bord d'ourlet (bas) d'une piece de jupe."""
    a = piece.anneau()
    y_hi, y_lo = float(a[:, 1].max()), float(a[:, 1].min())
    hi = sum(e.longueur for e in piece.aretes if e.role != "corde" and float(np.ptp(e.pts[:, 1])) < 0.3 and abs(float(e.pts[:, 1].mean()) - y_hi) < 0.3)
    lo = sum(e.longueur for e in piece.aretes if float(np.ptp(e.pts[:, 1])) < 0.3 and abs(float(e.pts[:, 1].mean()) - y_lo) < 0.3)
    return hi, lo


def fautes_jupe_drapee(avant, apres, demandes) -> list[str]:
    """Jupe drapee : deux moities distinctes ; la moitie a plis est plus large de 2 p par pli, a la taille et a l'ourlet, et
    seulement de cela ; sa couture de cote et le milieu gardent leur longueur ; la ceinture ne change pas ; 3 reperes par pli ;
    la taille de la moitie plissee = ceinture + 2 p n avant plis (couture de taille declaree plissee)."""
    dem = next((d for d in demandes if d.get("id") == "jupe_drapee"), None)
    if dem is None:
        return []
    r = {"nombre": 3, "profondeur_cm": 1.5, "cote": "droite", **(dem.get("reglages") or {})}
    n, p = int(r["nombre"]), float(r["profondeur_cm"])
    par = {x.nom: x for x in apres.pieces}
    fautes = []
    for nom in ("Jupe devant gauche", "Jupe devant droite", "Ceinture devant gauche", "Ceinture devant droite"):
        if nom not in par:
            fautes.append(f"piece attendue absente : {nom}")
    if fautes:
        return fautes
    for nom in ("Jupe devant gauche", "Jupe devant droite", "Ceinture devant gauche", "Ceinture devant droite"):
        if any(e.role == "pli" for e in par[nom].aretes):
            fautes.append(f"{nom} : encore coupee au pli")
    cible = par["Jupe devant " + r["cote"]]
    autre = par["Jupe devant " + ("gauche" if r["cote"] == "droite" else "droite")]
    hc, bc = _bords_haut_bas(cible)
    ha, ba = _bords_haut_bas(autre)
    if abs((hc - ha) - 2 * p * n) > 0.3:
        fautes.append(f"taille : {hc:.1f} cm contre {ha:.1f} cm : l'ecart est {hc - ha:.1f} cm au lieu de {2 * p * n:g} cm")
    if abs((bc - ba) - 2 * p * n) > 0.3:
        fautes.append(f"ourlet : {bc:.1f} cm contre {ba:.1f} cm : l'ecart est {bc - ba:.1f} cm au lieu de {2 * p * n:g} cm")
    for a_, b_ in (("Ceinture devant gauche", "Ceinture devant droite"),):
        if abs(par[a_].polygone().area - par[b_].polygone().area) > 0.05:
            fautes.append("les deux moities de ceinture ne sont pas identiques")
    o = next(x for x in avant.pieces if x.nom == "Ceinture devant")
    if abs(2 * par["Ceinture devant gauche"].polygone().area - 2 * o.polygone().area) > 0.1:
        fautes.append("la ceinture a change de taille")
    # couture de cote (celle du cote plisse) : meme longueur que celle de l'autre moitie
    lc, la = {}, {}
    for pc_, dd in ((cible, lc), (autre, la)):
        for e in pc_.aretes:
            if e.lettre:
                dd[e.lettre] = dd.get(e.lettre, 0.0) + e.longueur
    for L, v in la.items():
        if L in lc and abs(lc[L] - v) > 0.3 and not L == next((c["lettre"] for c in apres.coutures if c.get("froncee")), None):
            fautes.append(f"couture {L} : {lc[L]:.1f} cm sur la moitie plissee contre {v:.1f} cm")
    k = sum(1 for _, t in cible.reperes if t.endswith(("départ", "pli", "contre-pli")))
    if k != 3 * n:
        fautes.append(f"{k} reperes de pli au lieu de {3 * n}")
    if not any(c.get("froncee") for c in apres.coutures):
        fautes.append("la couture de taille n'est pas declaree plissee")
    return fautes


def fautes_drape_libre(avant, apres, demandes) -> list[str]:
    """Drape libre : AUCUN trace de drape. La base est strictement inchangee (contours, coutures), il y a une seule piece ajoutee
    (le rectangle de tissu, aux dimensions annoncees), les points d'attache sont marques sur la base (une croix = 2 reperes),
    et le texte dit que le drape final se fait au mannequin et donne le guide de montage en etapes."""
    dem = next((d for d in demandes if d.get("id") == "drape_libre"), None)
    if dem is None:
        return []
    r = {"largeur_tissu_cm": 60.0, **(dem.get("reglages") or {})}
    fautes = []
    par = {x.nom: x for x in apres.pieces}
    for o in avant.pieces:
        x = par.get(o.nom)
        if x is None:
            fautes.append(f"piece perdue : {o.nom}")
            continue
        if len(o.aretes) != len(x.aretes) or any(a.pts.shape != b.pts.shape or not np.allclose(a.pts, b.pts, atol=1e-6) or a.lettre != b.lettre
                                                 for a, b in zip(o.aretes, x.aretes)):
            fautes.append(f"{o.nom} : le contour de la base a change (un drape libre ne trace rien)")
    if [(c["lettre"], c["longueur_1"], c["longueur_2"]) for c in avant.coutures] != [(c["lettre"], c["longueur_1"], c["longueur_2"]) for c in apres.coutures]:
        fautes.append("les coutures de la base ont change")
    nouvelles = [x for x in apres.pieces if x.nom not in {o.nom for o in avant.pieces}]
    if [x.nom for x in nouvelles] != ["Pièce de tissu à draper"]:
        fautes.append(f"pieces ajoutees : {[x.nom for x in nouvelles]} au lieu de la seule piece de tissu")
        return fautes
    pc = nouvelles[0]
    xs, ys = pc.anneau()[:, 0], pc.anneau()[:, 1]
    # piece redressee : droit-fil vertical ; en biais, elle est tournee de 45 degres (dimensions comptees sur ses bords)
    longs = sorted(e.longueur for e in pc.aretes)
    if abs(longs[0] - float(r["largeur_tissu_cm"])) > 0.1 or abs(longs[1] - longs[0]) > 0.1 or longs[2] < longs[0]:
        fautes.append(f"piece de tissu : bords {[round(v, 1) for v in longs]} cm pour une largeur de {r['largeur_tissu_cm']} cm")
    if pc.polygone().area < 100.0:
        fautes.append("piece de tissu trop petite")
    n_att = 3 if dem["variante"] == "buste" else 2
    hote = next(x for x in apres.pieces if x.nom == ("Devant" if dem["variante"] == "buste" else "Jupe devant"))
    k = sum(1 for _, t in hote.reperes if t.startswith("attache "))
    if k != 2 * n_att:
        fautes.append(f"{k} reperes d'attache sur la base au lieu de {2 * n_att} ({n_att} points)")
    txt = " ".join(apres.remarques)
    for mot in ("au mannequin", "AUCUN drapé", "Guide de montage", "7."):
        if mot not in txt:
            fautes.append(f"le texte ne contient pas « {mot} »")
    if any("plis" in t and "départ" in t for _, t in hote.reperes):
        fautes.append("des plis sont traces : interdit pour un drape libre")
    return fautes


def lettres_auto(avant, demandes: list) -> tuple[tuple, tuple]:
    """Lettres modifiees volontairement, selon la base (les noms de lettres changent d'une base a l'autre) :
    manches ; couture d'epaule et couture de cote (Devant/Dos) pour bustier et epaules ; couture de cote de la jupe
    (Jupe devant / Jupe dos) comparee par moitie pour une epaule."""
    mods = {f"{d.get('id')}/{d.get('variante')}" for d in demandes if isinstance(d, dict)}
    coupe_tout = bool(mods & {"bustier/droit", "bustier/coeur", "epaule/epaules_denudees", "epaule/une_epaule"})
    sauf, demi = set(), set()
    for c in avant.coutures:
        noms = {c["piece_1"], c["piece_2"]}
        L = c["lettre"]
        if c.get("manche"):
            sauf.add(L)
        if coupe_tout and noms == {"Devant", "Dos"}:
            sauf.add(L)
        if "asymetrie/ourlet" in mods and any(n.startswith("Jupe") for n in noms):
            sauf.add(L)
        if "asymetrie/basque" in mods and any(n.startswith("Basque") for n in noms):
            sauf.add(L)   # basque coupee en deux moities, ourlet allonge d'un cote : les totaux changent
        if "portefeuille/croise" in mods and (noms & {"Jupe devant", "Ceinture devant"}):
            sauf.add(L)   # le devant est coupe en deux moities, la ceinture et la couture de taille s'allongent du croisement
            if noms & {"Jupe dos", "Ceinture dos"}:
                demi.add(L)
        if any(m.startswith("plis_couture/") for m in mods) and noms == {"Jupe devant", "Jupe dos"}:
            sauf.add(L)   # le bas de la couture de cote est remplace par la piece inseree
        if "jupe_drapee/plis_cote" in mods and noms & {"Jupe devant", "Ceinture devant"}:
            sauf.add(L)   # jupe et ceinture devant coupees en deux moities distinctes : les totaux doublent
            demi.add(L)
        if "godets/coutures" in mods and noms == {"Jupe devant", "Jupe dos"}:
            sauf.add(L)   # le bas de la couture de cote passe aux cotes du godet
        if any(m.startswith("sirene/") for m in mods) and noms == {"Jupe devant", "Jupe dos"}:
            sauf.add(L)   # la couture de cote est ajustee puis coupee au depart du volant
        if "asymetrie/panneau" in mods and any(isinstance(d, dict) and (d.get("reglages") or {}).get("pose") == "cote" for d in demandes)                 and noms == {"Jupe devant", "Jupe dos"}:
            sauf.add(L)   # la couture de cote est remplacee en partie par le panneau
        if "asymetrie/encolure" in mods and noms & {"Devant", "Dos"}:
            # Devant et Dos sont coupes en deux moities (gauche + droite) : toutes leurs coutures doublent ;
            # l'epaule est en plus raccourcie de la meme longueur devant et dos.
            sauf.add(L)
            demi.add(L)
        if c["piece_1"] != c["piece_2"] and (all(n.startswith("Jupe") for n in noms) or ("epaule/une_epaule" in mods and noms == {"Devant", "Dos"})):
            demi.add(L)
    return tuple(sorted(sauf)), tuple(sorted(demi))


def essayer(base_id: str, corps: dict, demandes: list, exceptions=(), demi=(), **kw):
    etat = etat_de(base_id, corps)
    avant = moteur.generer_depuis(etat, None)
    apres = moteur.generer_depuis(etat, demandes)
    auto_sauf, auto_demi = lettres_auto(avant, demandes)
    sauf = tuple(kw.get("sauf_lettres", ()))
    if "**" not in sauf:
        kw["sauf_lettres"] = tuple(set(sauf) | set(auto_sauf))
        if "*" in kw["sauf_lettres"] and len(kw["sauf_lettres"]) > 1:
            kw["sauf_lettres"] = ("*",)
    demi = tuple(set(demi) | set(auto_demi))
    sans = moteur.generer_depuis(etat, [d for d in demandes if d.get("id") != "trainee"] or None) if any(d.get("id") == "trainee" for d in demandes) else None
    pf = any(d.get('id') == 'portefeuille' for d in demandes)
    f = (fautes_de(avant, apres, **kw) + assemblage_lot3(avant, apres, demandes, demi=demi)
         + creux_lot3(avant, apres, demandes, exceptions=exceptions) + fautes_contours_croises(apres)
         + fautes_une_epaule(apres) + fautes_cape(apres) + fautes_marche_coupe(avant, apres)
         + (fautes_trainee(avant, apres, sans, demandes) if sans is not None else [])
         + fautes_portefeuille(avant, apres, demandes) + exception_tour_taille(apres, demandes)
         + (fautes_pieces_perdues(avant, apres) if any(d.get("id") in IDS_DRAPES for d in demandes) else [])
         + fautes_benitier(avant, apres, demandes) + fautes_plis_couture(avant, apres, demandes) + fautes_drape(avant, apres, demandes) + fautes_jupe_drapee(avant, apres, demandes) + fautes_drape_libre(avant, apres, demandes))
    if pf:
        f = [x for x in f if not x.startswith("controle « tour de taille »")]
    if any(d.get("id") == "jupe_drapee" for d in demandes):   # taille et ceinture : les plis sont repris dans la ceinture (verifie par fautes_jupe_drapee)
        f = [x for x in f if not x.startswith(("controle « tour de taille »", "controle « couture de taille »"))]
    if any(d.get("id") == "drape_libre" for d in demandes):   # exception documentee : la piece de tissu se pique au mannequin, elle n'a pas de couture sur le patron
        f = [x for x in f if not x.startswith("Pièce de tissu à draper : piece ajoutee sans bord a coudre")]
    sup = {c["lettre"] for c in apres.coutures if c.get("superpose")}
    if sup:   # fond + drape sont deux epaisseurs : la mesure brute double ; fautes_drape verifie la longueur de chaque epaisseur
        f = [x for x in f if not any(x.startswith(f"couture {L} (") for L in sup)]
    return avant, apres, f


# Cas : (base, demande, pieces attendues, lettres de base qui changent, exceptions de creux, lettres comparees par moitie)
CAS = [
    ("robe_droite", {"id": "bustier", "variante": "droit"}, (), ("manche", "D", "E"), (), ()),
    ("robe_droite", {"id": "bustier", "variante": "coeur"}, (), ("manche", "D", "E"), ("Devant",), ()),
    ("haut_ajuste", {"id": "bustier", "variante": "droit"}, (), ("manche", "D", "E"), (), ()),
    ("haut_ajuste", {"id": "bustier", "variante": "coeur", "reglages": {"baleines": "pinces", "bretelles": "fines"}},
     ("Bretelle",), ("manche", "D", "E"), ("Devant",), ()),
    ("robe_droite", {"id": "bustier", "variante": "droit", "reglages": {"bretelles": "larges", "baleines": "aucune"}},
     ("Bretelle",), ("manche", "D", "E"), (), ()),
    ("robe_droite", {"id": "epaule", "variante": "dos_nu"}, (), ("manche",), ("Dos",), ()),
    ("haut_ajuste", {"id": "epaule", "variante": "dos_nu"}, (), ("manche",), ("Dos",), ()),
    ("robe_droite", {"id": "epaule", "variante": "epaules_denudees"}, (), ("manche", "D", "E"), (), ()),
    ("haut_ajuste", {"id": "epaule", "variante": "epaules_denudees"}, (), ("manche", "D", "E"), (), ()),
    ("robe_droite", {"id": "epaule", "variante": "une_epaule"}, (), ("**",), (), ("D", "E", "F", "G", "H")),
    ("haut_ajuste", {"id": "epaule", "variante": "une_epaule"}, (), ("**",), (), ("D", "E")),
    ("robe_droite", {"id": "epaule", "variante": "cape"}, ("Cape devant", "Cape dos"), (), (), ()),
    ("haut_ajuste", {"id": "epaule", "variante": "cape", "reglages": {"longueur_cm": 35}}, ("Cape devant", "Cape dos"), (), (), ()),
    ("robe_droite", {"id": "asymetrie", "variante": "ourlet"}, (), (), (), ()),
    ("jupe_droite", {"id": "asymetrie", "variante": "ourlet"}, (), (), (), ()),
    ("robe_droite", {"id": "asymetrie", "variante": "encolure"}, (), (), (), ()),
    ("haut_ajuste", {"id": "asymetrie", "variante": "encolure"}, (), (), (), ()),
    ("robe_droite", {"id": "asymetrie", "variante": "panneau", "reglages": {"pose": "devant", "depuis_taille_cm": 22, "hauteur_cm": 12}},
     ("Panneau devant",), (), (), ()),
    ("jupe_droite", {"id": "asymetrie", "variante": "panneau", "reglages": {"pose": "devant"}}, ("Panneau devant",), (), (), ()),
    ("robe_droite", {"id": "asymetrie", "variante": "panneau", "reglages": {"pose": "cote", "depuis_taille_cm": 22}}, ("Panneau côté",), (), (), ()),
    ("jupe_droite", {"id": "asymetrie", "variante": "panneau", "reglages": {"pose": "cote"}}, ("Panneau côté",), (), (), ()),
    ("robe_droite", {"id": "sirene", "variante": "cercle"}, ("Volant devant", "Volant dos"), (), (), ()),
    ("jupe_droite", {"id": "sirene", "variante": "demi_cercle", "reglages": {"depart_repere": "hanche", "depart_cm": 20, "longueur_volant_cm": 35}},
     ("Volant devant", "Volant dos"), (), (), ()),
    ("jupe_evasee", {"id": "sirene", "variante": "cercle", "reglages": {"depart_cm": 4, "longueur_volant_cm": 35}}, ("Volant devant", "Volant dos"), (), (), ()),
    ("robe_droite", {"id": "sirene", "variante": "godets", "reglages": {"godets_par_moitie": 3, "angle_godets": 300}},
     ("Godet de volant devant 1", "Godet de volant devant 3", "Godet de volant dos 3"), (), (), ()),
    ("jupe_droite", {"id": "sirene", "variante": "godets", "reglages": {"godets_par_moitie": 2}},
     ("Godet de volant devant 2", "Godet de volant dos 2"), (), (), ()),
    ("robe_droite", {"id": "godets", "variante": "coutures"}, ("Godet de côté",), (), (), ()),
    ("jupe_droite", {"id": "godets", "variante": "coutures", "reglages": {"hauteur_cm": 20, "largeur_cm": 14}}, ("Godet de côté",), (), (), ()),
    ("jupe_evasee", {"id": "godets", "variante": "coutures"}, ("Godet de côté",), (), (), ()),
    ("jupe_droite", {"id": "godets", "variante": "fentes", "reglages": {"nombre": 2}},
     ("Godet devant 1", "Godet devant 2", "Godet dos 1", "Godet dos 2"), (), (), ()),
    ("robe_droite", {"id": "godets", "variante": "fentes", "reglages": {"nombre": 1, "hauteur_cm": 26}},
     ("Godet devant 1", "Godet dos 1"), (), (), ()),
    ("robe_droite", [{"id": "sirene", "variante": "cercle"}, {"id": "trainee", "variante": "moyenne"}], ("Volant devant", "Volant dos"), (), (), ()),
    ("jupe_droite", [{"id": "sirene", "variante": "demi_cercle", "reglages": {"depart_cm": 7}}, {"id": "trainee", "variante": "courte"}],
     ("Volant devant", "Volant dos"), (), (), ()),
    ("robe_droite", [{"id": "sirene", "variante": "godets", "reglages": {"godets_par_moitie": 3}}, {"id": "trainee", "variante": "longue"}],
     ("Godet de volant dos 3",), (), (), ()),
    ("jupe_cloche", {"id": "trainee", "variante": "moyenne"}, (), (), (), ()),
    ("robe_evasee", {"id": "trainee", "variante": "longue", "reglages": {"longueur_cm": 60}}, (), (), (), ()),
    ("jupe_droite", {"id": "portefeuille", "variante": "croise"},
     ("Jupe devant gauche", "Jupe devant droite", "Ceinture devant gauche", "Ceinture devant droite"), (), (), ()),
    ("jupe_evasee", {"id": "portefeuille", "variante": "croise", "reglages": {"croisement_cm": 24, "cote_dessus": "droite", "biais_cm": 8}},
     ("Jupe devant gauche", "Jupe devant droite"), (), (), ()),
    ("haut_basque", {"id": "asymetrie", "variante": "basque"},
     ("Basque devant gauche", "Basque devant droite", "Basque dos gauche", "Basque dos droite"), (), (), ()),
    ("haut_basque", {"id": "asymetrie", "variante": "basque", "reglages": {"difference_cm": 8, "cote_long": "gauche"}},
     ("Basque devant gauche", "Basque dos droite"), (), (), ()),
    ("robe_droite", {"id": "surjupe", "variante": "amovible"}, ("Surjupe", "Ceinture de surjupe"), (), (), ()),
    ("jupe_droite", {"id": "surjupe", "variante": "amovible", "reglages": {"finition": "parementure", "longueur_cm": 50, "ampleur": 1.6}},
     ("Surjupe", "Parementure de surjupe"), (), (), ()),
    ("haut_ajuste", {"id": "benitier", "variante": "devant"}, ("Doublure de col bénitier devant",), (), ("Devant",), ()),
    ("robe_droite", {"id": "benitier", "variante": "devant", "reglages": {"profondeur_cm": 18, "ampleur_cm": 8}},
     ("Doublure de col bénitier devant",), (), ("Devant",), ()),
    ("robe_droite", {"id": "benitier", "variante": "dos", "reglages": {"finition": "parementure", "profondeur_cm": 10}},
     ("Parementure de col bénitier dos",), (), ("Dos",), ()),
    ("robe_evasee", {"id": "benitier", "variante": "devant_dos"},
     ("Doublure de col bénitier devant", "Doublure de col bénitier dos"), (), ("Devant", "Dos"), ()),
    ("haut_basque", {"id": "benitier", "variante": "devant", "reglages": {"finition": "parementure", "hauteur_finition_cm": 6}},
     ("Parementure de col bénitier devant",), (), ("Devant",), ()),
    ("robe_droite", {"id": "plis_couture", "variante": "couches"}, ("Pli de côté",), (), (), ()),
    ("jupe_droite", {"id": "plis_couture", "variante": "couches", "reglages": {"nombre": 3, "profondeur_cm": 2.5, "sens": "vers_devant", "hauteur_cm": 25}},
     ("Pli de côté",), (), (), ()),
    ("robe_droite", {"id": "plis_couture", "variante": "creux", "reglages": {"profondeur_cm": 3, "hauteur_cm": 20}}, ("Pli de côté",), (), (), ()),
    ("jupe_evasee", {"id": "plis_couture", "variante": "creux", "reglages": {"nombre": 2, "profondeur_cm": 2}}, ("Pli de côté",), (), (), ()),
    ("jupe_droite", {"id": "plis_couture", "variante": "creux"}, ("Pli de côté",), (), (), ()),
    ("robe_droite", {"id": "drape", "variante": "hanche"}, ("Jupe devant haut", "Fond de drapé de hanche", "Drapé de hanche", "Jupe devant bas"), (), (), ()),
    ("jupe_droite", {"id": "drape", "variante": "hanche", "reglages": {"nombre": 3, "profondeur_cm": 2.0, "hauteur_cm": 10, "sens": "vers_le_haut"}},
     ("Fond de drapé de hanche", "Drapé de hanche"), (), (), ()),
    ("haut_ajuste", {"id": "drape", "variante": "buste"}, ("Devant haut", "Fond de drapé de buste", "Drapé de buste"), (), (), ()),
    ("robe_droite", {"id": "drape", "variante": "buste", "reglages": {"nombre": 3, "hauteur_cm": 6, "profondeur_cm": 1.5}},
     ("Devant haut", "Fond de drapé de buste", "Drapé de buste"), (), (), ()),
    ("robe_evasee", {"id": "drape", "variante": "hanche", "reglages": {"depuis_taille_cm": 24}}, ("Fond de drapé de hanche",), (), (), ()),
    ("jupe_droite", {"id": "jupe_drapee", "variante": "plis_cote"},
     ("Jupe devant gauche", "Jupe devant droite", "Ceinture devant gauche", "Ceinture devant droite"), (), (), ()),
    ("jupe_droite", {"id": "jupe_drapee", "variante": "plis_cote", "reglages": {"nombre": 2, "profondeur_cm": 2.0, "cote": "gauche", "sens": "vers_le_milieu"}},
     ("Jupe devant gauche", "Jupe devant droite"), (), (), ()),
    ("jupe_evasee", {"id": "jupe_drapee", "variante": "plis_cote", "reglages": {"nombre": 4, "profondeur_cm": 1.2}},
     ("Jupe devant gauche", "Jupe devant droite"), (), (), ()),
    ("robe_droite", {"id": "drape_libre", "variante": "buste"}, ("Pièce de tissu à draper",), (), (), ()),
    ("haut_ajuste", {"id": "drape_libre", "variante": "buste", "reglages": {"largeur_tissu_cm": 90, "sens_tissu": "droit_fil", "ampleur": 2.5}},
     ("Pièce de tissu à draper",), (), (), ()),
    ("robe_droite", {"id": "drape_libre", "variante": "hanche"}, ("Pièce de tissu à draper",), (), (), ()),
    ("jupe_evasee", {"id": "drape_libre", "variante": "hanche", "reglages": {"largeur_tissu_cm": 45, "marge_ourlet_cm": 2}}, ("Pièce de tissu à draper",), (), (), ()),
]

REFUS = [
    ("jupe_droite", {"id": "bustier", "variante": "droit"}, "ne s'applique pas"),
    ("kaba_simple", {"id": "bustier", "variante": "droit"}, "ne s'applique pas"),
    ("robe_droite", {"id": "bustier", "variante": "droit", "reglages": {"sous_aisselle_cm": 8}}, "trop près"),
    ("robe_droite", {"id": "bustier", "variante": "droit", "reglages": {"couverture_cm": 9}}, "limites"),
    ("robe_droite", [{"id": "bustier", "variante": "droit"}, {"id": "manche", "variante": "evasee"}], "ne vont pas ensemble"),
    ("robe_droite", [{"id": "bustier", "variante": "droit"}, {"id": "epaule", "variante": "cape"}], "ne vont pas ensemble"),
    ("jupe_droite", {"id": "epaule", "variante": "dos_nu"}, "ne s'applique pas"),
    ("robe_droite", {"id": "epaule", "variante": "inconnue"}, "variante inconnue"),
    ("haut_ajuste", {"id": "asymetrie", "variante": "ourlet"}, "n'a pas de jupe"),
    ("jupe_droite", {"id": "asymetrie", "variante": "encolure"}, "n'a pas de devant"),
    ("robe_droite", {"id": "asymetrie", "variante": "ourlet", "reglages": {"difference_cm": 80}}, "trop courte"),
    ("robe_droite", {"id": "asymetrie", "variante": "ourlet", "reglages": {"difference_cm": 100}}, "limites"),
    ("robe_droite", {"id": "asymetrie", "variante": "encolure", "reglages": {"avance_cm": 7}}, "moins de 1,5 cm d'épaule"),
    ("robe_droite", {"id": "asymetrie", "variante": "panneau", "reglages": {"pose": "devant", "depuis_taille_cm": 40, "hauteur_cm": 12}}, "trop près de l'ourlet"),
    ("robe_droite", {"id": "asymetrie", "variante": "panneau", "reglages": {"pose": "cote", "depuis_taille_cm": 50}}, "pas assez de couture de côté"),
    ("haut_ajuste", {"id": "surjupe", "variante": "amovible"}, "ne s'applique pas"),
    ("robe_droite", {"id": "surjupe", "variante": "amovible", "reglages": {"longueur_cm": 100}}, "limites"),
    ("robe_droite", {"id": "surjupe", "variante": "amovible", "reglages": {"ampleur": 1.0}}, "limites"),
    ("haut_ajuste", {"id": "asymetrie", "variante": "inconnue"}, "variante inconnue"),
    ("haut_ajuste", {"id": "sirene", "variante": "cercle"}, "ne s'applique pas"),
    ("haut_ajuste", {"id": "asymetrie", "variante": "basque"}, "n'a pas de basque"),
    ("haut_basque", {"id": "asymetrie", "variante": "basque", "reglages": {"difference_cm": 30}}, "trop courte"),
    ("haut_basque", {"id": "asymetrie", "variante": "basque", "reglages": {"difference_cm": 100}}, "limites"),
    ("robe_droite", {"id": "portefeuille", "variante": "croise"}, "ne s'applique pas"),
    ("jupe_cloche", {"id": "portefeuille", "variante": "croise"}, "ne s'applique pas"),
    ("jupe_droite", {"id": "portefeuille", "variante": "croise", "reglages": {"croisement_cm": 40}}, "recouvriraient"),
    ("jupe_droite", {"id": "portefeuille", "variante": "croise", "reglages": {"croisement_cm": 3}}, "limites"),
    ("jupe_droite", [{"id": "portefeuille", "variante": "croise"}, {"id": "sirene", "variante": "cercle"}], "ne vont pas ensemble"),
    ("haut_ajuste", {"id": "trainee", "variante": "courte"}, "ne s'applique pas"),
    ("robe_droite", {"id": "trainee", "variante": "courte"}, "pas assez de largeur"),
    ("robe_droite", {"id": "trainee", "variante": "enorme"}, "variante inconnue"),
    ("robe_evasee", {"id": "trainee", "variante": "courte", "reglages": {"longueur_cm": 200}}, "limites"),
    ("robe_droite", [{"id": "sirene", "variante": "cercle"}, {"id": "trainee", "variante": "courte"}, {"id": "asymetrie", "variante": "ourlet"}], "ne vont pas ensemble"),
    ("haut_ajuste", {"id": "godets", "variante": "coutures"}, "ne s'applique pas"),
    ("jupe_cloche", {"id": "godets", "variante": "fentes"}, "ne s'applique pas"),
    ("robe_droite", {"id": "godets", "variante": "coutures", "reglages": {"hauteur_cm": 60}}, "jusqu'à la hanche"),
    ("robe_droite", {"id": "godets", "variante": "fentes", "reglages": {"hauteur_cm": 55}}, "jusqu'à la hanche"),
    ("robe_droite", {"id": "godets", "variante": "coutures", "reglages": {"hauteur_cm": 10, "largeur_cm": 40}}, "trop large"),
    ("robe_droite", {"id": "godets", "variante": "fentes", "reglages": {"nombre": 6}}, "à moins de 4 cm"),
    ("robe_droite", [{"id": "godets", "variante": "coutures"}, {"id": "sirene", "variante": "cercle"}], "ne vont pas ensemble"),
    ("jupe_cloche", {"id": "sirene", "variante": "cercle"}, "ne s'applique pas"),
    ("robe_droite", {"id": "sirene", "variante": "cercle", "reglages": {"depart_cm": 1}}, "on ne pourrait pas marcher"),
    ("robe_droite", {"id": "sirene", "variante": "cercle", "reglages": {"depart_cm": 40}}, "dans la hanche"),
    ("robe_droite", {"id": "sirene", "variante": "cercle", "reglages": {"depart_repere": "hanche", "depart_cm": 4}}, "dans la hanche"),
    ("robe_droite", {"id": "sirene", "variante": "cercle", "reglages": {"depart_repere": "hanche", "depart_cm": 35}}, "on ne pourrait pas marcher"),
    ("robe_droite", {"id": "sirene", "variante": "cercle", "reglages": {"longueur_volant_cm": 95}}, "traînerait par terre"),
    ("robe_droite", {"id": "sirene", "variante": "godets", "reglages": {"angle_godets": 100}}, "limites"),
    ("robe_droite", [{"id": "sirene", "variante": "cercle"}, {"id": "asymetrie", "variante": "ourlet"}], "ne vont pas ensemble"),
    ("jupe_droite", {"id": "benitier", "variante": "devant"}, "ne s'applique pas"),
    ("kaba_simple", {"id": "benitier", "variante": "devant"}, "ne s'applique pas"),
    ("robe_droite", {"id": "benitier", "variante": "devant", "reglages": {"profondeur_cm": 3}}, "limites"),
    ("robe_droite", {"id": "benitier", "variante": "devant", "reglages": {"ampleur_cm": 30}}, "limites"),
    ("robe_droite", {"id": "benitier", "variante": "milieu"}, "variante inconnue"),
    ("robe_droite", [{"id": "benitier", "variante": "devant"}, {"id": "bustier", "variante": "droit"}], "ne vont pas ensemble"),
    ("robe_droite", [{"id": "benitier", "variante": "devant"}, {"id": "epaule", "variante": "cape"}], "ne vont pas ensemble"),
    ("robe_droite", [{"id": "benitier", "variante": "devant"}, {"id": "asymetrie", "variante": "encolure"}], "ne vont pas ensemble"),
    ("haut_ajuste", {"id": "plis_couture", "variante": "couches"}, "ne s'applique pas"),
    ("jupe_cloche", {"id": "plis_couture", "variante": "creux"}, "ne s'applique pas"),
    ("robe_droite", {"id": "plis_couture", "variante": "couches", "reglages": {"nombre": 4, "profondeur_cm": 5}}, "maximum"),
    ("robe_droite", {"id": "plis_couture", "variante": "couches", "reglages": {"hauteur_cm": 60}}, "jusqu'à la hanche"),
    ("robe_droite", {"id": "plis_couture", "variante": "couches", "reglages": {"profondeur_cm": 12}}, "limites"),
    ("robe_droite", {"id": "plis_couture", "variante": "inconnue"}, "variante inconnue"),
    ("robe_droite", [{"id": "plis_couture", "variante": "couches"}, {"id": "godets", "variante": "coutures"}], "ne vont pas ensemble"),
    ("robe_droite", [{"id": "plis_couture", "variante": "couches"}, {"id": "sirene", "variante": "cercle"}], "ne vont pas ensemble"),
    ("kaba_simple", {"id": "drape", "variante": "buste"}, "ne s'applique pas"),
    ("jupe_droite", {"id": "drape", "variante": "buste"}, "pas de « Devant »"),
    ("haut_ajuste", {"id": "drape", "variante": "hanche"}, "pas de « Jupe devant »"),
    ("robe_droite", {"id": "drape", "variante": "hanche", "reglages": {"nombre": 8, "profondeur_cm": 3, "hauteur_cm": 8}}, "se chevaucheraient"),
    ("robe_droite", {"id": "drape", "variante": "hanche", "reglages": {"depuis_taille_cm": 9}}, "pince"),
    ("robe_droite", {"id": "drape", "variante": "buste", "reglages": {"hauteur_cm": 14}}, "pince"),
    ("robe_droite", {"id": "drape", "variante": "hanche", "reglages": {"depuis_taille_cm": 44, "hauteur_cm": 20}}, "trop près du bas"),
    ("robe_droite", [{"id": "drape", "variante": "hanche"}, {"id": "bustier", "variante": "droit"}], "ne vont pas ensemble"),
    ("robe_droite", [{"id": "drape", "variante": "hanche"}, {"id": "benitier", "variante": "devant"}], "ne vont pas ensemble"),
    ("robe_droite", {"id": "drape", "variante": "milieu"}, "variante inconnue"),
    ("robe_droite", {"id": "jupe_drapee", "variante": "plis_cote"}, "ne s'applique pas"),
    ("jupe_cloche", {"id": "jupe_drapee", "variante": "plis_cote"}, "ne s'applique pas"),
    ("jupe_droite", {"id": "jupe_drapee", "variante": "plis_cote", "reglages": {"nombre": 3, "profondeur_cm": 2.9}}, "ne tiennent pas"),
    ("jupe_droite", {"id": "jupe_drapee", "variante": "plis_cote", "reglages": {"nombre": 5, "profondeur_cm": 2.2}}, "trop pour une seule moitié"),
    ("jupe_droite", {"id": "jupe_drapee", "variante": "plis_cote", "reglages": {"nombre": 1}}, "limites"),
    ("jupe_droite", [{"id": "jupe_drapee", "variante": "plis_cote"}, {"id": "portefeuille", "variante": "croise"}], "ne vont pas ensemble"),
    ("jupe_droite", [{"id": "jupe_drapee", "variante": "plis_cote"}, {"id": "plis_couture", "variante": "couches"}], "ne vont pas ensemble"),
    ("jupe_droite", {"id": "jupe_drapee", "variante": "milieu"}, "variante inconnue"),
    ("kaba_simple", {"id": "drape_libre", "variante": "buste"}, "ne s'applique pas"),
    ("jupe_droite", {"id": "drape_libre", "variante": "buste"}, "pas de devant et de dos"),
    ("haut_ajuste", {"id": "drape_libre", "variante": "hanche"}, "pas de « Jupe devant »"),
    ("robe_droite", {"id": "drape_libre", "variante": "buste", "reglages": {"largeur_tissu_cm": 10}}, "limites"),
    ("robe_droite", {"id": "drape_libre", "variante": "buste", "reglages": {"ampleur": 9}}, "limites"),
    ("robe_droite", {"id": "drape_libre", "variante": "buste", "reglages": {"sens_tissu": "oblique"}}, "choisir parmi"),
    ("robe_droite", {"id": "drape_libre", "variante": "sculptee"}, "variante inconnue"),
]


def main(args: list[str]) -> int:
    dossier = None
    if "--images" in args:
        i = args.index("--images")
        dossier = Path(args[i + 1])
        args = args[:i] + args[i + 2:]
    cibles = [a for a in args if not a.startswith("--")]
    corps_liste = echantillon(False) if "--un" not in args else echantillon(False)[:1]
    total = echecs = 0
    for base_id, demande, attendues, sauf, exceptions, demi in CAS:
        dems = demande if isinstance(demande, list) else [demande]
        demande = dems[-1]
        if cibles and not any(d["id"] in cibles for d in dems):
            continue
        for k, c in enumerate(corps_liste):
            t = time.time()
            try:
                avant, apres, f = essayer(base_id, c, dems, exceptions=exceptions, demi=demi,
                                          nouvelles_pieces=attendues, sauf_lettres=sauf)
            except Exception as e:  # noqa: BLE001
                f = [f"erreur : {type(e).__name__} : {e}"]
                avant = apres = None
            total += 1
            etiquette = f"{base_id} {'+'.join(d['id'] + '/' + str(d.get('variante', '-')) for d in dems)} {c['id']}"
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
    for base_id, demande, morceau in REFUS:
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
    # test du refus d'un contour qui se croise (sur le bustier en coeur, celui qui avait casse)
    total += 1
    f_croise = autotest_contour_croise()
    if f_croise:
        echecs += 1
        print("ECHEC contour croise :", " ; ".join(f_croise))
    else:
        print("ok    contour croise refuse (et contour valide accepte)")
    # test de detection des deux defauts de « une epaule » (bout d'emmanchure, decrochement)
    total += 1
    f_ep = autotest_une_epaule()
    if f_ep:
        echecs += 1
        print("ECHEC une epaule :", " ; ".join(f_ep))
    else:
        print("ok    une epaule : bout d'emmanchure et decrochement detectes")
    # test de detection des marches de ligne de coupe (bretelle, bas de cape)
    total += 1
    f_m = autotest_marche_coupe()
    if f_m:
        echecs += 1
        print("ECHEC marche de coupe :", " ; ".join(f_m))
    else:
        print("ok    marche de ligne de coupe detectee (bretelle, bas de cape)")
    print(f"{total - echecs}/{total} ok")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
