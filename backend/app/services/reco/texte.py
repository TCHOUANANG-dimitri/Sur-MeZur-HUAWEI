"""Outils de texte pour la recherche : accents, pluriels, fautes de frappe.

Aucune dépendance : tout est écrit ici (normalisation Unicode et distance de
Damerau-Levenshtein, qui compte une lettre échangée comme UNE faute).
"""

from __future__ import annotations

import re
import unicodedata

from . import reglages as R

_NON_MOT = re.compile(r"[^a-z0-9]+")


def sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texte.lower()) if unicodedata.category(c) != "Mn")


def singulier(mot: str) -> str:
    """Retire un pluriel simple (« robes » -> « robe », « kabas » -> « kaba », « manteaux » -> « manteau »)."""
    if len(mot) > 3 and mot.endswith("eaux"):
        return mot[:-1]
    if len(mot) > 3 and mot.endswith("s") and not mot.endswith("ss"):
        return mot[:-1]
    return mot


def mots(texte: str) -> list[str]:
    """Mots d'un texte, sans accents ni majuscules ni ponctuation (« mi-cuisse » -> mi, cuisse)."""
    return [m for m in _NON_MOT.split(sans_accents(texte)) if m]


def mots_norm(texte: str) -> list[str]:
    return [singulier(m) for m in mots(texte)]


def cle(texte: str) -> str:
    """Forme de comparaison d'une expression : mots normalisés séparés par une espace."""
    return " ".join(mots_norm(texte))


def distance(a: str, b: str, borne: int = 3) -> int:
    """Distance d'édition (insertion, retrait, remplacement, échange de deux lettres voisines).

    Coupe court au-delà de `borne` (renvoie borne + 1) : on ne cherche que des fautes légères.
    """
    if a == b:
        return 0
    if abs(len(a) - len(b)) > borne:
        return borne + 1
    prev2: list[int] | None = None
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cout = 0 if ca == cb else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cout)
            if prev2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > borne:
            return borne + 1
        prev2, prev = prev, cur
    return prev[-1]


def fautes_permises(mot: str) -> int:
    if len(mot) >= R.FAUTE_2_A_PARTIR_DE:
        return 2
    if len(mot) >= R.FAUTE_1_A_PARTIR_DE:
        return 1
    return 0


def proche(mot: str, candidat: str) -> bool:
    """`mot` (tapé) est-il une faute légère de `candidat` ?"""
    n = fautes_permises(mot)
    return n > 0 and distance(mot, candidat, n) <= n
