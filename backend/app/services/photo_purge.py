"""Suppression reelle des photos a la demande (M5, F-5).

« Supprimer mes photos » efface les fichiers du disque PUIS leurs adresses en
base. Un fichier qui resiste (droits, disque) garde son adresse : la demande
est alors annoncee en echec et peut etre relancee, au lieu d'etre declaree
faite. Les mesures chiffrees sont conservees.

Chaque demande laisse une ligne au journal d'audit sans donnee personnelle :
ni nom, ni numero, ni adresse IP, seulement l'identifiant et des comptes.

Les sauvegardes nocturnes (14 jours) gardent une copie jusqu'a leur rotation :
voir retention.py.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.admin import AuditLog
from app.models.enums import JobStatus
from app.services.activity import utcnow
from app.services.storage import erase_upload, upload_exists

PHOTO_FIELDS = ("front_photo_url", "side_photo_url")

FAILED_FR = "Certaines photos n'ont pas pu être supprimées. Réessayez, ou contactez le support."


@dataclass
class PurgeResult:
    deleted: int = 0
    failed: int = 0


_CANCELLED_FR = "Photos supprimées à votre demande avant la fin de l'analyse."


def _cancel_pending(row) -> None:
    """Une analyse sans photo ne se terminera jamais : on la clot."""
    status = getattr(row, "status", None)
    if status == JobStatus.processing and not any(getattr(row, field) for field in PHOTO_FIELDS):
        row.status = JobStatus.failed
        row.error_message = _CANCELLED_FR
        row.finished_at = utcnow()


def purge_rows(rows: Iterable, result: PurgeResult | None = None) -> PurgeResult:
    """Efface les photos de lignes portant `front_photo_url`/`side_photo_url`."""
    result = result or PurgeResult()
    for row in rows:
        had_photo = False
        for field in PHOTO_FIELDS:
            url = getattr(row, field)
            if not url:
                continue
            had_photo = True
            existed = upload_exists(url)
            if erase_upload(url):
                setattr(row, field, None)
                result.deleted += int(existed)
            else:
                result.failed += 1
        if had_photo:
            _cancel_pending(row)
    return result


def record_purge(db: Session, entity_type: str, entity_id: str, actor_id: str, result: PurgeResult) -> None:
    db.add(AuditLog(
        actor_id=actor_id,
        actor_name="à la demande",
        action="photos.supprimees",
        entity_type=entity_type,
        entity_id=entity_id,
        summary=f"Photos supprimées à la demande : {result.deleted} fichier(s), {result.failed} échec(s)",
        details={"deleted": result.deleted, "failed": result.failed},
        ip=None,
    ))
