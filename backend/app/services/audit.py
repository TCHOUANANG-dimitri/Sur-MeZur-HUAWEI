"""
Journal des actions de l'administration (13.3, exigence Q6).

Appele par chaque route admin qui modifie des donnees. La ligne est ajoutee
a la meme transaction que la modification : si celle-ci echoue, rien n'est
journalise, et inversement une action reussie est toujours tracee.

Aucune donnee personnelle superflue n'est ecrite dans `summary` (exigence
Q5) : l'identifiant de l'element suffit a retrouver le reste.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.admin import AuditLog
from app.models.users import User
from app.services import rate_limit


def client_ip(request: Request | None) -> str | None:
    """Meme lecture que la limitation de debit : jamais une adresse que
    l'appelant a ecrite lui-meme."""
    if request is None or request.client is None:
        return None
    return rate_limit.client_ip(request)[:64]


def record(
    db: Session,
    actor: User | None,
    action: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
    summary: str | None = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        actor_name=actor.full_name if actor else "système",
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=(summary or "")[:500] or None,
        details=details or {},
        ip=client_ip(request),
    )
    db.add(entry)
    return entry
