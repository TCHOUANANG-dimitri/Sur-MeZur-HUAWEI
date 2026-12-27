"""Limitation de tentatives en memoire, par processus (A1.5).

Sans nouvelle dependance et sans Redis : un dictionnaire de fenetres
glissantes en memoire partagee de processus. Suffisant au volume de la
plateforme, et le cahier des charges demande explicitement « en memoire par
processus ».

Modele : « compteur par fenetre glissante ». Chaque cle (regle, cible) garde
les horodatages des appels de la fenetre ; tout appel au-dela de la limite
reçoit un 429. La fenetre se purge a l'usage (et un balayage periodique de
faible cout retire les regles inactives).

`client_ip()` ne croit `X-Forwarded-For` que s'il a ete complete par un proxy
de confiance (la boucle locale, plus `TRUSTED_PROXIES`) : tout ce que
l'appelant ecrit lui-meme dans l'en-tete est ignore. `X-Real-IP` n'est pas lu.
"""

from __future__ import annotations

import ipaddress
import threading
import time

from fastapi import HTTPException, Request, status

from app.core.config import settings

# Fenetres (secondes) et limites imposées par le cahier des charges (A1.5).
WINDOW_MINUTE = 60
WINDOW_HOUR = 3600
WINDOW_15_MIN = 900

LIMITS = {
    # Connexion : seuls les ECHECS comptent.
    # - un numero depuis une adresse : 10 / 15 min (on bloque l'attaquant, pas
    #   le titulaire du compte) ;
    # - un numero, toutes adresses confondues : 30 / heure ; au-dela, seules
    #   les adresses depuis lesquelles le compte s'est deja connecte passent ;
    # - une adresse, tous numeros : 30 / 15 min (au Cameroun, beaucoup de
    #   personnes partagent la meme adresse mobile).
    "login_pair": (10, WINDOW_15_MIN),
    "login_phone": (30, WINDOW_HOUR),
    "login_ip": (30, WINDOW_15_MIN),
    # Double authentification : 5 essais par jeton (jeton valable 5 min) et
    # 10 echecs par compte, pour qu'un nouveau jeton ne remette pas a zero.
    "mfa_token": (5, 300),
    "mfa_user": (10, WINDOW_15_MIN),
    # Changement de mot de passe : mot de passe actuel errone, par compte.
    "pwd_change": (5, WINDOW_15_MIN),
    # Compte invite : 30 creations par heure par IP.
    "guest_ip": (30, WINDOW_HOUR),
    # Formulaire de contact anonyme : 5 par heure par IP.
    "ticket_ip": (5, WINDOW_HOUR),
    # Inscription : 10 par heure par IP.
    "register_ip": (10, WINDOW_HOUR),
    # Enquete patrons (lien public par jeton) : appels et photos par jeton.
    "enquete_ip": (600, WINDOW_HOUR),
    "enquete_photo": (120, WINDOW_HOUR),
    # Invitation de mesure par lien : consultations de jetons par adresse.
    "invite_ip": (60, WINDOW_HOUR),
    # Acces direct sans lien personnel : creation d'une fiche tailleur.
    "enquete_new_ip": (10, WINDOW_HOUR),
    # Compteur « modele retenu dans une fiche », anonyme : par adresse.
    "model_select": (120, WINDOW_HOUR),
    # Numero d'un tailleur : rendu a chaque affichage de profil, mais la
    # route donne un numero. Bornee par compte connecte (pas par IP : le
    # numero suit la personne, pas sa connexion).
    "tailor_contact": (60, WINDOW_MINUTE),
    # Fil, recherche, suggestions, modeles proches (M4) : par compte ou par adresse.
    "reco_read": (120, WINDOW_MINUTE),
    # Memes routes pour un visiteur SANS compte (R-1) : limite plus basse, chaque
    # appel anonyme peut couter un classement complet.
    "reco_read_anon": (30, WINDOW_MINUTE),
    # Envoi groupe des gestes (lots de 50 au plus).
    "reco_events": (30, WINDOW_MINUTE),
    # Lien public d'une fiche de mesures : les ECHECS (jeton inconnu, expire,
    # revoque) sont comptes par adresse, pour interdire de deviner un jeton ;
    # le total est borne aussi, pour qu'un lien valide ne serve pas de robinet.
    "fiche_miss": (20, WINDOW_15_MIN),
    "fiche_ip": (120, WINDOW_HOUR),
}

TOO_MANY_FR = "Trop de tentatives. Attendez quelques minutes avant de réessayer."

_LOCK = threading.Lock()
# (regle, cible) -> liste des horodatages (monotonic) sur la fenetre courante.
_STORE: dict[tuple[str, str], list[float]] = {}


def _parse_ip(value: str):
    """Adresse IP lue dans une entree d'en-tete (port et crochets toleres)."""
    value = value.strip()
    if value.startswith("["):
        value = value[1:].split("]", 1)[0]
    elif value.count(":") == 1:
        value = value.split(":", 1)[0]
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


def trusted_networks() -> list:
    """`TRUSTED_PROXIES` : adresses ou plages des proxies places devant l'API."""
    networks = []
    for item in settings.trusted_proxies.split(","):
        if item.strip():
            try:
                networks.append(ipaddress.ip_network(item.strip(), strict=False))
            except ValueError:
                continue  # signale au demarrage (core/startup_checks.py)
    return networks


def client_ip(request: Request) -> str:
    """Adresse du client vue a travers les proxies.

    Chaque proxy AJOUTE a droite de `X-Forwarded-For` l'adresse qui l'a
    appele. On remonte donc la liste depuis la droite, et seulement tant que
    l'adresse courante est un proxy de confiance : la premiere adresse qui n'en
    est pas un est le client. Ce qui se trouve plus a gauche a pu etre ecrit
    par n'importe qui.
    """
    peer = request.client.host if request.client else "unknown"
    current = _parse_ip(peer)
    if current is None:
        return peer
    hops = [h for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    # uvicorn (--proxy-headers) a deja repris l'entree ajoutee par nginx.
    if hops and _parse_ip(hops[-1]) == current:
        hops.pop()
    networks = trusted_networks()
    while hops and (current.is_loopback or any(current in n for n in networks)):
        previous = _parse_ip(hops.pop())
        if previous is None:
            break
        current = previous
    return str(current)


def _bucket(target: str) -> str:
    """Un abonne IPv6 dispose d'un /64 entier : il compte pour une seule cible."""
    try:
        address = ipaddress.ip_address(target)
    except ValueError:
        return target
    if address.version == 6:
        return str(ipaddress.ip_network(f"{target}/64", strict=False))
    return target


def check(rule: str, target: str, request: Request | None = None) -> None:
    """Compte un appel pour (regle, cible) et leve 429 si la fenetre est
    pleine. L'appel est comptabilise meme quand il est refuse : c'est le
    comportement attendu d'un compteur de tentatives."""
    limit, window = LIMITS[rule]
    now = time.monotonic()
    key = (rule, _bucket(target))
    cutoff = now - window
    with _LOCK:
        times = _STORE.setdefault(key, [])
        # Purge au passage : on ne garde que la fenetre courante.
        if len(times) > limit * 2 and times[0] < cutoff:
            _STORE[key] = [t for t in times if t >= cutoff]
            times = _STORE[key]
        times.append(now)
        over = len([t for t in times if t >= cutoff]) > limit
    if over:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=TOO_MANY_FR)


def is_full(rule: str, target: str) -> bool:
    """La fenetre est-elle deja pleine ? Ne compte rien : pour les regles qui
    ne retiennent que les echecs (voir `hit`)."""
    limit, window = LIMITS[rule]
    cutoff = time.monotonic() - window
    with _LOCK:
        return len([t for t in _STORE.get((rule, _bucket(target)), []) if t >= cutoff]) >= limit


def ensure_free(rule: str, target: str) -> None:
    if is_full(rule, target):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=TOO_MANY_FR)


def hit(rule: str, target: str) -> None:
    """Enregistre un echec."""
    _, window = LIMITS[rule]
    now = time.monotonic()
    key = (rule, _bucket(target))
    with _LOCK:
        _STORE[key] = [t for t in _STORE.get(key, []) if t >= now - window] + [now]


def _prune() -> None:
    """Vide les entrees inactives depuis plus d'une heure (appel de fond)."""
    border = time.monotonic() - WINDOW_HOUR - 60
    with _LOCK:
        dead = [k for k, v in _STORE.items() if not v or v[-1] < border]
        for k in dead:
            del _STORE[k]