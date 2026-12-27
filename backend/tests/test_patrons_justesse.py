"""Justesse des patrons sur des corps synthetiques varies (aucune personne
reelle : tests/donnees/corps_synthetiques.json).

Pour chaque modele de base et chaque corps :
- contours : lignes de couture et de coupe sans auto-intersection, la coupe
  contient la couture, la pliure est droite et verticale (symetrie) ;
- tours : la somme des largeurs des pieces aux niveaux mesures retrouve la
  mensuration + aisance ;
- assemblage : les coutures qui se rejoignent ont la meme longueur (ou un
  ecart voulu : embu de manche, fronces) ; le col fait l'encolure ;
- longueur : le vetement a la longueur demandee ;
- planche : les pieces ne se chevauchent pas sur les feuilles.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_patrons_justesse            # 4 corps
    ./venv/Scripts/python.exe -m tests.test_patrons_justesse --tous     # 30 corps, pantalons dans leurs 3 formes
    ... --sortie resultats.jsonl   # ecrit chaque essai, reprend la ou il s'est arrete
    ... --sexe female              # une moitie, pour lancer deux essais en parallele
"""

import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from shapely.geometry import LineString, Polygon, box  # noqa: E402

from app.services import patrons  # noqa: E402
from app.services.patrons import blocs  # noqa: E402
from app.services.patrons import catalogue as cat  # noqa: E402
from app.services.patrons.fiche import couture_de_taille, planche_a4  # noqa: E402
from app.services.patrons.marges import COTE, MONTAGE, OURLET_MANCHE  # noqa: E402

DONNEES = json.loads((Path(__file__).parent / "donnees" / "corps_synthetiques.json").read_text(encoding="utf-8"))
CORPS = DONNEES["corps"]


def echantillon(tous: bool) -> list[dict]:
    if tous:
        # D'abord le median et les extremes de tour de poitrine, puis vers le milieu :
        # une serie interrompue a deja vu les corps les plus differents.
        out = []
        for sexe in ("female", "male"):
            g = [c for c in CORPS if c["sexe"] == sexe]
            tri = sorted((c for c in g if not c["median"]), key=lambda c: c["mesures"]["tour_poitrine"])
            out += [c for c in g if c["median"]]
            while tri:
                out.append(tri.pop())
                if tri:
                    out.append(tri.pop(0))
        return out
    out = []
    for sexe in ("female", "male"):
        g = [c for c in CORPS if c["sexe"] == sexe]
        tri = sorted(g, key=lambda c: c["mesures"]["tour_poitrine"])
        out += [next(c for c in g if c["median"]), tri[-1]]
    return out


def _p(patron, nom):
    return next((x for x in patron.pieces if x.nom == nom), None)


def _haut(p) -> float:
    return float(p.anneau()[:, 1].max()) + p.decalage


def _bas(p) -> float:
    return float(p.anneau()[:, 1].min())


def tours(patron) -> list[tuple[str, float, float, float]]:
    """(nom, tour trace, tour attendu, tolerance) en cm, tour complet."""
    prog, corps = patron.base.programme, patron.corps
    out = []
    if prog in ("jupe_ajustee", "robe_ajustee"):
        d, b = _p(patron, "Jupe devant"), _p(patron, "Jupe dos")
        tour = 0.0
        for p in (d, b):
            y = float(p.anneau()[:, 1].max()) - corps["hips_line"]
            tour += 2 * blocs.largeur_a(p, y)
        out.append(("bassin (jupe)", tour, corps["hips"], 2.0))
    if prog in ("robe_ajustee", "robe_cloche", "haut_ajuste", "haut_basque"):
        # longueur des bords de taille inscrite sur les pieces (hors pinces)
        tour = 2 * sum(couture_de_taille(patron, _p(patron, nom)) for nom in ("Devant", "Dos"))
        out.append(("taille (corsage)", tour, corps["waist"], 2.0))
    if prog == "pantalon":
        c_d = _p(patron, "Ceinture devant")
        c_b = _p(patron, "Ceinture dos")
        taille = 2 * (np.ptp(c_d.anneau()[:, 0]) + np.ptp(c_b.anneau()[:, 0]))
        out.append(("taille (ceinture)", float(taille), corps["waist"], 1.5))
        tour = 0.0
        for nom in ("Pantalon devant", "Pantalon dos"):
            p = _p(patron, nom)
            tour += 2 * blocs.largeur_a(p, float(p.anneau()[:, 1].max()) - corps["hips_line"])
        # au niveau du bassin, les jambes portent aussi un peu de la fourche
        out.append(("bassin (pantalon)", tour, corps["hips"], 6.0))
    if prog in ("robe_ajustee", "robe_cloche", "haut_ajuste", "haut_basque", "ample", "chemise", "senator", "veste"):
        if patron.base.id != "kaba_empiece":
            tour = 0.0
            ok = True
            for nom in ("Devant", "Dos"):
                p = _p(patron, nom)
                y = _haut(p) - corps["_bust_line"] if "_bust_line" in corps else _haut(p) - corps["bust_line"]
                emp = _p(patron, f"Empiècement {nom.lower()}")
                if y > p.anneau()[:, 1].max() and emp is not None:
                    p, y = emp, _haut(emp) - corps["bust_line"]
                if not p.anneau()[:, 1].min() < y < p.anneau()[:, 1].max():
                    ok = False
                    break
                w = blocs.largeur_a(p, y)
                if patron.base.programme in ("chemise", "veste") and nom == "Devant":
                    w -= 2.5 if prog == "veste" else 1.75  # croisure
                    tour += p.quantite * w
                else:
                    tour += 2 * w
            if ok:
                if prog in ("robe_ajustee", "robe_cloche", "haut_ajuste", "haut_basque"):
                    out.append(("poitrine", tour, corps["bust"], 6.0))
                else:  # vetement droit ou evase : jamais plus etroit que corps + aisance, evasement permis
                    out.append(("poitrine (au moins)", min(tour, corps["bust"]) if tour >= corps["bust"] - 2 else tour,
                                corps["bust"], 2.0))
    if prog == "boubou_femme":
        d = _p(patron, "Devant")
        piqure = next(r for r, t in d.reperes if t.startswith("piqûre"))
        out.append(("poitrine (piqûre x4, aisance 24)", 4 * float(piqure[2][0] - d.anneau()[:, 0].min()),
                    patron.mesures["tour_poitrine"] + 24, 1.0))
    if prog == "sirene":
        for niveau, mesure, aisance in (("poitrine", "tour_poitrine", patron.aisances.get("chest", 2)),
                                        ("taille", "tour_taille", patron.aisances.get("chest", 2)),
                                        ("bassin", "tour_bassin", patron.aisances.get("chest", 2) + 1)):
            y = patron.niveaux["hauteur"][niveau]
            tour = sum(2 * blocs.largeur_a(p, _bas(p) + y) for p in patron.pieces)
            out.append((niveau + " (robe)", tour, patron.mesures[mesure] + aisance, 0.6))
    return out


def assemblage(patron) -> list[str]:
    """Coutures dont les longueurs ne s'assemblent pas."""
    fautes = []
    taille = ("Ceinture", "Devant", "Dos")
    for c in patron.coutures:
        a, b = c["longueur_1"], c["longueur_2"]
        ecart = abs(a - b)
        noms = (c["piece_1"], c["piece_2"])
        if ecart <= 0.5:
            continue
        if c.get("manche") and ecart <= 4.5:
            continue  # embu de tete de manche
        if (patron.base.programme in ("robe_ajustee", "robe_cloche", "haut_ajuste", "haut_basque")
                and set(noms) == {"Devant", "Dos"} and ecart <= 1.6):
            continue  # cote du corsage ajuste : ecart signale dans la fiche, a recouper
        if any(n.startswith("Empiècement") for n in noms) and b >= a:
            continue  # fronces voulues
        if max(a, b) / max(min(a, b), 0.1) > 1.15 and any(n.startswith(("Jupe", "Étage")) for n in noms):
            continue  # fronces (etages)
        if all(n.startswith(("Jupe", "Pantalon")) for n in noms) and ecart <= 3:
            continue  # embu dos signale dans la fiche
        fautes.append(f"{c['lettre']} {noms[0]} {a} / {noms[1]} {b}")
    return fautes


def contours(patron) -> list[str]:
    fautes = []
    for p in patron.pieces:
        couture = p.polygone()
        coupe = Polygon(p.coupe)
        if not couture.is_valid:
            fautes.append(f"{p.nom} : couture qui se recoupe")
            continue
        if not coupe.is_valid:
            fautes.append(f"{p.nom} : coupe qui se recoupe")
        if couture.difference(coupe.buffer(0.05)).area > 0.5:
            fautes.append(f"{p.nom} : la coupe ne contient pas la couture")
        for a in p.aretes:
            if a.role == "pli" and np.ptp(a.pts[:, 0]) > 0.05:
                fautes.append(f"{p.nom} : pliure non verticale")
            if a.role != "pli" and a.marge <= 0:
                fautes.append(f"{p.nom} : bord sans valeur de couture")
            if p.nom.startswith("Pantalon") and a.nom_bord in ("encolure", "emmanchure"):
                fautes.append(f"{p.nom} : fourche prise pour une encolure")
    return fautes


def longueur(patron) -> list[str]:
    prog = patron.base.programme
    voulu = patron.style.get("longueur_cm")
    if not voulu:
        return []
    if any("pour ne pas toucher le sol" in r for r in patron.remarques):
        return []
    if prog in ("jupe_ajustee", "jupe_cloche"):
        # milieu devant (pliure), de la ligne de taille a l'ourlet, ceinture non comprise
        h = next(a for a in _p(patron, "Jupe devant").aretes if a.role == "pli").longueur
        tol = 2.0
    elif prog == "pantalon":
        h = float(np.ptp(_p(patron, "Pantalon devant").anneau()[:, 1]))
        tol = 2.5
    elif prog == "ample_etages":
        # dos du haut et etages du dos poses bout a bout, moins la nuque sous l'epaule
        h = sum(float(np.ptp(p.anneau()[:, 1])) for p in patron.pieces
                if p.nom == "Dos" or (p.nom.startswith("Étage") and p.nom.endswith(" dos"))) - 2.0
        tol = 1.0
    elif prog in ("boubou_femme", "agbada"):
        h = float(np.ptp(_p(patron, "Dos").anneau()[:, 1]))
        tol = 0.2
    elif prog == "sirene":
        h = patron.niveaux["hauteur"]["taille"]
        tol = 0.1
    elif prog in ("ample", "chemise", "senator", "veste"):
        d = _p(patron, "Dos")
        # de la nuque (environ 2 cm sous le haut de l'epaule) a l'ourlet
        h = float(d.anneau()[:, 1].max() - d.anneau()[:, 1].min()) + d.decalage - 2.0
        tol = 1.0
    else:
        return []
    return [] if abs(h - voulu) <= tol else [f"longueur {h:.1f} pour {voulu} demandés"]


def saillie_fourche(p, hauteur_bassin: float) -> float:
    """Ce qu'une jambe gagne en largeur du bassin a son propre point de fourche.
    Le dos du pantalon est remonte de 10 % de la hauteur de bassin (hipline_ext = 1,1
    dans GarmentCode) : ses niveaux se comptent depuis sa ligne de taille, pas depuis
    le haut de la piece."""
    a = p.anneau()

    def bords(y):
        seg = LineString([(a[:, 0].min() - 5, y), (a[:, 0].max() + 5, y)]).intersection(p.polygone())
        xs = [q[0] for g in getattr(seg, "geoms", [seg]) for q in g.coords]
        return min(xs), max(xs)

    taille = a[:, 1].max() - (blocs.MONTEE_DOS * hauteur_bassin if p.nom.endswith("dos") else 0.0)
    y_h = taille - hauteur_bassin
    g, d = bords(y_h)
    zone = a[(a[:, 1] < y_h) & (a[:, 1] > y_h - 30)]
    cote = 1 if zone[:, 0].max() - d > g - zone[:, 0].min() else -1
    pointe = zone[np.argmax(cote * zone[:, 0])]
    return float(cote * (pointe[0] - (d if cote == 1 else g)))


def coupe_metier(patron) -> list[str]:
    """Regles de coupe : fourche dos plus longue que la fourche devant, genou
    proche du bas, cintrage du senator."""
    fautes = []
    prog = patron.base.programme
    if prog == "pantalon" and patron.style.get("forme", "droit") != "large":
        saillies, genou, bas = {}, 0.0, 0.0
        for nom in ("Pantalon devant", "Pantalon dos"):
            p = _p(patron, nom)
            a = p.anneau()
            haut, pied = float(a[:, 1].max()), float(a[:, 1].min())
            y_f = haut - patron.corps["hips_line"] - patron.corps["crotch_hip_diff"]
            saillies[nom] = blocs.largeur_a(p, y_f + 0.5) - blocs.largeur_a(p, haut - patron.corps["hips_line"])
            y_g = patron.mesures.get("hauteur_genou") or (
                patron.mesures.get("hauteur_bassin", 20) + patron.mesures.get("longueur_jupe", 32))
            genou += blocs.largeur_a(p, haut - y_g)
            bas += blocs.largeur_a(p, pied + 0.3)
        if saillies["Pantalon dos"] < saillies["Pantalon devant"] - 0.5:
            fautes.append(f"fourche dos {saillies['Pantalon dos']:.1f} plus courte que devant {saillies['Pantalon devant']:.1f}")
        # Second controle, a cote du premier : pointe de fourche mesuree au vrai niveau de chaque
        # piece (le dos monte au-dessus de la taille). Reference FreeSewing Titan : 6,9 cm au dos
        # pour 4,7 a 4,9 devant, soit 1,4 a 1,5 fois.
        pointe_dos = saillie_fourche(_p(patron, "Pantalon dos"), patron.corps["hips_line"])
        pointe_devant = saillie_fourche(_p(patron, "Pantalon devant"), patron.corps["hips_line"])
        if pointe_dos < 1.3 * pointe_devant:
            fautes.append(f"pointe de fourche dos {pointe_dos:.1f} inférieure à 1,3 fois le devant {pointe_devant:.1f}")
        mini = 0.72 * patron.corps["leg_circ"] + 6.0
        if genou > max(bas + 7.5, mini + 2.5):
            fautes.append(f"genou {genou:.1f} pour un bas de {bas:.1f}")
    if prog == "senator" and patron.style.get("cintrage") == "cintre":
        d = _p(patron, "Devant")
        haut = float(d.anneau()[:, 1].max()) + d.decalage
        poitrine = blocs.largeur_a(d, haut - patron.corps["bust_line"])
        taille = blocs.largeur_a(d, haut - patron.corps["waist_over_bust_line"])
        if patron.mesures.get("tour_poitrine", 0) - patron.mesures.get("tour_taille", 0) > 6 and taille >= poitrine - 0.3:
            fautes.append(f"senator non cintré : taille {taille:.1f}, poitrine {poitrine:.1f}")
    return fautes


def coutures_et_valeurs(patron) -> list[str]:
    """Lettres de couture completes et valeurs de couture coherentes avec la fiche."""
    fautes = []
    prog = patron.base.programme
    # Ceinture : tout son bord du bas se coud a la jupe ou au pantalon, donc porte une lettre.
    for p in patron.pieces:
        if p.nom.startswith("Ceinture"):
            bas = float(p.anneau()[:, 1].min())
            if any(a.role != "pli" and np.allclose(a.pts[:, 1], bas, atol=0.05) and not a.lettre for a in p.aretes):
                fautes.append(f"{p.nom} : une partie du bord de taille n'a pas de lettre de couture")
    # Une consigne qui chiffre une couture partielle doit etre celle de la liste des coutures.
    for r in patron.remarques:
        m = re.search(r"coudre seulement les (\d+(?:,\d+)?) cm", r)
        if m:
            voulu = float(m.group(1).replace(",", "."))
            for c in patron.coutures:
                if c["lettre"] == "B" and abs(c["longueur_1"] - voulu) > 0.5:
                    fautes.append(f"couture B {c['longueur_1']} cm pour {voulu:g} cm cousus dans la consigne")
        m = re.search(r"ajouter (\d+(?:,\d+)?) cm de couture au milieu", r)
        if m and abs(float(m.group(1).replace(",", ".")) - COTE) > 0.01:
            fautes.append(f"consigne milieu dos {m.group(1)} cm, valeur des côtés {COTE:g} cm")
    if prog == "sirene":  # meme valeur au bord superieur de toutes les pieces
        hauts = set()
        ymax = max(float(p.anneau()[:, 1].max()) for p in patron.pieces)
        for p in patron.pieces:
            for a in p.aretes:
                if a.role != "pli" and np.allclose(a.pts[:, 1], ymax, atol=0.05):
                    hauts.add(round(a.marge, 2))
        if len(hauts) > 1:
            fautes.append(f"valeurs de couture différentes au bord supérieur de la robe : {sorted(hauts)}")
    if prog == "boubou_femme":  # ouverture de la main : ourlet de manche
        for p in patron.pieces:
            for a in p.aretes:
                if a.role == "ourlet_manche" and abs(a.marge - OURLET_MANCHE) > 0.01:
                    fautes.append(f"{p.nom} : ouverture de la main à {a.marge:g} cm au lieu de {OURLET_MANCHE:g}")
    if prog == "veste":  # le bord du devant sur lequel se coud la parementure
        bords = [a for p in patron.pieces for a in p.aretes if a.nom_bord == "parementure"]
        if not bords or any(abs(a.marge - MONTAGE) > 0.01 for a in bords):
            fautes.append(f"bord du devant de la veste : valeur {[a.marge for a in bords]} au lieu de {MONTAGE:g}")
    return fautes


def planche(patron) -> list[str]:
    poses, col, lig, feuilles, total = planche_a4(patron.pieces)
    boites = [box(x, y, x + l, y + h) for _, x, y, l, h in poses]
    for i in range(len(boites)):
        for j in range(i + 1, len(boites)):
            if boites[i].intersection(boites[j]).area > 1:
                return ["pièces qui se chevauchent sur la planche"]
    return []


FORMES = ("droit", "fusele", "large")


def essai(base, corps, style=None) -> dict:
    t = time.time()
    forme = (style or {}).get("forme")
    r = {"base": base.id + (f"/{forme}" if forme else ""), "corps": corps["id"], "fautes": [], "tours": []}
    try:
        p = patrons.generer(base.id, corps["mesures"], style)
        if forme and p.style.get("forme") != forme:
            r["fautes"].append(f"forme {forme} demandée, {p.style.get('forme')} tracée")
    except Exception as e:  # noqa: BLE001
        r["fautes"].append(f"génération : {type(e).__name__} {e}")
        return r
    r["fautes"] += [f"contrôle {c['controle']} : {c['detail']}" for c in p.controles if c["statut"] == "echec"]
    r["a_verifier"] = [f"{c['controle']} : {c['detail']}" for c in p.controles if c["statut"] == "a_verifier"]
    try:
        r["fautes"] += contours(p) + assemblage(p) + longueur(p) + coupe_metier(p) + coutures_et_valeurs(p) + planche(p)
        for nom, trace, attendu, tol in tours(p):
            r["tours"].append([nom, round(float(trace - attendu), 2), tol])
            if abs(trace - attendu) > tol:
                r["fautes"].append(f"tour {nom} : {trace:.1f} pour {attendu:.1f} cm")
    except Exception as e:  # noqa: BLE001
        r["fautes"].append(f"mesure : {type(e).__name__} {e}")
    r["s"] = round(time.time() - t, 1)
    return r


def main() -> None:
    tous = "--tous" in sys.argv
    sortie = Path(sys.argv[sys.argv.index("--sortie") + 1]) if "--sortie" in sys.argv else None
    faits = {}
    if sortie and sortie.exists():
        for ligne in sortie.read_text(encoding="utf-8").splitlines():
            x = json.loads(ligne)
            faits[(x["base"], x["corps"])] = x
    resultats = []
    sexe = sys.argv[sys.argv.index("--sexe") + 1] if "--sexe" in sys.argv else None
    for corps in [c for c in echantillon(tous) if sexe in (None, c["sexe"])]:
        for base in cat.BASES:
            if (base.genre == "femme") != (corps["sexe"] == "female"):
                continue
            # Avec --tous, les pantalons sont aussi essayes dans leurs trois formes.
            styles = [{"forme": f} for f in FORMES] if tous and "forme" in base.style_defaut else [None]
            for style in styles:
                cle = base.id + (f"/{style['forme']}" if style else "")
                r = faits.get((cle, corps["id"]))
                if r is None:
                    r = essai(base, corps, style)
                    if sortie:
                        with sortie.open("a", encoding="utf-8") as f:
                            f.write(json.dumps(r, ensure_ascii=False) + "\n")
                    print(("  ok   " if not r["fautes"] else "  FAIL ") + f"{cle} / {corps['id']}"
                          + ("" if not r["fautes"] else " : " + " ; ".join(r["fautes"][:4])), flush=True)
                resultats.append(r)
    mauvais = [r for r in resultats if r["fautes"]]
    print(f"{len(resultats)} patrons, {len(mauvais)} en échec", flush=True)
    print("FIN", flush=True)
    sys.exit(1 if mauvais else 0)


if __name__ == "__main__":
    main()
