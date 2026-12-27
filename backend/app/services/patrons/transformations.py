"""Base + transformations : une particularite d'un vetement est une OPERATION appliquee a un patron de base.

Note de conception (19/12/2026, accord de l'utilisateur ; cadre : Coordination\\TRANSFORMATIONS.md) :

1. Une transformation = une operation independante. Elle recoit un `Contexte` (pieces et coutures deja tracees a la
   ligne de COUTURE, corps avec aisances, mesures, style, remarques) et ses reglages en cm ; elle modifie les pieces,
   ajoute des pieces, des reperes, des remarques (montage, metrage) ; elle ne touche jamais au patron de base ailleurs.
2. Sans transformation demandee, rien de ce module ne s'execute : chaque base reste strictement identique
   (tests/test_transformations.py compare l'empreinte des 20 bases sur 4 corps a celle d'avant).
3. Ordre d'application FIXE, par `ordre` croissant : on change d'abord la forme (pinces, decoupes, ampleur),
   puis on ajoute (empiecements, manches, cols), puis les accessoires (poches, fentes) et les finitions, enfin
   les reperes de decor. L'ordre de la demande n'a pas d'effet.
4. Compatibilite : chaque transformation dit sur quelles bases elle s'applique (`bases`), et la table
   INCOMPATIBLES dit quelles paires ne vont pas ensemble. Un cas impossible leve `PatronImpossible` avec une phrase
   en francais ; jamais un patron faux, jamais un oubli silencieux.
5. Valeurs en cm : chaque reglage porte ses sources. Sans deux sources il est marque PROVISOIRE (liste des
   questions de la styliste : `questions_styliste()`).
6. Les marges (couture, ourlet) sont ajoutees APRES, par marges.appliquer_marges : une transformation travaille
   sur la ligne de couture, comme blocs.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from . import catalogue as cat


class TransformationImpossible(ValueError):
    """Message destine au tailleur, en francais (le moteur le convertit en PatronImpossible)."""


@dataclass
class Contexte:
    base: cat.ModeleBase
    pieces: list
    coutures: list
    corps: dict          # corps GarmentCode avec aisances
    mes: dict            # mesures normalisees (cm)
    style: dict
    remarques: list
    controles: list
    genre: str = "femme"
    appliquees: list = field(default_factory=list)   # journal : ce qui a vraiment ete fait


@dataclass(frozen=True)
class Reglage:
    nom: str
    label: str
    defaut: float | str
    unite: str = "cm"
    mini: float | None = None
    maxi: float | None = None
    choix: tuple = ()
    sources: tuple = ()            # au moins 2 pour une valeur sure
    provisoire: bool = True        # True tant qu'il n'y a pas 2 sources citees

    def verifier(self, valeur):
        if self.choix:
            if valeur not in self.choix:
                raise TransformationImpossible(f"« {self.label} » : choisir parmi {', '.join(map(str, self.choix))}.")
            return valeur
        try:
            v = float(valeur)
        except (TypeError, ValueError):
            raise TransformationImpossible(f"« {self.label} » doit etre un nombre ({self.unite}).")
        if (self.mini is not None and v < self.mini) or (self.maxi is not None and v > self.maxi):
            raise TransformationImpossible(
                f"« {self.label} » : {v:g} {self.unite} hors des limites ({self.mini:g} a {self.maxi:g} {self.unite}).")
        return v


@dataclass(frozen=True)
class Transformation:
    id: str
    nom: str
    lot: int
    ordre: int
    variantes: tuple
    reglages: tuple                                  # tuple[Reglage]
    pose: Callable[[Contexte, str, dict], None]      # (contexte, variante, reglages) -> modifie le contexte
    bases: Callable[[cat.ModeleBase], str | None]    # None si compatible, sinon la phrase d'explication
    sources: tuple = ()
    statut: str = "experimental"

    def reglages_par_defaut(self) -> dict:
        return {r.nom: r.defaut for r in self.reglages}


REGISTRE: dict[str, Transformation] = {}
# paires qui ne vont pas ensemble : (id, id) -> explication
INCOMPATIBLES: dict[frozenset, str] = {}


def enregistrer(t: Transformation) -> Transformation:
    if t.id in REGISTRE:
        raise ValueError(f"transformation en double : {t.id}")
    REGISTRE[t.id] = t
    return t


def incompatible(a: str, b: str, raison: str) -> None:
    INCOMPATIBLES[frozenset((a, b))] = raison


def toutes_les_bases(_b: cat.ModeleBase) -> None:
    return None


def seulement(programmes: set[str] | None = None, categories: set[str] | None = None, ids: set[str] | None = None,
              pourquoi: str = "ce modele") -> Callable[[cat.ModeleBase], str | None]:
    def f(b: cat.ModeleBase) -> str | None:
        ok = ((programmes and b.programme in programmes) or (categories and b.categorie in categories)
              or (ids and b.id in ids))
        return None if ok else f"Cette transformation ne s'applique pas a « {b.label} » : {pourquoi}."
    return f


def normaliser_demandes(demandes) -> list[dict]:
    """Accepte « id », {"id":..., "variante":..., "reglages":{...}} ; rend une liste de dicts."""
    out = []
    for d in demandes or []:
        if isinstance(d, str):
            d = {"id": d}
        if not isinstance(d, dict) or "id" not in d:
            raise TransformationImpossible("Une transformation demandee n'a pas d'identifiant.")
        out.append({"id": d["id"], "variante": d.get("variante"), "reglages": dict(d.get("reglages") or {})})
    return out


def verifier(base: cat.ModeleBase, demandes) -> list[dict]:
    """Valide la demande (existence, base compatible, variante, reglages, paires) et rend les demandes
    completees (variante et reglages par defaut), triees dans l'ordre d'application."""
    demandes = normaliser_demandes(demandes)
    vues = set()
    complet = []
    for d in demandes:
        t = REGISTRE.get(d["id"])
        if t is None:
            raise TransformationImpossible(f"Transformation inconnue : {d['id']}.")
        if t.id in vues:
            raise TransformationImpossible(f"« {t.nom} » est demandee deux fois : une seule fois par patron.")
        vues.add(t.id)
        pb = t.bases(base)
        if pb:
            raise TransformationImpossible(pb)
        variante = d["variante"] or t.variantes[0]
        if variante not in t.variantes:
            raise TransformationImpossible(f"« {t.nom} » : variante inconnue « {variante} » (possibles : {', '.join(t.variantes)}).")
        regl = t.reglages_par_defaut()
        for k, v in d["reglages"].items():
            r = next((x for x in t.reglages if x.nom == k), None)
            if r is None:
                raise TransformationImpossible(f"« {t.nom} » n'a pas de reglage « {k} ».")
            regl[k] = r.verifier(v)
        complet.append({"id": t.id, "variante": variante, "reglages": regl, "ordre": t.ordre})
    ids = [d["id"] for d in complet]
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            raison = INCOMPATIBLES.get(frozenset((a, b)))
            if raison:
                raise TransformationImpossible(f"« {REGISTRE[a].nom} » et « {REGISTRE[b].nom} » ne vont pas ensemble : {raison}")
    return sorted(complet, key=lambda d: (d["ordre"], d["id"]))


def appliquer(ctx: Contexte, demandes) -> None:
    """Applique les transformations demandees dans l'ordre fixe. Rien a faire si la liste est vide."""
    for d in verifier(ctx.base, demandes):
        t = REGISTRE[d["id"]]
        avant = {id(p) for p in ctx.pieces}
        t.pose(ctx, d["variante"], d["reglages"])
        ctx.appliquees.append({"id": t.id, "nom": t.nom, "variante": d["variante"], "reglages": d["reglages"],
                               "pieces_ajoutees": [p.nom for p in ctx.pieces if id(p) not in avant],
                               "provisoire": [r.nom for r in t.reglages if r.provisoire]})


def catalogue_transformations(base_id: str | None = None) -> list[dict]:
    """Liste pour l'application et pour l'IA : ce qui existe, ce qui s'applique a la base, les reglages."""
    base = cat.BASES_PAR_ID.get(base_id) if base_id else None
    out = []
    for t in sorted(REGISTRE.values(), key=lambda t: (t.lot, t.ordre, t.id)):
        pb = t.bases(base) if base else None
        out.append({"id": t.id, "nom": t.nom, "lot": t.lot, "variantes": list(t.variantes),
                    "reglages": [{"nom": r.nom, "label": r.label, "defaut": r.defaut, "unite": r.unite, "mini": r.mini,
                                  "maxi": r.maxi, "choix": list(r.choix), "provisoire": r.provisoire} for r in t.reglages],
                    "applicable": pb is None, "pourquoi_non": pb, "statut": t.statut})
    return out


def questions_styliste() -> list[str]:
    """Valeurs provisoires a faire confirmer par la styliste."""
    out = []
    for t in sorted(REGISTRE.values(), key=lambda t: (t.lot, t.ordre)):
        for r in t.reglages:
            if r.provisoire:
                out.append(f"{t.nom} : « {r.label} » = {r.defaut} {r.unite} (provisoire, {len(r.sources)} source(s)).")
    return out
