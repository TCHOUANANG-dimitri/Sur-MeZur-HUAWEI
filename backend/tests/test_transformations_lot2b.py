"""Tests du lot 2 (suite) : empiecements, volants du bas, plis (24/12/2026). Les cols tailleur et chale sont dans test_transformations_lot2.py.

Memes outils que le lot 1 et le lot 2 (fautes_de, fautes_assemblage, fautes_pieces_perdues, fautes_fermeture) + des controles propres :
- empiecement : les deux morceaux couvrent exactement la piece d'origine (aire), la ligne se coud de meme longueur des deux cotes,
  la profondeur au bord exterieur est celle demandee, les pinces sont toutes conservees, creux et coins rentrants admis = ceux de la forme ;
- volant : la jupe est raccourcie de la hauteur du volant, la couture du volant a la longueur du bord (cercle) ou ampleur x (droit froncé,
  couture declaree froncee), les deux volants se cousent de meme hauteur ;
- plis : la taille et l'ourlet gagnent n x (2 p) (plat) ou n x (4 p) (creux), les coutures de cote ne changent pas, repères pli par pli,
  la couture de taille est declaree plissee ; religieuse : contour inchange, n plis reperes ; soleil : rien de trace, remarque de calcul.

Usage (depuis backend/) :
    python -m tests.test_transformations_lot2b                 # 4 corps
    python -m tests.test_transformations_lot2b empiecement     # une transformation
    python -m tests.test_transformations_lot2b --un            # 1 corps (S0025)
    ... --images dossier
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from app.services.patrons import moteur  # noqa: E402
from tests.test_transformations_lot1 import (  # noqa: E402
    _longueur_par_noms, angles_rentrants, essayer as essayer_lot1, etat_de, fautes_assemblage, fautes_creux, fautes_de,
    fautes_pieces_perdues, profondeur_creux, lettres)
from tests.test_transformations_lot2 import _dem, _piece, corps_liste, fautes_fermeture  # noqa: E402

# --- Controles ------------------------------------------------------------------------------------------------------


def _hauteur_p(p) -> float:
    a = p.anneau()
    return float(a[:, 1].max() - a[:, 1].min())


def _top(p) -> float:
    return float(p.anneau()[:, 1].max())


def fautes_empiecement(avant, apres, demande: dict) -> list[str]:
    fautes = fautes_fermeture(apres)
    v = demande["variante"]
    reg = demande.get("reglages", {})
    ou = reg.get("ou", "devant_et_dos")
    p = float(reg.get("profondeur_cm", 18.0))
    creux = 0.0 if v == "droit" else float(reg.get("creux_cm", 5.0))
    cibles = {"devant": ["Devant"], "dos": ["Dos"], "devant_et_dos": ["Devant", "Dos"], "hanches": ["Jupe devant", "Jupe dos"]}[ou]
    nouv = {c["lettre"]: c for c in apres.coutures if c["lettre"] not in {k["lettre"] for k in avant.coutures}}
    if len(nouv) != len(cibles):
        fautes.append(f"{len(nouv)} couture(s) nouvelle(s) au lieu de {len(cibles)}")
    for nom in cibles:
        haut_nom = ("Jupe empiècement " + nom.split(" ", 1)[1]) if nom.startswith("Jupe") else f"Empiècement {nom.lower()}"
        h, b, o = _piece(apres, haut_nom), _piece(apres, nom), _piece(avant, nom)
        if h is None or b is None:
            fautes.append(f"{nom} : morceaux absents ({haut_nom})")
            continue
        aire = h.polygone().area + b.polygone().area
        if abs(aire - o.polygone().area) > 0.5:
            fautes.append(f"{nom} : aire {aire:.1f} cm2 apres, {o.polygone().area:.1f} avant")
        # ligne de decoupe : bords cousus entre les deux morceaux
        cs = [c for c in nouv.values() if {c["piece_1"], c["piece_2"]} == {haut_nom, nom}]
        if len(cs) != 1:
            fautes.append(f"{nom} : {len(cs)} couture(s) entre l'empiecement et la piece")
            continue
        c = cs[0]
        lh = _longueur_par_noms(apres, [haut_nom], c["lettre"])
        lb = _longueur_par_noms(apres, [nom], c["lettre"])
        if abs(lh - lb) > 0.1 or abs(c["longueur_1"] - c["longueur_2"]) > 0.1:
            fautes.append(f"{nom} : ligne de decoupe {lh:.2f} / {lb:.2f} cm")
        # profondeur au bord exterieur : le point de la ligne le plus eloigne de la pliure
        pli = next(a for a in o.aretes if a.role == "pli")
        xp = float(pli.pts[:, 0].mean())
        bord = [a for a in b.aretes if a.lettre == c["lettre"]]
        pts = np.vstack([a.pts for a in bord])
        loin = pts[int(np.argmax(np.abs(pts[:, 0] - xp)))]
        if abs((_top(o) - float(loin[1])) - p) > 0.15:
            fautes.append(f"{nom} : profondeur au bord {_top(o) - float(loin[1]):.2f} cm au lieu de {p} cm")
        milieu = pts[int(np.argmin(np.abs(pts[:, 0] - xp)))]
        if abs((_top(o) - float(milieu[1])) - (p + creux)) > 0.15:
            fautes.append(f"{nom} : profondeur au milieu {_top(o) - float(milieu[1]):.2f} cm au lieu de {p + creux} cm")
        # pinces : toutes gardees
        if len(h.pinces) + len(b.pinces) != len(o.pinces):
            fautes.append(f"{nom} : {len(h.pinces) + len(b.pinces)} pince(s) apres, {len(o.pinces)} avant")
        # creux et coins rentrants : ceux de la forme
        da, ra = profondeur_creux(o.polygone()), angles_rentrants(o.polygone())
        for q in (h, b):
            if not q.polygone().is_valid:
                fautes.append(f"{q.nom} : contour qui se recoupe")
                continue
            if profondeur_creux(q.polygone()) > da + creux + 1.5:
                fautes.append(f"{q.nom} : creux de {profondeur_creux(q.polygone()):.1f} cm (forme : {creux} cm)")
            if angles_rentrants(q.polygone()) > ra + (3 if v == "carre" else 1):
                fautes.append(f"{q.nom} : {angles_rentrants(q.polygone())} coin(s) rentrant(s) au lieu de {ra}")
        for q in (h, b):
            for rep in ("cran de milieu", "cran de côté"):
                if not any(rep in t for _, t in q.reperes):
                    fautes.append(f"{q.nom} : repere « {rep} » absent")
    return fautes


def fautes_volant(avant, apres, demande: dict) -> list[str]:
    fautes = fautes_fermeture(apres)
    v = demande["variante"]
    reg = demande.get("reglages", {})
    h = float(reg.get("hauteur_cm", 18.0))
    ampl = float(reg.get("ampleur", 2.0))
    nouv = [c for c in apres.coutures if c["lettre"] not in {k["lettre"] for k in avant.coutures}]
    if v == "cascade":
        n = int(reg.get("etages", 2))
        for cote, jupe in (("devant", "Jupe devant"), ("dos", "Jupe dos")):
            o, j = _piece(avant, jupe), _piece(apres, jupe)
            ha, hb = float(o.anneau()[:, 1].max() - o.anneau()[:, 1].min()), float(j.anneau()[:, 1].max() - j.anneau()[:, 1].min())
            if abs((ha - hb) - h) > 0.1:
                fautes.append(f"{jupe} : raccourcie de {ha - hb:.2f} cm au lieu de {h} cm")
            amont, bord = jupe, _longueur_par_noms(apres, [jupe], next((c["lettre"] for c in nouv if c["piece_1"] == jupe), ""))
            for k in range(1, n + 1):
                nom = f"Volant {k} {cote}"
                f = _piece(apres, nom)
                cs = [c for c in nouv if c["piece_1"] == amont and c["piece_2"] == nom]
                if f is None or len(cs) != 1:
                    fautes.append(f"{nom} : piece ou couture avec {amont} absente")
                    break
                c = cs[0]
                if not c.get("froncee") or abs(c["longueur_2"] / c["longueur_1"] - ampl) > 0.02:
                    fautes.append(f"{nom} : couture {c['longueur_1']} / {c['longueur_2']} cm (ampleur attendue {ampl}, froncee)")
                if abs(c["longueur_1"] - bord) > 0.15:
                    fautes.append(f"{nom} : bord de l'etage du dessus {bord:.1f} cm, couture {c['longueur_1']} cm")
                if abs(_hauteur_p(f) - h / n) > 0.05:
                    fautes.append(f"{nom} : hauteur {_hauteur_p(f):.2f} cm au lieu de {h / n:.2f} cm")
                if (k == n) != any(a.role == "ourlet_fin" for a in f.aretes):
                    fautes.append(f"{nom} : ourlet fin au mauvais etage")
                amont, bord = nom, float(np.ptp(f.anneau()[:, 0]))        # etage droit : largeur de la bande = longueur de son bas
        for k in range(1, n + 1):
            cs = [c for c in nouv if {c["piece_1"], c["piece_2"]} == {f"Volant {k} devant", f"Volant {k} dos"}]
            if len(cs) != 1 or abs(cs[0]["longueur_1"] - h / n) > 0.3 or abs(cs[0]["longueur_1"] - cs[0]["longueur_2"]) > 0.3:
                fautes.append(f"etage {k} : couture de cote absente ou de longueur differente de la hauteur")
        return fautes
    for jupe, vol in (("Jupe devant", "Volant devant"), ("Jupe dos", "Volant dos")):
        o, j, f = _piece(avant, jupe), _piece(apres, jupe), _piece(apres, vol)
        if j is None or f is None:
            fautes.append(f"{jupe} / {vol} absent")
            continue
        ha, hb = float(o.anneau()[:, 1].max() - o.anneau()[:, 1].min()), float(j.anneau()[:, 1].max() - j.anneau()[:, 1].min())
        if abs((ha - hb) - h) > 0.1:
            fautes.append(f"{jupe} : raccourcie de {ha - hb:.2f} cm au lieu de {h} cm")
        cs = [c for c in nouv if {c["piece_1"], c["piece_2"]} == {jupe, vol}]
        if len(cs) != 1:
            fautes.append(f"{jupe} : {len(cs)} couture(s) avec le volant")
            continue
        c = cs[0]
        bord_j = _longueur_par_noms(apres, [jupe], c["lettre"])
        bord_v = _longueur_par_noms(apres, [vol], c["lettre"])
        if v == "droit_fronce":
            if not c.get("froncee"):
                fautes.append(f"{jupe} : couture du volant non declaree froncee")
            if abs(bord_v / bord_j - ampl) > 0.02:
                fautes.append(f"{jupe} : volant {bord_v:.1f} cm sur {bord_j:.1f} cm (ampleur {bord_v / bord_j:.2f} au lieu de {ampl})")
        else:
            if c.get("froncee") or abs(bord_v - bord_j) > 0.3:
                fautes.append(f"{jupe} : couture du volant {bord_j:.2f} / {bord_v:.2f} cm")
        if not any(a.role == "ourlet_fin" for a in f.aretes):
            fautes.append(f"{vol} : ourlet fin absent")
    cotes = [c for c in nouv if {c["piece_1"], c["piece_2"]} == {"Volant devant", "Volant dos"}]
    if len(cotes) != 1 or abs(cotes[0]["longueur_1"] - cotes[0]["longueur_2"]) > 0.3:
        fautes.append("volants : couture de cote absente ou inegale")
    elif abs(cotes[0]["longueur_1"] - h) > 0.3:
        fautes.append(f"volants : couture de cote {cotes[0]['longueur_1']} cm au lieu de {h} cm de haut")
    return fautes


def fautes_plis(avant, apres, demande: dict) -> list[str]:
    fautes = fautes_fermeture(apres)
    v = demande["variante"]
    reg = demande.get("reglages", {})
    n = int(reg.get("nombre", 2))
    p = float(reg.get("profondeur_cm", 1.5))
    if v in ("plats", "creux"):
        ajout = (2.0 if v == "plats" else 4.0) * p
        la, lb = lettres(avant), lettres(apres)
        for nom in ("Jupe devant", "Jupe dos"):
            o, j = _piece(avant, nom), _piece(apres, nom)
            top_o = [e for e in o.aretes if e.lettre and e.pts[:, 1].mean() > _top(o) - 0.5 and abs(e.pts[0, 1] - e.pts[-1, 1]) < 0.5]
            top_j = [e for e in j.aretes if e.lettre and e.pts[:, 1].mean() > _top(j) - 0.5 and abs(e.pts[0, 1] - e.pts[-1, 1]) < 0.5]
            lo, lj = sum(e.longueur for e in top_o), sum(e.longueur for e in top_j)
            if abs((lj - lo) - n * ajout) > 0.2:
                fautes.append(f"{nom} : taille +{lj - lo:.2f} cm au lieu de +{n * ajout:g} cm")
            bas_o = [e for e in o.aretes if not e.lettre and e.role == "" and e.pts[:, 1].mean() < o.anneau()[:, 1].min() + 0.5]
            bas_j = [e for e in j.aretes if not e.lettre and e.role == "" and e.pts[:, 1].mean() < j.anneau()[:, 1].min() + 0.5]
            if abs((sum(e.longueur for e in bas_j) - sum(e.longueur for e in bas_o)) - n * ajout) > 0.2:
                fautes.append(f"{nom} : ourlet +{sum(e.longueur for e in bas_j) - sum(e.longueur for e in bas_o):.2f} cm au lieu de +{n * ajout:g} cm")
            if abs(float(j.anneau()[:, 1].max() - j.anneau()[:, 1].min()) - float(o.anneau()[:, 1].max() - o.anneau()[:, 1].min())) > 0.05:
                fautes.append(f"{nom} : hauteur changee")
            lignes = [t for _, t in j.reperes if t.split(" ", 1)[-1] in (("pli",) if v == "plats" else ("a pli", "b pli"))]
            if len(lignes) != n * (1 if v == "plats" else 2):
                fautes.append(f"{nom} : {len(lignes)} ligne(s) de pli reperee(s) pour {n} pli(s)")
        # coutures de cote : inchangees ; couture de taille : declaree plissee
        for k, x in la.items():
            c = next((c for c in apres.coutures if c["lettre"] == k), None)
            if c is None:
                continue
            if abs(lb.get(k, 0.0) - x) > 0.6 and not c.get("froncee"):
                fautes.append(f"couture {k} : {x:.1f} -> {lb.get(k, 0.0):.1f} cm sans etre declaree plissee")
        if not any(c.get("froncee") for c in apres.coutures):
            fautes.append("couture de taille non declaree plissee")
        if not any(t.startswith("Plis") for t in apres.remarques):
            fautes.append("remarque de plis absente")
    elif v == "religieuse":
        nom = "Dos" if reg.get("ou") == "dos" else "Devant"
        o, j = _piece(avant, nom), _piece(apres, nom)
        if len(o.aretes) != len(j.aretes) or any(np.abs(a.pts - b.pts).max() > 1e-9 for a, b in zip(o.aretes, j.aretes)):
            fautes.append(f"{nom} : le contour a change (il doit rester le meme)")
        lignes = [t for _, t in j.reperes if t.startswith("pli religieuse")]
        if len(lignes) != n:
            fautes.append(f"{nom} : {len(lignes)} pli(s) repere(s) au lieu de {n}")
        if len(apres.pieces) != len(avant.pieces):
            fautes.append("pieces ajoutees ou retirees")
        txt = next((t for t in apres.remarques if t.startswith("Plis religieuse")), "")
        if f"{2 * p:g}".replace(".", ",") not in txt:
            fautes.append("remarque : le supplement de tissu (2 x profondeur) n'est pas ecrit")
    else:
        if len(apres.pieces) != len(avant.pieces) or any(len(a.aretes) != len(b.aretes) for a, b in zip(avant.pieces, apres.pieces)):
            fautes.append("plis soleil : aucune piece ne doit changer")
        txt = next((t for t in apres.remarques if t.startswith("Plis soleil")), "")
        if "CALCUL DU TISSU" not in txt or "rayon intérieur" not in txt:
            fautes.append("plis soleil : calcul du tissu absent")
    return fautes


# --- Cas ---------------------------------------------------------------------------------------------------------------

EMP_HAUT = ("Empiècement devant", "Empiècement dos")
EMP_BAS = ("Jupe empiècement devant", "Jupe empiècement dos")
CAS: list[tuple] = []
for _v in ("droit", "arrondi", "v", "carre"):
    CAS.append(("haut_ajuste", _dem("empiecement", _v), EMP_HAUT))
CAS += [
    ("haut_ajuste", _dem("empiecement", "droit", ou="dos", profondeur_cm=12.0), ("Empiècement dos",)),
    ("haut_ajuste", _dem("empiecement", "arrondi", ou="devant", profondeur_cm=20.0, creux_cm=8.0), ("Empiècement devant",)),
    ("haut_ajuste", _dem("empiecement", "v", ou="devant", profondeur_cm=22.0, creux_cm=10.0), ("Empiècement devant",)),
    ("robe_droite", _dem("empiecement", "carre", ou="devant", profondeur_cm=20.0, largeur_cm=20.0), ("Empiècement devant",)),
    ("robe_droite", _dem("empiecement", "arrondi"), EMP_HAUT),
    ("kaba_simple", _dem("empiecement", "droit", profondeur_cm=24.0), EMP_HAUT),
    ("kaba_simple", _dem("empiecement", "arrondi", ou="devant", profondeur_cm=26.0), ("Empiècement devant",)),
    ("jupe_droite", _dem("empiecement", "droit", ou="hanches", profondeur_cm=20.0), EMP_BAS),
    ("jupe_droite", _dem("empiecement", "arrondi", ou="hanches", profondeur_cm=20.0, creux_cm=4.0), EMP_BAS),
    ("jupe_droite", _dem("empiecement", "v", ou="hanches", profondeur_cm=20.0, creux_cm=6.0), EMP_BAS),
    ("robe_droite", _dem("empiecement", "carre", ou="hanches", profondeur_cm=20.0, creux_cm=4.0, largeur_cm=14.0), EMP_BAS),
]
VOL = ("Volant devant", "Volant dos")
for _v in ("droit_fronce", "cercle", "demi_cercle"):
    CAS.append(("jupe_droite", _dem("volant", _v), VOL))
CASC = lambda n: tuple(f"Volant {k} {c}" for c in ("devant", "dos") for k in range(1, n + 1))  # noqa: E731
CAS += [
    ("jupe_droite", _dem("volant", "cascade"), CASC(2)),
    ("jupe_droite", _dem("volant", "cascade", hauteur_cm=24.0, etages=3, ampleur=1.6), CASC(3)),
    ("robe_droite", _dem("volant", "cascade", hauteur_cm=30.0, etages=4, ampleur=1.5), CASC(4)),
]
CAS += [
    ("robe_droite", _dem("volant", "droit_fronce"), VOL),
    ("robe_droite", _dem("volant", "cercle"), VOL),
    ("jupe_droite", _dem("volant", "droit_fronce", hauteur_cm=25.0, ampleur=2.5), VOL),
    ("jupe_droite", _dem("volant", "cercle", hauteur_cm=12.0), VOL),
]
CAS += [
    ("jupe_droite", _dem("plis_taille", "plats"), ()),
    ("jupe_droite", _dem("plis_taille", "creux", nombre=1), ()),
    ("jupe_droite", _dem("plis_taille", "plats", nombre=3, profondeur_cm=1.0, piquer_jusqu_a="ourlet"), ()),
    ("robe_droite", _dem("plis_taille", "plats", nombre=2, profondeur_cm=1.5), ()),
    ("haut_ajuste", _dem("plis_taille", "religieuse"), ()),
    ("haut_ajuste", _dem("plis_taille", "religieuse", ou="dos", nombre=4, espacement_cm=2.0), ()),
    ("kaba_simple", _dem("plis_taille", "religieuse", nombre=5, profondeur_cm=0.6, longueur_cm=18.0), ()),
    ("jupe_droite", _dem("plis_taille", "soleil"), ()),
    ("robe_droite", _dem("plis_taille", "soleil", nombre_plis=120, ampleur_ourlet=4.0), ()),
]
UN_SEUL_CORPS: set[str] = set()

REFUS = [
    # empiecement
    ("chemise_classique", _dem("empiecement", "droit"), "ne s'applique pas"),
    ("jupe_droite", _dem("empiecement", "droit"), "hanches"),
    ("haut_ajuste", _dem("empiecement", "droit", ou="hanches"), "jupe"),
    ("haut_ajuste", _dem("empiecement", "droit", profondeur_cm=6.0), "bas de l'encolure"),
    ("haut_ajuste", _dem("empiecement", "droit", profondeur_cm=40.0), "trop profond"),
    ("haut_ajuste", _dem("empiecement", "inconnue"), "inconnue"),
    ("haut_ajuste", _dem("empiecement", "droit", profondeur_cm=3.0), "limites"),
    ("haut_ajuste", _dem("empiecement", "droit", ou="partout"), "choisir parmi"),
    ("jupe_droite", _dem("empiecement", "droit", ou="hanches", profondeur_cm=6.0), "pince"),
    ("kaba_empiece", _dem("empiecement", "droit"), "empiècement"),
    ("haut_ajuste", [_dem("empiecement", "droit"), _dem("col", "mao")], "ne vont pas ensemble"),
    ("haut_ajuste", [_dem("empiecement", "droit"), _dem("manche_raglan", "deux_pieces")], "ne vont pas ensemble"),
    # volant
    ("kaba_simple", _dem("volant", "cercle"), "ne s'applique pas"),
    ("chemise_classique", _dem("volant", "droit_fronce"), "ne s'applique pas"),
    ("jupe_droite", _dem("volant", "cercle", hauteur_cm=70.0), "limites"),
    ("jupe_droite", _dem("volant", "droit_fronce", hauteur_cm=55.0), "ne tient pas"),
    ("jupe_droite", _dem("volant", "droit_fronce", ampleur=5.0), "limites"),
    ("jupe_droite", _dem("volant", "froufrou"), "inconnue"),
    ("jupe_droite", _dem("volant", "cascade", hauteur_cm=12.0, etages=3), "trop bas"),
    ("jupe_droite", _dem("volant", "cascade", hauteur_cm=30.0, etages=4, ampleur=2.0), "ampleur cumulée"),
    ("jupe_droite", _dem("volant", "cascade", etages=7), "limites"),
    ("jupe_droite", [_dem("volant", "cercle"), _dem("sirene", "cercle")], "ne vont pas ensemble"),
    ("jupe_droite", [_dem("volant", "cercle"), _dem("plis_taille", "plats")], "ne vont pas ensemble"),
    ("robe_evasee", _dem("volant", "droit_fronce", hauteur_cm=15.0), "ne s'applique pas"),
    # plis
    ("haut_ajuste", _dem("plis_taille", "plats"), "jupe ou d'une robe"),
    ("jupe_droite", _dem("plis_taille", "religieuse"), "est une jupe"),
    ("haut_ajuste", _dem("plis_taille", "soleil"), "jupe ou une robe"),
    ("chemise_classique", _dem("plis_taille", "religieuse"), "ne s'applique pas"),
    ("jupe_droite", _dem("plis_taille", "plats", nombre=8, profondeur_cm=3.0), "ne tiennent pas"),
    ("jupe_droite", _dem("plis_taille", "creux", nombre=3, profondeur_cm=2.5), "ne tiennent pas"),
    ("jupe_droite", _dem("plis_taille", "plats", nombre=20), "limites"),
    ("haut_ajuste", _dem("plis_taille", "religieuse", nombre=12, espacement_cm=6.0, depart_cm=10.0), "croise une pince"),
    ("kaba_simple", _dem("plis_taille", "religieuse", nombre=12, espacement_cm=6.0, depart_cm=10.0), "sort de la pièce"),
    ("jupe_droite", [_dem("plis_taille", "plats"), _dem("plis_couture", "couches")], "ne vont pas ensemble"),
    ("jupe_droite", [_dem("plis_taille", "plats"), _dem("jupe_drapee", "plis_cote")], "ne vont pas ensemble"),
]

FILTRES_PLIS = ("controle « tour de taille »", "controle « couture de taille »")


def essayer_gen(base_id: str, corps: dict, demande: dict, attendues: tuple):
    etat = etat_de(base_id, corps)
    avant = moteur.generer_depuis(etat, None)
    apres = moteur.generer_depuis(etat, [demande])
    i = demande["id"]
    f = fautes_de(avant, apres, nouvelles_pieces=attendues, sauf_lettres=("*",) if i == "volant" else (("**",) if i == "plis_taille" else ()))
    f += fautes_assemblage(avant, apres, [demande]) + fautes_pieces_perdues(avant, apres)
    if i == "empiecement":
        f += fautes_empiecement(avant, apres, demande)
    elif i == "volant":
        f += fautes_creux(avant, apres, demandes=[demande]) + fautes_volant(avant, apres, demande)
    else:
        f += fautes_creux(avant, apres, demandes=[demande]) + fautes_plis(avant, apres, demande)
        f = [x for x in f if not x.startswith(FILTRES_PLIS)]       # les plis sont repris dans la ceinture : verifie par fautes_plis
    return avant, apres, f


def main(args: list[str]) -> int:
    dossier = None
    if "--images" in args:
        i = args.index("--images")
        dossier = Path(args[i + 1])
        args = args[:i] + args[i + 2:]
    cibles = [a for a in args if not a.startswith("--")]
    corps = corps_liste("--un" in args)
    total = echecs = 0
    for base_id, demande, attendues in CAS:
        if cibles and demande["id"] not in cibles:
            continue
        for k, c in enumerate(corps[:1] if base_id in UN_SEUL_CORPS else corps):
            t = time.time()
            etiquette = f"{base_id} {demande['id']}/{demande.get('variante', '-')}{' ' + str(demande['reglages']) if demande.get('reglages') else ''} {c['id']}"
            avant = apres = None
            try:
                avant, apres, f = essayer_gen(base_id, c, demande, attendues)
            except Exception as e:  # noqa: BLE001
                f = [f"erreur : {type(e).__name__} : {e}"]
            total += 1
            if f:
                echecs += 1
                print("ECHEC", etiquette, "|", " ; ".join(f[:5]))
            else:
                print("ok   ", etiquette, f"({time.time() - t:.0f}s)")
            if dossier is not None and k == 0 and avant is not None and not demande.get("reglages"):
                sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "Marketing" / "recherche" / "patrons" / "transformations" / "_outils"))
                from avant_apres import planche
                dossier.mkdir(parents=True, exist_ok=True)
                texte = next((t for t in apres.remarques if t.startswith(("Empiècement", "Volant", "Plis"))), "")
                planche(avant, apres, str(dossier / f"{demande['id']}_{demande.get('variante', 'standard')}_{base_id}.png"),
                        f"{demande['id']} ({demande.get('variante', 'standard')}) sur {base_id} — corps {c['id']}", texte)
    for base_id, demande, morceau in REFUS:
        if cibles and (demande[0] if isinstance(demande, list) else demande)["id"] not in cibles:
            continue
        total += 1
        liste = demande if isinstance(demande, list) else [demande]
        try:
            essayer_lot1(base_id, corps[0], liste)
            echecs += 1
            print("ECHEC refus attendu non obtenu :", base_id, demande)
        except Exception as e:  # noqa: BLE001
            if morceau in str(e) and type(e).__name__ == "PatronImpossible":
                print("ok    refus :", base_id, liste[0]["id"], "->", str(e)[:100])
            else:
                echecs += 1
                print("ECHEC refus mal formule :", base_id, demande, type(e).__name__, str(e)[:160])
    print(f"{total - echecs}/{total} ok")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
