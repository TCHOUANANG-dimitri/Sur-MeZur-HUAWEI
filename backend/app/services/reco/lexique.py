"""Le vocabulaire de la recherche : lecture de `lexique_recherche.json` et traduction d'un texte tapé.

Un texte tapé devient une liste d'éléments :
- un **terme connu** (« mariage » -> occasion = cérémonie ; « manches longues » -> manches = longues),
  qui filtre sur la fiche du modèle ET sur son texte ;
- un **mot libre**, cherché dans le nom, la description et les mots-clés des modèles.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import texte

FICHIER = Path(__file__).with_name("lexique_recherche.json")
PHRASE_MAX_MOTS = 4


@dataclass(frozen=True)
class Element:
    """Un morceau compris de la recherche."""
    texte: str                                 # mots tels que normalisés (« manche longue »)
    attributs: tuple[tuple[str, str], ...]     # ((famille, valeur), ...) : plusieurs = l'un OU l'autre ; vide = mot libre

    @property
    def libre(self) -> bool:
        return not self.attributs


@lru_cache(maxsize=1)
def charger() -> dict:
    return json.loads(FICHIER.read_text(encoding="utf-8"))


def recharger() -> None:
    charger.cache_clear()
    _phrases.cache_clear()


@lru_cache(maxsize=1)
def _phrases() -> dict[str, tuple[tuple[str, str], ...]]:
    """expression normalisée -> ((famille, valeur), ...)."""
    sortie: dict[str, list[tuple[str, str]]] = {}
    for famille, f in charger()["familles"].items():
        for valeur, v in f["valeurs"].items():
            for mot in [v["label"], *v.get("mots", [])]:
                cle = texte.cle(mot)
                if cle and (famille, valeur) not in sortie.setdefault(cle, []):
                    sortie[cle].append((famille, valeur))
    return {k: tuple(v) for k, v in sortie.items()}


def familles() -> dict[str, dict]:
    return charger()["familles"]


def label(famille: str, valeur: str) -> str:
    return familles().get(famille, {}).get("valeurs", {}).get(valeur, {}).get("label", valeur)


def label_famille(famille: str) -> str:
    return familles().get(famille, {}).get("label", famille)


def mots_vides() -> set[str]:
    return {texte.cle(m) for m in charger().get("mots_vides", [])}


def alias_occasion(valeur: str) -> str:
    return charger().get("occasion_alias", {}).get(valeur, valeur)


def comprendre(requete: str) -> list[Element]:
    """Découpe la recherche : expressions connues d'abord (les plus longues), le reste en mots libres."""
    jetons = texte.mots_norm(requete)
    phrases = _phrases()
    vides = mots_vides()
    sortie: list[Element] = []
    i = 0
    while i < len(jetons):
        trouve = False
        for n in range(min(PHRASE_MAX_MOTS, len(jetons) - i), 0, -1):
            morceau = " ".join(jetons[i:i + n])
            if morceau in phrases:
                sortie.append(Element(morceau, phrases[morceau]))
                i += n
                trouve = True
                break
        if not trouve:
            if jetons[i] not in vides:
                sortie.append(Element(jetons[i], ()))
            i += 1
    # Un même terme tapé deux fois ne compte qu'une fois.
    vus: set[str] = set()
    unique = []
    for e in sortie:
        if e.texte not in vus:
            vus.add(e.texte)
            unique.append(e)
    return unique


def termes_connus() -> list[tuple[str, str, str]]:
    """[(libellé affiché, famille, valeur)] pour toutes les valeurs du vocabulaire."""
    return [(v["label"], famille, valeur)
            for famille, f in familles().items() for valeur, v in f["valeurs"].items()]
