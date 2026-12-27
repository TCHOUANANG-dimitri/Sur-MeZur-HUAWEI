# DOIT rester en tout premier : pose les limites de threading avant que quoi
# que ce soit n'importe torch, NumPy ou OpenCV — une fois OpenMP initialisé,
# ces variables n'ont plus aucun effet. Voir le module pour la mesure qui a
# motivé ce garde-fou (3 s en local contre >5 min en production).
from app.core.thread_limits import set_env_limits

set_env_limits()

import logging
import os
import socket
import sys

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.measurements import PhotosRefusees
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.guichet import Guichet, places_du_pool
from app.core.startup_checks import enforce as enforce_secure_settings
from app.db.base import Base, engine
from app.models import *  # noqa: F401,F403 -- ensures all models are registered on Base
from app.services.uploads_static import SecureUploads

# Uvicorn ne configure que ses propres loggers : sans cette ligne, tous les
# `logger.info` des modules `app.*` remontent à une racine sans handler et sont
# silencieusement jetés (niveau par défaut WARNING).
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger("app").setLevel(logging.INFO)


class _SansParametres(logging.Filter):
    """R-2 : retire la partie apres `?` de l'adresse journalisee par uvicorn.

    Le fil et la recherche portent les gouts du visiteur dans l'adresse (GET) :
    `q`, `hint_*`, curseur. Les journaux ne doivent pas les garder. Le chemin,
    le code de reponse et la duree restent intacts.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) >= 3:
            args = list(record.args)
            if isinstance(args[2], str) and "?" in args[2]:
                args[2] = args[2].split("?", 1)[0]
                record.args = tuple(args)
        return True


logging.getLogger("uvicorn.access").addFilter(_SansParametres())

logger = logging.getLogger(__name__)


def _lan_ip() -> str:
    """IP de la machine sur le réseau local, telle que la verra le téléphone."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))  # aucune donnée envoyée, sert à choisir l'interface
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "<ip-de-votre-machine>"


def _guard_bind_address() -> None:
    """
    Refuse de démarrer si uvicorn n'écoute que sur 127.0.0.1.

    Sans `--host 0.0.0.0`, uvicorn n'accepte que les connexions locales : le
    téléphone envoie sa requête dans le vide et l'application affiche « le
    serveur n'a pas répondu ». Le symptôme est à l'autre bout de la chaîne, ce
    qui coûte beaucoup de temps à diagnostiquer — mieux vaut échouer ici, tout
    de suite, avec la bonne commande sous les yeux.

    Ne s'applique qu'au poste de développement : sur un hébergement géré, la
    plateforme impose elle-même l'adresse d'écoute, et refuser de démarrer ici
    couperait la production pour un problème qui n'existe qu'en local.

    Contournement volontaire : SURMEZUR_ALLOW_LOCALHOST=1
    """
    argv = " ".join(sys.argv)
    if "uvicorn" not in argv.lower():
        return  # lancé autrement (tests, gunicorn, import) : rien à vérifier
    if os.environ.get("SURMEZUR_ALLOW_LOCALHOST") == "1":
        return
    # Render définit RENDER et PORT ; PORT seul couvre les autres plateformes
    # (Railway, Heroku, Fly…). Aucune ne correspond à un poste de dev.
    if os.environ.get("RENDER") or os.environ.get("PORT"):
        return

    host = None
    for i, arg in enumerate(sys.argv):
        if arg == "--host" and i + 1 < len(sys.argv):
            host = sys.argv[i + 1]
        elif arg.startswith("--host="):
            host = arg.split("=", 1)[1]

    if host in ("0.0.0.0", "::"):
        return

    ip = _lan_ip()
    reason = "aucun --host fourni (uvicorn utilise 127.0.0.1)" if host is None else f"--host {host}"
    print(
        "\n"
        "==========================================================================\n"
        "  DEMARRAGE REFUSE : le telephone ne pourrait pas joindre l'API\n"
        "==========================================================================\n"
        f"  Cause : {reason}\n"
        "  Consequence : l'application mobile affichera\n"
        "                \"le serveur n'a pas repondu apres 15 s\"\n"
        "\n"
        "  Commande correcte :\n"
        "      python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload\n"
        "\n"
        "  ou simplement :   .\\start.ps1\n"
        "\n"
        f"  L'application mobile joindra alors http://{ip}:8000\n"
        "\n"
        "  Pour demarrer quand meme en local uniquement :\n"
        "      $env:SURMEZUR_ALLOW_LOCALHOST=1\n"
        "==========================================================================\n",
        file=sys.stderr,
        flush=True,
    )
    raise SystemExit(1)


_guard_bind_address()
# En production, refuse un secret faible, le code OTP à l'écran, un ENV mal
# écrit ou des fichiers privés sous le dossier public (core/startup_checks.py).
enforce_secure_settings(settings)

# En production, la carte de l'API (/docs, /redoc, /openapi.json) n'est pas
# publiee : elle decrit toutes les routes.
_DOCS = {} if not settings.is_production else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="Sur-MeZur API", version="0.1.1", **_DOCS)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    headers = response.headers
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "no-referrer")
    # Une reponse faite pour un compte (ou qui porte des jetons) ne doit
    # rester dans aucun cache partage.
    path = request.url.path
    if path.startswith("/api") and ("authorization" in request.headers or path.startswith("/api/auth")):
        headers.setdefault("Cache-Control", "no-store")
    return response

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 13.8 — mode maintenance : le site renvoie 503 avec le message choisi, sauf
# pour l'administration, la connexion et la configuration publique (que le
# site lit pour afficher la page de maintenance).
_MAINTENANCE_OPEN = ("/api/admin", "/api/auth", "/api/public", "/api/health", "/api/me")


@app.middleware("http")
async def maintenance_guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api") and not path.startswith(_MAINTENANCE_OPEN) and request.method != "OPTIONS":
        from app.services.platform_settings import get_setting

        try:
            # Dans un fil a part : une attente de la base ici figerait tout le serveur.
            state = await run_in_threadpool(get_setting, "maintenance") or {}
        except Exception:  # base indisponible : ne pas masquer la vraie erreur
            state = {}
        if state.get("enabled"):
            from app.core.security import decode_token

            auth = request.headers.get("authorization", "")
            data = decode_token(auth[7:]) if auth.lower().startswith("bearer ") else None
            if not data or data.get("role") != "admin":
                return JSONResponse(
                    status_code=503,
                    content={"detail": state.get("message") or "Maintenance en cours", "maintenance": True},
                )
    return await call_next(request)


# Ajoute en dernier : c'est la premiere couche traversee (core/guichet.py).
app.add_middleware(Guichet, places=places_du_pool(engine.pool))


# /uploads ne sert que les dossiers publics du catalogue (liste blanche) et que
# des images : voir services/uploads_static.py. Les photos privées sont dans
# `protected_dir` et ne sortent que par des routes qui vérifient le droit.
app.mount("/uploads", SecureUploads(directory=settings.upload_dir), name="uploads")
app.include_router(api_router, prefix="/api")


@app.exception_handler(PhotosRefusees)
async def photos_refusees(request: Request, exc: PhotosRefusees):
    """`detail` reste une chaine (anciennes versions) ; `problemes` : toutes les raisons, par photo."""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "problemes": exc.problemes})


def _boot() -> None:
    """
    Initialisation du processus : schéma de base + préchauffage vision.

    Appelée à l'IMPORT du module, pas seulement depuis l'événement `startup`
    de FastAPI. Raison : en production, Passenger charge cette application
    via `passenger_wsgi.py`, qui la convertit en WSGI avec `a2wsgi`. Or
    `a2wsgi.ASGIMiddleware` ne construit que des scopes `{"type": "http"}` —
    il n'émet JAMAIS d'événement de cycle de vie ASGI (vérifié dans son code
    source : la gestion du lifespan n'existe que dans `wsgi.py`, le sens
    inverse). Tout ce qui vivait dans `on_startup` ne s'exécutait donc jamais
    sur O2Switch : ni la création du schéma, ni surtout le préchauffage.

    Conséquence mesurée : sans préchauffage, le premier calcul de mesures
    d'un processus paie l'import de torch + mobile_sam (9 s + 8 s à chaud,
    jusqu'à ~56 s disque froid) AVANT même de commencer à calculer — pendant
    que le mobile, lui, abandonne au bout de 90 s et affiche « Échec de
    l'analyse » alors que rien n'a échoué.

    Idempotente : `create_all` ne recrée pas ce qui existe et
    `warm_up_async` ne lance qu'un seul thread par processus, donc le double
    appel (import + éventuel `startup` sous uvicorn) est sans effet.
    """
    try:
        Base.metadata.create_all(bind=engine)
    except Exception:
        logger.exception("Création du schéma impossible au démarrage")

    # Donnees de depart de l'administration web : canaux d'acquisition et
    # pages d'information. Sans effet si deja presentes.
    try:
        from app.api.v1.support import seed_pages
        from app.db.base import SessionLocal
        from app.services.acquisition import seed_channels

        with SessionLocal() as db:
            seed_channels(db)
            seed_pages(db)
    except Exception:
        logger.exception("Données de départ de l'administration non créées")

    # Liens de fiches partagees crees avant le 17/12/2026 : le jeton en clair
    # est remplace par son empreinte (les liens deja envoyes continuent de
    # marcher jusqu'a leur date). Sans effet quand tout est deja fait.
    try:
        from app.db.base import SessionLocal
        from app.services.share_links import hash_legacy_tokens

        with SessionLocal() as db:
            hash_legacy_tokens(db)
    except Exception:
        logger.exception("Jetons des fiches partagées non convertis")

    # 2.7 : nettoyage quotidien des comptes invites.
    try:
        from app.services.account_tools import start_guest_cleanup_loop

        start_guest_cleanup_loop()
    except Exception:
        logger.exception("Nettoyage automatique des invités non démarré")

    # Préchauffage MediaPipe/SAM en tâche de fond : chargé en parallèle de
    # l'ouverture du port, sans bloquer le premier client.
    try:
        from app.services import vision
        vision.warm_up_async()
    except Exception:
        logger.exception("Préchauffage vision impossible au démarrage")

    # Petites images du catalogue : préparées en fond, pas pendant la visite.
    try:
        from app.services.reco import cartes
        if settings.preparer_petites_images or (settings.preparer_petites_images is None and settings.env == "production"):
            cartes.prechauffer_en_fond()
    except Exception:
        logger.exception("Préparation des petites images non démarrée")

    # File des analyses : reprend aussi celles qu'un redémarrage a interrompues.
    try:
        from app.services import measure_queue

        measure_queue.demarrer()
    except Exception:
        logger.exception("File des mesures non démarrée")


_boot()


@app.on_event("startup")
def on_startup() -> None:
    # Conservé pour uvicorn (ASGI natif), où le lifespan fonctionne
    # réellement. Sans effet supplémentaire : `_boot` a déjà tout fait à
    # l'import, et les deux opérations sont idempotentes.
    _boot()


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/health/base")
def health_base():
    """Pour la surveillance externe : l'API répond ET joint la base. Rien de sensible."""
    from sqlalchemy import text

    from app.db.base import SessionLocal

    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Base de données injoignable")
        return JSONResponse({"status": "base injoignable"}, status_code=503)
    return {"status": "ok"}
