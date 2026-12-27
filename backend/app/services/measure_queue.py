"""File d'attente des analyses de mesure, tenue en base (MEASUREMENT_WORKER_MODE=file).

Une analyse lancée par `BackgroundTasks` occupe un thread du serveur tant qu'elle
tourne, sans aucune limite : un afflux fait passer toutes les analyses de front, leurs
étapes dépassent le délai de 30 s de la chaîne et les autres routes n'ont plus de
thread. Et une analyse en cours au redémarrage de l'API est perdue : la session reste
« processing » pour toujours.

Ici, la table `measurement_sessions` est la file : une session en cours avec une photo
de face attend son tour. Chaque processus uvicorn lance `measure_concurrency` threads
qui prennent une session à la fois. Trois garanties :

- pas de doublon entre processus : la prise est un UPDATE conditionnel, un seul gagne ;
- pas de perte : une prise qui n'a pas abouti après `measure_claim_timeout_s` (processus
  tué, redémarrage) est reprise par le premier thread libre ;
- pas de boucle sans fin : une session qui a fait tomber `measure_max_attempts` analyses
  est mise en échec. Le client est prévenu et peut reprendre ses photos.

Aucune dépendance en plus (ni Redis ni Celery) : ce volume ne les justifie pas.
"""

from __future__ import annotations

import logging
import random
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, update

from app.core.config import settings
from app.db.base import SessionLocal
from app.models.enums import JobStatus
from app.models.measurements import MeasurementSession

logger = logging.getLogger(__name__)

_ATTENTE_S = 3.0
# Au-delà, le client est parti depuis longtemps : mieux vaut lui demander de recommencer
# que de calculer sur de vieilles photos, par exemple au premier passage à ce mode.
_AGE_MAX = timedelta(hours=2)
# Une session qui attend le retour du service (photos gardées) patiente plus longtemps.
ATTENTE_SERVICE_MAX = timedelta(days=14)
_MESSAGE_ABANDON = "L'analyse n'a pas pu aboutir. Reprenez vos photos pour relancer le calcul."

_reveil = threading.Event()
_lancement_lock = threading.Lock()
_lance = False


def reveiller() -> None:
    """Une session vient d'arriver : le thread libre de ce processus la prend sans attendre."""
    _reveil.set()


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def prendre_session() -> tuple[str, str] | None:
    """Prend la plus ancienne session en attente. -> (id, jeton), ou None si la file est vide."""
    limite = _maintenant() - timedelta(seconds=settings.measure_claim_timeout_s)
    libre = or_(MeasurementSession.analyse_prise_le.is_(None), MeasurementSession.analyse_prise_le < limite)
    with SessionLocal() as db:
        candidates = (
            db.query(MeasurementSession.id)
            .filter(
                MeasurementSession.status == JobStatus.processing,
                MeasurementSession.front_photo_url.isnot(None),
                libre,
            )
            .order_by(MeasurementSession.started_at)
            .limit(5)
            .all()
        )
        for (session_id,) in candidates:
            jeton = uuid.uuid4().hex
            # Conditions répétées dans l'UPDATE : si un autre processus a pris la session
            # entre-temps, aucune ligne n'est modifiée.
            pris = db.execute(
                update(MeasurementSession)
                .where(MeasurementSession.id == session_id,
                       MeasurementSession.status == JobStatus.processing, libre)
                .values(analyse_prise_le=_maintenant(), analyse_jeton=jeton,
                        analyse_essais=func.coalesce(MeasurementSession.analyse_essais, 0) + 1)
            ).rowcount
            db.commit()
            if pris == 1:
                return session_id, jeton
    return None


def _trop_vieille(ligne: MeasurementSession) -> bool:
    debut = ligne.started_at
    if debut is None:
        return False
    if debut.tzinfo is None:   # SQLite rend des dates sans fuseau
        debut = debut.replace(tzinfo=timezone.utc)
    from app.api.v1.measurements import MESSAGE_ATTENTE_SERVICE

    limite = ATTENTE_SERVICE_MAX if ligne.error_message == MESSAGE_ATTENTE_SERVICE else _AGE_MAX
    return _maintenant() - debut > limite


def traiter_une() -> bool:
    """Traite une session de la file. -> True si une session a été prise."""
    from app.api.v1.measurements import _fail_session, _run_measurement_job

    prise = prendre_session()
    if prise is None:
        return False
    session_id, jeton = prise
    with SessionLocal() as db:
        ligne = db.get(MeasurementSession, session_id)
        essais = (ligne.analyse_essais or 0) if ligne else 0
        vieille = bool(ligne) and _trop_vieille(ligne)
        if ligne and (essais > settings.measure_max_attempts or vieille):
            logger.warning("Session %s abandonnée (essais=%s, trop ancienne=%s)", session_id, essais, vieille)
            _fail_session(db, session_id, _MESSAGE_ABANDON,
                          [{"code": "lecture_impossible", "photo": "service", "bloquant": True}])
            return True
    if essais > 1:
        logger.warning("Reprise de la session %s (essai %s)", session_id, essais)
    _run_measurement_job(session_id, jeton=jeton)
    return True


def _boucle() -> None:
    # Décalage aléatoire : les processus redémarrés ensemble n'interrogent pas la base en même temps.
    time.sleep(random.uniform(0, _ATTENTE_S))
    while True:
        try:
            if traiter_une():
                continue
        except Exception:
            logger.exception("File des mesures : erreur, nouvel essai dans quelques secondes")
        _reveil.wait(_ATTENTE_S)
        _reveil.clear()


def demarrer() -> None:
    """Lance les threads de ce processus. Idempotent, sans effet hors du mode « file »."""
    global _lance
    if settings.measurement_worker_mode != "file" or not settings.vision_enabled:
        return
    with _lancement_lock:
        if _lance:
            return
        _lance = True
    nombre = max(1, settings.measure_concurrency)
    for k in range(nombre):
        threading.Thread(target=_boucle, name=f"file-mesures-{k}", daemon=True).start()
    logger.info("File des mesures démarrée : %s analyse(s) à la fois dans ce processus", nombre)
