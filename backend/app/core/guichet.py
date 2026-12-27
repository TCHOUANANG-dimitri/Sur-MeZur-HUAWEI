"""Guichet d'entree : pas plus de demandes en cours que de connexions a la base.

Sans lui, au-dela d'environ 200 visiteurs, le serveur se bloquait seul (essai du
26/12/2026) : une demande prend une connexion en verifiant le compte, puis attend un
fil d'execution pour continuer, alors que tous les fils attendent une connexion.
Ici, l'attente se fait AVANT de prendre quoi que ce soit ; au-dela de
`ATTENTE_MAX_S`, la reponse est un 503 clair avec Retry-After, au lieu d'un blocage.

La place est rendue des que la reponse commence : un telechargement lent ou un calcul
lance en fond ne retient personne. Les images (/uploads) et /api/health passent toujours.
"""

from __future__ import annotations

import asyncio
import weakref

ATTENTE_MAX_S = 10.0
RESERVE = 2             # connexions gardees pour les taches de fond et les sessions secondaires
_LIBRES = ("/api/health",)
_CORPS = '{"detail":"Le service est momentanément chargé. Réessayez dans un instant."}'.encode()


def places_du_pool(pool) -> int:
    """Taille du guichet pour ce pool SQLAlchemy ; 10 si le pool n'a pas de limite connue."""
    try:
        total = pool.size() + max(0, pool._max_overflow)
    except AttributeError:
        return 10
    return max(2, total - RESERVE)


class Guichet:
    def __init__(self, app, places: int, attente_max: float = ATTENTE_MAX_S):
        self.app, self.places, self.attente_max = app, places, attente_max
        # Un semaphore par boucle asyncio : il ne peut pas servir a deux boucles (tests, a2wsgi).
        self._par_boucle: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()

    def _semaphore(self) -> asyncio.Semaphore:
        boucle = asyncio.get_running_loop()
        s = self._par_boucle.get(boucle)
        if s is None:
            s = self._par_boucle[boucle] = asyncio.Semaphore(self.places)
        return s

    async def __call__(self, scope, receive, send):
        chemin = scope.get("path", "")
        if scope["type"] != "http" or not chemin.startswith("/api") or chemin.startswith(_LIBRES) or scope["method"] == "OPTIONS":
            await self.app(scope, receive, send)
            return
        s = self._semaphore()
        try:
            await asyncio.wait_for(s.acquire(), self.attente_max)
        except asyncio.TimeoutError:
            await send({"type": "http.response.start", "status": 503, "headers": [
                (b"content-type", b"application/json"), (b"content-length", str(len(_CORPS)).encode()),
                (b"retry-after", b"5"), (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": _CORPS})
            return
        tenue = True

        def rendre():
            nonlocal tenue
            if tenue:
                tenue = False
                s.release()

        async def envoyer(message):
            if message["type"] == "http.response.start":
                rendre()
            await send(message)

        try:
            await self.app(scope, receive, envoyer)
        finally:
            rendre()
