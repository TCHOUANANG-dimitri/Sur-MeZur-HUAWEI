"""Moteur « garmentcode-v1 » : modele de base + style + mesures -> patron.

    generer("jupe_droite", {"waist": 72, "hips": 100, ...}, style={"longueur_cm": 60})

Etapes :
1. mesures -> corps GarmentCode (corps.py), puis aisances ajoutees aux tours ;
2. modele de base + style -> parametres GarmentCode (`_design`) ; les
   longueurs en cm sont converties dans les fractions qu'attend GarmentCode ;
3. GarmentCode trace les panneaux (copie dans third_party/garmentcode) ;
4. geometrie.py en fait des pieces de coupe, export.py les dessine ;
5. controles : contours fermes, coutures de meme longueur, longueur au sol.

GarmentCode est importe a la demande : le backend demarre sans lui.
"""

from __future__ import annotations

import copy
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import blocs
from . import catalogue as cat
from .corps import LIBELLES, LIBELLES_AISANCE, RAPPORT_COU, MesuresInvalides, avec_aisances, corps_garmentcode, normaliser
from .export import cotes_piece, horodatage, pdf_echelle, pdf_tracage, points_tracage, svg_patron
from .geometrie import ouvrir_pli, preparer, rectangle
from . import transformations as trf
from . import transformations_lot1  # noqa: F401  (enregistre les transformations du lot 1)
from . import transformations_decoupes  # noqa: F401  (decoupes : princesse, verticale, horizontale)
from . import transformations_lot3  # noqa: F401  (lot 3 : bustier, epaules, asymetrie, sirene et traine, surjupe, drapes)
from . import transformations_encolures  # noqa: F401  (lot 2 : encolures et cols)
from . import transformations_empiecements  # noqa: F401  (lot 2 : empiecements)
from . import transformations_volants  # noqa: F401  (lot 2 : volants du bas)
from . import transformations_plis  # noqa: F401  (lot 2 : plis a la taille, religieuse, soleil)
from . import transformations_fronces  # noqa: F401  (lot 2 : fronces, coulisse, elastique)
from . import transformations_basques  # noqa: F401  (lot 2 : basque)
from . import transformations_etages  # noqa: F401  (lot 2 : jupe a etages)
from . import transformations_bas  # noqa: F401  (lot 2 : bas arrondi, plus long derriere)
from .marges import COTE, appliquer_marges

MOTEUR = "garmentcode-v1"
GC_DIR = Path(__file__).resolve().parents[3] / "third_party" / "garmentcode"
VALEUR_COUTURE_CM = 1.0  # trace provisoire ; valeurs par bord : marges.py

# Col « ras du cou » (chemise, col mao) : memes regles d'encolure.
COL_AU_COU = ("chemise", "senator", "veste")
FRONCES = {"legeres": 1.3, "moyennes": 1.6, "fortes": 2.0}
# Senator / veste (cm)
COL_MAO_H = 4.0
PATTE_L = 28.0
FENTE_SENATOR = 18.0
COTE_AGBADA_CM = 40.0  # agbada : hauteur cousue de chaque cote, depuis l'ourlet ; le haut reste ouvert
# Fourche du pantalon : ce qui depasse du bassin. Reference FreeSewing Titan
# (a la pointe) : devant 4,7 a 4,9 et dos 6,9 cm pour 97 a 99 cm de bassin.
FOURCHE_DEVANT = 0.21  # part de la demi-largeur devant au bassin (GarmentCode : 0,25, trop long)
FOURCHE_DOS = 0.067  # dos : au moins cette part du tour de bassin trace
# et au moins cette fois la fourche devant (Titan : 1,4 a 1,5 ; au-dessous de 1,55 le
# controle de justesse, qui lit le dos 2 cm au-dessus de sa pointe, ne passe pas partout)
FOURCHE_DOS_SUR_DEVANT = 1.6
AISANCE_BRAS = 7.0  # senator : aisance minimale de la manche au tour de bras
MANCHE_PAR_CM = 1.6  # cm de largeur de manche gagnes par cm d'emmanchure (mesure sur le trace)
CREUX_MAXI = 2.5  # senator : creux de taille au plus par couture de cote (reference : 1 pouce)
EVASEMENT_MANCHE = 1.6  # bas de manche evasee : fois la manche droite (a confirmer)
AISANCE_MONTANT = 1.5  # pantalon : cm ajoutes a la profondeur de fourche
BAS_DROIT = {"homme": 46.0, "femme": 43.0}  # tour du bas de jambe d'un pantalon droit
BAS_FUSELE = 36.0
EMPIECEMENT_CHEMISE = 10.0  # profondeur de l'empiecement dos sous le haut de l'epaule

# Chemise (cm). Croisure : ce qui depasse du milieu devant pour boutonner.
CROISURE_CM = 1.75
PIED_DE_COL_H = 3.0
COL_H = 4.5
POIGNET_H = 6.0
POIGNET_AISANCE = 5.0  # autour du poignet, plus la croisure
ESPACE_BOUTONS = 9.0
ENC_DEVANT_CM = 8.0  # profondeur d'encolure de chemise, sous le point de cou
ENC_DOS_CM = 2.0
NUQUE_SOUS_EPAULE = 2.0  # la nuque (C7) est environ 2 cm sous le point d'epaule cote cou

_verrou = threading.Lock()
_gc: dict = {}


class PatronImpossible(ValueError):
    """Demande impossible a tracer (base inconnue, mesures, style)."""


def _charger():
    """Importe GarmentCode une seule fois (il s'installe dans sys.path sous les
    noms `pygarment` et `assets`, comme dans son depot d'origine)."""
    with _verrou:
        if not _gc:
            if str(GC_DIR) not in sys.path:
                sys.path.insert(0, str(GC_DIR))
            import yaml
            from assets.bodies.body_params import BodyParameters
            from assets.garment_programs.meta_garment import MetaGarment, TotalLengthError

            with open(GC_DIR / "assets" / "design_params" / "default.yaml", encoding="utf-8") as f:
                _gc["defaut"] = yaml.safe_load(f)["design"]
            _gc.update(MetaGarment=MetaGarment, BodyParameters=BodyParameters, TotalLengthError=TotalLengthError)
    return _gc


@dataclass
class Patron:
    base: cat.ModeleBase
    style: dict
    pieces: list
    coutures: list
    corps: dict
    provenance: dict
    mesures: dict
    aisances: dict
    controles: list = field(default_factory=list)
    remarques: list = field(default_factory=list)
    niveaux: dict = field(default_factory=dict)  # robe sirene : hauteurs et tours traces
    client: dict = field(default_factory=dict)  # fiche livrable : {"code": ...}
    transformations: list = field(default_factory=list)  # journal des transformations appliquees

    @property
    def lignes_cartouche(self) -> list[str]:
        estimees = sorted(k for k, v in self.provenance.items() if v == "estimee")
        # Visible sur le SVG et sur chaque PDF, juste sous le titre : un modele
        # experimental ne se coupe pas sans toile d'essai.
        alerte = (["MODÈLE EXPÉRIMENTAL : faire une toile avant de couper le tissu."]
                  if self.base.statut == "experimental" else [])
        return [
            f"Patron Sur-MeZur — {self.base.label}",
            *alerte,
            "Échelle 1:1, cotes en cm sur la ligne de couture — valeurs de couture et ourlet "
            f"(ourlet {_fmt(self.base.ourlet)} cm) compris dans la ligne de coupe (sauf pliure).",
            "Mesures : " + ", ".join(f"{LIBELLES.get(k, k)} {_fmt(v)}" for k, v in self.mesures.items()),
            "Aisances : " + (", ".join(f"{LIBELLES_AISANCE.get(k, k)} +{_fmt(v)}" for k, v in self.aisances.items() if v) or "aucune")
            + f" — {len(estimees)} valeur(s) du corps estimée(s) — {horodatage()}",
        ]

    def fiche(self) -> dict:
        """Fiche technique (JSON) rangee dans TailorPatternRequest.result."""
        return {
            "engine": MOTEUR,
            "base": {"id": self.base.id, "label": self.base.label, "categorie": self.base.categorie,
                     "statut": self.base.statut},
            "style": self.style,
            "scale": "1:1 mm",
            "seam_allowance_mm": VALEUR_COUTURE_CM * 10,
            "ourlet_mm": self.base.ourlet * 10,
            "mesures_cm": self.mesures,
            "aisances_cm": self.aisances,
            "corps_garmentcode": {k: {"valeur": round(v, 1), "provenance": self.provenance.get(k)}
                                  for k, v in sorted(self.corps.items()) if not k.startswith("_")},
            "estimated_values": any(v == "estimee" for k, v in self.provenance.items()
                                    if k in ("bust", "waist", "hips", "waist_line", "height")),
            "pieces": [
                {"nom": p.nom, "consigne": p.consigne, "quantite": p.quantite, **cotes_piece(p),
                 "points": [{k: v for k, v in pt.items() if k != "_p"} for pt in points_tracage(p)]}
                for p in self.pieces
            ],
            "coutures": self.coutures,
            "controles": self.controles,
            "remarques": self.remarques,
            **({"transformations": self.transformations} if self.transformations else {}),
        }


def _fmt(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def _regler(design: dict, chemin: str, valeur, maxi: float | None = None) -> None:
    """`maxi` : plafond a la place de celui de GarmentCode (ses plages servent a
    tirer des vetements au hasard ; un kaba long les depasse)."""
    noeud = design
    for p in chemin.split("."):
        noeud = noeud[p]
    lo_hi = noeud.get("range")
    if noeud.get("type") in ("float", "int") and lo_hi:
        valeur = min(max(valeur, lo_hi[0]), maxi if maxi is not None else lo_hi[1])
    noeud["v"] = valeur


def _manches(d: dict, style: dict) -> None:
    frac = cat.MANCHES.get(style.get("manches", "courtes"), 0.25)
    if frac is None:
        _regler(d, "sleeve.sleeveless", True)
        return
    _regler(d, "sleeve.sleeveless", False)
    _regler(d, "sleeve.length", frac)
    if frac >= 0.75:
        _regler(d, "sleeve.end_width", 0.8)


def _encolure(d: dict, style: dict) -> None:
    e = style.get("encolure", "ronde")
    _regler(d, "collar.f_collar", cat.ENCOLURES.get(e, "CircleNeckHalf"))
    _regler(d, "collar.b_collar", "CircleNeckHalf")
    if e == "v":
        _regler(d, "collar.fc_depth", 0.6)
    elif e == "bateau":
        _regler(d, "collar.width", 0.7)
        _regler(d, "collar.fc_depth", 0.3)


def _design(base: cat.ModeleBase, style: dict, corps: dict, remarques: list, passage_pied: float = 0.0) -> dict:
    """Parametres GarmentCode pour cette base et ce style. Les longueurs (cm)
    deviennent les fractions de GarmentCode, bornees a ses plages."""
    d = copy.deepcopy(_charger()["defaut"])
    jambe = corps["height"] - corps["head_l"] - corps["waist_line"] - corps["hips_line"]  # _leg_length
    niveau_taille = jambe + corps["hips_line"]
    L = float(style.get("longueur_cm") or 0)
    sol = corps["height"] - corps["head_l"]  # nuque -> sol

    # Au plus 3 cm au-dessus du sol (GarmentCode compte aussi la pente d'epaule).
    maxi = niveau_taille - 3 if base.longueur_depuis == "taille" else sol - 6
    if L > maxi:
        remarques.append(f"Longueur ramenée de {_fmt(L)} à {_fmt(round(maxi))} cm pour ne pas toucher le sol.")
        L = maxi
    # Partie jupe d'une robe : longueur depuis la taille.
    L_jupe = L - corps["waist_line"] if base.longueur_depuis == "nuque" else L
    frac_jupe = (L_jupe - corps["hips_line"]) / jambe

    prog = base.programme
    if prog in ("jupe_ajustee", "robe_ajustee"):
        _regler(d, "meta.bottom", "PencilSkirt")
        _regler(d, "pencil-skirt.length", frac_jupe)
        evase = {"peu": 1.15, "moyenne": 1.3, "forte": 1.45}.get(style.get("ampleur"), 1.0)
        _regler(d, "pencil-skirt.flare", evase)
        fente = float(style.get("fente_cm") or 0)
        if fente > 0:
            _regler(d, "pencil-skirt.back_slit", fente / max(frac_jupe * jambe, 1))
    if prog == "haut_basque":
        basque = float(style.get("basque_cm") or 18)
        if not 8 <= basque <= 35:
            remarques.append(f"Longueur de basque ramenée entre 8 et 35 cm.")
            basque = min(max(basque, 8), 35)
        style["basque_cm"] = basque
        _regler(d, "meta.bottom", "SkirtCircle")
        _regler(d, "flare-skirt.length", (basque - corps["hips_line"]) / jambe)
        _regler(d, "flare-skirt.suns", {"peu": 0.35, "moyenne": 0.6, "forte": 1.0}.get(style.get("ampleur"), 0.6))
    if prog in ("jupe_cloche", "robe_cloche"):
        _regler(d, "meta.bottom", "SkirtCircle")
        _regler(d, "flare-skirt.length", frac_jupe)
        _regler(d, "flare-skirt.suns", {"peu": 0.35, "moyenne": 0.5, "forte": 1.0}.get(style.get("ampleur"), 0.5))
    if prog in ("jupe_ajustee", "jupe_cloche", "pantalon"):
        _regler(d, "meta.wb", "StraightWB")
    if prog in ("robe_ajustee", "robe_cloche", "haut_ajuste", "haut_basque"):
        _regler(d, "meta.upper", "FittedShirt")
        _manches(d, style)
        _encolure(d, style)
    if prog in ("ample", "ample_etages", *COL_AU_COU):
        _regler(d, "meta.upper", "Shirt")
        _regler(d, "shirt.width", 1.0)  # l'aisance est deja dans le tour de poitrine
        _manches(d, style)
        _encolure(d, style)
    if prog in COL_AU_COU:
        # Encolure de chemise : au ras du cou (largeur = celle du cou), creusee
        # devant, presque droite au dos. Le pied de col s'y monte.
        _regler(d, "collar.f_collar", "CircleNeckHalf")
        _regler(d, "collar.b_collar", "CircleNeckHalf")
        # Largeur d'encolure de chemise ~ tour de cou / 3 + 2 cm (encolure ~ cou
        # + 2 cm, pour boutonner sans serrer) ; GarmentCode
        # l'exprime en fraction (negative) de sa largeur de cou.
        tour_cou = corps["neck_w"] / RAPPORT_COU
        cible = tour_cou / 3 + 2
        d["collar"]["width"]["v"] = max(-0.5, min(0.0, cible / corps["neck_w"] - 1))
        # Profondeurs : premiere passe a 0, corrigees ensuite (generer).
        d["collar"]["fc_depth"]["v"] = 0.0
        d["collar"]["bc_depth"]["v"] = 0.0
        _regler(d, "shirt.length", L / corps["waist_line"])
        _regler(d, "shirt.flare", 1.0)
        if style.get("manches") == "longues" and prog == "chemise":
            # La manche s'arrete au poignet rapporte (un peu de blousant garde),
            # et se resserre vers lui (quelques centimetres de plis).
            _regler(d, "sleeve.end_width", 0.55)
            _regler(d, "sleeve.length", max(0.6, 1 - (POIGNET_H - 1) / corps["arm_length"]))
        elif style.get("manches") == "longues":
            _regler(d, "sleeve.end_width", 0.5 if prog == "veste" else 0.7)
    if prog == "ample":
        _regler(d, "shirt.length", L / corps["waist_line"], maxi=6.0)
        _regler(d, "shirt.flare", {"peu": 1.0, "moyenne": 1.25, "forte": 1.5}.get(style.get("ampleur"), 1.0))
    if prog == "ample_etages":
        _regler(d, "shirt.length", 1.0)
        _regler(d, "meta.bottom", "SkirtLevels")
        _regler(d, "levels-skirt.base", "Skirt2")
        _regler(d, "levels-skirt.level", "Skirt2")
        etages = int(style.get("etages") or 2)  # etages en tout, jupe de base comprise
        _regler(d, "levels-skirt.num_levels", etages - 1)
        _regler(d, "levels-skirt.level_ruffle", 1.3)
        _regler(d, "levels-skirt.base_length_frac", 1 / etages)
        _regler(d, "levels-skirt.length", frac_jupe)
        _regler(d, "skirt.ruffle", 1.0)
    if prog == "pantalon":
        forme = style.get("forme", "droit")
        # `corps` vient de _corps_pantalon : la fourche dos y est deja assuree.
        ext_mini = corps["leg_circ"] - corps["hips"] / 2 + 5
        largeur = 1.0
        if forme == "large":
            largeur, evase = 1.25, 1.2
        else:
            # Tour du bas de jambe vise (GarmentCode, sans reglage, garde en bas
            # le tour de cuisse : 59 cm chez un homme moyen).
            vise = (BAS_DROIT["homme" if base.genre == "homme" else "femme"] if forme == "droit" else BAS_FUSELE)
            vise = max(vise, passage_pied + (6.0 if forme == "droit" else 3.0))
            tour_base = corps["hips"] / 2 + ext_mini * largeur - 4.0  # bas de jambe sans evasement
            evase = 1.0 + (vise - tour_base) / corps["leg_circ"]
        _regler(d, "meta.bottom", "Pants")
        _regler(d, "pants.length", frac_jupe, maxi=0.99)
        _regler(d, "pants.width", largeur)
        _regler(d, "pants.flare", evase)
    return d


def _corps_pantalon(corps: dict) -> dict:
    """Corps donne a GarmentCode pour un pantalon. GarmentCode calcule la fourche
    dos par « cuisse - demi-bassin + 5 - fourche devant » : avec une cuisse fine
    elle tombe presque a zero, devant plus long que dos. On releve le tour de
    cuisse du trace juste assez pour la garantir (le corps, lui, ne change pas)."""
    devant = (corps["hips"] - corps["hip_back_width"]) / 2 * FOURCHE_DEVANT
    dos = max(FOURCHE_DOS * corps["hips"], FOURCHE_DOS_SUR_DEVANT * devant)
    mini = dos + devant + corps["hips"] / 2 - 5
    return dict(corps, leg_circ=round(max(corps["leg_circ"], mini), 2), crotch_front_ratio=FOURCHE_DEVANT)


def _verifier_style(base: cat.ModeleBase, style: dict | None) -> dict:
    propre = dict(base.style_defaut)
    for k, v in (style or {}).items():
        if k not in base.style_defaut:
            continue  # reglage sans effet sur cette base : ignore
        regle = cat.STYLES[k]
        if regle["type"] == "choix":
            if v not in regle["choix"]:
                raise PatronImpossible(f"{regle['label']} : « {v} » n'est pas un choix possible.")
        else:
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise PatronImpossible(f"{regle['label']} : nombre attendu.")
            if v < 0 or v > 200:
                raise PatronImpossible(f"{regle['label']} : valeur hors limites.")
        propre[k] = v
    return propre


def longueur_mesuree(arret: str, m: dict) -> tuple[float, str] | None:
    """Longueur par defaut d'un modele tiree des mesures (cm, et d'ou elle
    vient). None si les mesures necessaires manquent."""
    dos, bassin, jupe, pant, haut = (m.get(k) for k in (
        "longueur_dos", "hauteur_bassin", "longueur_jupe", "longueur_pantalon", "longueur_haut"))
    if arret == "jupe_genou" and bassin and jupe:
        return bassin + jupe, "genou (hauteur de bassin + longueur de jupe)"
    if arret == "robe_genou" and dos and bassin and jupe:
        return dos + bassin + jupe, "genou (longueur dos + hauteur de bassin + longueur de jupe)"
    if arret == "cheville" and dos and pant:
        return dos + pant - 6, "au-dessus de la cheville (longueur dos + longueur de pantalon - 6)"
    if arret == "cheville_pleine" and dos and pant:
        return dos + pant - 2, "cheville (longueur dos + longueur de pantalon - 2)"
    if arret == "tunique_genou" and haut:
        return haut - 3, "genou (longueur du haut - 3)"
    if arret == "tunique_genou" and dos and bassin:
        return dos + bassin + 30, "près du genou (longueur dos + hauteur de bassin + 30)"
    if arret == "chemise" and dos and bassin:
        return dos + bassin + 8, "sous les hanches (longueur dos + hauteur de bassin + 8)"
    if arret == "agbada" and dos and pant:
        return dos + pant - 14, "mi-mollet (longueur dos + longueur de pantalon - 14)"
    if arret == "sol" and pant:
        return pant + 6, "au sol (longueur de pantalon + 6, de la taille)"
    return None


def _verifier_transformations(base, transformations) -> None:
    if transformations:
        try:
            trf.verifier(base, transformations)
        except trf.TransformationImpossible as e:
            raise PatronImpossible(str(e))


def _finir(etat: dict, transformations: list | None) -> Patron:
    """Fin commune : transformations (sur la ligne de couture), reperes, controles, valeurs de couture."""
    pieces, coutures, controles = etat["pieces"], etat["coutures"], etat["controles"]
    remarques = etat["remarques"]
    journal: list = []
    if transformations:
        ctx = trf.Contexte(etat["base"], pieces, coutures, etat["corps"], etat["mes"], etat["style"], remarques,
                           controles, etat["genre"])
        try:
            trf.appliquer(ctx, transformations)
        except trf.TransformationImpossible as e:
            raise PatronImpossible(str(e))
        journal = ctx.appliquees
        pieces, coutures = ctx.pieces, ctx.coutures
    base = etat["base"]
    _reperes_et_notes(pieces, etat["corps"], base, remarques)
    controles = controles + _controles(pieces, coutures, etat["corps"], base)
    appliquer_marges(pieces, coutures, base.ourlet)
    p = Patron(base, etat["style"], pieces, coutures, etat["corps"], etat["provenance"], etat["mes"], etat["ais"],
               controles, remarques, etat["niveaux"])
    p.transformations = journal
    return p


def generer_depuis(etat: dict, transformations: list | None = None) -> Patron:
    """Refait la fin d'un patron deja trace (etat recu par `generer(..., _etat=...)`) avec d'autres
    transformations : la partie lente (GarmentCode) n'est pas recalculee. Sert aux tests."""
    _verifier_transformations(etat["base"], transformations)
    return _finir(copy.deepcopy(etat), transformations)


def generer(base_id: str, mesures: dict, style: dict | None = None, genre: str | None = None,
            aisances: dict | None = None, transformations: list | None = None, _etat: dict | None = None) -> Patron:
    base = cat.BASES_PAR_ID.get(base_id)
    if base is None:
        raise PatronImpossible(f"Modèle de base inconnu : {base_id}")
    demande = dict(style or {})
    style = _verifier_style(base, style)
    genre = genre if genre in ("femme", "homme") else base.genre
    try:
        corps, provenance = corps_garmentcode(mesures, genre)
    except MesuresInvalides as e:
        raise PatronImpossible(str(e))
    ais = dict(base.aisances)
    ais.update({k: float(v) for k, v in (aisances or {}).items() if k in ("chest", "waist", "hips", "thigh")})
    corps_aise = avec_aisances(corps, ais)
    if base.programme == "ample_etages":
        # Kaba : pas de taille marquee. La jupe a etages part de la largeur du
        # haut (GarmentCode la prendrait au tour de taille, plus etroit).
        corps_aise["waist"] = corps_aise["bust"]
        corps_aise["waist_back_width"] = corps_aise["back_width"]
    if base.programme == "pantalon":
        # Aisance de montant : le pantalon ne doit pas toucher l'entrejambe
        # (tableau « Pantalon de base » : hauteur du montant + 1,5 cm).
        corps_aise["crotch_hip_diff"] = round(corps_aise["crotch_hip_diff"] + AISANCE_MONTANT, 2)
    # Longueur par defaut d'un pantalon : longueur taille-sol mesuree si connue.
    mes = {k: round(v, 1) for k, v in normaliser(mesures).items()}
    origine_longueur = None
    if base.arret and not demande.get("longueur_cm"):
        trouve = longueur_mesuree(base.arret, mes)
        if trouve:
            style["longueur_cm"] = round(trouve[0], 1)
            origine_longueur = trouve[1]
    if base.programme == "pantalon" and "longueur_cm" not in demande:
        longueur = mes.get("longueur_pantalon") or mes.get("taille_sol")
        if longueur:
            style["longueur_cm"] = longueur
            origine_longueur = "cheville (longueur de pantalon)"

    remarques: list[str] = []
    if origine_longueur:
        remarques.append(f"Longueur {_fmt(style['longueur_cm'])} cm : {origine_longueur}.")

    _verifier_transformations(base, transformations)   # refuse avant tout calcul

    def terminer(pieces, coutures, controles, niveaux=None):
        etat = dict(base=base, style=style, genre=genre, corps=corps_aise, provenance=provenance, mes=mes,
                    ais=ais, remarques=remarques, pieces=pieces, coutures=coutures, controles=controles,
                    niveaux=niveaux or {})
        if _etat is not None:
            _etat.update(copy.deepcopy(etat))   # pour les tests : refaire la fin sans recalculer GarmentCode
        return _finir(etat, transformations)

    if base.programme == "agbada":
        pieces, coutures = _pieces_agbada(corps_aise, style, remarques)
        return terminer(pieces, coutures, [])
    if base.programme == "boubou_femme":
        pieces, coutures, notes = blocs.boubou_femme(mes, corps, style)
        remarques.extend(notes)
        return terminer(pieces, coutures, [])
    if base.programme == "sirene":
        pieces, coutures, notes, niveaux = blocs.robe_sirene(mes, corps, style, ais.get("chest", 2))
        remarques.extend(notes)
        controles = [_controle_tours_sirene(pieces, niveaux)]
        return terminer(pieces, coutures, controles, niveaux)
    gc = _charger()
    if base.programme == "pantalon":
        corps_trace = _corps_pantalon(corps_aise)
    elif base.programme in ("jupe_cloche", "robe_cloche", "haut_basque"):
        corps_trace = dict(corps_aise, split_by_back_width=1)  # cercle partage comme la taille du corps
    else:
        corps_trace = corps_aise
    design = _design(base, style, corps_trace, remarques, float(mes.get("tour_cheville") or 0))
    body = gc["BodyParameters"](GC_DIR / "assets" / "bodies" / ("mean_male.yaml" if genre == "homme" else "mean_female.yaml"))
    body.load_from_dict(corps_trace)
    # GarmentCode reecrit certaines valeurs du design en place : une copie par trace.
    vetement = gc["MetaGarment"](base.id, body, copy.deepcopy(design))
    col_au_cou = base.programme in COL_AU_COU
    # Tunique et boubou d'homme : GarmentCode creuserait le dos de 6 a 8 cm.
    homme_rond = base.programme == "ample" and genre == "homme" and style.get("encolure") == "ronde"
    if base.programme == "ample" or col_au_cou:
        # Premiere passe : on mesure ce que GarmentCode a trace, puis on corrige
        # les profondeurs d'encolure et la longueur (GarmentCode compte la pente
        # d'epaule en plus de la longueur demandee).
        essai, essai_coutures = preparer(vetement.assembly().pattern, VALEUR_COUTURE_CM)
        pente = body["_bust_line"]
        if base.programme == "senator" and mes.get("largeur_epaules"):
            # Methode de reference : profondeur d'emmanchure = moitie des epaules.
            # Dans ce trace la manche suit l'emmanchure : on ne remonte pas au
            # point de ne plus laisser AISANCE_BRAS au tour de bras.
            actuelle = _profondeur_emmanchure(essai, essai_coutures)
            if actuelle:
                visee = mes["largeur_epaules"] / 2
                large, bras = _largeur_de_manche(essai), mes.get("tour_biceps")
                if large and bras:
                    visee = max(visee, min(actuelle - (large - bras - AISANCE_BRAS) / MANCHE_PAR_CM, actuelle))
                nouveau = max(corps_aise["armscye_depth"] + visee - actuelle, 7.0)
                corps_aise["armscye_depth"] = round(nouveau, 2)
                body.load_from_dict(corps_aise)
        voulus = ()
        if col_au_cou:
            voulus = (("Devant", "fc_depth", ENC_DEVANT_CM), ("Dos", "bc_depth", ENC_DOS_CM))
        elif homme_rond:
            voulus = (("Devant", "fc_depth", ENC_DEVANT_CM + 2.0), ("Dos", "bc_depth", ENC_DOS_CM + 0.5))
        for nom, cle, voulu in voulus:
            piece = next((p for p in essai if p.nom == nom), None)
            if piece is not None:
                design["collar"][cle]["v"] += (voulu - _profondeur_encolure(piece)) / pente
        dos = next((p for p in essai if p.nom == "Dos"), None)
        longueur = float(style.get("longueur_cm") or 0)
        if dos is not None and longueur:
            trace = float(np.ptp(dos.anneau()[:, 1])) - NUQUE_SOUS_EPAULE
            sol = corps_aise["height"] - corps_aise["head_l"]
            voulu = min(longueur, sol - 6)
            param = design["shirt"]["length"]
            nouveau = param["v"] - (trace - voulu) / corps_aise["waist_line"]
            param["v"] = min(max(nouveau, 0.5), 6.0)
        vetement = gc["MetaGarment"](base.id, body, copy.deepcopy(design))
    if base.programme == "ample_etages" and style.get("longueur_cm"):
        # Kaba a etages : GarmentCode compte la pente d'epaule en plus de la longueur du haut ;
        # on mesure la hauteur cumulee du dos (haut + etages) et on raccourcit le haut de l'exces.
        essai, essai_coutures = preparer(vetement.assembly().pattern, VALEUR_COUTURE_CM)
        _nommer_etages(essai, essai_coutures)
        trace = _hauteur_dos_cumulee(essai) - NUQUE_SOUS_EPAULE
        voulu = min(float(style["longueur_cm"]), corps_aise["height"] - corps_aise["head_l"] - 6)
        param = design["shirt"]["length"]
        param["v"] = min(max(param["v"] - (trace - voulu) / corps_aise["waist_line"], 0.5), 6.0)
        vetement = gc["MetaGarment"](base.id, body, copy.deepcopy(design))
    controles = []
    try:
        vetement.assert_total_length()
        controles.append({"controle": "longueur", "statut": "ok", "detail": "le vêtement ne dépasse pas le sol"})
    except gc["TotalLengthError"]:
        controles.append({"controle": "longueur", "statut": "a_verifier", "detail": "le vêtement touche le sol"})
    spec = vetement.assembly().pattern
    if vetement.is_self_intersecting():
        controles.append({"controle": "contours", "statut": "echec", "detail": "une pièce se recoupe"})

    pieces, coutures = preparer(spec, VALEUR_COUTURE_CM)
    if base.programme == "ample_etages":
        _nommer_etages(pieces, coutures)
    if base.programme == "chemise":
        pieces += _pieces_chemise(pieces, corps_aise, style, remarques)
        if style.get("empiecement") in ("dos", "devant_et_dos"):
            blocs.empiecement(pieces, coutures, "Dos", EMPIECEMENT_CHEMISE)
            if style["empiecement"] == "devant_et_dos":
                blocs.empiecement(pieces, coutures, "Devant", EMPIECEMENT_CHEMISE)
            for p in pieces:
                if p.nom.startswith("Empiècement"):
                    p.consigne += " (+ 1 en doublure)"
            remarques.append(f"Empiècement à {_fmt(EMPIECEMENT_CHEMISE)} cm sous le haut de l'épaule, coupé en double.")
    if base.programme == "haut_basque":
        _nommer_basque(pieces, coutures, style, remarques)
    if style.get("forme_manches") == "evasee":
        if blocs.evaser_manche(pieces, coutures, EVASEMENT_MANCHE):
            remarques.append(f"Manches évasées : bas élargi {_fmt(EVASEMENT_MANCHE)} fois ; arrondir et ourler fin.")
        else:
            remarques.append("Manches évasées : sans effet sur des manches absentes ou trop courtes.")
    if base.id == "kaba_empiece":
        _empiecement_kaba(pieces, coutures, mes, corps_aise, style, remarques)
    if base.programme == "senator":
        if style.get("cintrage") == "cintre":
            _cintrer_senator(pieces, coutures, corps, corps_aise, ais, remarques)
        pieces += _senator(pieces, coutures, corps_aise, mes, style, remarques)
        controles.append(_controle_bras(pieces, mes))
    if base.programme == "veste":
        pieces += _veste(pieces, corps_aise, mes, style, remarques)
    if base.programme == "pantalon":
        if style.get("forme", "droit") != "large":
            genou = mes.get("hauteur_genou") or (
                mes["hauteur_bassin"] + mes["longueur_jupe"] if {"hauteur_bassin", "longueur_jupe"} <= set(mes) else 0)
            affine = blocs.affiner_genou(
                pieces, coutures, corps_aise["hips_line"] + corps_aise["crotch_hip_diff"], genou,
                0.72 * corps["leg_circ"] + 6.0, blocs.MONTEE_DOS * corps_aise["hips_line"])
            if affine:
                remarques.append(f"Genou : tour ramené à {_fmt(round(affine[1], 1))} cm (bas de jambe + 4,5 cm).")
        pieces += _braguette(mes, corps_aise, remarques)
        controles.append(_controle_cheville(pieces, mes))
    return terminer(pieces, coutures, controles)


def _profondeur_encolure(piece) -> float:
    """Profondeur d'encolure d'une piece au pli : du point de cou (haut de
    l'epaule) au haut de la pliure."""
    pli = next(a for a in piece.aretes if a.role == "pli")
    haut_pli = max(pli.pts[0][1], pli.pts[-1][1])
    return float(piece.anneau()[:, 1].max() - haut_pli)


def _bord_d_encolure(piece) -> float:
    """Longueur du bord d'encolure d'une piece au pli : le bord qui part du
    haut de la pliure (milieu devant ou dos)."""
    import numpy as np

    pli = next(a for a in piece.aretes if a.role == "pli")
    haut = pli.pts[0] if pli.pts[0][1] > pli.pts[-1][1] else pli.pts[-1]
    for a in piece.aretes:
        if a is pli:
            continue
        if np.allclose(a.pts[0], haut, atol=0.05) or np.allclose(a.pts[-1], haut, atol=0.05):
            return a.longueur
    raise PatronImpossible("Encolure introuvable sur la pièce " + piece.nom)


def _pieces_chemise(pieces, corps, style, remarques) -> list:
    """Chemise : devants ouverts (milieu devant + croisure), puis les pieces
    que GarmentCode ne trace pas — pied de col, col, patte de boutonnage,
    poignets — en rectangles cotes, a partir de l'encolure reellement tracee."""
    devant = next(p for p in pieces if p.nom == "Devant")
    dos = next(p for p in pieces if p.nom == "Dos")
    encolure = 2 * (_bord_d_encolure(devant) + _bord_d_encolure(dos))
    hauteur_milieu = next(a for a in devant.aretes if a.role == "pli").longueur

    milieu = ouvrir_pli(devant, CROISURE_CM, VALEUR_COUTURE_CM)
    devant.quantite = 2
    devant.consigne = "Couper 2 (en vis-à-vis)"
    if milieu is not None:
        devant.reperes.append((milieu, "milieu devant — boutons"))

    ajout = [
        rectangle("pied_de_col", "Pied de col", round(encolure + 2 * CROISURE_CM, 1), PIED_DE_COL_H, 2,
                  "Couper 2 (+ 1 en entoilage)", VALEUR_COUTURE_CM),
        rectangle("col", "Col", round(encolure + 2, 1), COL_H, 2,
                  "Couper 2 (+ 1 en entoilage)", VALEUR_COUTURE_CM),
        rectangle("patte", "Patte de boutonnage", 2 * CROISURE_CM, round(hauteur_milieu, 1), 2,
                  "Couper 2 (+ 2 en entoilage)", VALEUR_COUTURE_CM),
    ]
    longues = style.get("manches") == "longues"
    if longues:
        poignet = round(float(corps.get("wrist") or 17) + POIGNET_AISANCE + 2 * CROISURE_CM, 1)
        ajout.append(rectangle("poignet", "Poignet", poignet, POIGNET_H, 4,
                               "Couper 4 (+ 2 en entoilage)", VALEUR_COUTURE_CM))

    n_boutons = max(4, round(hauteur_milieu / ESPACE_BOUTONS))
    remarques.append(
        f"Encolure tracée : {_fmt(round(encolure, 1))} cm (tour complet). Le pied de col fait l'encolure "
        f"+ {_fmt(2 * CROISURE_CM)} cm de croisure ; le col se monte sur le pied de col, "
        "milieux dos l'un sur l'autre."
    )
    remarques.append(
        f"Devant : le bord est à {_fmt(CROISURE_CM)} cm du milieu devant (croisure). La patte se coud "
        "endroit contre endroit sur ce bord, puis se retourne vers l'intérieur. Boutons et boutonnières "
        f"sur le milieu devant : {n_boutons} boutons, le premier sur le pied de col, puis tous les "
        f"{_fmt(round(hauteur_milieu / n_boutons, 1))} cm environ (boutonnières à droite pour un homme, "
        "à gauche pour une femme)."
    )
    if longues:
        remarques.append(
            f"Poignet : {_fmt(POIGNET_H)} cm de haut fini, 4 pièces (dessus et dessous de 2 poignets). Fente de manche de 10 cm au bas de la couture "
            "arrière ; répartir l'excédent du bas de manche en 2 plis vers la fente."
        )
    return ajout


def _pieces_agbada(corps, style, remarques):
    """Agbada : deux grands panneaux au pli (devant, dos) qui vont de l'axe du
    corps jusqu'au poignet, avec l'encolure. Coupe traditionnelle, tracee
    sans GarmentCode (qui ne sait pas faire des « ailes » aussi larges)."""
    import numpy as np

    from .geometrie import Arete, Piece, ligne_de_coupe, redresser

    sol = corps["height"] - corps["head_l"]
    L = min(float(style.get("longueur_cm") or 130), sol - 6)
    W = round(corps["shoulder_w"] / 2 + 0.95 * corps["arm_length"], 1)  # axe -> poignet
    cou = corps["neck_w"] / RAPPORT_COU
    demi_enc = cou / 6 + 1.5
    cousu = min(COTE_AGBADA_CM, L)

    def panneau(cle, nom, profondeur):
        t = np.linspace(0, np.pi / 2, 24)
        encolure = np.column_stack([demi_enc * np.sin(t), L - profondeur * np.cos(t)])  # pli -> epaule
        aretes = [
            Arete(np.array([[0.0, 0.0], [W, 0.0]]), False, (cle, 0)),          # bas
            Arete(np.array([[W, 0.0], [W, cousu]]), False, (cle, 1)),          # cote cousu (du bas vers le poignet)
            Arete(np.array([[W, cousu], [W, L]]), False, (cle, 5), role="ouvert"),  # cote ouvert (passage des bras)
            Arete(np.array([[W, L], [demi_enc, L]]), False, (cle, 2)),         # epaule
            Arete(encolure[::-1].copy(), True, (cle, 3)),                       # encolure
            Arete(np.array([[0.0, L - profondeur], [0.0, 0.0]]), False, (cle, 4), role="pli"),
        ]
        piece = Piece(cle, nom, aretes, 1, "Couper 1 au pli")
        piece.coupe = ligne_de_coupe(piece, VALEUR_COUTURE_CM)
        redresser(piece)
        return piece

    devant, dos = panneau("agbada_f", "Devant", 12.0), panneau("agbada_b", "Dos", 2.0)
    for p in (devant, dos):
        p.aretes[3].lettre = "A"  # epaule
        p.aretes[1].lettre = "B"  # cote, sur la partie cousue seulement
    long_epaule = round(devant.aretes[3].longueur, 1)
    coutures = [
        {"lettre": "A", "piece_1": "Devant", "longueur_1": long_epaule, "piece_2": "Dos",
         "longueur_2": round(dos.aretes[3].longueur, 1), "manche": False, "bords": 2},
        {"lettre": "B", "piece_1": "Devant", "longueur_1": round(cousu, 1), "piece_2": "Dos",
         "longueur_2": round(cousu, 1), "manche": False, "bords": 2},
    ]
    remarques.append(
        f"Panneaux de {_fmt(round(2 * W))} cm de large (d'un poignet à l'autre) : coudre les épaules (A) "
        "de l'encolure au poignet."
    )
    return [devant, dos], coutures


def _hauteur_dos_cumulee(pieces) -> float:
    """Kaba a etages : hauteur du dos (haut) plus celle de chaque etage du dos, posees bout a bout."""
    import numpy as np

    return float(sum(np.ptp(p.anneau()[:, 1]) for p in pieces
                     if p.nom == "Dos" or (p.nom.startswith("Étage") and p.nom.endswith(" dos"))))


def _nommer_etages(pieces, coutures) -> None:
    """Jupe a etages : GarmentCode nomme la jupe de base « skirt » puis les
    etages 0, 1... ; pour le tailleur, etage 1 = celui du haut."""
    import re

    def renomme(nom: str) -> str:
        if nom.startswith("Jupe "):
            return "Étage 1 " + nom[5:]
        m = re.match(r"Étage (\d+) (.*)", nom)
        return f"Étage {int(m.group(1)) + 2} {m.group(2)}" if m else nom

    for p in pieces:
        p.nom = renomme(p.nom)
    for c in coutures:
        c["piece_1"], c["piece_2"] = renomme(c["piece_1"]), renomme(c["piece_2"])


def _nommer_basque(pieces, coutures, style, remarques) -> None:
    def renomme(n):
        return "Basque " + n[5:] if n.startswith("Jupe ") else n

    for p in pieces:
        p.nom = renomme(p.nom)
    for c in coutures:
        c["piece_1"], c["piece_2"] = renomme(c["piece_1"]), renomme(c["piece_2"])
    remarques.append(
        f"Basque de {_fmt(style['basque_cm'])} cm : couper en arc de cercle dans le biais du tissu, la monter à la "
        "taille après les pinces ; ourlet fin (roulotté ou biais) pour suivre l'arrondi."
    )


def _empiecement_kaba(pieces, coutures, mes, corps, style, remarques) -> None:
    h_poitrine = mes.get("hauteur_poitrine") or corps["bust_line"]
    # Methode de reference : l'empiecement descend a la hauteur de poitrine.
    profondeur = round(min(max(float(style.get("empiecement_cm") or 0) or h_poitrine, 12.0), 34.0), 1)
    facteur = FRONCES.get(style.get("fronces"), 1.5)
    faits = [blocs.empiecement(pieces, coutures, nom, profondeur, facteur) for nom in ("Devant", "Dos")]
    if not all(faits):
        raise PatronImpossible("L'empiècement n'a pas pu être découpé sur ce modèle.")
    remarques.append(
        f"Empiècement : découpe à {_fmt(profondeur)} cm sous le haut de l'épaule. Passer deux fils de fronce "
        f"en haut du bas du kaba et froncer jusqu'à la longueur de l'empiècement (tissu ajouté : x {_fmt(facteur)}). Couper l'empiècement en double (doublure)."
    )
    for p in pieces:
        if p.nom.startswith("Empiècement"):
            p.consigne += " (+ 1 en doublure)"


def _profondeur_emmanchure(pieces, coutures) -> float:
    """Du haut de l'epaule au bas de l'emmanchure du devant (cm)."""
    devant = next((p for p in pieces if p.nom == "Devant"), None)
    if devant is None:
        return 0.0
    montees = {c["lettre"] for c in coutures if c.get("manche") and c["piece_1"] != c["piece_2"]}
    ys = [float(a.pts[:, 1].min()) for a in devant.aretes if a.lettre in montees]
    return float(devant.anneau()[:, 1].max() - min(ys)) if ys else 0.0


def _largeur_de_manche(pieces) -> float:
    """Plus grande largeur de la manche (au dessous de bras)."""
    manche = next((p for p in pieces if p.nom == "Manche"), None)
    if manche is None:
        return 0.0
    a = manche.anneau()
    return max(blocs.largeur_a(manche, y) for y in np.linspace(a[:, 1].min() + 0.5, a[:, 1].max() - 6.0, 40))


def _cintrer_senator(pieces, coutures, corps, corps_aise, ais, remarques) -> None:
    """Cotes creuses a la taille : tour de taille + la meme aisance qu'a la
    poitrine (methode de reference), sans depasser CREUX_MAXI par couture."""
    niveaux, poitrines = {}, {}
    for nom, depuis_epaule in (("Devant", corps["waist_over_bust_line"]), ("Dos", corps["waist_line"] + 2.0)):
        piece = next((p for p in pieces if p.nom == nom), None)
        if piece is not None:
            haut = float(piece.anneau()[:, 1].max())
            niveaux[nom] = haut - depuis_epaule
            poitrines[nom] = haut - corps["bust_line"]
    if len(niveaux) < 2:
        return
    creux = blocs.cintrer(pieces, coutures, niveaux, corps["waist"] + ais.get("chest", 12), CREUX_MAXI,
                          poitrines=poitrines)
    if creux:
        remarques.append(f"Cintrage : côtés creusés de {_fmt(round(creux, 1))} cm à la taille (devant et dos).")


def _controle_bras(pieces, mes) -> dict:
    """La manche doit laisser passer le bras avec de l'aisance."""
    manche = next((p for p in pieces if p.nom == "Manche"), None)
    bras = mes.get("tour_biceps")
    if manche is None or not bras:
        return {"controle": "tour de bras", "statut": "info", "detail": "non vérifié (manche ou mesure absente)"}
    large = _largeur_de_manche(pieces)
    ok = large >= bras + 4.0
    return {"controle": "tour de bras", "statut": "ok" if ok else "a_verifier",
            "detail": f"manche {_fmt(round(large, 1))} cm au plus large pour un tour de bras de {_fmt(bras)} cm"}


def _fentes_de_cote(pieces, noms, longueur) -> None:
    import numpy as np

    for p in pieces:
        if p.nom not in noms:
            continue
        a = p.anneau()
        bas = a[:, 1].min()
        droite = a[:, 0].mean() < (a[:, 0].min() + a[:, 0].max()) / 2
        cotes = [x for x in p.aretes if x.lettre and x.pts[:, 1].min() < bas + 1.0]
        if not cotes:
            continue
        x = max(cotes, key=lambda c: c.longueur)
        pt = x.pts[x.pts[:, 1].argmin()]
        haut = x.pts[x.pts[:, 1].argmax()]
        u = (haut - pt) / max(np.linalg.norm(haut - pt), 1e-6)
        p.reperes.append((np.array([pt, pt + u * longueur]) + np.array([-0.8 if not droite else 0.8, 0.0]),
                          f"fente de côté {_fmt(longueur)} cm"))


def _devant_au_cou(pieces) -> tuple:
    devant = next(p for p in pieces if p.nom == "Devant")
    dos = next(p for p in pieces if p.nom == "Dos")
    return devant, dos, _bord_d_encolure(devant), _bord_d_encolure(dos)


def _senator(pieces, coutures, corps, mes, style, remarques) -> list:
    """Tunique senator : col mao monte sur l'encolure tracee, patte de
    boutonnage courte au milieu devant, empiecement(s) et fentes de cote."""
    import numpy as np

    devant, dos, enc_devant, enc_dos = _devant_au_cou(pieces)
    encolure = 2 * (enc_devant + enc_dos)
    pli = next(a for a in devant.aretes if a.role == "pli")
    haut = pli.pts[pli.pts[:, 1].argmax()]
    patte = min(PATTE_L, pli.longueur * 0.5)
    devant.reperes.append((np.array([haut, haut - [0.0, patte]]) + [0.6 if haut[0] < devant.anneau()[:, 0].mean() else -0.6, 0.0],
                           f"fente de patte {_fmt(patte)} cm (milieu devant)"))
    _fentes_de_cote(pieces, ("Devant", "Dos"), FENTE_SENATOR)
    choix = style.get("empiecement", "dos")
    profondeur = round(corps["armscye_depth"] * 0.75 + 4.0, 1)
    if choix in ("dos", "devant_et_dos"):
        blocs.empiecement(pieces, coutures, "Dos", profondeur)
    if choix == "devant_et_dos":
        blocs.empiecement(pieces, coutures, "Devant", profondeur + 3.0)
    col = blocs.col_mao(encolure / 2, COL_MAO_H)
    bande = blocs.rectangle_nomme("patte_senator", "Patte de boutonnage", 7.0, round(patte + 4.0, 1), 2,
                                  "Couper 2 (+ 2 en entoilage) ; plier en deux : 3,5 cm finis")
    coutures.append({"lettre": blocs.lettre_libre(coutures), "piece_1": "Col mao",
                     "longueur_1": round(col.aretes[0].longueur, 1), "piece_2": "Encolure (demi-tour)",
                     "longueur_2": round(enc_devant + enc_dos, 1), "manche": False, "bords": 2, "montage": True})
    col.aretes[0].lettre = coutures[-1]["lettre"]
    remarques.append(
        f"Col mao : {_fmt(round(encolure, 1))} cm de tour d'encolure tracé ; col de {_fmt(COL_MAO_H)} cm de haut, "
        "milieu dos au pli, coins du devant arrondis. Entoiler un des deux cols."
    )
    n = max(3, round(patte / 8))
    remarques.append(
        f"Patte : fendre le devant sur {_fmt(patte)} cm au milieu, coudre les deux pattes endroit contre endroit, "
        f"la droite sur la gauche ; {n} boutons ou pressions cachées. Broderie éventuelle avant montage."
    )
    remarques.append(f"Côtés : laisser ouvertes les fentes tracées ({_fmt(FENTE_SENATOR)} cm) en bas ; poches de côté possibles dans la couture au-dessus.")
    return [col, bande]


def _veste(pieces, corps, mes, style, remarques) -> list:
    """Veste africaine : devants ouverts, col mao, parementure de devant,
    poches plaquees."""
    import numpy as np

    devant, dos, enc_devant, enc_dos = _devant_au_cou(pieces)
    milieu = ouvrir_pli(devant, 2.5, VALEUR_COUTURE_CM, role_bord="parementure")  # la parementure se coud sur ce bord
    devant.quantite = 2
    devant.consigne = "Couper 2 (en vis-à-vis)"
    if milieu is not None:
        devant.reperes.append((milieu, "milieu devant — boutons"))
    a = devant.anneau()
    h = float(a[:, 1].max() - a[:, 1].min())
    encolure = 2 * (enc_devant + enc_dos)
    col = blocs.col_mao(encolure / 2, COL_MAO_H + 0.5)
    ajout = [col]
    parement = blocs.bande_de_devant(devant, 9.0, "Parementure devant")
    if parement is not None:
        ajout.append(parement)
    ajout.append(blocs.poche_plaquee("poche_basse", "Poche basse", 16.0, 18.0, 2))
    ajout.append(blocs.poche_plaquee("poche_poitrine", "Poche poitrine", 11.5, 13.0, 1))
    # Positions des poches sur le devant (reperes).
    x_m = float(milieu[:, 0].mean()) if milieu is not None else a[:, 0].min()
    sens = 1.0 if x_m < a[:, 0].mean() else -1.0
    haut = float(a[:, 1].max())
    h_poitrine = mes.get("hauteur_poitrine") or corps["bust_line"]
    for nom, dy, largeur, hauteur, dx in (("poche poitrine", h_poitrine - 4.0, 11.5, 13.0, 8.0),
                                          ("poche basse", min(corps["waist_line"] + 6.0, h - 22.0), 16.0, 18.0, 6.0)):
        y0 = haut - dy
        x0 = x_m + sens * dx
        carre = np.array([[x0, y0], [x0 + sens * largeur, y0], [x0 + sens * largeur, y0 - hauteur],
                          [x0, y0 - hauteur], [x0, y0]])
        devant.reperes.append((carre, nom))
    n = max(4, round(h * 0.7 / 11))
    remarques.append(
        f"Devant : bord à 2,5 cm du milieu (croisure) ; {n} boutons sur le milieu devant, boutonnières à droite "
        "pour un homme. Parementure entoilée cousue le long du devant et retournée."
    )
    remarques.append(f"Col mao : tour d'encolure tracé {_fmt(round(encolure, 1))} cm ; col entoilé, milieu dos au pli.")
    remarques.append("Veste non doublée en base : surfiler ou gansser les coutures ; doublure = devants et dos retaillés sans la parementure.")
    remarques.append("Fentes : 18 cm au bas des coutures de côté. Essayage en toile conseillé (modèle difficile).")
    _fentes_de_cote(pieces, ("Devant", "Dos"), 18.0)
    return ajout


def _braguette(mes, corps, remarques) -> list:
    montant = mes.get("hauteur_braguette")
    longueur = round(min(max((montant or corps["hips_line"] + 8) * 0.62, 15.0), 24.0), 1)
    remarques.append(
        f"Braguette : fermeture à glissière de {_fmt(round(longueur - 2))} cm au milieu devant ; "
        "sous-pont et parement ci-joints."
    )
    return [blocs.rectangle_nomme("sous_pont", "Parement et sous-pont de braguette", 8.0, longueur, 2,
                                  "Couper 2 (+ 1 en entoilage)")]


def _controle_cheville(pieces, mes) -> dict:
    """L'ouverture du bas de jambe doit laisser passer le pied."""
    bas = []
    for nom in ("Pantalon devant", "Pantalon dos"):
        p = next((x for x in pieces if x.nom == nom), None)
        if p is None:
            return {"controle": "passage du pied", "statut": "info", "detail": "jambe non trouvée"}
        a = p.anneau()
        bas.append(blocs.largeur_a(p, a[:, 1].min() + 0.2))
    tour = sum(bas)
    pied = mes.get("tour_cheville")
    if not pied:
        return {"controle": "passage du pied", "statut": "info",
                "detail": f"bas de jambe {_fmt(round(tour, 1))} cm (passage du pied non mesuré)"}
    ok = tour >= pied + 1
    return {"controle": "passage du pied", "statut": "ok" if ok else "a_verifier",
            "detail": f"bas de jambe {_fmt(round(tour, 1))} cm pour un passage du pied de {_fmt(pied)} cm"
            + ("" if ok else " : ajouter une fente ou élargir le bas")}


def _controle_tours_sirene(pieces, niveaux) -> dict:
    """La somme des pieces a chaque niveau doit faire le tour vise."""
    ecarts = []
    for niveau in ("poitrine", "taille", "bassin"):
        y = niveaux["hauteur"][niveau]
        tour = 0.0
        for p in pieces:
            a = p.anneau()
            # reperes et pieces sont deja dans le repere trace (ourlet a y = 0)
            tour += 2 * blocs.largeur_a(p, y + float(a[:, 1].min()))
        ecarts.append((niveau, tour, niveaux["tour"][niveau]))
    ok = all(abs(t - v) <= 0.6 for _, t, v in ecarts)
    return {"controle": "tours de la robe", "statut": "ok" if ok else "a_verifier",
            "detail": " ; ".join(f"{n} {_fmt(round(t, 1))} / {_fmt(round(v, 1))} cm" for n, t, v in ecarts)}


def _reperes_et_notes(pieces, corps, base, remarques) -> None:
    """Ligne des hanches sur les jupes droites et pantalons, et consignes
    pratiques que le trace seul ne dit pas."""
    import numpy as np
    from shapely.geometry import LineString

    if base.programme in ("jupe_ajustee", "robe_ajustee", "pantalon", "haut_basque"):
        for p in pieces:
            if not p.nom.startswith(("Jupe", "Pantalon")):
                continue
            anneau = p.anneau()
            y = anneau[:, 1].max() - corps["hips_line"]
            if p.nom == "Pantalon dos":
                y -= blocs.MONTEE_DOS * corps["hips_line"]
            ligne = LineString([(anneau[:, 0].min() - 1, y), (anneau[:, 0].max() + 1, y)]).intersection(p.polygone())
            if ligne.geom_type == "LineString" and not ligne.is_empty:
                p.reperes.append((np.asarray(ligne.coords), "ligne des hanches"))
    ceinture = next((p for p in pieces if p.nom.startswith("Ceinture")), None)
    if ceinture is not None:
        h = float(np.ptp(ceinture.anneau()[:, 1]))
        croisee = any(a.role == "croisure" for a in ceinture.aretes)
        remarques.append(f"Ceinture : hauteur finie {_fmt(round(h, 1))} cm. Si elle est pliée en deux, "
                         "tracer le double de hauteur (plus les coutures). "
                         + ("" if croisee else "Ajouter 4 cm de croisure côté fermeture. ")
                         + "Les longueurs partent de la ligne de taille : la ceinture se monte au-dessus.")
    if (base.programme in ("robe_ajustee", "robe_cloche", "haut_ajuste", "jupe_ajustee", "haut_basque")
            and not any(t.startswith(("Taille à élastique", "Taille à coulisse")) for t in remarques)):
        remarques.append("Fermeture : les pièces sont tracées au pli. Pour une fermeture éclair au milieu dos, "
                         f"couper le dos en 2 et ajouter {_fmt(COTE)} cm de couture au milieu (comme les côtés).")
    if base.id == "boubou_simple":
        remarques.append("Côtés : laisser une fente de 25 à 30 cm au bas de chaque couture de côté.")
    if base.id == "agbada_simple":
        remarques.append(f"Côtés : coudre seulement les {_fmt(COTE_AGBADA_CM)} cm du bas ; le haut reste ouvert pour passer les bras, "
                         "les pans tombent sur les bras. Ourler les bords ouverts.")
    remarques.append(f"Valeurs comprises dans la ligne de coupe : côtés, épaules, entrejambe 1,5 cm ; montages 1 cm ; "
                     f"encolure 0,7 cm ; ourlet du bas {_fmt(base.ourlet)} cm ; ourlet de manche 3 cm.")


def _controles(pieces, coutures, corps, base) -> list[dict]:
    out = []
    invalides = [p.nom for p in pieces if not p.polygone().is_valid]
    out.append({"controle": "contours", "statut": "echec" if invalides else "ok",
                "detail": ("pièce(s) mal fermée(s) : " + ", ".join(invalides)) if invalides else "toutes les pièces sont fermées"})
    haut = lambda n: n.startswith("Ceinture") or n in ("Devant", "Dos")  # noqa: E731
    bas = lambda n: n.split()[0] in ("Jupe", "Pantalon", "Basque") or n.startswith("Étage 1 ")  # noqa: E731
    taille = [c for c in coutures if (haut(c["piece_1"]) and bas(c["piece_2"])) or (bas(c["piece_1"]) and haut(c["piece_2"]))]
    if taille:
        t_haut = sum(c["longueur_1"] if haut(c["piece_1"]) else c["longueur_2"] for c in taille)
        # couture froncee ou plissee : la longueur finie est celle du haut
        t_bas = sum(c["longueur_1" if haut(c["piece_1"]) else "longueur_2"] if c.get("froncee")
                    else c["longueur_2" if haut(c["piece_1"]) else "longueur_1"] for c in taille)
        ok = abs(t_haut - t_bas) <= 0.6
        out.append({"controle": "couture de taille", "statut": "ok" if ok else "a_verifier",
                    "detail": f"haut {_fmt(round(t_haut, 1))} cm / bas {_fmt(round(t_bas, 1))} cm (demi-tours, pièces au pli)"})
    for c in coutures:
        ecart = c["longueur_1"] - c["longueur_2"]
        noms = (c["piece_1"], c["piece_2"])
        dos_devant = all(n.split()[0] in ("Jupe", "Pantalon") for n in noms) and any(n.endswith("dos") for n in noms)
        if abs(ecart) <= 0.5:
            statut, detail = "ok", "même longueur"
        elif c in taille:
            statut, detail = "info", (f"écart de {_fmt(round(abs(ecart), 1))} cm : les coutures de côté du haut et du bas "
                                      "sont décalées d'autant, seul le tour total compte (voir couture de taille)")
        elif dos_devant and abs(ecart) <= 3:
            statut, detail = "info", (f"dos plus long de {_fmt(round(abs(ecart), 1))} cm vers la hanche : embu prévu "
                                      "par le tracé, à répartir en cousant (ou recouper le dos)")
        elif (base.programme in ("robe_ajustee", "robe_cloche", "haut_ajuste", "haut_basque") and not c["manche"]
                and set(noms) == {"Devant", "Dos"} and abs(ecart) <= 1.6):
            long_ = noms[0] if ecart > 0 else noms[1]
            statut, detail = "info", (f"côté {long_.lower()} plus long de {_fmt(round(abs(ecart), 1))} cm : "
                                      "aligner à l'emmanchure et recouper l'excédent à la taille")
        elif c["manche"] and 0 < abs(ecart) <= 4.5:
            statut, detail = "ok", f"embu de manche {_fmt(round(abs(ecart), 1))} cm (normal)"
        elif c.get("froncee") or max(c["longueur_1"], c["longueur_2"]) / max(min(c["longueur_1"], c["longueur_2"]), 0.1) > 1.15:
            statut, detail = "ok", "fronces prévues (un bord plus long que l'autre)"
        else:
            statut, detail = "a_verifier", f"écart de {_fmt(round(abs(ecart), 1))} cm"
        out.append({"controle": f"couture {c['lettre']}", "statut": statut,
                    "detail": f"{c['piece_1']} {_fmt(c['longueur_1'])} / {c['piece_2']} {_fmt(c['longueur_2'])} cm — {detail}"})
    ceintures = [p for p in pieces if p.nom.startswith("Ceinture")]
    if ceintures:
        tour = sum(cotes_piece(p)["largeur_cm"] * (2 if p.consigne.endswith("au pli") else p.quantite) for p in ceintures)
        attendu = corps["waist"]
        # jupe portefeuille : chaque moitie de ceinture deborde de la croisure, deux fois sur le tour
        recouvrement = 2 * max((c.get("croisure_cm", 0.0) for c in coutures), default=0.0)
        ok = abs(tour - attendu - recouvrement) <= 1.5
        out.append({"controle": "tour de taille", "statut": "ok" if ok else "a_verifier",
                    "detail": f"ceinture {_fmt(round(tour, 1))} cm pour {_fmt(round(attendu + recouvrement, 1))} cm attendus (taille + aisance"
                              + (f" + {_fmt(round(recouvrement, 1))} cm de croisure)" if recouvrement else ")")})
    return out


def fichiers(patron: Patron) -> dict[str, bytes]:
    """Les fichiers a stocker : svg (ecran), pdf A4 a assembler, pdf pleine
    taille, fiche de tracage."""
    lignes = patron.lignes_cartouche
    a4, _ = pdf_echelle(patron.pieces, lignes)
    plein, _ = pdf_echelle(patron.pieces, lignes, pleine_page=True)
    return {
        "svg": svg_patron(patron.pieces, lignes).encode("utf-8"),
        "a4.pdf": a4,
        "plein.pdf": plein,
        "tracage.pdf": pdf_tracage(patron.pieces, lignes, VALEUR_COUTURE_CM, patron.coutures, patron.remarques),
    }
