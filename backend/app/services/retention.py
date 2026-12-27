"""Durees de conservation (decision 10 du 16/12/2026).

- Photos de mesure : supprimees apres 90 jours ; les MESURES restent.
- Journaux (connexions, sessions d'administration, adresses IP du journal
  d'audit) : 30 jours.

`appliquer_conservation(..., apply=False)` ne fait que COMPTER (simulation).
Aucun nom, numero ni adresse n'est ecrit dans le resultat ni dans le journal
d'audit : seulement des nombres.

Les copies hors de la base suivent les memes durees.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.admin import AdminSession, AuditLog, LoginEvent
from app.models.measurements import MeasurementDataset, MeasurementSession
from app.services.activity import utcnow
from app.services.photo_purge import PurgeResult, purge_rows
from app.services.storage import PROTECTED_PREFIX

PHOTO_DAYS = 90
LOG_DAYS = 30
DEBUG_DAYS = 7  # analyses de debogage : jamais utiles longtemps
SWEPT_DIRS = ("measurement_photos", "tailor_measurements")


@dataclass
class RetentionReport:
    apply: bool
    photo_days: int
    log_days: int
    sessions_with_photos: int = 0
    datasets_with_photos: int = 0
    datasets_kept_for_training: int = 0
    files_deleted: int = 0
    files_failed: int = 0
    orphan_files: int = 0
    login_events: int = 0
    admin_sessions: int = 0
    audit_ips_cleared: int = 0
    notes: list[str] = field(default_factory=list)


def _aware_floor(now: datetime, days: int) -> datetime:
    return now - timedelta(days=days)


def _has_photo(row) -> bool:
    return bool(row.front_photo_url or row.side_photo_url)


def _referenced_names(db: Session) -> set[str]:
    names: set[str] = set()
    for model in (MeasurementSession, MeasurementDataset):
        for front, side in db.query(model.front_photo_url, model.side_photo_url):
            for url in (front, side):
                if url:
                    names.add(os.path.basename(url))
    return names


def _sweep_orphans(db: Session, now: datetime, photo_days: int, apply: bool, report: RetentionReport) -> None:
    """Fichiers prives plus vieux que la limite et que plus aucune ligne ne cite
    (envois interrompus, lignes supprimees) : ils echappaient a la purge par ligne."""
    referenced = _referenced_names(db)
    jobs = [(d, photo_days) for d in SWEPT_DIRS] + [("debug", DEBUG_DAYS)]
    for folder, days in jobs:
        root = os.path.join(settings.protected_dir, folder)
        if not os.path.isdir(root):
            continue
        limit = (now - timedelta(days=days)).timestamp()
        for entry in os.scandir(root):
            if not entry.is_file(follow_symlinks=False):
                continue
            if entry.stat().st_mtime >= limit:
                continue
            if folder != "debug" and entry.name in referenced:
                continue  # une ligne la cite : traitee par la purge par ligne selon SON age
            report.orphan_files += 1
            if apply:
                try:
                    os.remove(entry.path)
                    report.files_deleted += 1
                except OSError:
                    report.files_failed += 1


def appliquer_conservation(
    db: Session,
    *,
    apply: bool = False,
    photo_days: int = PHOTO_DAYS,
    log_days: int = LOG_DAYS,
    include_training: bool = False,
    now: datetime | None = None,
) -> RetentionReport:
    now = now or utcnow()
    report = RetentionReport(apply=apply, photo_days=photo_days, log_days=log_days)
    photo_limit = _aware_floor(now, photo_days)
    log_limit = _aware_floor(now, log_days)

    # 1. Photos de mesure (sessions : comptes clients ET carnet des tailleurs).
    sessions = [s for s in db.query(MeasurementSession).filter(MeasurementSession.created_at < photo_limit) if _has_photo(s)]
    report.sessions_with_photos = len(sessions)

    datasets = []
    for d in db.query(MeasurementDataset).filter(MeasurementDataset.created_at < photo_limit):
        if not _has_photo(d):
            continue
        if d.consent and d.usable_for_training and not include_training:
            report.datasets_kept_for_training += 1
            continue
        datasets.append(d)
    report.datasets_with_photos = len(datasets)

    if apply:
        result = PurgeResult()
        purge_rows(sessions, result)
        purge_rows(datasets, result)
        report.files_deleted += result.deleted
        report.files_failed += result.failed

    # 2. Fichiers sans ligne.
    _sweep_orphans(db, now, photo_days, apply, report)

    # 3. Journaux.
    for attr, model in (("login_events", LoginEvent), ("admin_sessions", AdminSession)):
        query = db.query(model).filter(model.created_at < log_limit)
        setattr(report, attr, query.count())
        if apply:
            query.delete(synchronize_session=False)
    audit = db.query(AuditLog).filter(AuditLog.created_at < log_limit, AuditLog.ip.isnot(None))
    report.audit_ips_cleared = audit.count()
    if apply:
        audit.update({AuditLog.ip: None}, synchronize_session=False)

    if apply:
        db.add(AuditLog(
            actor_id=None, actor_name="conservation automatique", action="conservation.purge",
            entity_type=None, entity_id=None,
            summary=(f"Conservation : {report.files_deleted} fichier(s) supprime(s), {report.files_failed} echec(s), "
                     f"{report.login_events} connexion(s) et {report.admin_sessions} session(s) retirees"),
            details={k: v for k, v in report.__dict__.items() if isinstance(v, (int, bool))},
            ip=None,
        ))
        db.commit()
    return report
