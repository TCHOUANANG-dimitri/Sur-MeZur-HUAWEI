"""Liens publics des fiches de mesures partagees par un tailleur.

- Le jeton n'est JAMAIS conserve : seule son empreinte SHA-256 l'est. Un jeton
  de 24 octets aleatoires a ~192 bits d'entropie, une empreinte non salee suffit
  (aucun dictionnaire a craindre) et reste cherchable par index.
- Un lien expire (30 jours au plus) ou est revoque par le tailleur ; en creer un
  nouveau revoque les precedents de la meme fiche.
- Les liens crees avant le 17/12/2026 portaient le jeton en clair : on garde
  leur date d'expiration, on calcule l'empreinte et on efface le clair.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.tailor_tools import TailorShareToken

logger = logging.getLogger(__name__)

SHARE_DAYS = 30


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def create_link(db: Session, tailor_id: str, tailor_client_id: str, now: datetime | None = None) -> tuple[str, TailorShareToken]:
    """Cree un lien et revoque les liens encore valides de la meme fiche.
    Renvoie (jeton en clair, a donner une seule fois ; ligne)."""
    now = now or datetime.now(timezone.utc)
    revoke_client_links(db, tailor_client_id, now)
    token = secrets.token_urlsafe(24)
    row = TailorShareToken(
        token=None,
        token_hash=hash_token(token),
        tailor_id=tailor_id,
        tailor_client_id=tailor_client_id,
        expires_at=now + timedelta(days=SHARE_DAYS),
    )
    db.add(row)
    return token, row


def revoke_client_links(db: Session, tailor_client_id: str, now: datetime | None = None) -> int:
    """Revoque tous les liens encore ouverts d'une fiche ; renvoie leur nombre."""
    now = now or datetime.now(timezone.utc)
    count = 0
    for row in db.query(TailorShareToken).filter(
        TailorShareToken.tailor_client_id == tailor_client_id, TailorShareToken.revoked_at.is_(None)
    ):
        row.revoked_at = now
        count += 1
    return count


def find_link(db: Session, token: str) -> TailorShareToken | None:
    """Ligne du lien pour ce jeton, ou None. Ne controle ni l'expiration ni la revocation."""
    if not token or len(token) > 64:
        return None
    return db.query(TailorShareToken).filter(TailorShareToken.token_hash == hash_token(token)).first()


def state_of(row: TailorShareToken, now: datetime | None = None) -> str:
    """`ok`, `revoked` ou `expired`."""
    now = now or datetime.now(timezone.utc)
    if row.revoked_at is not None:
        return "revoked"
    expires = _utc(row.expires_at)
    if expires is not None and expires < now:
        return "expired"
    return "ok"


def hash_legacy_tokens(db: Session) -> int:
    """Remplace les jetons en clair des anciens liens par leur empreinte
    (expiration conservee : un lien deja envoye marche jusqu'a sa date).
    Idempotente. Renvoie le nombre de lignes traitees."""
    rows = db.query(TailorShareToken).filter(TailorShareToken.token.isnot(None)).all()
    for row in rows:
        row.token_hash = row.token_hash or hash_token(row.token)
        row.token = None
    if rows:
        db.commit()
        logger.info("Liens de fiches : %d jeton(s) en clair remplace(s) par leur empreinte", len(rows))
    return len(rows)
