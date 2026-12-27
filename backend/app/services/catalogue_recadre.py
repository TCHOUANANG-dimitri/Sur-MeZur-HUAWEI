"""Versions recadrees des images du catalogue (decision du 16/12/2026 : couper les visages).

Les originaux restent intacts dans `upload_dir`. Les versions recadrees (sous le
menton, sans flou ni bandeau, metadonnees retirees) vivent dans un dossier
SEPARE, hors du depot (`settings.catalogue_recadre_dir`, par defaut
`uploads_recadre` a cote de `upload_dir`), avec `table.json` :

    {"version": 1, "images": {"femme/kaba/kaba-0001": "femme/kaba/kaba-0001.jpg"}}

cle = genre/dossier-categorie/nom sans extension (la meme que
`catalogue_masque`), valeur = fichier relatif au dossier des recadrages.

`/uploads/<chemin d'origine>` sert alors la version recadree : aucune adresse ne
mene a l'original d'une image recadree (les vignettes et les dimensions du fil
sont, elles aussi, calculees sur la version recadree).
"""

from __future__ import annotations

import json
import threading
import time
from functools import lru_cache
from pathlib import Path

from app.core.config import settings
from app.services.catalogue_masque import cle_depuis_chemin

_CACHE: dict = {"t": 0.0, "table": {}, "dossier": None}
_LOCK = threading.Lock()
_DUREE = 30.0


@lru_cache(maxsize=16)
def dossier_absolu(chemin: str) -> Path:
    """Chemin complet d'un dossier de reglage. Garde en memoire : le fil le demandait 60 fois par page."""
    return Path(chemin).resolve()


def dossier() -> Path:
    if settings.catalogue_recadre_dir:
        return dossier_absolu(str(settings.catalogue_recadre_dir))
    return dossier_absolu(str(settings.upload_dir)).parent / "uploads_recadre"


def invalider() -> None:
    _CACHE["t"] = 0.0


def table() -> dict[str, str]:
    """{cle en minuscules: fichier relatif} ; vide si le dossier ou la table manquent."""
    now = time.monotonic()
    racine = dossier()
    if _CACHE["t"] and now - _CACHE["t"] < _DUREE and _CACHE["dossier"] == racine:
        return _CACHE["table"]
    with _LOCK:
        fichier = racine / "table.json"
        out: dict[str, str] = {}
        try:
            if fichier.is_file():
                data = json.loads(fichier.read_text(encoding="utf-8"))
                out = {str(k).lower(): str(v) for k, v in (data.get("images") or {}).items()}
        except Exception:
            out = _CACHE["table"] if _CACHE["dossier"] == racine else {}
        _CACHE.update(t=now, table=out, dossier=racine)
        return out


def fichier_recadre(chemin: str) -> Path | None:
    """Fichier recadre pour un chemin `/uploads/...` ou relatif ; `None` s'il n'y en a pas."""
    t = table()
    if not t:
        return None
    cle = cle_depuis_chemin(chemin if str(chemin).startswith("/") else "/" + str(chemin))
    if not cle:
        return None
    rel = t.get(cle.lower())
    if not rel:
        return None
    racine = dossier()
    cible = (racine / rel).resolve()
    try:
        cible.relative_to(racine)
    except ValueError:
        return None
    return cible if cible.is_file() else None
