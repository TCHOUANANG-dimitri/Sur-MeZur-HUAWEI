"""Les goûts appris des gestes, avec oubli dans le temps (M4_reco_explication.md § 3).

Un geste (`Geste`) vaut des points (`reglages.SIGNAUX`) qui diminuent de moitié à chaque demi-vie.
Les points d'un geste sur un modèle vont à CHACUNE de ses caractéristiques ; une recherche ou une
pastille donne ses points aux caractéristiques reconnues (le texte tapé n'est pas utilisé ici).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import reglages as R
from .index import Doc


@dataclass
class Geste:
    type: str                       # clé de SIGNAUX : like, vue, fiche, partage, envoi_tailleur, recherche, pastille, pas_pour_moi
    age_jours: float                # ancienneté au moment du calcul
    modele: str | None = None
    ms: int = 0                     # durée (vues)
    attributs: list[tuple[str, str]] = field(default_factory=list)   # recherche, pastille
    jour: int = 0                   # numéro du jour (pour ne garder qu'une vue par modèle et par jour)


def oubli(age_jours: float, demi_vie: float) -> float:
    """1 le jour même, 0,5 après une demi-vie, 0,25 après deux..."""
    return 0.5 ** (max(0.0, age_jours) / demi_vie)


def facteur_vue(ms: float) -> float:
    if ms < R.VUE_MIN_MS:
        return 0.0
    return min(1.0, (ms - R.VUE_MIN_MS) / (R.VUE_PLEINE_MS - R.VUE_MIN_MS))


def nettoyer(gestes: list[Geste]) -> list[Geste]:
    """Une seule vue par modèle et par jour (la plus longue) : remonter dix fois ne compte pas dix fois."""
    vues: dict[tuple[str | None, int], Geste] = {}
    sortie = []
    for g in gestes:
        if g.type == "vue":
            cle = (g.modele, g.jour)
            if cle not in vues or g.ms > vues[cle].ms:
                vues[cle] = g
        else:
            sortie.append(g)
    return sortie + list(vues.values())


def points(g: Geste) -> float:
    poids, demi_vie = R.SIGNAUX[g.type]
    if g.type == "vue":
        poids *= facteur_vue(g.ms)
    return poids * oubli(g.age_jours, demi_vie)


@dataclass
class Profil:
    p: dict[tuple[str, str], float]     # préférence (famille, valeur) entre -1 et 1
    S: dict[tuple[str, str], float]     # points cumulés
    preuves: float
    confiance: float
    ideal: float

    def vide(self) -> bool:
        return not self.p


def profil_de_gout(gestes: list[Geste], docs: dict[str, Doc]) -> Profil:
    S: dict[tuple[str, str], float] = {}
    preuves = 0.0
    for g in nettoyer(gestes):
        pts = points(g)
        if pts == 0:
            continue
        if g.type in ("recherche", "pastille"):
            retenus = [(f, v) for f, v in g.attributs if f in R.FAMILLES_GOUT]
            if not retenus:
                continue
            preuves += abs(pts)
            for cle in retenus:
                S[cle] = S.get(cle, 0.0) + pts
            continue
        d = docs.get(g.modele or "")
        if d is None:
            continue   # modèle retiré du catalogue public : il ne compte plus
        preuves += abs(pts)
        for famille in R.FAMILLES_GOUT:
            vals = d.valeurs(famille)
            for v in vals:  # plusieurs valeurs (2 couleurs) : les points se partagent
                S[(famille, v)] = S.get((famille, v), 0.0) + pts / len(vals)
    totaux: dict[str, float] = {}
    for (famille, _), s in S.items():
        totaux[famille] = totaux.get(famille, 0.0) + abs(s)
    p = {cle: s / (R.K_PRUDENCE + totaux[cle[0]]) for cle, s in S.items()}
    ideal = sum(alpha * max([v for (f, _), v in p.items() if f == famille] + [0.0])
                for famille, alpha in R.FAMILLES_GOUT.items())
    return Profil(p=p, S=S, preuves=preuves, confiance=preuves / (preuves + R.K_CONFIANCE), ideal=ideal)


def score_gout(d: Doc, profil: Profil) -> tuple[float, list[tuple[str, str, float]]]:
    """G = ressemblance (entre -1 et 1) du modèle avec le « modèle idéal » de la personne.

    total = somme(importance de la famille x préférence moyenne des valeurs du modèle)
    G     = total / total du modèle idéal      (la prudence vient ensuite de la confiance)
    """
    total = 0.0
    details: list[tuple[str, str, float]] = []
    for famille, alpha in R.FAMILLES_GOUT.items():
        vals = d.valeurs(famille)
        if not vals:
            continue
        pref = sum(profil.p.get((famille, v), 0.0) for v in vals) / len(vals)
        total += alpha * pref
        for v in vals:
            c = alpha * profil.p.get((famille, v), 0.0) / len(vals)
            if c > 0:
                details.append((famille, v, c))
    details.sort(key=lambda x: -x[2])
    if total > 0 and profil.ideal > 0:
        total /= profil.ideal
    return max(-1.0, min(1.0, total)), details


def description_du_gout(profil: Profil, maximum: int = 3) -> list[dict]:
    """Pour l'écran « Ce que Sur-MeZur a compris » : par famille, les valeurs préférées, en mots."""
    familles = []
    for famille in R.FAMILLES_GOUT:
        items = sorted(((v, val) for (f, v), val in profil.p.items() if f == famille and val > 0.02),
                       key=lambda x: -x[1])[:maximum]
        if items:
            familles.append((famille, items))
    return [{"famille": f, "valeurs": [(v, round(val, 2)) for v, val in items]} for f, items in familles]
