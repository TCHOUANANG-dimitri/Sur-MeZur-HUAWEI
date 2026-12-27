"""Controle des reglages au demarrage de l'API (M5, F-6).

En production, un reglage dangereux (secret de signature par defaut, code OTP
renvoye a l'ecran, fichiers prives sous le dossier public) fait REFUSER le
demarrage : une panne visible vaut mieux qu'un faux jeton administrateur.
Les messages ne recopient jamais un secret.
"""

from __future__ import annotations

import ipaddress
import logging
import os
from pathlib import Path

from app.core.config import Settings

logger = logging.getLogger(__name__)

ENVIRONMENTS = ("development", "test", "production")
_JWT_MIN_LENGTH = 32
_JWT_MIN_DISTINCT = 10
_PLACEHOLDERS = ("change-me", "changeme", "a_remplacer", "remplacer", "votre-secret", "your-secret")


def _inside(child: str, parent: str) -> bool:
    child_path, parent_path = Path(child).resolve(), Path(parent).resolve()
    return child_path == parent_path or parent_path in child_path.parents


def configuration_problems(settings: Settings) -> list[str]:
    """Raisons de ne pas demarrer ; liste vide quand les reglages sont surs."""
    env = settings.env.strip().lower()
    if env not in ENVIRONMENTS:
        return [f"ENV inconnu : écrire ENV=production (valeurs admises : {', '.join(ENVIRONMENTS)})."]
    if env != "production":
        postgres = settings.database_url.startswith("postgres")
        if postgres and os.environ.get("SURMEZUR_DEV_POSTGRES") != "1":
            return [
                "Base PostgreSQL avec ENV différent de « production » : sur un serveur, écrire "
                "ENV=production (sur un poste de développement : SURMEZUR_DEV_POSTGRES=1)."
            ]
        return []

    problems: list[str] = []
    secret = settings.jwt_secret.strip()
    if any(mark in secret.lower() for mark in _PLACEHOLDERS):
        problems.append("JWT_SECRET est la valeur d'exemple : en générer une (openssl rand -hex 48).")
    elif len(secret) < _JWT_MIN_LENGTH or len(set(secret)) < _JWT_MIN_DISTINCT:
        problems.append(
            f"JWT_SECRET trop faible : au moins {_JWT_MIN_LENGTH} caractères aléatoires (openssl rand -hex 48)."
        )
    if settings.jwt_algorithm not in ("HS256", "HS384", "HS512"):
        problems.append("JWT_ALGORITHM doit être HS256, HS384 ou HS512.")
    if settings.otp_dev_code:
        problems.append("OTP_DEV_CODE=true renvoie les codes à l'écran : écrire OTP_DEV_CODE=false.")
    if "*" in settings.cors_origin_list:
        problems.append("CORS_ORIGINS ne doit pas contenir « * ».")
    for name, folder in (
        ("PROTECTED_DIR", settings.protected_dir),
        ("DATASET_DIR", settings.dataset_dir),
        ("AVATAR_OUTPUT_DIR", settings.avatar_output_dir),
    ):
        if _inside(folder, settings.upload_dir):
            problems.append(f"{name} se trouve sous UPLOAD_DIR, qui est public : le placer ailleurs.")
    return problems


def configuration_warnings(settings: Settings) -> list[str]:
    if not settings.is_production:
        return []
    warnings = []
    if not settings.trusted_proxies.strip():
        warnings.append(
            "TRUSTED_PROXIES est vide : les visiteurs relayés par le site web partagent les limites "
            "de débit de son adresse (voir GET /api/admin/diagnostic/ip)."
        )
    for item in settings.trusted_proxies.split(","):
        if item.strip():
            try:
                ipaddress.ip_network(item.strip(), strict=False)
            except ValueError:
                warnings.append(f"TRUSTED_PROXIES : « {item.strip()} » n'est pas une adresse, entrée ignorée.")
    return warnings


def enforce(settings: Settings) -> None:
    for warning in configuration_warnings(settings):
        logger.warning(warning)
    problems = configuration_problems(settings)
    if problems:
        raise RuntimeError("Démarrage refusé, réglages dangereux :\n- " + "\n- ".join(problems))
