"""
Mesure indisponible : en panne du service, la session reste dans la file avec ses
photos, le client est prevenu une fois, puis une seconde fois quand la mesure est
prete ; une panne trop longue finit en echec clair. Le calcul est remplace par un faux.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_mesure_attente
"""

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-attente-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["PROTECTED_DIR"] = f"{_TMP}/protected"
os.environ["DATASET_DIR"] = f"{_TMP}/dataset"
os.environ["AVATAR_OUTPUT_DIR"] = f"{_TMP}/avatars"
os.environ["VISION_ENABLED"] = "false"
os.environ["SURMEZUR_ALLOW_LOCALHOST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.api.v1 import measurements as M  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.db.base import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ClientProfile, User  # noqa: E402
from app.models.enums import JobStatus, MeasurementSource  # noqa: E402
from app.models.measurements import MeasurementSession as S  # noqa: E402
from app.models.misc import Notification  # noqa: E402
from app.services import measure_queue as Q  # noqa: E402

settings.measurement_worker_mode = "file"
client = TestClient(app)
FAILS: list[str] = []


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


RESULTAT = ({"chest": 90.0}, {"chest": 0.8}, {"stature_m": 1.7}, MeasurementSource.ai)
with SessionLocal() as _db:
    _u = User(phone="+237600000001", full_name="Test", password_hash=hash_password("x"), role="client")
    _o = User(phone="+237600000002", full_name="Autre", password_hash=hash_password("x"), role="client")
    _db.add_all([_u, _o])
    _db.flush()
    _p = ClientProfile(user_id=_u.id)
    _po = ClientProfile(user_id=_o.id)
    _db.add_all([_p, _po])
    _db.commit()
    USER_ID, PROFIL_ID, AUTRE_ID = _u.id, _p.id, _o.id

H = {"Authorization": f"Bearer {create_access_token(USER_ID, 'client')}"}
HA = {"Authorization": f"Bearer {create_access_token(AUTRE_ID, 'client')}"}


def nouvelle(age_min=1):
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        s = S(client_id=PROFIL_ID, status=JobStatus.processing, height_cm=170, weight_kg=70, gender="male",
              front_photo_url="protected://x/f.jpg", side_photo_url="protected://x/s.jpg",
              started_at=now - timedelta(minutes=age_min), analyse_essais=0)
        db.add(s)
        db.commit()
        return s.id


def lire(i):
    with SessionLocal() as db:
        s = db.get(S, i)
        db.expunge(s)
        return s


def notifs(type_):
    with SessionLocal() as db:
        return db.query(Notification).filter(Notification.user_id == USER_ID, Notification.type == type_).count()


def panne(_p):
    raise M.ServiceIndisponible("Le service de mesure est temporairement indisponible.")


def decaler_prise(i, minutes):
    with SessionLocal() as db:
        db.get(S, i).analyse_prise_le = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        db.commit()


print("Panne du service : la session attend, photos gardees")
M._measure = panne
sid = nouvelle()
check(Q.traiter_une(), "la file prend la session")
s = lire(sid)
check(s.status == JobStatus.processing, "la session reste en cours (pas en echec)")
check(s.error_message == M.MESSAGE_ATTENTE_SERVICE, "message d'attente pose pour l'ecran")
check(s.front_photo_url and s.side_photo_url, "les deux photos sont gardees")
check((s.analyse_essais or 0) == 0, "la panne ne compte pas comme un essai rate")
check(notifs("measurement_waiting") == 1, "le client est prevenu qu'il peut partir (une fois)")
check(not Q.traiter_une(), "pas de reprise immediate (pas de boucle serree)")

print("\nLe client voit l'attente ; un autre compte ne voit rien")
r = client.get(f"/api/measurements/session/{sid}", headers=H)
check(r.status_code == 200 and r.json()["status"] == "processing" and r.json()["error_message"] == M.MESSAGE_ATTENTE_SERVICE,
      "GET session : en cours + message d'attente")
check(client.get(f"/api/measurements/session/{sid}", headers=HA).status_code in (403, 404), "autre compte : refuse")
check(client.get(f"/api/measurements/session/{sid}").status_code == 401, "sans compte : refuse")

print("\nService toujours en panne : reprise plus tard, une seule notification")
decaler_prise(sid, 10)
check(Q.traiter_une(), "reprise apres le delai")
check(lire(sid).status == JobStatus.processing and notifs("measurement_waiting") == 1, "toujours en attente, pas de second message")

print("\nLe service revient : mesure calculee, client prevenu")
M._measure = lambda p: RESULTAT
decaler_prise(sid, 10)
check(Q.traiter_une(), "reprise")
s = lire(sid)
check(s.status == JobStatus.ready and s.measurement_id, "mesure prete")
check(s.error_message is None, "message d'attente efface")
check(notifs("measurement_ready") == 1, "notification « mesure prete »")
r = client.get("/api/notifications", headers=H)
check(any(n["type"] == "measurement_ready" for n in r.json()), "visible dans les notifications du client")
check(not any(n["type"] == "measurement_ready" for n in client.get("/api/notifications", headers=HA).json()), "pas chez un autre compte")

print("\nPanne trop longue : echec clair apres 14 jours")
M._measure = panne
vieux = nouvelle(age_min=60 * 24 * 15)
with SessionLocal() as db:
    db.get(S, vieux).error_message = M.MESSAGE_ATTENTE_SERVICE
    db.commit()
check(Q.traiter_une(), "la file prend la vieille session")
check(lire(vieux).status == JobStatus.failed, "abandonnee apres 14 jours d'attente")
recent = nouvelle(age_min=60 * 24 * 3)
with SessionLocal() as db:
    db.get(S, recent).error_message = M.MESSAGE_ATTENTE_SERVICE
    db.commit()
check(Q.traiter_une() and lire(recent).status == JobStatus.processing, "3 jours d'attente : patiente encore")

print("\nUne session ordinaire de plus de 2 h reste abandonnee")
ordinaire = nouvelle(age_min=60 * 3)
check(Q.traiter_une(), "prise")
check(lire(ordinaire).status == JobStatus.failed, "comportement d'avant inchange")

print("\nAutres modes : l'echec reste immediat")
settings.measurement_worker_mode = "inline"
sid2 = nouvelle()
M._run_measurement_job(sid2)
check(lire(sid2).status == JobStatus.failed, "hors mode file : echec (aucune reprise possible)")

print(f"\n{len(FAILS)} echec(s)")
for f_ in FAILS:
    print("  -", f_)
sys.exit(1 if FAILS else 0)
