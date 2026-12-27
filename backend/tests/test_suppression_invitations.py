"""
U-1 : la suppression d'un compte avec des invitations de mesure (client qui a
accepte, tailleur qui en a envoye) doit reussir sur PostgreSQL. SQLite ne le voit
pas par defaut (cles etrangeres ignorees) : le test active PRAGMA foreign_keys=ON.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_suppression_invitations
"""

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-suppr-inv-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["PROTECTED_DIR"] = f"{_TMP}/protected"
os.environ["DATASET_DIR"] = f"{_TMP}/dataset"
os.environ["AVATAR_OUTPUT_DIR"] = f"{_TMP}/avatars"
os.environ["VISION_ENABLED"] = "false"
os.environ["SURMEZUR_ALLOW_LOCALHOST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import event  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.base import SessionLocal, engine  # noqa: E402


@event.listens_for(engine, "connect")
def _fk_on(dbapi_conn, _rec):  # noqa: ANN001
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


engine.dispose()  # les connexions deja ouvertes n'ont pas le PRAGMA

from app.main import app  # noqa: E402,F401
from app.models import ClientProfile, Measurement, TailorProfile, User  # noqa: E402
from app.models.tailor_tools import MeasureInvite, TailorClient, TailorClientMeasurement  # noqa: E402
from app.services.user_deletion import delete_user_cascade  # noqa: E402

FAILS: list[str] = []


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def monde(n=1):
    """Un tailleur, une fiche, une cliente qui a accepte, une invitation en attente."""
    with SessionLocal() as db:
        t = User(role="tailor", phone=f"+23760000051{n}", full_name="Tailleur", password_hash=hash_password("x"))
        c = User(role="client", phone=f"+23760000052{n}", full_name="Cliente", password_hash=hash_password("x"))
        db.add_all([t, c])
        db.flush()
        tp = TailorProfile(user_id=t.id, tailor_type="individual", shop_name="Atelier", city="Douala")
        cp = ClientProfile(user_id=c.id)
        db.add_all([tp, cp])
        db.flush()
        f1, f2 = TailorClient(tailor_id=tp.id, full_name="Fiche partagee"), TailorClient(tailor_id=tp.id, full_name="Fiche en attente")
        m = Measurement(client_id=cp.id, source="ai", version=1, height_cm=170, weight_kg=65, gender="female", data={"chest": 90.0})
        db.add_all([f1, f2, m])
        db.flush()
        now = datetime.now(timezone.utc)
        acceptee = MeasureInvite(
            tailor_id=tp.id, tailor_client_id=f1.id, token_hash=f"a{n}" * 32, expires_at=now + timedelta(days=5),
            accepted_at=now, accepted_by_user_id=c.id, shared_measurement_id=m.id, confirmed_at=now,
        )
        attente = MeasureInvite(tailor_id=tp.id, tailor_client_id=f2.id, token_hash=f"b{n}" * 32, expires_at=now + timedelta(days=5))
        db.add_all([acceptee, attente])
        db.add(
            TailorClientMeasurement(
                tailor_client_id=f1.id, measurement_id=m.id, data={"chest": 90.0}, source="invitation", note="partagee"
            )
        )
        db.add(TailorClientMeasurement(tailor_client_id=f1.id, data={"waist": 70.0}, source="tailor"))
        f1.linked_user_id = c.id
        db.commit()
        return dict(t=t.id, c=c.id, f1=f1.id)


def reste(db, f1):
    return db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == f1).all()


with SessionLocal() as db:
    pk = db.execute(__import__("sqlalchemy").text("PRAGMA foreign_keys")).scalar()
check(pk == 1, "cles etrangeres actives dans ce test (comme sur PostgreSQL)")

print("\n== Une cliente qui a accepte supprime son compte")
w = monde()
with SessionLocal() as db:
    delete_user_cascade(db, db.get(User, w["c"]))
    db.commit()
with SessionLocal() as db:
    check(db.get(User, w["c"]) is None, "le compte de la cliente a disparu (sans erreur de cle etrangere)")
    lignes = reste(db, w["f1"])
    check(all(x.source != "invitation" for x in lignes), "la mesure partagee quitte le carnet du tailleur")
    check(len(lignes) == 1 and lignes[0].source == "tailor", "les mesures prises par le tailleur lui-meme restent")
    check(db.query(MeasureInvite).filter(MeasureInvite.accepted_by_user_id == w["c"]).count() == 0, "plus d'invitation rattachee a la cliente")
    check(db.query(MeasureInvite).count() == 1, "l'invitation encore en attente du tailleur est conservee")
    check(db.get(TailorClient, w["f1"]).linked_user_id is None, "la fiche n'est plus liee a ce compte")
    check(db.get(User, w["t"]) is not None, "le tailleur est intact")

print("\n== Un tailleur supprime son compte")
with SessionLocal() as db:
    delete_user_cascade(db, db.get(User, w["t"]))
    db.commit()
with SessionLocal() as db:
    check(db.get(User, w["t"]) is None, "le compte du tailleur a disparu (invitations comprises)")
    check(db.query(MeasureInvite).count() == 0, "ses invitations ont disparu")
    check(db.query(TailorClient).count() == 0 and db.query(TailorClientMeasurement).count() == 0, "son carnet a disparu")

print("\n== Un tailleur supprime son compte alors qu'une cliente a accepte")
w = monde(2)
with SessionLocal() as db:
    delete_user_cascade(db, db.get(User, w["t"]))
    db.commit()
with SessionLocal() as db:
    check(db.get(User, w["t"]) is None, "le tailleur est supprime meme si une cliente avait accepte")
    check(db.get(User, w["c"]) is not None, "la cliente et ses mesures restent")
    check(db.query(Measurement).count() == 1, "la mesure de la cliente est intacte")
    check(db.query(MeasureInvite).count() == 0, "aucune invitation orpheline")

print()
if FAILS:
    print(f"{len(FAILS)} ECHEC(S)")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("Tout est vert.")
