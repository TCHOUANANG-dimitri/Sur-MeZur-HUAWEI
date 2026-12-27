"""Tests du lot 2 (fin) : fronces, basque, jupe à étages, bas arrondi ou plus long derrière (25/12/2026).

Contrôles communs (mêmes outils que les autres lots) : contours fermés et sans croisement, coutures assemblées de même longueur (hors
fronces et plis), aucune pièce perdue en silence, aucun creux ni coin rentrant nouveau. Contrôles propres ci-dessous.

Usage (depuis backend/) :
    python -m tests.test_transformations_lot2c                  # 4 corps
    python -m tests.test_transformations_lot2c basque           # une transformation
    python -m tests.test_transformations_lot2c --un             # 1 corps (S0025)
    ... --images dossier
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from app.services.patrons import moteur  # noqa: E402
from tests.test_transformations_lot1 import (essayer as essayer_lot1, etat_de, fautes_assemblage, fautes_creux, fautes_de,  # noqa: E402
                                             fautes_pieces_perdues)
from tests.test_transformations_lot2 import _dem, _piece, corps_liste, fautes_fermeture  # noqa: E402


def _long(p, nom: str, lettre: str) -> float:
    return sum(e.longueur for e in _piece(p, nom).aretes if e.lettre == lettre)


def _hauteur(piece) -> float:
    a = piece.anneau()
    return float(a[:, 1].max() - a[:, 1].min())


def _bas_libre(piece) -> float:
    """Longueur des bords d'ourlet (bas de pièce, non cousus)."""
    bas = float(piece.anneau()[:, 1].min())
    return sum(e.longueur for e in piece.aretes if not e.lettre and e.role in ("", "ourlet_fin", "ourlet_courbe")
               and float(e.pts[:, 1].mean()) < bas + 0.3 * _hauteur(piece) and abs(e.pts[-1, 0] - e.pts[0, 0]) >= abs(e.pts[-1, 1] - e.pts[0, 1]))


def _reperes(piece, texte: str) -> int:
    return sum(1 for _, t in piece.reperes if t.startswith(texte))


def _nouvelles(avant, apres) -> list[dict]:
    vieux = {(c["lettre"], c["piece_1"], c["piece_2"]) for c in avant.coutures}
    return [c for c in apres.coutures if (c["lettre"], c["piece_1"], c["piece_2"]) not in vieux]


def _taille(p, jupe: str) -> dict:
    return next(c for c in p.coutures if jupe in (c["piece_1"], c["piece_2"])
                and ({c["piece_1"], c["piece_2"]} - {jupe}).pop().startswith(("Ceinture", "Devant", "Dos")))


def fautes_fronces(avant, apres, demande, corps) -> list[str]:
    v, reg = demande["variante"], demande.get("reglages", {})
    ampl = float(reg.get("ampleur", 1.5))
    f: list[str] = []
    if v == "taille":
        for jupe in ("Jupe devant", "Jupe dos"):
            c = _taille(apres, jupe)
            autre = ({c["piece_1"], c["piece_2"]} - {jupe}).pop()
            fini = _long(apres, autre, c["lettre"])
            plat = _long(apres, jupe, c["lettre"])
            o, j = _piece(avant, jupe), _piece(apres, jupe)
            fini0 = _long(avant, jupe, _taille(avant, jupe)["lettre"])
            if abs(fini - _long(avant, autre, c["lettre"])) > 0.05:
                f.append(f"{jupe} : la couture finie ({autre}) a changé")
            if not c.get("froncee") or abs(plat / fini0 - ampl) > 0.03:
                f.append(f"{jupe} : {plat:.1f} cm à plat pour {fini0:.1f} finis (ampleur {plat / fini0:.2f} au lieu de {ampl})")
            if j.pinces:
                f.append(f"{jupe} : des pinces restent")
            cordes0 = sum(e.longueur for e in o.aretes if e.role == "corde")
            ajout = plat - fini0 - cordes0
            if abs((_bas_libre(j) - _bas_libre(o)) - ajout) > 0.3:
                f.append(f"{jupe} : ourlet +{_bas_libre(j) - _bas_libre(o):.2f} cm au lieu de +{ajout:.2f}")
            for t in ("début des fronces", "fin des fronces"):
                if _reperes(j, t) != 1:
                    f.append(f"{jupe} : repère « {t} » absent")
    elif v in ("coulisse", "elastique"):
        if any(p.nom.startswith("Ceinture") for p in apres.pieces):
            f.append("la ceinture est toujours là")
        total = 0.0
        w = float(reg.get("largeur_cm", 3.0))
        for cote in ("devant", "dos"):
            j, b = _piece(apres, f"Jupe {cote}"), _piece(apres, f"Coulisse {cote}")
            cs = [c for c in apres.coutures if {c["piece_1"], c["piece_2"]} == {f"Jupe {cote}", f"Coulisse {cote}"}]
            if len(cs) != 1 or abs(cs[0]["longueur_1"] - cs[0]["longueur_2"]) > 0.3:
                f.append(f"{cote} : couture jupe / coulisse absente ou inégale")
                continue
            total += 2 * cs[0]["longueur_1"]
            if abs(_hauteur(b) - 2 * (w + 1)) > 0.05:
                f.append(f"coulisse {cote} : hauteur {_hauteur(b):.1f} cm au lieu de {2 * (w + 1)}")
            if j.pinces or _reperes(j, "début des fronces") != 1 or _reperes(j, "fin des fronces") != 1:
                f.append(f"jupe {cote} : pinces restantes ou repères de fronces absents")
        if total < corps["mesures"]["tour_bassin"]:
            f.append(f"taille de {total:.1f} cm : ne passe pas les hanches ({corps['mesures']['tour_bassin']} cm)")
        if any(t.startswith("Fermeture :") for t in apres.remarques):
            f.append("remarque de fermeture éclair contradictoire")
        cote_c = [c for c in apres.coutures if {c["piece_1"], c["piece_2"]} == {"Coulisse devant", "Coulisse dos"}]
        if len(cote_c) != 1:
            f.append("côtés de la coulisse non cousus")
    elif v == "empiecement":
        neuves = [c for c in apres.coutures if c.get("froncee") and ("mpiècement" in c["piece_1"] + c["piece_2"])]
        if not neuves:
            f.append("aucune couture froncée sous l'empiècement")
        for c in neuves:
            haut, bas = sorted((c["piece_1"], c["piece_2"]), key=lambda n: "mpiècement" not in n)
            r = _long(apres, bas, c["lettre"]) / _long(apres, haut, c["lettre"])
            if abs(r - ampl) > 0.03:
                f.append(f"{bas} : ampleur {r:.2f} au lieu de {ampl}")
            q = _piece(apres, bas)
            pli = float(np.mean([e.pts[:, 0].mean() for e in q.aretes if e.role == "pli"]))
            if any(abs(np.asarray(r)[:, 0] - pli).min() > 3.0 for r, t in q.reperes if t.startswith("cran de milieu")):
                f.append(f"{bas} : cran de milieu loin de la pliure")
            if _reperes(_piece(apres, bas), "début des fronces") != 1 or _reperes(_piece(apres, bas), "fin des fronces") != 1:
                f.append(f"{bas} : repères de fronces absents")
    elif v == "encolure":
        noms = ("Devant",) if reg.get("ou", "devant") == "devant" else ("Devant", "Dos")
        for nom in noms:
            b = f"Biais d'encolure froncée {nom.lower()}"
            cs = [c for c in apres.coutures if {c["piece_1"], c["piece_2"]} == {nom, b}]
            if len(cs) != 1:
                f.append(f"{nom} : biais d'encolure non cousu")
                continue
            fini, plat = _long(apres, b, cs[0]["lettre"]), _long(apres, nom, cs[0]["lettre"])
            if not cs[0].get("froncee") or abs(plat / fini - ampl) > 0.03:
                f.append(f"{nom} : ampleur {plat / fini:.2f} au lieu de {ampl}")
            # la longueur finie est celle de l'encolure d'origine : contour du haut moins le tissu ajouté
            o = _piece(avant, nom)
            ajout = plat - fini
            larg = lambda p: float(np.ptp(p.anneau()[:, 0]))  # noqa: E731
            if abs((larg(_piece(apres, nom)) - larg(o)) - ajout) > 0.3:
                f.append(f"{nom} : largeur ajoutée {larg(_piece(apres, nom)) - larg(o):.2f} cm au lieu de {ajout:.2f}")
            # de la pliure vers l'epaule, l'encolure froncee ne fait que monter : pas de bosse ni de bourrelet
            q = _piece(apres, nom)
            pli = float(np.mean([e.pts[:, 0].mean() for e in q.aretes if e.role == "pli"]))
            pts = np.vstack([e.pts for e in q.aretes if e.lettre == cs[0]["lettre"]])
            y = pts[np.argsort(np.abs(pts[:, 0] - pli), kind="stable"), 1]
            fin = int(np.argmax(y))
            if np.any(np.diff(y[:fin]) < -0.05):
                f.append(f"{nom} : encolure qui redescend (bosse)")
            if _reperes(_piece(apres, nom), "début des fronces") != 1:
                f.append(f"{nom} : repère de début absent")
    return f


def fautes_basque(avant, apres, demande, corps) -> list[str]:
    v, reg = demande["variante"], demande.get("reglages", {})
    h = float(reg.get("longueur_cm", 16.0))
    f: list[str] = []
    neuves = _nouvelles(avant, apres)
    total_bas = 0.0
    for nom in ("Devant", "Dos"):
        b = f"Basque {nom.lower()}"
        cs = [c for c in neuves if {c["piece_1"], c["piece_2"]} == {nom, b}]
        if len(cs) != 1:
            f.append(f"{nom} : basque non cousue")
            continue
        c = cs[0]
        fini, plat = _long(apres, nom, c["lettre"]), _long(apres, b, c["lettre"])
        # le haut fini est le bas du corsage d'origine
        o = _piece(avant, nom)
        attendu = sum(e.longueur for e in o.aretes if not e.lettre and e.role == "" and float(e.pts[:, 1].mean()) < o.anneau()[:, 1].min() + 4.0
                      and abs(e.pts[-1, 0] - e.pts[0, 0]) > abs(e.pts[-1, 1] - e.pts[0, 1]))
        if attendu == 0:  # robe : couture de taille déjà lettrée
            attendu = _long(avant, nom, c["lettre"])
        if abs(fini - attendu) > 0.05:
            f.append(f"{nom} : bas du corsage {fini:.2f} cm au lieu de {attendu:.2f}")
        if v in ("droite", "cercle"):
            if c.get("froncee") or abs(plat - fini) > 0.3:
                f.append(f"{b} : haut {plat:.2f} cm pour {fini:.2f} cm de taille")
        else:
            voulu = fini * float(reg.get("ampleur", 1.8)) if v == "froncee" else fini + 2 * float(reg.get("profondeur_cm", 2)) * int(reg.get("nombre_plis", 4))
            if not c.get("froncee") or abs(plat - voulu) > 0.3:
                f.append(f"{b} : {plat:.2f} cm à plat au lieu de {voulu:.2f}")
        total_bas += 2 * _bas_libre(_piece(apres, b)) if v in ("froncee", "plissee") else 2 * sum(
            e.longueur for e in _piece(apres, b).aretes if e.role == "ourlet_fin")
        if v == "plissee" and _reperes_fin(_piece(apres, b), "pli") != int(reg.get("nombre_plis", 4)):
            f.append(f"{b} : repères de plis absents")
        if v == "froncee" and (_reperes(_piece(apres, b), "début des fronces") != 1 or _reperes(_piece(apres, b), "fin des fronces") != 1):
            f.append(f"{b} : repères de fronces absents")
    cs = [c for c in neuves if {c["piece_1"], c["piece_2"]} == {"Basque devant", "Basque dos"}]
    if len(cs) != 1 or abs(cs[0]["longueur_1"] - h) > 0.15 or abs(cs[0]["longueur_2"] - h) > 0.15:
        f.append(f"côtés de basque absents ou différents de {h} cm : {[(c['longueur_1'], c['longueur_2']) for c in cs]}")
    hanche = corps["mesures"]["tour_bassin"] if h >= 20 else corps["mesures"]["tour_taille"]
    if total_bas < hanche:
        f.append(f"bas de basque {total_bas:.1f} cm : trop étroit ({hanche} cm)")
    return f


def _reperes_fin(piece, texte: str) -> int:
    return sum(1 for _, t in piece.reperes if t.endswith(" " + texte))


def fautes_etages(avant, apres, demande, corps) -> list[str]:
    reg = demande.get("reglages", {})
    n = int(reg.get("nombre", 3))
    f: list[str] = []
    for cote in ("devant", "dos"):
        o, haut = _piece(avant, f"Jupe {cote}"), _piece(apres, f"Jupe {cote}")
        pieces = [_piece(apres, f"Étage {k} {cote}") for k in range(2, n + 1)]
        if haut is None or any(p is None for p in pieces):
            f.append(f"{cote} : étages absents")
            continue
        total = _hauteur(haut) + sum(_hauteur(p) for p in pieces)
        if abs(total - _hauteur(o)) > 0.15:
            f.append(f"{cote} : longueur totale {total:.2f} cm au lieu de {_hauteur(o):.2f}")
        amont = f"Jupe {cote}"
        for k, p in zip(range(2, n + 1), pieces):
            cs = [c for c in apres.coutures if c["piece_1"] == amont and c["piece_2"] == p.nom]
            a = float(reg.get(f"ampleur_{k}", 1.5))
            h = float(reg.get(f"hauteur_{k}_cm", 0.0))
            if len(cs) != 1 or not cs[0].get("froncee") or abs(cs[0]["longueur_2"] / cs[0]["longueur_1"] - a) > 0.02:
                f.append(f"{p.nom} : couture froncée absente ou ampleur fausse")
                break
            if h > 0 and abs(_hauteur(p) - h) > 0.05:
                f.append(f"{p.nom} : hauteur {_hauteur(p):.2f} cm au lieu de {h}")
            if _reperes(p, "début des fronces") != 1 or _reperes(p, "fin des fronces") != 1:
                f.append(f"{p.nom} : repères de fronces absents")
            amont = p.nom
        for k in range(2, n + 1):
            cs = [c for c in apres.coutures if {c["piece_1"], c["piece_2"]} == {f"Étage {k} devant", f"Étage {k} dos"}]
            if len(cs) != 1 or abs(cs[0]["longueur_1"] - cs[0]["longueur_2"]) > 0.1:
                f.append(f"étage {k} : côtés non cousus")
    if _piece(apres, f"Étage {n + 1} devant") is not None:
        f.append("un étage de trop")
    return f


def fautes_bas(avant, apres, demande, corps) -> list[str]:
    v, reg = demande["variante"], demande.get("reglages", {})
    f: list[str] = []
    noms = ("Devant", "Dos") if avant.base.programme == "ample" else ("Jupe devant", "Jupe dos")
    d = float(reg.get("difference_cm", 10.0))
    m = float(reg.get("remontee_cm", 4.0))
    dm = float(reg.get("devant_remonte_cm", 0.0))
    for i, nom in enumerate(noms):
        o, p = _piece(avant, nom), _piece(apres, nom)
        courbes = [e for e in p.aretes if e.role == "ourlet_courbe"]
        attendu = v == "arrondi" or i == 1 or dm > 0
        if attendu != (len(courbes) == 1):
            f.append(f"{nom} : bas courbe {'absent' if attendu else 'inattendu'}")
            continue
        if not attendu:
            continue
        if abs(courbes[0].marge - 1.5) > 1e-6 or "ourlet" not in courbes[0].nom_bord:
            f.append(f"{nom} : ourlet {courbes[0].marge} cm ({courbes[0].nom_bord}) au lieu de 1,5")
        # les pieces sont replacees apres les marges : on compare des longueurs (milieu = pliure), pas des positions
        mil = lambda q: sum(e.longueur for e in q.aretes if e.role == "pli")  # noqa: E731
        veut = 0.0 if v == "arrondi" else (d if i == 1 else -dm)
        if abs((mil(p) - mil(o)) - veut) > 0.05:
            f.append(f"{nom} : milieu {mil(p) - mil(o):+.2f} cm (voulu {veut:+.2f})")
    # coutures de côté : devant et dos gardent le même écart qu'avant ; seuls les côtés raccourcissent, de la remontée
    pertes = []
    for c in avant.coutures:
        if {c["piece_1"], c["piece_2"]} != set(noms):
            continue
        n = next((x for x in apres.coutures if x["lettre"] == c["lettre"]), None)
        if n is None or abs((n["longueur_1"] - n["longueur_2"]) - (c["longueur_1"] - c["longueur_2"])) > 0.3:
            f.append(f"couture {c['lettre']} : devant et dos ne s'accordent plus")
            continue
        pertes.append(c["longueur_1"] - n["longueur_1"])
    veut = m if v == "arrondi" else 0.0
    if abs(max(pertes) - veut) > (0.6 if v == "arrondi" else 0.05) or any(x > 0.1 and abs(x - max(pertes)) > 0.1 for x in pertes):
        f.append(f"côtés : raccourcis de {[round(x, 2) for x in pertes]} cm au lieu de {veut:.2f}")
    return f


CONTROLES = {"fronces": fautes_fronces, "basque": fautes_basque, "etages": fautes_etages, "bas": fautes_bas}

# (base, demandes, pieces attendues) ; la premiere demande est celle controlee
CAS: list[tuple] = []
for _b in ("jupe_droite", "robe_droite"):
    CAS.append((_b, [_dem("fronces", "taille")], ()))
CAS += [
    ("jupe_droite", [_dem("fronces", "taille", ampleur=2.5)], ()),
    ("jupe_evasee", [_dem("fronces", "taille", ampleur=1.6)], ()),
    ("jupe_droite", [_dem("fronces", "coulisse")], ("Coulisse devant", "Coulisse dos")),
    ("jupe_droite", [_dem("fronces", "elastique", largeur_cm=4.0)], ("Coulisse devant", "Coulisse dos")),
    ("jupe_droite", [_dem("fronces", "empiecement"), _dem("empiecement", "droit", ou="hanches", profondeur_cm=20.0)], ()),
    ("haut_ajuste", [_dem("fronces", "empiecement"), _dem("empiecement", "droit")], ()),
    ("kaba_simple", [_dem("fronces", "empiecement", ampleur=1.8), _dem("empiecement", "arrondi", profondeur_cm=24.0)], ()),
    ("haut_ajuste", [_dem("fronces", "encolure")], ("Biais d'encolure froncée devant",)),
    ("haut_ajuste", [_dem("fronces", "encolure", ou="devant_et_dos", ampleur=1.4)], ("Biais d'encolure froncée devant", "Biais d'encolure froncée dos")),
    ("kaba_simple", [_dem("fronces", "encolure", ampleur=1.6)], ("Biais d'encolure froncée devant",)),
]
_BQ = ("Basque devant", "Basque dos")
for _v in ("droite", "cercle", "froncee", "plissee"):
    CAS.append(("haut_ajuste", [_dem("basque", _v)], _BQ))
    CAS.append(("robe_droite", [_dem("basque", _v)], _BQ))
CAS += [
    ("robe_evasee", [_dem("basque", "cercle", angle="360", longueur_cm=25.0)], _BQ),
    ("haut_ajuste", [_dem("basque", "cercle", angle="90", longueur_cm=10.0)], _BQ),
    ("haut_ajuste", [_dem("basque", "froncee", ampleur=2.5, longueur_cm=25.0)], _BQ),
    ("robe_droite", [_dem("basque", "plissee", nombre_plis=3, profondeur_cm=3.0, longueur_cm=12.0)], _BQ),
]
_ET = lambda n: tuple(f"Étage {k} {c}" for c in ("devant", "dos") for k in range(2, n + 1))  # noqa: E731
CAS += [
    ("jupe_droite", [_dem("etages", "fronces")], _ET(3)),
    ("robe_droite", [_dem("etages", "fronces")], _ET(3)),
    ("jupe_droite", [_dem("etages", "fronces", nombre=2, hauteur_2_cm=20.0, ampleur_2=2.0)], _ET(2)),
    ("robe_droite", [_dem("etages", "fronces", nombre=4, ampleur_2=1.6, ampleur_3=1.4, ampleur_4=1.3)], _ET(4)),
    ("jupe_droite", [_dem("etages", "fronces"), _dem("fronces", "elastique")], _ET(3) + ("Coulisse devant",)),
    ("jupe_droite", [_dem("etages", "fronces", nombre=2, hauteur_2_cm=20.0), _dem("poche_cote")], _ET(2)),
]
CAS += [
    ("jupe_droite", [_dem("bas", "arrondi")], ()),
    ("jupe_evasee", [_dem("bas", "arrondi", remontee_cm=8.0)], ()),
    ("robe_droite", [_dem("bas", "arrondi")], ()),
    ("kaba_simple", [_dem("bas", "arrondi", remontee_cm=10.0)], ()),
    ("jupe_droite", [_dem("bas", "plus_long_derriere")], ()),
    ("robe_droite", [_dem("bas", "plus_long_derriere", difference_cm=20.0, devant_remonte_cm=10.0)], ()),
    ("kaba_simple", [_dem("bas", "plus_long_derriere", difference_cm=8.0)], ()),
]
# pince de poitrine transformee en fronces (existe deja, lot 1) : repassee sur les 4 corps
CAS_PINCE = [("haut_ajuste", [_dem("pince_poitrine", "fronces")], ()), ("robe_droite", [_dem("pince_poitrine", "fronces")], ())]

REFUS = [
    ("jupe_droite", [_dem("etages", "fronces"), _dem("poche_cote")], "trop courte"),
    ("chemise_classique", [_dem("fronces", "taille")], "ne s'applique pas"),
    ("haut_ajuste", [_dem("fronces", "taille")], "jupe droite ou une robe"),
    ("jupe_cloche", [_dem("fronces", "taille")], "ne s'applique pas"),
    ("jupe_droite", [_dem("fronces", "taille", ampleur=1.0)], "au moins"),
    ("jupe_droite", [_dem("fronces", "taille", ampleur=4.0)], "limites"),
    ("robe_droite", [_dem("fronces", "coulisse")], "jupe seulement"),
    ("jupe_droite", [_dem("fronces", "elastique", largeur_cm=9.0)], "limites"),
    ("jupe_droite", [_dem("fronces", "empiecement")], "demander d'abord"),
    ("robe_droite", [_dem("fronces", "empiecement"), _dem("empiecement", "droit")], "cousu à la jupe"),
    ("robe_droite", [_dem("fronces", "encolure")], "haut ajusté et le kaba"),
    ("haut_ajuste", [_dem("fronces", "encolure", ampleur=2.5)], "limitée"),
    ("haut_ajuste", [_dem("fronces", "encolure"), _dem("col", "mao")], "ne vont pas ensemble"),
    ("jupe_droite", [_dem("fronces", "taille"), _dem("plis_taille", "plats")], "ne vont pas ensemble"),
    ("jupe_droite", [_dem("basque", "cercle")], "ne s'applique pas"),
    ("haut_basque", [_dem("basque", "cercle")], "déjà sa basque"),
    ("haut_ajuste", [_dem("basque", "cercle", longueur_cm=50.0)], "limites"),
    ("haut_ajuste", [_dem("basque", "cercle", angle="45")], "choisir parmi"),
    ("haut_ajuste", [_dem("basque", "plissee", nombre_plis=8, profondeur_cm=4.0)], "ne tiennent pas"),
    ("haut_ajuste", [_dem("basque", "plissee", nombre_plis=2, profondeur_cm=1.0, longueur_cm=30.0)], "pour les hanches"),
    ("haut_ajuste", [_dem("basque", "cercle"), _dem("decoupe_princesse")], "ne vont pas ensemble"),
    ("haut_ajuste", [_dem("basque", "cercle"), _dem("asymetrie", "encolure")], "ne vont pas ensemble"),
    ("kaba_simple", [_dem("etages", "fronces")], "ne s'applique pas"),
    ("jupe_droite", [_dem("etages", "fronces", nombre=5)], "limites"),
    ("jupe_droite", [_dem("etages", "fronces", nombre=2, hauteur_2_cm=45.0)], "à l'étage 1"),
    ("jupe_droite", [_dem("etages", "fronces", nombre=2, hauteur_2_cm=3.0)], "trop bas"),
    ("jupe_droite", [_dem("etages", "fronces", nombre=4, ampleur_2=3.0, ampleur_3=3.0)], "cumulée"),
    ("jupe_droite", [_dem("etages", "fronces"), _dem("volant", "cercle")], "ne vont pas ensemble"),
    ("jupe_droite", [_dem("etages", "fronces"), _dem("fente", "dos")], "ne vont pas ensemble"),
    ("haut_ajuste", [_dem("bas", "arrondi")], "ne s'applique pas"),
    ("jupe_droite", [_dem("bas", "arrondi", remontee_cm=30.0)], "limites"),
    ("jupe_droite", [_dem("bas", "plus_long_derriere", devant_remonte_cm=25.0)], "trop court"),
    ("jupe_droite", [_dem("bas", "arrondi"), _dem("volant", "cercle")], "ne vont pas ensemble"),
    ("jupe_droite", [_dem("bas", "arrondi"), _dem("godets")], "ne vont pas ensemble"),
    ("jupe_droite", [_dem("bas", "arrondi"), _dem("etages", "fronces")], "ne vont pas ensemble"),
]


def essayer_gen(base_id: str, corps: dict, demandes: list, attendues: tuple):
    etat = etat_de(base_id, corps)
    d = demandes[0]
    i = d["id"]
    # la reference est le meme patron SANS la transformation controlee (avec les autres demandes)
    avant = moteur.generer_depuis(etat, demandes[1:] or None)
    apres = moteur.generer_depuis(etat, demandes)
    d = next(x for x in apres.transformations if x["id"] == i)
    d = {"id": i, "variante": d["variante"], "reglages": demandes[0].get("reglages", {})}
    sauf = ("**",) if i in ("fronces", "basque", "etages", "pince_poitrine") else ("*",) if i == "bas" else ()
    f = fautes_fermeture(apres) + fautes_de(avant, apres, nouvelles_pieces=attendues, sauf_lettres=sauf)
    # Couper et ecarter a la pliure sous une decoupe ou une encolure creuse, ou relever le milieu en courbe, augmente la profondeur
    # mesuree du creux (la forme s'etale) : tolerance elargie dans ces seuls cas (5 cm ; 7 cm pour l'encolure, controlee aussi
    # par « l'encolure ne redescend pas ») ; aucun coin rentrant en plus n'est admis.
    etale = (i == "fronces" and d["variante"] in ("empiecement", "encolure")) or d["reglages"].get("devant_remonte_cm", 0) > 0
    f += fautes_assemblage(avant, apres, demandes) + fautes_pieces_perdues(avant, apres)
    f += fautes_creux(avant, apres, marge_cm=(7.0 if d["variante"] == "encolure" else 5.0) if etale else 0.5, demandes=demandes)
    f += [f"contrôle « {c['controle']} » : {c['statut']} ({c['detail']})" for c in apres.controles
          if c["statut"] == "echec" or (c["controle"] == "couture de taille" and c["statut"] != "ok")]
    if i in CONTROLES:
        f += CONTROLES[i](avant, apres, d, corps)
    elif i == "pince_poitrine":
        j = _piece(apres, "Devant")
        if _reperes(j, "début des fronces") != 1 or _reperes(j, "fin des fronces") != 1:
            f.append("repères de début et de fin des fronces absents")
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
    vus = set()
    for base_id, demandes, attendues in CAS + CAS_PINCE:
        d0 = demandes[0]
        if cibles and d0["id"] not in cibles:
            continue
        for k, c in enumerate(corps):
            t = time.time()
            etiquette = f"{base_id} " + " + ".join(f"{d['id']}/{d.get('variante', '-')}{' ' + str(d['reglages']) if d.get('reglages') else ''}" for d in demandes) + f" {c['id']}"
            avant = apres = None
            try:
                avant, apres, f = essayer_gen(base_id, c, demandes, attendues)
            except Exception as e:  # noqa: BLE001
                f = [f"erreur : {type(e).__name__} : {e}"]
            total += 1
            if f:
                echecs += 1
                print("ECHEC", etiquette, "|", " ; ".join(f[:5]))
            else:
                print("ok   ", etiquette, f"({time.time() - t:.0f}s)")
            cle = (d0["id"], d0.get("variante"))
            if dossier is not None and k == 0 and apres is not None and cle not in vus:
                vus.add(cle)
                sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "Marketing" / "recherche" / "patrons" / "transformations" / "_outils"))
                dossier_outils = Path("donnees_locales/Marketing/recherche/patrons/transformations/_outils")
                sys.path.insert(0, str(dossier_outils))
                from avant_apres import planche
                dossier.mkdir(parents=True, exist_ok=True)
                brut = moteur.generer_depuis(etat_de(base_id, c), None)
                planche(brut, apres, str(dossier / f"{d0['id']}_{d0.get('variante', 'standard')}_{base_id}.png"),
                        f"{d0['id']} ({d0.get('variante', 'standard')}) sur {base_id} — corps {c['id']}")
    for base_id, demandes, morceau in REFUS:
        if cibles and demandes[0]["id"] not in cibles:
            continue
        total += 1
        try:
            essayer_lot1(base_id, corps[0], demandes)
            echecs += 1
            print("ECHEC refus attendu non obtenu :", base_id, demandes)
        except Exception as e:  # noqa: BLE001
            if morceau in str(e) and type(e).__name__ == "PatronImpossible":
                print("ok    refus :", base_id, demandes[0]["id"], "->", str(e)[:100])
            else:
                echecs += 1
                print("ECHEC refus mal formule :", base_id, demandes, type(e).__name__, str(e)[:200])
    print(f"{total - echecs}/{total} ok")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
