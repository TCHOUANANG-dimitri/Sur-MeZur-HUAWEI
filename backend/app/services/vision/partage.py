"""
Lecture des photos partagee entre les calculs d'une meme analyse (et le controle a l'envoi) : points MediaPipe, encodage
MobileSAM et masque du corps sont les memes pour l'ancien calcul, la chaine 21/27 et la methode « silhouette » ; sans ce
partage chaque photo etait relue et reencodee quatre ou cinq fois.

Cle = contenu du fichier (les copies reduites sont reecrites a chaque appel). En memoire seulement, quelques entrees,
videe a la fin de chaque analyse (`oublier`). Une valeur reprise est exactement celle qui aurait ete recalculee.
"""
from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from pathlib import Path

_MAXI = {"pose": 8, "sam": 6, "masque": 6}
_cache: dict[str, OrderedDict] = {genre: OrderedDict() for genre in _MAXI}
_verrou = threading.Lock()
ACTIF = True                       # mis a False par les mesures de temps « avant »


def empreinte(chemin: str | Path) -> str | None:
    try:
        return hashlib.sha1(Path(chemin).read_bytes()).hexdigest()
    except OSError:
        return None


def lire(genre: str, cle):
    if not ACTIF or cle is None:
        return None
    with _verrou:
        return _cache[genre].get(cle)


def garder(genre: str, cle, valeur) -> None:
    if not ACTIF or cle is None or valeur is None:
        return
    with _verrou:
        c = _cache[genre]
        c[cle] = valeur
        c.move_to_end(cle)
        while len(c) > _MAXI[genre]:
            c.popitem(last=False)


def encoder(predicteur, cle, image_rgb) -> None:
    """`predicteur.set_image(image_rgb)`, sans refaire l'encodage d'une image deja encodee."""
    etat = lire("sam", cle)
    if etat is None:
        predicteur.set_image(image_rgb)
        garder("sam", cle, (predicteur.features, predicteur.original_size, predicteur.input_size))
    else:
        predicteur.features, predicteur.original_size, predicteur.input_size = etat
        predicteur.is_image_set = True


def oublier() -> None:
    with _verrou:
        for c in _cache.values():
            c.clear()
