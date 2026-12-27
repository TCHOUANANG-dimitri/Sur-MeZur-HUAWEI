"""Tests du lot 2 des transformations : encolures et cols (23/12/2026).

Meme style que le lot 1 (`essayer`, `fautes_creux`, `fautes_pieces_perdues` sont repris), avec en plus :
- un controle des creux propre aux encolures (le creux de l'encolure elle-meme est le dessin voulu : on compare le contour
  une fois l'encolure « rebouchee » jusqu'a la hauteur du point de cou) ;
- le controle de l'epaule : le point de cou glisse du MEME ecart sur le devant et le dos ;
- le controle des cols : longueur de couture du col = longueur de l'encolure (0,3 cm), pieces cousues.

Usage (depuis backend/) :
    python -m tests.test_transformations_lot2                 # 4 corps
    python -m tests.test_transformations_lot2 encolure        # une transformation
    python -m tests.test_transformations_lot2 --un            # 1 corps (S0025)
    ... --images dossier   # ecrit l'image avant/apres du 1er corps
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from shapely.geometry import Polygon  # noqa: E402

from app.services.patrons import moteur  # noqa: E402
from tests.test_patrons_justesse import echantillon  # noqa: E402
from tests.test_transformations_lot1 import (  # noqa: E402
    _longueur_par_noms, angles_rentrants, essayer as essayer_lot1, etat_de, fautes_assemblage, fautes_creux, fautes_de,
    fautes_pieces_perdues, profondeur_creux)

TETE_MIN = 52.0


# --- Outils de lecture ---------------------------------------------------------------------------------------


def _piece(p, nom):
    return next((x for x in p.pieces if x.nom == nom), None)


def lettre_epaule(p) -> str | None:
    """Lettre de la couture d'epaule du devant : le bord a lettre le plus haut de la piece « Devant »."""
    d = _piece(p, "Devant")
    if d is None:
        return None
    ar = [a for a in d.aretes if a.lettre and not a.courbe]
    if not ar:
        return None
    return max(ar, key=lambda a: float(a.pts[:, 1].mean())).lettre


def chaine_cou(piece, lettre_ep: str) -> list:
    """Bords qui vont du haut du pli au bord d'epaule (encolure, en un ou plusieurs bords)."""
    ar = piece.aretes
    n = len(ar)
    ip = next((i for i, a in enumerate(ar) if a.role == "pli"), None)
    if ip is None:
        return []
    pli = ar[ip]
    haut_a_la_fin = pli.pts[-1][1] >= pli.pts[0][1]
    pas = 1 if haut_a_la_fin else -1
    out, j = [], (ip + pas) % n
    while ar[j].lettre != lettre_ep and len(out) < 6:
        out.append(ar[j])
        j = (j + pas) % n
    if haut_a_la_fin is False:
        out = list(out)  # du pli vers l'epaule dans tous les cas
    return out


def points_chaine(aretes: list) -> np.ndarray:
    pts = [aretes[0].pts]
    for a in aretes[1:]:
        p = a.pts if np.linalg.norm(a.pts[0] - pts[-1][-1]) <= np.linalg.norm(a.pts[-1] - pts[-1][-1]) else a.pts[::-1]
        pts.append(p[1:])
    return np.vstack(pts)


def rempli(piece, lettre_ep: str) -> Polygon:
    """Piece dont l'encolure est rebouchee jusqu'a la hauteur du point de cou (pour juger des creux ailleurs que dans l'encolure)."""
    poly = piece.polygone()
    ch = chaine_cou(piece, lettre_ep)
    if not ch:
        return poly
    pts = points_chaine(ch)
    pli = next(a for a in piece.aretes if a.role == "pli")
    xp = float(pli.pts[:, 0].mean())
    # le point de cou est le bout du cote epaule ; le haut du pli est l'autre bout
    bouts = [pts[0], pts[-1]]
    cou = max(bouts, key=lambda q: abs(q[0] - xp))
    zone = Polygon(np.vstack([pts, [[xp, cou[1]]]]))
    if not zone.is_valid:
        zone = zone.buffer(0)
    return poly.union(zone).buffer(0)


def fautes_fermeture(apres) -> list[str]:
    """Chaque piece est fermee bord a bord : la fin d'un bord est le debut du suivant (0,05 cm)."""
    fautes = []
    for x in apres.pieces:
        n = len(x.aretes)
        for i, a in enumerate(x.aretes):
            b = x.aretes[(i + 1) % n]
            if np.linalg.norm(a.pts[-1] - b.pts[0]) > 0.05:
                fautes.append(f"{x.nom} : le bord {i} ne rejoint pas le bord suivant ({np.linalg.norm(a.pts[-1] - b.pts[0]):.2f} cm)")
    return fautes


def fautes_creux_lot2(avant, apres, demandes: list) -> list[str]:
    """Devant et dos : creux et coins rentrants jugés une fois l'encolure rebouchee ; les autres pieces modifiees : regle du lot 1."""
    fautes = []
    ep = lettre_epaule(avant)
    par_nom = {x.nom: x for x in avant.pieces}
    for x in apres.pieces:
        o = par_nom.get(x.nom)
        if o is None:
            continue
        if x.nom == "Devant" and any(d.get("id") == "col" and d.get("variante") in ("tailleur", "chale") for d in demandes):
            # Col a revers : le devant s'ouvre ; le cran (tailleur) et l'angle du col sur l'epaule (chale) sont des coins rentrants voulus.
            pa, pb = o.polygone(), x.polygone()
            if not pb.is_valid:
                fautes.append("Devant : contour qui se recoupe")
            elif profondeur_creux(pb) > (9.0 if any(d.get("variante") == "chale" for d in demandes) else 6.5):
                # tailleur : le cran ; chale : la courbe en S du revers (creux jusqu'a 8 cm vu sur 4 corps, courbe regardee sur image) -> 9 cm
                fautes.append(f"Devant : creux de {profondeur_creux(pb):.1f} cm (cran ou courbe de revers trop profonds)")
            elif angles_rentrants(pb) > angles_rentrants(pa) + 2:
                fautes.append(f"Devant : {angles_rentrants(pb)} coin(s) rentrant(s) au lieu de {angles_rentrants(pa)} + 2 admis (cran et col)")
            continue
        if x.nom in ("Devant", "Dos") and ep:
            pa, pb = rempli(o, ep), rempli(x, ep)
            if not pb.is_valid:
                fautes.append(f"{x.nom} : contour qui se recoupe")
                continue
            da, db = profondeur_creux(pa), profondeur_creux(pb)
            if db > da + 0.5:
                fautes.append(f"{x.nom} : creux de {db:.1f} cm au lieu de {da:.1f} cm (hors encolure)")
            ra, rb = angles_rentrants(pa), angles_rentrants(pb)
            if rb > ra:
                fautes.append(f"{x.nom} : {rb} coin(s) rentrant(s) au lieu de {ra} (hors encolure)")
        elif x.nom in ("Col", "Pied de col"):
            continue                         # remplaces par le col chemise (forme courbe voulue)
        elif not x.nom.startswith(("Devant", "Dos")):
            # pieces de la base autres que devant et dos : aucun creux nouveau
            pa, pb = o.polygone(), x.polygone()
            if pb.is_valid and pa.is_valid and profondeur_creux(pb) > profondeur_creux(pa) + 0.5:
                fautes.append(f"{x.nom} : creux de {profondeur_creux(pb):.1f} cm au lieu de {profondeur_creux(pa):.1f} cm")
    return fautes


def fautes_epaule(avant, apres) -> list[str]:
    """Le point de cou glisse du meme ecart sur le devant et sur le dos : la couture d'epaule garde son ecart de la base."""
    ep = lettre_epaule(avant)
    if ep is None:
        return ["epaule introuvable"]
    lf0, ld0 = _longueur_par_noms(avant, ["Devant"], ep), _longueur_par_noms(avant, ["Dos"], ep)
    lf1, ld1 = _longueur_par_noms(apres, ["Devant"], ep), _longueur_par_noms(apres, ["Dos"], ep)
    fautes = []
    if abs((lf0 - lf1) - (ld0 - ld1)) > 0.05:
        fautes.append(f"epaule : le devant perd {lf0 - lf1:.2f} cm, le dos {ld0 - ld1:.2f} cm")
    if abs((lf1 - ld1) - (lf0 - ld0)) > 0.05:
        fautes.append("epaule : l'ecart devant / dos de la couture change")
    if min(lf1, ld1) < 2.0:
        fautes.append(f"epaule : {min(lf1, ld1):.1f} cm seulement")
    # meme point d'epaule cote cou : la couture d'epaule est declaree de meme longueur
    for c in apres.coutures:
        if c["lettre"] == ep and abs(c["longueur_1"] - c["longueur_2"]) > 0.6:
            fautes.append(f"couture d'epaule {ep} : {c['longueur_1']} / {c['longueur_2']}")
    return fautes


def longueur_cou(p, ep: str, nom: str) -> float:
    x = _piece(p, nom)
    return float(sum(a.longueur for a in chaine_cou(x, ep))) if x is not None else 0.0


def fautes_encolure(avant, apres, demande: dict) -> list[str]:
    fautes = fautes_fermeture(apres) + fautes_epaule(avant, apres)
    ep = lettre_epaule(avant)
    if ep is None:
        return fautes
    lf, ld = longueur_cou(apres, ep, "Devant"), longueur_cou(apres, ep, "Dos")
    tour = 2 * (lf + ld)
    reg = demande.get("reglages", {})
    fente = float(reg.get("fente_cm", 8.0)) if demande.get("variante") in ("goutte", "fendue") else 0.0
    if tour + 2 * fente < TETE_MIN - 0.01:
        fautes.append(f"encolure de {tour:.1f} cm : la tete ne passe pas")
    # finition : bords de l'encolure de la finition = bords du devant et du dos (0,1 cm) ; couture de meme longueur
    fin = reg.get("finition", "parementure")
    noms = {x.nom for x in apres.pieces}
    if fin == "parementure":
        for nom, parem in (("Devant", "Parementure d'encolure devant"), ("Dos", "Parementure d'encolure dos")):
            if parem not in noms:
                fautes.append(f"{parem} absente")
                continue
            q = _piece(apres, parem)
            lettres = {a.lettre for a in chaine_cou(_piece(apres, nom), ep) if a.lettre}
            lg = sum(a.longueur for a in q.aretes if a.lettre in lettres)
            if abs(lg - longueur_cou(apres, ep, nom)) > 0.1:
                fautes.append(f"{parem} : bord d'encolure {lg:.2f} cm pour {longueur_cou(apres, ep, nom):.2f} cm sur « {nom} »")
        pf, pd = _piece(apres, "Parementure d'encolure devant"), _piece(apres, "Parementure d'encolure dos")
        if pf is not None and pd is not None:
            # epaule des deux parementures : meme longueur (0,1 cm)
            cs = [c for c in apres.coutures if {c["piece_1"], c["piece_2"]} == {pf.nom, pd.nom}]
            if len(cs) != 1 or abs(cs[0]["longueur_1"] - cs[0]["longueur_2"]) > 0.1:
                fautes.append("parementures : couture d'epaule absente ou inegale")
    elif fin == "volant":
        ampl = float(reg.get("ampleur_volant", 1.8))
        h = float(reg.get("hauteur_volant_cm", 5.0))
        v = _piece(apres, "Volant d'encolure")
        c = [c for c in apres.coutures if c["piece_1"] == "Volant d'encolure"]
        if v is None or len(c) != 1:
            fautes.append("volant d'encolure absent ou couture absente")
        else:
            if not c[0].get("froncee"):
                fautes.append("volant d'encolure : couture non declaree froncee")
            if abs(c[0]["longueur_2"] - (lf + ld)) > 0.1 or abs(c[0]["longueur_1"] / c[0]["longueur_2"] - ampl) > 0.02:
                fautes.append(f"volant d'encolure : {c[0]['longueur_1']} cm sur {c[0]['longueur_2']} cm d'encolure (attendu {lf + ld:.1f} x {ampl})")
            if v.quantite != 2 or abs(_hauteur(v) - h) > 0.05:
                fautes.append(f"volant d'encolure : quantite {v.quantite}, hauteur {_hauteur(v):.2f} cm au lieu de {h} cm")
    else:
        if "Biais d'encolure" not in noms:
            fautes.append("biais d'encolure absent")
        else:
            c = [c for c in apres.coutures if c["piece_1"] == "Biais d'encolure"]
            if len(c) != 1 or abs(c[0]["longueur_1"] - c[0]["longueur_2"]) > 0.1 or abs(c[0]["longueur_1"] - (lf + ld)) > 0.1:
                fautes.append(f"biais d'encolure : couture {c[0]['longueur_1'] if c else '?'} cm pour {lf + ld:.1f} cm d'encolure")
    # largeur et profondeur obtenues = celles demandees
    d = _piece(apres, "Devant")
    pli = next(a for a in d.aretes if a.role == "pli")
    xp = float(pli.pts[:, 0].mean())
    ch = points_chaine(chaine_cou(d, ep))
    cou = max([ch[0], ch[-1]], key=lambda q: abs(q[0] - xp))
    largeur = 2 * abs(float(cou[0]) - xp)
    if float(reg.get("largeur_cm", -1)) > 0 and abs(largeur - float(reg["largeur_cm"])) > 0.05:
        fautes.append(f"largeur {largeur:.2f} cm au lieu de {reg['largeur_cm']}")
    if float(reg.get("profondeur_devant_cm", -1)) > 0 and demande.get("variante") != "goutte":
        prof = float(cou[1]) - float(min(ch[:, 1].min(), pli.pts[:, 1].max()))
        hautpli = float(max(pli.pts[0][1], pli.pts[-1][1]))
        if abs((float(cou[1]) - hautpli) - float(reg["profondeur_devant_cm"])) > 0.05:
            fautes.append(f"profondeur devant {float(cou[1]) - hautpli:.2f} cm au lieu de {reg['profondeur_devant_cm']}")
    return fautes


# --- Essai complet --------------------------------------------------------------------------------------------


def essayer_enc(base_id: str, corps: dict, demande: dict, attendues: tuple = ()):
    etat = etat_de(base_id, corps)
    avant = moteur.generer_depuis(etat, None)
    apres = moteur.generer_depuis(etat, [demande])
    ep = lettre_epaule(avant)
    sauf = (ep,) if ep else ()
    f = fautes_de(avant, apres, nouvelles_pieces=attendues, sauf_lettres=sauf)
    f += fautes_assemblage(avant, apres, [demande]) + fautes_creux_lot2(avant, apres, [demande]) + fautes_pieces_perdues(avant, apres)
    f += fautes_encolure(avant, apres, demande)
    return avant, apres, f


def _dem(i, v=None, **reg):
    d = {"id": i}
    if v:
        d["variante"] = v
    if reg:
        d["reglages"] = reg
    return d


COLS_BANDE_NOM = {"mao": "Col mao", "montant": "Col montant", "claudine": "Col claudine"}
PAREM = ("Parementure d'encolure devant", "Parementure d'encolure dos")
BIAIS = ("Biais d'encolure",)
VOLANT_ENC = ("Volant d'encolure",)
BASES_ENC = ("haut_ajuste", "robe_droite", "kaba_simple")

CAS_LOT2: list[tuple] = []
for _b in BASES_ENC:
    for _v in ("ronde", "v", "carree", "bateau", "coeur", "goutte", "fendue", "dos_nu"):
        CAS_LOT2.append((_b, _dem("encolure", _v), PAREM))
# reglages : profondeur et largeur, biais
CAS_LOT2 += [
    ("haut_ajuste", _dem("encolure", "ronde", largeur_cm=24.0, profondeur_devant_cm=9.0, profondeur_dos_cm=3.0), PAREM),
    ("haut_ajuste", _dem("encolure", "v", profondeur_devant_cm=14.0), PAREM),
    ("robe_droite", _dem("encolure", "carree", largeur_cm=20.0, profondeur_devant_cm=10.0), PAREM),
    ("robe_droite", _dem("encolure", "ronde", finition="biais", largeur_finition_cm=3.0), BIAIS),
    ("haut_ajuste", _dem("encolure", "coeur", finition="biais"), BIAIS),
    ("haut_ajuste", _dem("encolure", "ronde", finition="volant"), VOLANT_ENC),
    ("robe_droite", _dem("encolure", "carree", finition="volant", hauteur_volant_cm=8.0, ampleur_volant=2.2), VOLANT_ENC),
    ("kaba_simple", _dem("encolure", "bateau", finition="volant", hauteur_volant_cm=4.0), VOLANT_ENC),
    ("kaba_simple", _dem("encolure", "goutte", fente_sur="devant", fente_cm=10.0), PAREM),
    ("haut_ajuste", _dem("encolure", "fendue", fente_sur="dos", fente_cm=12.0), PAREM),
    ("haut_basque", _dem("encolure", "bateau"), PAREM),
    ("robe_evasee", _dem("encolure", "v"), PAREM),
    ("tunique_droite", _dem("encolure", "carree"), PAREM),
]

COLS_TOUS = ("mao", "montant", "claudine")
for _b in BASES_ENC:
    for _v in COLS_TOUS:
        CAS_LOT2.append((_b, _dem("col", _v), (COLS_BANDE_NOM[_v],)))
CAS_LOT2 += [
    ("chemise_classique", _dem("col", "chemise"), ("Col", "Pied de col")),
    ("chemise_classique", _dem("col", "chemise", hauteur_cm=5.5, hauteur_pied_cm=3.5, pointe_cm=7.5), ("Col", "Pied de col")),
    ("haut_ajuste", _dem("col", "mao", hauteur_cm=5.0, profondeur_devant_cm=4.0), ("Col mao",)),
    ("robe_droite", _dem("col", "claudine", ouverture_deg=170.0, hauteur_cm=8.0), ("Col claudine",)),
    ("haut_ajuste", _dem("col", "montant", hauteur_cm=8.0, profondeur_dos_cm=2.5), ("Col montant",)),
    ("robe_evasee", _dem("col", "mao"), ("Col mao",)),
    ("tunique_droite", _dem("col", "claudine"), ("Col claudine",)),
]

# Cols a revers (tailleur, chale) : haut ajuste seulement
CAS_LOT2 += [
    ("haut_ajuste", _dem("col", "tailleur"), ("Col tailleur", "Parementure de revers")),
    ("haut_ajuste", _dem("col", "chale"), ("Parementure de revers",)),
    ("haut_ajuste", _dem("col", "tailleur", largeur_revers_cm=8.0, croisure_cm=3.8, hauteur_cassure_cm=8.0, cran_cm=4.2, hauteur_cm=8.0), ("Col tailleur", "Parementure de revers")),
    ("haut_ajuste", _dem("col", "chale", largeur_revers_cm=10.0, croisure_cm=2.5, hauteur_cassure_cm=0.0), ("Parementure de revers",)),
]

# Bases dont l'etat n'est calcule que sur S0025 (le calcul GarmentCode d'une base est long : une minute par corps)
UN_SEUL_CORPS = {"haut_basque", "robe_evasee", "tunique_droite"}

# Refus attendus : (base, demande(s), morceau du message)
REFUS_LOT2 = [
    ("haut_ajuste", _dem("encolure", "ronde", finition="volant", ampleur_volant=4.0), "limites"),
    ("haut_ajuste", _dem("encolure", "ronde", finition="volant", hauteur_volant_cm=20.0), "limites"),
    ("chemise_classique", _dem("encolure", "ronde"), "ne s'applique pas"),
    ("tunique_senator", _dem("encolure", "v"), "ne s'applique pas"),
    ("jupe_droite", _dem("encolure", "ronde"), "ne s'applique pas"),
    ("haut_ajuste", _dem("encolure", "inconnue"), "inconnue"),
    ("haut_ajuste", _dem("encolure", "ronde", largeur_cm=60.0), "limites"),
    ("haut_ajuste", _dem("encolure", "ronde", largeur_cm=36.0), "trop large"),
    ("haut_ajuste", _dem("encolure", "ronde", largeur_cm=8.0), "tête"),
    ("haut_ajuste", _dem("encolure", "v", profondeur_devant_cm=30.0), "trop profonde"),
    ("haut_ajuste", _dem("encolure", "ronde", largeur_cm=12.0, profondeur_devant_cm=4.0, profondeur_dos_cm=2.0), "tête"),
    ("haut_ajuste", _dem("encolure", "goutte", profondeur_devant_cm=14.0, fente_cm=20.0), "goutte"),
    ("haut_ajuste", _dem("encolure", "ronde", finition="ourlet"), "choisir parmi"),
    ("haut_ajuste", [_dem("encolure", "ronde"), _dem("manche_raglan", "deux_pieces")], "ne vont pas ensemble"),
    ("haut_ajuste", [_dem("encolure", "ronde"), _dem("manche_kimono", "classique")], "ne vont pas ensemble"),
    ("haut_ajuste", [_dem("pince_poitrine", "encolure"), _dem("encolure", "ronde")], "pince de poitrine"),
    ("haut_ajuste", _dem("col", "chemise"), "fermé devant"),
    ("chemise_classique", _dem("col", "mao"), "déjà son col"),
    ("tunique_senator", _dem("col", "claudine"), "ne s'applique pas"),
    ("jupe_droite", _dem("col", "mao"), "ne s'applique pas"),
    ("haut_ajuste", _dem("col", "inconnu"), "inconnue"),
    ("haut_ajuste", _dem("col", "mao", hauteur_cm=20.0), "limites"),
    ("haut_ajuste", _dem("col", "mao", largeur_encolure_cm=30.0), "proche du cou"),
    ("haut_ajuste", [_dem("col", "mao"), _dem("encolure", "ronde")], "ne vont pas ensemble"),
    ("haut_ajuste", [_dem("col", "mao"), _dem("manche_raglan", "deux_pieces")], "ne vont pas ensemble"),
    ("haut_ajuste", [_dem("col", "mao"), _dem("manche_kimono", "classique")], "ne vont pas ensemble"),
    ("haut_ajuste", [_dem("pince_poitrine", "encolure"), _dem("col", "mao")], "pince de poitrine"),
    # cols a revers
    ("robe_droite", _dem("col", "tailleur"), "haut ajusté"),
    ("kaba_simple", _dem("col", "chale"), "haut ajusté"),
    ("chemise_classique", _dem("col", "tailleur"), "haut ajusté"),
    ("tunique_senator", _dem("col", "chale"), "ne s'applique pas"),
    ("veste_col_mao", _dem("col", "tailleur"), "ne s'applique pas"),
    ("haut_ajuste", _dem("col", "tailleur", croisure_cm=6.0), "limites"),
    ("haut_ajuste", _dem("col", "chale", hauteur_cassure_cm=40.0), "limites"),
    ("haut_ajuste", _dem("col", "tailleur", hauteur_cassure_cm=24.0), "ligne de cou"),   # cassure tres haute : le cran ne tient plus (le refus « point de cassure trop haut » n est pas atteignable dans les limites sur ce corps)
    ("haut_ajuste", _dem("col", "tailleur", largeur_revers_cm=2.0), "trop étroit"),
    ("haut_ajuste", _dem("col", "tailleur", largeur_revers_cm=14.0, cran_cm=2.0), "cran"),
    ("haut_ajuste", [_dem("col", "chale"), _dem("manche_raglan", "deux_pieces")], "ne vont pas ensemble"),
    ("haut_ajuste", [_dem("col", "tailleur"), _dem("encolure", "ronde")], "ne vont pas ensemble"),
    ("haut_ajuste", [_dem("pince_poitrine", "encolure"), _dem("col", "tailleur")], "pince de poitrine"),
]

# Refus attendus SELON LE CORPS : (corps, base, transformation, variante) -> morceau du message
REFUS_PAR_CORPS2: dict = {}


def corps_liste(un: bool) -> list[dict]:
    c = echantillon(False)
    return c[:1] if un else c


def main(args: list[str]) -> int:
    dossier = None
    if "--images" in args:
        i = args.index("--images")
        dossier = Path(args[i + 1])
        args = args[:i] + args[i + 2:]
    cibles = [a for a in args if not a.startswith("--")]
    corps = corps_liste("--un" in args)
    total = echecs = 0
    for base_id, demande, attendues in CAS_LOT2:
        if cibles and demande["id"] not in cibles:
            continue
        for k, c in enumerate(corps[:1] if base_id in UN_SEUL_CORPS else corps):
            t = time.time()
            cle = (c["id"], base_id, demande["id"], demande.get("variante"))
            etiquette = f"{base_id} {demande['id']}/{demande.get('variante', '-')}{' ' + str(demande['reglages']) if demande.get('reglages') else ''} {c['id']}"
            avant = apres = None
            try:
                avant, apres, f = essayer_lot(base_id, c, demande, attendues)
            except Exception as e:  # noqa: BLE001
                f = [f"erreur : {type(e).__name__} : {e}"]
                refus = REFUS_PAR_CORPS2.get(cle)
                if refus and type(e).__name__ == "PatronImpossible" and refus in str(e):
                    total += 1
                    print("ok    refus attendu", etiquette, "->", str(e)[:100])
                    continue
            if not f and cle in REFUS_PAR_CORPS2:
                f = ["refus attendu non obtenu (fausse reussite) : " + REFUS_PAR_CORPS2[cle]]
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
                texte = next((t for t in apres.remarques if t.startswith(("Encolure", "Col"))), "")
                planche(avant, apres, str(dossier / f"{demande['id']}_{demande.get('variante', 'standard')}_{base_id}.png"),
                        f"{demande['id']} ({demande.get('variante', 'standard')}) sur {base_id} — corps {c['id']}", texte)
    for base_id, demande, morceau in REFUS_LOT2:
        if cibles and (demande[0] if isinstance(demande, list) else demande)["id"] not in cibles:
            continue
        total += 1
        c = corps[0]
        liste = demande if isinstance(demande, list) else [demande]
        try:
            essayer_lot1(base_id, c, liste)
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


def essayer_lot(base_id: str, corps: dict, demande: dict, attendues: tuple):
    if demande["id"] == "encolure":
        return essayer_enc(base_id, corps, demande, attendues)
    return essayer_col(base_id, corps, demande, attendues)


COLS_BANDE = {"mao": "Col mao", "montant": "Col montant", "claudine": "Col claudine", "tailleur": "Col tailleur"}


def fautes_revers(avant, apres, demande: dict) -> list[str]:
    """Cols a revers (tailleur, chale) : devant ouvert (couper 2), croisure, largeur du revers, parementure de meme contour,
    couture du col = encolure du dos (+ ligne de cou), crans."""
    fautes = fautes_fermeture(apres)
    v = demande["variante"]
    reg = demande.get("reglages", {})
    noms = {x.nom for x in apres.pieces}
    devant, dos = _piece(apres, "Devant"), _piece(apres, "Dos")
    if devant.quantite != 2 or any(a.role == "pli" for a in devant.aretes):
        fautes.append("devant : doit etre ouvert au milieu (couper 2, sans pli)")
    if "Parementure de revers" not in noms:
        return fautes + ["parementure de revers absente"]
    ep = lettre_epaule(avant)
    lb = longueur_cou(apres, ep, "Dos")
    cour = {c["lettre"]: c for c in apres.coutures}
    nouv = [c for c in apres.coutures if c["lettre"] not in {k["lettre"] for k in avant.coutures}]
    # parementure : bords cousus de meme longueur que ceux du devant (mesure sur les bords)
    cf = [c for c in nouv if c["piece_1"] == "Parementure de revers"]
    if len(cf) != 1:
        fautes.append(f"parementure : {len(cf)} couture(s) sur le devant au lieu de 1")
    else:
        e1 = _longueur_par_noms(apres, ["Parementure de revers"], cf[0]["lettre"])
        e2 = _longueur_par_noms(apres, ["Devant"], cf[0]["lettre"])
        if abs(e1 - e2) > 0.1:
            fautes.append(f"parementure : {e1:.2f} cm cousus sur {e2:.2f} cm du devant")
    pf = _piece(apres, "Parementure de revers")
    if not pf.polygone().is_valid or pf.quantite != 2:
        fautes.append("parementure : contour invalide ou quantite differente de 2")
    # croisure : le bord vertical du devant (couture de parementure) est a c cm du repere « milieu devant (boutons) »
    c = float(reg.get("croisure_cm", 3.0))
    mil = next((pts for pts, t in devant.reperes if t.startswith("milieu devant")), None)
    lettre_f = cf[0]["lettre"] if len(cf) == 1 else None
    bords_f = [a for a in devant.aretes if a.lettre == lettre_f] if lettre_f else []
    if mil is None:
        fautes.append("devant : repere « milieu devant » absent")
    elif bords_f:
        verticaux = [a for a in bords_f if not a.courbe and abs(a.pts[0][0] - a.pts[-1][0]) < 0.05]
        if not verticaux:
            fautes.append("devant : bord de croisure vertical introuvable")
        else:
            dist = abs(float(verticaux[0].pts[0][0]) - float(np.asarray(mil)[:, 0].mean()))
            if abs(dist - c) > 0.1:
                fautes.append(f"croisure : {dist:.2f} cm au lieu de {c} cm")
    w = float(reg.get("largeur_revers_cm", -1))
    w = w if w > 0 else {"tailleur": 6.4, "chale": 8.9}[v]
    # largeur du revers : point du bord du revers le plus eloigne de la ligne de pliure
    pl = next((np.asarray(pts) for pts, t in devant.reperes if t == "ligne de pliure du revers"), None)
    if pl is None:
        fautes.append("devant : ligne de pliure du revers absente")
    elif bords_f:
        from shapely.geometry import LineString as LS, Point as Pt
        ligne = LS(pl)
        # seuls les points situes entre le point de cassure et le point de cou (projection sur la ligne de pliure) comptent :
        # au-dela, le col chale continue autour du cou et s'eloigne de la ligne
        d0, d1 = np.asarray(pl[0], float), np.asarray(pl[-1], float)
        u = (d1 - d0) / np.linalg.norm(d1 - d0)
        entre = [q for a in bords_f for q in a.pts if -0.01 <= float(np.dot(np.asarray(q, float) - d0, u)) <= np.linalg.norm(d1 - d0) + 0.01]
        far = max(ligne.distance(Pt(q)) for q in entre)
        if abs(far - w) > 0.15:
            fautes.append(f"revers : {far:.2f} cm de large au lieu de {w} cm")
    if v == "tailleur":
        col = _piece(apres, "Col tailleur")
        if col is None:
            return fautes + ["col tailleur absent"]
        cs = [c_ for c_ in nouv if c_["piece_1"] == "Col tailleur"]
        if len(cs) != 1:
            return fautes + [f"col tailleur : {len(cs)} couture(s) au lieu de 1"]
        cc = cs[0]
        bord = sum(a.longueur for a in col.aretes if a.lettre == cc["lettre"])
        gorge = _longueur_par_noms(apres, ["Devant"], cc["lettre"])
        if abs(bord - (lb + gorge)) > TOLERANCE_COL:
            fautes.append(f"col tailleur : bord de couture {bord:.2f} cm, encolure du dos {lb:.2f} + ligne de cou {gorge:.2f} cm")
        if abs(cc["longueur_1"] - cc["longueur_2"]) > TOLERANCE_COL:
            fautes.append(f"couture {cc['lettre']} : {cc['longueur_1']} / {cc['longueur_2']} cm")
        for rep in ("milieu dos", "cran d'épaule"):
            if not any(rep in t for _, t in col.reperes):
                fautes.append(f"col tailleur : repere « {rep} » absent")
        if _hauteur(col) < 5.0:
            fautes.append("col tailleur : trop bas")
    else:
        cs = [c_ for c_ in nouv if c_["piece_1"] == "Devant" and c_["piece_2"] == "Dos"]
        if len(cs) != 1:
            return fautes + [f"chale : {len(cs)} couture(s) devant / dos au lieu de 1"]
        cc = cs[0]
        if abs(cc["longueur_1"] - lb) > TOLERANCE_COL or abs(cc["longueur_2"] - lb) > TOLERANCE_COL:
            fautes.append(f"chale : bord de cou {cc['longueur_1']} cm pour {lb:.2f} cm d'encolure du dos")
        mm = [c_ for c_ in nouv if c_["piece_1"] == "Devant" and c_["piece_2"] == "Devant"]
        if len(mm) != 1:
            fautes.append("chale : couture du milieu dos du col absente")
    for p_, rep in (("Dos", "cran milieu dos"),):
        if not any(rep in t for _, t in _piece(apres, p_).reperes):
            fautes.append(f"{p_} : repere « {rep} » absent")
    return fautes


def fautes_col(avant, apres, demande: dict) -> list[str]:
    fautes = fautes_fermeture(apres)
    v = demande["variante"]
    noms = {x.nom for x in apres.pieces}
    cour = {c["lettre"]: c for c in apres.coutures}
    if v == "chemise":
        # le pied de col et le col remplacent les rectangles de la base ; pied de col = encolure (meme longueur que la base, 0,3 cm)
        base_pied = _piece(avant, "Pied de col")
        base_l = max(a.longueur for a in base_pied.aretes) / 2
        for nom in ("Pied de col", "Col"):
            if nom not in noms:
                fautes.append(f"{nom} absent")
        cs = [c for c in apres.coutures if c["piece_1"] in ("Pied de col", "Col") and c["lettre"] not in {k["lettre"] for k in avant.coutures}]
        if len(cs) != 2:
            fautes.append(f"coutures du col chemise : {len(cs)} au lieu de 2")
        for c in cs:
            if abs(c["longueur_1"] - c["longueur_2"]) > TOLERANCE_COL:
                fautes.append(f"couture {c['lettre']} ({c['piece_1']} / {c['piece_2']}) : {c['longueur_1']} / {c['longueur_2']} cm")
            lg = _longueur_par_noms(apres, c["piece_1"].split(" + "), c["lettre"])
            if abs(lg - c["longueur_1"]) > 0.1:
                fautes.append(f"couture {c['lettre']} : la longueur declaree ne suit pas les bords")
        pied = [c for c in cs if c["piece_1"] == "Pied de col"]
        if pied and abs(pied[0]["longueur_1"] - base_l) > TOLERANCE_COL:
            fautes.append(f"pied de col {pied[0]['longueur_1']} cm au lieu de {base_l:.1f} cm (encolure de la base)")
        for nom in ("Pied de col", "Col"):
            x = _piece(apres, nom)
            if x is not None and not any("milieu dos" in t for _, t in x.reperes):
                fautes.append(f"{nom} : cran de milieu dos absent")
        return fautes
    if v in ("tailleur", "chale"):
        return fautes_revers(avant, apres, demande)
    nom = COLS_BANDE[v]
    if nom not in noms:
        return fautes + [f"{nom} absent"]
    col = _piece(apres, nom)
    ep = lettre_epaule(avant)
    lf, ld = longueur_cou(apres, ep, "Devant"), longueur_cou(apres, ep, "Dos")
    cs = [c for c in apres.coutures if c["piece_1"] == nom]
    if len(cs) != 1:
        return fautes + [f"{nom} : {len(cs)} couture(s) sur l'encolure au lieu de 1"]
    c = cs[0]
    bord = sum(a.longueur for a in col.aretes if a.lettre == c["lettre"])
    if abs(bord - (lf + ld)) > TOLERANCE_COL:
        fautes.append(f"{nom} : bord du bas {bord:.2f} cm, encolure {lf + ld:.2f} cm")
    if abs(c["longueur_1"] - c["longueur_2"]) > TOLERANCE_COL:
        fautes.append(f"couture {c['lettre']} : {c['longueur_1']} / {c['longueur_2']} cm")
    for rep in ("milieu dos", "cran d'épaule"):
        if not any(rep in t for _, t in col.reperes):
            fautes.append(f"{nom} : repere « {rep} » absent")
    for p, rep in (("Dos", "cran milieu dos"), ("Devant", "cran milieu devant")):
        if not any(rep in t for _, t in _piece(apres, p).reperes):
            fautes.append(f"{p} : repere « {rep} » absent")
    # tour d'encolure et tour de cou (col mao et montant : au ras du cou)
    tour = 2 * (lf + ld)
    tour_cou = float(demande.get("_tour_cou", 0.0))
    if v in ("mao", "montant") and tour_cou and not (tour_cou - 1.0 <= tour <= tour_cou + 8.0):
        fautes.append(f"encolure {tour:.1f} cm pour un tour de cou de {tour_cou:.1f} cm")
    if v == "claudine" and col.quantite != 4:
        fautes.append("claudine : pieces gauche et droite (couper 4) attendues")
    hmin = {"mao": 3.0, "montant": 4.0, "claudine": 4.0}[v]
    if _hauteur(col) < hmin:
        fautes.append(f"{nom} : trop bas")
    return fautes


def _hauteur(p) -> float:
    a = p.anneau()
    return float(a[:, 1].max() - a[:, 1].min())


TOLERANCE_COL = 0.3


def essayer_col(base_id: str, corps: dict, demande: dict, attendues: tuple):
    etat = etat_de(base_id, corps)
    avant = moteur.generer_depuis(etat, None)
    apres = moteur.generer_depuis(etat, [{k: v for k, v in demande.items() if not k.startswith("_")}])
    ep = lettre_epaule(avant)
    chemise = demande["variante"] == "chemise"
    sauf = () if chemise or not ep else (ep,)
    f = fautes_de(avant, apres, nouvelles_pieces=attendues, sauf_lettres=sauf)
    f += fautes_assemblage(avant, apres, [demande]) + fautes_creux_lot2(avant, apres, [demande]) + fautes_pieces_perdues(avant, apres)
    if not chemise:
        f += fautes_epaule(avant, apres)
        d2 = dict(demande)
        d2["_tour_cou"] = float(etat["mes"].get("tour_cou") or etat["corps"]["neck_w"] / 0.52)
        f += fautes_col(avant, apres, d2)
    else:
        f += fautes_col(avant, apres, demande)
    return avant, apres, f


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
