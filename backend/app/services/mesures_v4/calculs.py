"""
Calcul de toutes les mesures du tailleur à partir d'une `Entree`.

Trois familles (voir definitions.py) :
  - reprises de la production telles quelles (modèles + corrections v3) ;
  - modèles ANSUR complémentaires (cou à la base, passage du pied) ;
  - géométrie lue sur les repères et les silhouettes (hauteurs, longueurs,
    demi-tours, zone poitrine), où la vue de profil porte les galbes.

Les facteurs marqués HYPOTHÈSE ne sont confrontés à aucun ruban : ils devront
être calibrés sur la séance de mesures du tailleur (même protocole que les
facteurs de production, voir vision/features.py).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import ansur_extra
from . import reperes as R
from .definitions import ARRETS, PAR_CLE, mesures_du_sexe
from .vues import Entree, Vue

# HYPOTHÈSE : rapport arc / corde d'une pointe d'épaule à l'autre en passant par le
# haut du dos (dos convexe). À calibrer au ruban.
ARC_EPAULE_DOS = 1.07
# Rapport largeur acromiale / distance entre points d'épaule MediaPipe (production).
JOINT_TO_ACROMION = 1.09
# HYPOTHÈSE : demi-écart des pointes de poitrine, en fraction du tour de poitrine
# (écart typique 18-20 cm pour 90-100 cm de tour). Sert à la hauteur de poitrine.
DEMI_ECART_SUR_TOUR = 0.10
# HYPOTHÈSE : l'entrejambe est à mi-profondeur de la section au niveau de la fourche.
FOURCHE_FRACTION_PROFONDEUR = 0.45
# HYPOTHÈSE : le creux de la taille (définition du tailleur) est 3 cm au-dessus du
# nombril (hauteur ANSUR waistheightomphalion). À calibrer au ruban.
CREUX_SUR_NOMBRIL_CM = 3.0
# La pointe de poitrine est cherchée à partir de 3 cm sous l'aisselle : plus haut, le
# bord avant du profil est celui du bras et de l'épaule.
APEX_SOUS_AISSELLE_CM = 6.0
# HYPOTHÈSE : le ruban du dessus de poitrine passe 4 cm sous la ligne où le bras se
# détache du torse sur la silhouette. Sur cette ligne même, la coupe englobe encore
# le bras.
DESSUS_SOUS_AISSELLE_CM = 4.0
# HYPOTHÈSE (21/11/2026) : le point d'épaule côté cou (ISO « side neck point ») est ~3,5 cm
# au-dessus du creux du cou devant, et à une demi-largeur de cou de l'axe. Sert à la hauteur de
# poitrine et à la longueur d'épaule. À recaler sur la vérité synthétique (verite.py : snp_R).
SNP_AU_DESSUS_DU_CREUX_CM = 3.5
# HYPOTHÈSE : une épaule est un peu plus longue que la demi-différence entre la largeur
# acromiale et la largeur du cou à la base (pente de l'épaule).
PENTE_EPAULE = 1.05

# Plages plausibles (cm, adulte, larges) : hors plage, la valeur est rendue comme
# « non fiable » plutôt que livrée fausse au tailleur.
PLAGES = {
    "tour_cou": (28, 55), "tour_cheville": (24, 45), "tour_cuisse": (32, 80),
    "longueur_devant": (25, 60), "longueur_dos": (30, 62), "largeur_epaules": (30, 58),
    "longueur_epaule": (8, 20),
    "hauteur_bassin": (10, 35), "hauteur_genou": (40, 80), "hauteur_cuisse": (8, 35),
    "longueur_pantalon": (75, 125), "hauteur_braguette": (18, 42), "hauteur_poitrine": (15, 45),
    "tour_dessus_poitrine": (65, 135), "tour_dessous_poitrine": (55, 125),
    "hauteur_dessus_poitrine": (2, 20), "hauteur_dessous_poitrine": (2, 15),
    "hauteur_fessier": (15, 40), "carrure_dos": (25, 52),
}


@dataclass
class Resultat:
    valeur: float | dict | None
    methode: str
    statut: str
    detail: str = ""


def ellipse(largeur: float, profondeur: float) -> float:
    """Périmètre d'ellipse (Ramanujan), identique à la production."""
    a, b = largeur / 2.0, profondeur / 2.0
    return math.pi * (3 * (a + b) - math.sqrt((3 * a + b) * (a + 3 * b)))


def _r(x):
    return None if x is None else round(float(x), 1)


class _Contexte:
    """Niveaux communs (en hauteur au-dessus du sol, cm), calculés une fois.

    Taille, bassin et entrejambe ne sont PAS lus sur la silhouette : sur photo
    habillée ces niveaux sont instables (le tissu du pantalon fait pont entre les jambes). On prend les hauteurs des modèles ANSUR alimentés par la
    photo (erreur 1,0-1,4 cm sur ANSUR) et la hauteur d'entrejambe de la production.
    Les niveaux lus sur la photo restent disponibles (`*_photo`) pour comparaison."""

    def __init__(self, e: Entree):
        self.e = e
        self.f: Vue = e.vues["face"]
        self.p: Vue | None = e.vues.get("profil")
        self.d: Vue | None = e.vues.get("dos")
        self.ep = max(0.0, e.epaisseur_vetement_cm or 0.0)
        f = self.f
        self.ansur = ansur_extra.predire(e.sexe, e.features)
        niv = f.niveaux or {"waist": 0.62, "hip": 1.0}
        self.y_taille_photo = R.niveau_torse_y(f, niv["waist"])
        self.y_bassin_photo = R.niveau_torse_y(f, niv["hip"])
        ax = self.ansur
        self.y_taille = (R.ligne_y(f, ax["controle_taille_sol"] + CREUX_SUR_NOMBRIL_CM)
                         if ax else None) or self.y_taille_photo
        self.y_bassin = (R.ligne_y(f, ax["controle_fesses_sol"]) if ax else None) or self.y_bassin_photo
        ch = e.features.get("crotchheight")
        self.y_entre = (R.ligne_y(f, ch) if ch else None) or R.entrejambe_y(f, e.features)
        self.y_genou = R.genou_y(f)
        self.y_cheville = R.cheville_y(f)
        self.y_mi_cuisse = None if self.y_entre is None else (self.y_entre + self.y_genou) / 2
        self.y_mi_mollet = (self.y_genou + self.y_cheville) / 2
        self.y_aisselle = R.aisselle_y(f)

    def h(self, y):
        return None if y is None else R.hauteur_cm(self.f, y)

    # --- profil ---------------------------------------------------------------
    @property
    def m_profil(self):
        p = self.p
        if p is None:
            return None
        return p.masque_sans_bras if p.masque_sans_bras is not None else p.masque

    def y_profil(self, h_cm):
        return None if (self.p is None or h_cm is None) else R.ligne_y(self.p, h_cm)

    def profondeur(self, h_cm) -> float | None:
        y = self.y_profil(h_cm)
        if y is None or self.m_profil is None:
            return None
        return R.largeur_cm(self.p, self.m_profil, y)

    def largeur_face(self, y) -> float | None:
        m = self.f.masque_sans_bras if self.f.masque_sans_bras is not None else self.f.masque
        return None if (m is None or y is None) else R.largeur_cm(self.f, m, y)

    def _chemin(self, h0, h1, cote) -> float | None:
        y0, y1 = self.y_profil(h0), self.y_profil(h1)
        if y0 is None or y1 is None or self.m_profil is None:
            return None
        return R.chemin_bord_cm(self.p, self.m_profil, y0, y1, cote)

    def chemin_devant(self, h0, h1) -> float | None:
        """Trajet du ruban sur le devant du corps entre deux hauteurs (galbe du profil)."""
        return self._chemin(h0, h1, "devant")

    def chemin_dos(self, h0, h1) -> float | None:
        return self._chemin(h0, h1, "dos")

    def apex(self):
        """(hauteur cm, avancée px) de la pointe de poitrine, lue de profil entre
        l'aisselle et la taille."""
        if self.m_profil is None:
            return None
        h_ais = self.h(self.y_aisselle)
        ya = None if h_ais is None else self.y_profil(h_ais - APEX_SOUS_AISSELLE_CM)
        yt = self.y_profil(self.h(self.y_taille))
        if ya is None or yt is None:
            return None
        s = R.saillie_avant(self.p, self.m_profil, ya, yt, "max")
        return None if s is None else (R.hauteur_cm(self.p, s[0]), s[1])

    def dessous_poitrine(self, h_apex):
        """Hauteur cm du creux sous la poitrine : avancée minimale juste sous la pointe."""
        ya, yt = self.y_profil(h_apex), self.y_profil(self.h(self.y_taille))
        if ya is None or yt is None:
            return None
        s = R.saillie_avant(self.p, self.m_profil, ya + 2, ya + 0.6 * (yt - ya), "min")
        return None if s is None else R.hauteur_cm(self.p, s[0])


# ---------------------------------------------------------------------------
# Cuisse et plis d'aisselle (corrections proposées le 03/12/2026)
# ---------------------------------------------------------------------------

# Deux cuisses séparées dont les largeurs diffèrent plus que ce rapport : la plus large touche
# sans doute une main ou un objet, on garde la plus étroite.
ASYMETRIE_CUISSES = 1.25
# Plis d'aisselle : recherche limitée au haut du torse (0 = épaules, 1 = hanches), lecture sur ~2 cm.
PLIS_BAS_RECHERCHE = 0.45
PLIS_FENETRE_CM = 2.0
# Largeur plausible entre les plis, en fraction de l'écart des articulations d'épaule.
PLIS_SUR_EPAULES = (0.6, 1.3)


def _plages(ligne) -> list[tuple[int, int]]:
    """Segments contigus (début, fin incluse) d'une ligne de masque."""
    b = np.flatnonzero(np.diff(np.concatenate(([0], np.asarray(ligne, np.int8), [0]))))
    return [(int(g), int(d) - 1) for g, d in zip(b[::2], b[1::2])]


def _plage_en(plages: list[tuple[int, int]], x: float, tolerance: float) -> tuple[int, int] | None:
    """Segment qui contient x, sinon le plus proche à moins de `tolerance` pixels."""
    if not plages:
        return None
    ecart, plage = min((max(g - x, x - d, 0.0), (g, d)) for g, d in plages)
    return plage if ecart <= tolerance else None


def largeur_cuisse_px(masque, y: float, centres: list[float]) -> tuple[float, str] | None:
    """Largeur (px) d'UNE cuisse sur la ligne y, à partir des axes des jambes (`centres`, un ou deux x).

    Jambes jointes (ou jupe) : un MÊME segment couvre les deux axes -> moitié de sa largeur.
    Jambes séparées : deux segments -> moyenne des deux (aucun choix de jambe, donc rien ne bascule quand
    les deux genoux ont la même visibilité). L'ancien test (l'axe des HANCHES est dans le segment d'une
    jambe) divisait par deux une cuisse seule qui débordait d'un pixel sur cet axe (corps #500 et #1980)."""
    yi = int(max(0, min(masque.shape[0] - 1, round(y))))
    plages = _plages(masque[yi])
    ecart = abs(centres[0] - centres[-1])
    tol = 0.5 * ecart if len(centres) == 2 else float(masque.shape[1])
    lues = [q for q in (_plage_en(plages, x, tol) for x in centres) if q is not None]
    if not lues:
        return None
    larg = [float(d - g + 1) for g, d in lues]
    if len(lues) == 2 and lues[0] == lues[1]:
        if larg[0] >= ecart:
            return larg[0] / 2.0, "jambes jointes : moitié du segment commun"
        return larg[0], "une seule jambe lisible"
    if len(lues) == 1:
        return larg[0], "une seule jambe lisible"
    if max(larg) > ASYMETRIE_CUISSES * min(larg):
        return min(larg), "jambes séparées, très inégales : la plus étroite"
    return sum(larg) / 2.0, "jambes séparées : moyenne des deux"


def plis_aisselle(vue: Vue) -> tuple[float, float, float] | None:
    """(x gauche, x droit, y) du torse entre les deux plis d'aisselle, sur une vue de face ou de dos.

    À mi-emmanchure, les bras sont soudés au torse dans la silhouette : rien n'y marque la fin du dos.
    On descend jusqu'au creux des aisselles, première hauteur où un bras est détaché du torse DES DEUX
    côtés, et on lit la largeur du torse sur ~2 cm. Les plis montent presque à la verticale de ces creux.
    Bras collés au corps : None (« non fiable ») plutôt qu'une largeur bras compris."""
    m = vue.masque
    if m is None or not vue.cm_par_px:
        return None
    sy, hy = R.epaules_y(vue), R.hanches_y(vue)
    epaules = abs(vue.pose.point(R.LEFT_SHOULDER).x - vue.pose.point(R.RIGHT_SHOULDER).x)
    bras_min = 2.0 / vue.cm_par_px                          # un bras fait au moins 2 cm de large
    n = max(3, int(round(PLIS_FENETRE_CM / vue.cm_par_px)))
    lus: list[tuple[int, int, float]] = []
    for y in np.arange(sy, sy + PLIS_BAS_RECHERCHE * (hy - sy), 1.0):
        yi = int(round(y))
        if not 0 <= yi < m.shape[0]:
            continue
        plages = _plages(m[yi])
        torse = _plage_en(plages, R.centre_x(vue, y), 0.0)
        if torse is None:
            continue
        bras = [(g, d) for g, d in plages if d - g + 1 >= bras_min]
        detache = any(d < torse[0] for _, d in bras) and any(g > torse[1] for g, _ in bras)
        if detache and PLIS_SUR_EPAULES[0] * epaules <= torse[1] - torse[0] + 1 <= PLIS_SUR_EPAULES[1] * epaules:
            lus.append((torse[0], torse[1], float(y)))
            if len(lus) >= n:
                break
    if len(lus) < 3:
        return None
    g, d = float(np.median([q[0] for q in lus])), float(np.median([q[1] for q in lus]))
    return g, d, lus[0][2]


def _tour_section(c: _Contexte, h_cm) -> float | None:
    """Tour au niveau h : ellipse largeur de face x profondeur de profil, vêtement retiré
    comme pour le tronc en production."""
    if h_cm is None:
        return None
    w = c.largeur_face(R.ligne_y(c.f, h_cm))
    d = c.profondeur(h_cm)
    if w is None or d is None:
        return None
    return ellipse(max(w - 2 * c.ep, 5.0), max(d - 2 * c.ep, 3.0))


def calculer(e: Entree) -> dict[str, Resultat]:
    from app.services.vision.pose import (LEFT_HIP, LEFT_KNEE, LEFT_SHOULDER, RIGHT_HIP, RIGHT_KNEE,
                                          RIGHT_SHOULDER)

    c = _Contexte(e)
    f, prod = c.f, e.prod
    out: dict[str, Resultat] = {}

    def prod_(cle, k, detail=""):
        out[cle] = Resultat(_r(prod.get(k)), "prod", PAR_CLE[cle].statut, detail)

    # --- Production, inchangée -------------------------------------------------
    prod_("tour_poitrine", "chest")
    prod_("tour_taille", "waist")
    prod_("tour_bassin", "hips")
    prod_("tour_biceps", "biceps")
    prod_("tour_poignet", "wrist")
    # La carrure de production se lit au niveau de l'aisselle ; la définition est maintenant la
    # mi-hauteur d'emmanchure (plus haut, un peu plus étroite) : à recaler sur la collecte.
    prod_("carrure_devant", "shoulder", "production, niveau de l'aisselle : à recaler à mi-hauteur d'emmanchure")
    prod_("longueur_manche", "sleeve_length")

    # --- Modèles ANSUR complémentaires -----------------------------------------
    ax = c.ansur
    out["tour_cou"] = Resultat(ax.get("tour_cou"), "ansur", "a_calibrer",
                               f"cou à la base ; prod (mi-cou) = {_r(prod.get('neck'))}")
    out["tour_cheville"] = Resultat(ax.get("tour_cheville"), "ansur", "a_calibrer",
                                    f"passage du pied ; prod (au plus fin) = {_r(prod.get('ankle'))}")

    # --- Cuisse au milieu : ellipse jambe de face x jambe de profil --------------
    v, comment = None, ""
    if c.y_mi_cuisse is not None and f.masque is not None:
        jambes = []                                   # (visibilité du genou, x de l'axe de la jambe)
        for h_, k_ in ((LEFT_HIP, LEFT_KNEE), (RIGHT_HIP, RIGHT_KNEE)):
            hp, kp = f.pose.point(h_), f.pose.point(k_)
            t = (c.y_mi_cuisse - hp.y) / max(kp.y - hp.y, 1e-6)
            jambes.append((kp.visibility, hp.x + t * (kp.x - hp.x)))
        centres = [x for vis, x in jambes if vis >= R.VIS_MIN] or [max(jambes)[1]]
        lu = largeur_cuisse_px(f.masque, c.y_mi_cuisse, centres)
        if lu is not None:
            w = lu[0] * f.cm_par_px
            comment = " ; " + lu[1]
            d = c.profondeur(c.h(c.y_mi_cuisse)) or w
            v = ellipse(max(w - 2 * c.ep, 5.0), max(d - 2 * c.ep, 5.0))
    out["tour_cuisse"] = Resultat(_r(v), "geometrie", "a_calibrer",
                                  f"milieu de cuisse ; prod (haut de cuisse) = {_r(prod.get('thigh'))}{comment}")

    # --- Longueur devant et hauteur taille dos (21/11/2026 : ce sont des LONGUEURS) ---------
    # devant : du creux du cou à la taille, par le milieu du devant (galbe lu sur le profil) ;
    # dos : de la bosse de la nuque (C7, hauteur ANSUR « cervicale ») à la taille, le long du dos.
    h_t = c.h(c.y_taille)
    y_cou, _, cou_lu = R.base_cou(f)
    h_cou = c.h(y_cou)
    ld = None
    if h_cou is not None and h_t is not None:
        ld = c.chemin_devant(h_cou, h_t) or (h_cou - h_t)
    out["longueur_devant"] = Resultat(_r(ld), "geometrie", "experimental",
                                      "creux du cou → taille, galbe du profil"
                                      + ("" if cou_lu else " ; creux du cou non visible, placé par proportion"))
    h_c7 = ax.get("controle_nuque_sol") if ax else None
    lo = None
    if h_c7 is not None and h_t is not None:
        lo = c.chemin_dos(h_c7, h_t) or (h_c7 - h_t)
    out["longueur_dos"] = Resultat(_r(lo), "geometrie", "experimental",
                                   "bosse de la nuque (hauteur ANSUR) → taille, galbe du dos (profil)")

    # --- Largeur d'épaules (pointe à pointe par le dos) et longueur d'épaule (une épaule) ----
    corde = e.features.get("biacromialbreadth")
    src = "face"
    if c.d is not None and c.d.cm_par_px:
        corde = c.d.pose.distance(LEFT_SHOULDER, RIGHT_SHOULDER) * c.d.cm_par_px * JOINT_TO_ACROMION
        src = "dos"
    out["largeur_epaules"] = Resultat(_r(None if corde is None else corde * ARC_EPAULE_DOS), "geometrie",
                                      "a_calibrer", f"corde acromiale ({src}) x {ARC_EPAULE_DOS} (hypothèse)")
    cou_cm = ax.get("tour_cou") if ax else None
    out["longueur_epaule"] = Resultat(
        _r(None if corde is None or cou_cm is None else max((corde - cou_cm / math.pi) / 2.0, 0.0) * PENTE_EPAULE),
        "geometrie", "a_calibrer",
        f"(corde acromiale - largeur du cou) / 2 x {PENTE_EPAULE} (hypothèse) : point d'épaule côté cou → pointe d'épaule")

    # --- Hauteurs le long du côté -----------------------------------------------
    h_b, h_g = c.h(c.y_bassin), c.h(c.y_genou)
    bombe = 0.0
    wb, wt = e.features.get("hipbreadth"), e.features.get("waistbreadth")
    if wb and wt and h_t is not None and h_b is not None:
        dy, dx = h_t - h_b, max(0.0, (wb - wt) / 2)
        bombe = math.hypot(dy, dx) - dy          # le ruban passe sur la hanche
    out["hauteur_bassin"] = Resultat(_r(None if h_b is None else h_t - h_b + bombe), "geometrie",
                                     "a_calibrer", "taille → bassin, sur le côté")
    out["hauteur_genou"] = Resultat(_r(None if h_g is None else h_t - h_g + bombe), "geometrie",
                                    "a_calibrer", "taille → genou, sur le côté")
    h_mc = c.h(c.y_mi_cuisse)
    out["hauteur_cuisse"] = Resultat(_r(None if h_mc is None else h_mc - h_g), "geometrie", "a_calibrer",
                                     "milieu de cuisse → genou")
    h_ch = c.h(c.y_cheville)
    out["longueur_pantalon"] = Resultat(_r(h_t - h_ch + 2 * bombe), "geometrie", "a_calibrer",
                                        "taille → cheville, sur le côté (passe sur la hanche)")

    # --- Braguette : devant, taille -> entrejambe ---------------------------------
    h_e = c.h(c.y_entre)
    brag = None
    chemin = c.chemin_devant(h_t, h_e) if h_e is not None else None
    if chemin is not None:
        prof_e = c.profondeur(h_e + 1.0) or 0.0
        brag = chemin + FOURCHE_FRACTION_PROFONDEUR * prof_e
    elif h_e is not None:
        brag = h_t - h_e
    controle = None
    if ax.get("controle_montant_total") and ax.get("controle_montant_dos"):
        controle = ax["controle_montant_total"] - ax["controle_montant_dos"] + CREUX_SUR_NOMBRIL_CM
    out["hauteur_braguette"] = Resultat(
        _r(brag), "geometrie", "a_calibrer",
        "galbe du ventre (profil) + passage sous la fourche (hypothèse) ; "
        f"contrôle ANSUR (montant devant) = {_r(controle)}")

    # --- Longueurs jusqu'à l'arrêt choisi ----------------------------------------
    arrets_h = {"taille": h_t, "bassin": h_b, "mi_cuisse": h_mc, "genou": h_g,
                "mi_mollet": c.h(c.y_mi_mollet), "cheville": h_ch}
    y_haut = R.haut_epaule_y(f)
    h0 = c.h(y_haut)
    if h0 is not None:
        haut = {}
        for nom in ARRETS:
            h1 = arrets_h.get(nom)
            if h1 is None:
                continue
            v = c.chemin_devant(h0, h1)
            haut[nom] = _r(v if v is not None else h0 - h1)
        out["longueur_haut"] = Resultat(haut, "geometrie", "a_calibrer",
                                        "dessus de l'épaule près du cou, par devant, jusqu'à chaque arrêt")
    else:
        out["longueur_haut"] = Resultat(None, "geometrie", "a_calibrer", "dessus de l'épaule introuvable")
    out["longueur_jupe"] = Resultat(
        {nom: _r(h_b - arrets_h[nom]) for nom in ARRETS[2:]
         if arrets_h.get(nom) is not None and h_b is not None},
        "geometrie", "a_calibrer", "bassin → arrêt, sur le côté")

    # --- Zone poitrine -------------------------------------------------------------
    apex = c.apex()
    h_apex = None if apex is None else apex[0]
    hp_ = None
    if h_cou is not None and h_apex is not None:
        # départ au point d'épaule côté cou : ~3,5 cm plus haut que le creux du cou et à une
        # demi-largeur de cou de l'axe ; arrivée à une demi-ouverture de poitrine de l'axe
        trajet = (c.chemin_devant(h_cou, h_apex) or (h_cou - h_apex)) + SNP_AU_DESSUS_DU_CREUX_CM
        demi_ecart = DEMI_ECART_SUR_TOUR * (prod.get("chest") or 90.0)
        demi_cou = (cou_cm / math.pi / 2.0) if cou_cm else 6.0
        hp_ = math.hypot(trajet, max(demi_ecart - demi_cou, 0.0))
    out["hauteur_poitrine"] = Resultat(
        _r(hp_), "geometrie", "experimental",
        "point d'épaule côté cou → pointe ; départ 3,5 cm au-dessus du creux du cou (hypothèse)"
        + ("" if cou_lu else " ; base du cou non visible, placée par proportion"))

    h_ais = c.h(c.y_aisselle)
    h_dessus = None if h_ais is None else h_ais - DESSUS_SOUS_AISSELLE_CM
    out["tour_dessus_poitrine"] = Resultat(_r(_tour_section(c, h_dessus)), "geometrie", "experimental",
                                           f"ellipse {DESSUS_SOUS_AISSELLE_CM:g} cm sous l'aisselle (hypothèse)")
    h_sous = None if h_apex is None else c.dessous_poitrine(h_apex)
    out["tour_dessous_poitrine"] = Resultat(_r(_tour_section(c, h_sous)), "geometrie", "experimental",
                                            "ellipse au creux sous la poitrine (profil)")
    out["hauteur_dessus_poitrine"] = Resultat(
        _r(None if h_apex is None or h_dessus is None
           else (c.chemin_devant(h_apex, h_dessus) or h_dessus - h_apex)),
        "geometrie", "experimental", "pointe → ligne sous les aisselles, sur le galbe")
    out["hauteur_dessous_poitrine"] = Resultat(
        _r(None if h_apex is None or h_sous is None else (c.chemin_devant(h_sous, h_apex) or h_apex - h_sous)),
        "geometrie", "experimental", "pointe → creux sous la poitrine, sur le galbe")
    out["ecart_poitrine"] = Resultat(None, "a_venir", "experimental",
                                     "invisible sur une silhouette : modèle synthétique (lot C)")

    # --- Arrière du corps -------------------------------------------------------------
    fes = None
    if c.m_profil is not None and h_mc is not None and h_b is not None:
        yb, ymc = c.y_profil(h_b), c.y_profil(h_mc)
        if yb is not None and ymc is not None:
            yp = R.pli_fessier_y(c.p, c.m_profil, yb, ymc)
            if yp is not None:
                fes = c.chemin_dos(h_t, R.hauteur_cm(c.p, yp))
    out["hauteur_fessier"] = Resultat(_r(fes), "geometrie", "experimental",
                                      "taille → pli sous les fesses, sur le galbe arrière (profil)")
    cd, plis = None, None
    if c.d is not None:
        plis = plis_aisselle(c.d)
        if plis is not None:
            cd = (plis[1] - plis[0] + 1) * c.d.cm_par_px      # largeur droite : le ruban, courbé, sera un peu plus long
    out["carrure_dos"] = Resultat(_r(cd), "dos", "a_calibrer",
                                  "photo de dos requise" if c.d is None else
                                  ("largeur du dos entre les plis d'aisselle" if plis is not None
                                   else "NON FIABLE : plis d'aisselle illisibles (bras collés au corps)"))

    _garde_fous(out, prod)
    keep = {m.cle for m in mesures_du_sexe(e.sexe)}
    return {k: v for k, v in out.items() if k in keep}


def _non_fiable(r: Resultat, raison: str) -> None:
    r.detail = f"NON FIABLE ({raison}, valeur lue {r.valeur}) ; {r.detail}"
    r.valeur = None


def _garde_fous(out: dict[str, Resultat], prod: dict) -> None:
    """Une valeur hors plage ou incohérente avec les autres n'est pas livrée."""
    for k, (lo, hi) in PLAGES.items():
        r = out.get(k)
        if r is not None and isinstance(r.valeur, (int, float)) and not lo <= r.valeur <= hi:
            _non_fiable(r, f"hors plage {lo}-{hi} cm")
    poitrine = prod.get("chest")
    if poitrine:
        r = out.get("tour_dessus_poitrine")
        if r is not None and r.valeur is not None and r.valeur > poitrine + 3:
            _non_fiable(r, "plus grand que le tour de poitrine : aisselle ou bras dans la silhouette")
        r = out.get("tour_dessous_poitrine")
        if r is not None and r.valeur is not None and r.valeur > poitrine:
            _non_fiable(r, "plus grand que le tour de poitrine")
