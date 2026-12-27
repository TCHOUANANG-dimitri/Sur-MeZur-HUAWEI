"""
Durees de conservation (decision 10) : photos de mesure 90 jours, journaux 30 jours.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_conservation

Base SQLite jetable, dossiers jetables, images synthetiques (aucune personne).
"""

import io
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-conservation-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["PROTECTED_DIR"] = f"{_TMP}/protected"
os.environ["DATASET_DIR"] = f"{_TMP}/dataset"
os.environ["AVATAR_OUTPUT_DIR"] = f"{_TMP}/avatars"
os.environ["VISION_ENABLED"] = "false"
os.environ["SURMEZUR_ALLOW_LOCALHOST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.base import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402,F401  (cree le schema)
from app.models import Measurement, MeasurementSession, TailorClient, TailorProfile, User  # noqa: E402
from app.models.admin import AdminSession, AuditLog, LoginEvent  # noqa: E402
from app.models.measurements import MeasurementDataset  # noqa: E402
from app.services.retention import appliquer_conservation  # noqa: E402

FAILS: list[str] = []
NOW = datetime.now(timezone.utc)


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 24), (90, 60, 160)).save(buf, "JPEG")
    return buf.getvalue()


def private_file(folder: str, name: str, age_days: int) -> str:
    path = Path(settings.protected_dir) / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(jpeg())
    stamp = time.time() - age_days * 86400
    os.utime(path, (stamp, stamp))
    return f"protected://{folder}/{name}"


def exists(url: str) -> bool:
    folder, name = url[len("protected://"):].split("/", 1)
    return (Path(settings.protected_dir) / folder / name).is_file()


def run_script(*args: str):
    backend = Path(__file__).resolve().parents[1]
    return subprocess.run([sys.executable, "-m", "scripts.purger_conservation", *args], capture_output=True, text=True,
                          encoding="utf-8", cwd=str(backend), env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def main() -> None:
    with SessionLocal() as db:
        user = User(role="tailor", phone="+237699000999", full_name="Essai", password_hash="x")
        db.add(user)
        db.flush()
        tp = TailorProfile(user_id=user.id, tailor_type="independent", shop_name="Atelier")
        db.add(tp)
        db.flush()
        carnet = TailorClient(tailor_id=tp.id, full_name="Cliente du carnet")
        db.add(carnet)
        db.flush()
        m = Measurement(client_id=None, tailor_client_id=carnet.id, source="ai", height_cm=170, data={"chest": 90.0})
        db.add(m)
        db.flush()

        u_old_f, u_old_s = private_file("measurement_photos", "vieux-f.jpg", 100), private_file("measurement_photos", "vieux-s.jpg", 100)
        u_new_f, u_new_s = private_file("measurement_photos", "recent-f.jpg", 10), private_file("measurement_photos", "recent-s.jpg", 10)
        u_car_f = private_file("tailor_measurements", "carnet-f.jpg", 95)
        u_ds_ok = private_file("measurement_photos", "jeu-consenti.jpg", 120)
        u_ds_no = private_file("measurement_photos", "jeu-sans-accord.jpg", 120)
        u_orphan_old = private_file("measurement_photos", "orphelin-vieux.jpg", 200)
        u_orphan_new = private_file("measurement_photos", "orphelin-recent.jpg", 3)
        u_debug_old = private_file("debug", "essai-vieux.jpg", 9)
        u_debug_new = private_file("debug", "essai-recent.jpg", 1)
        u_dispute = private_file("disputes", "litige-vieux.jpg", 300)

        old = MeasurementSession(client_id=None, status="ready", front_photo_url=u_old_f, side_photo_url=u_old_s,
                                 measurement_id=m.id, created_at=NOW - timedelta(days=100))
        new = MeasurementSession(client_id=None, status="ready", front_photo_url=u_new_f, side_photo_url=u_new_s,
                                 created_at=NOW - timedelta(days=10))
        car = MeasurementSession(client_id=None, tailor_client_id=carnet.id, status="ready", front_photo_url=u_car_f,
                                 created_at=NOW - timedelta(days=95))
        ds_ok = MeasurementDataset(front_photo_url=u_ds_ok, consent=True, usable_for_training=True, created_at=NOW - timedelta(days=120))
        ds_no = MeasurementDataset(front_photo_url=u_ds_no, consent=False, usable_for_training=False, created_at=NOW - timedelta(days=120))
        db.add_all([old, new, car, ds_ok, ds_no])
        db.add_all([
            LoginEvent(user_id=user.id, ip="41.0.0.1", created_at=NOW - timedelta(days=45)),
            LoginEvent(user_id=user.id, ip="41.0.0.2", created_at=NOW - timedelta(days=5)),
            AuditLog(action="x.vieux", ip="41.0.0.3", created_at=NOW - timedelta(days=45)),
            AuditLog(action="x.recent", ip="41.0.0.4", created_at=NOW - timedelta(days=2)),
        ])
        db.commit()
        ids = {"old": old.id, "new": new.id, "car": car.id, "m": m.id, "ds_ok": ds_ok.id, "ds_no": ds_no.id, "user": user.id}
        sess_old = db.query(AdminSession).count()

    print("== Simulation : rien n'est efface")
    run = run_script()
    check(run.returncode == 0 and "SIMULATION" in run.stdout, f"simulation sans erreur ({run.stderr[-200:]})")
    check(all(exists(u) for u in (u_old_f, u_old_s, u_new_f, u_car_f, u_ds_ok, u_ds_no, u_orphan_old, u_debug_old, u_dispute)),
          "tous les fichiers sont encore la")
    with SessionLocal() as db:
        check(db.get(MeasurementSession, ids["old"]).front_photo_url == u_old_f, "adresses intactes")
        check(db.query(LoginEvent).count() == 2 and db.query(AuditLog).filter(AuditLog.ip.isnot(None)).count() == 2, "journaux intacts")
    check("sessions de mesure avec photos de plus de 90 jours : 2" in run.stdout, f"compte annonce : sessions ({run.stdout.splitlines()[1:3]})")
    check("fichiers prives orphelins : 2" in run.stdout, "compte annonce : orphelins (vieux orphelin + debug)")

    print("== Application")
    run = run_script("--appliquer")
    check(run.returncode == 0 and "APPLIQUE" in run.stdout, f"application sans erreur ({run.stderr[-200:]})")
    check(not any(exists(u) for u in (u_old_f, u_old_s, u_car_f, u_ds_no, u_orphan_old, u_debug_old)), "photos de plus de 90 jours, orphelins et debug > 7 jours : supprimes")
    check(all(exists(u) for u in (u_new_f, u_new_s, u_orphan_new, u_debug_new)), "photos recentes gardees")
    check(exists(u_ds_ok), "photo consentie pour l'entrainement gardee")
    check(exists(u_dispute), "photos de litige hors perimetre : gardees")
    with SessionLocal() as db:
        o = db.get(MeasurementSession, ids["old"])
        check(o.front_photo_url is None and o.side_photo_url is None, "adresses effacees en base")
        check(o.measurement_id == ids["m"] and db.get(Measurement, ids["m"]).data == {"chest": 90.0}, "la mesure et son lien restent")
        check(db.get(MeasurementSession, ids["car"]).front_photo_url is None, "photos du carnet tailleur supprimees aussi")
        check(db.get(MeasurementSession, ids["new"]).front_photo_url == u_new_f, "session recente intacte")
        check(db.get(MeasurementDataset, ids["ds_ok"]).front_photo_url == u_ds_ok, "echantillon consenti intact")
        check(db.get(MeasurementDataset, ids["ds_no"]).front_photo_url is None, "echantillon sans accord purge")
        ips = {(a.action, a.ip) for a in db.query(AuditLog)}
        check(("x.vieux", None) in ips and ("x.recent", "41.0.0.4") in ips, "IP du journal d'audit effacee apres 30 jours seulement")
        check(db.query(LoginEvent).count() == 1, "connexions de plus de 30 jours supprimees")
        trace = db.query(AuditLog).filter(AuditLog.action == "conservation.purge").first()
        check(trace is not None and "41.0" not in f"{trace.summary} {trace.details}" and trace.ip is None, "trace sans donnee personnelle")

    print("== Rejouer ne change rien")
    run = run_script("--appliquer")
    check(run.returncode == 0 and "sessions de mesure avec photos de plus de 90 jours : 0" in run.stdout, "deuxieme passage : rien a faire")

    print("== Option explicite pour l'entrainement")
    run = run_script("--appliquer", "--inclure-entrainement")
    check(not exists(u_ds_ok), "avec --inclure-entrainement l'echantillon consenti est purge")

    print("== Un fichier qui resiste n'est pas annonce comme supprime")
    with SessionLocal() as db:
        url = private_file("measurement_photos", "tetu.jpg", 100)
        s = MeasurementSession(client_id=None, status="failed", front_photo_url=url, created_at=NOW - timedelta(days=100))
        db.add(s)
        db.commit()
        sid = s.id
    real_remove = os.remove

    def refuse(path, *a, **k):
        raise PermissionError("verrouille")

    os.remove = refuse
    try:
        with SessionLocal() as db:
            report = appliquer_conservation(db, apply=True)
    finally:
        os.remove = real_remove
    with SessionLocal() as db:
        check(report.files_failed >= 1 and db.get(MeasurementSession, sid).front_photo_url == url, "echec compte, adresse gardee pour reessayer")

    print("== Duree minimale")
    run = run_script("--photos-jours", "1")
    check(run.returncode == 2, "refuse une duree sous 7 jours")

    print()
    if FAILS:
        print(f"ECHECS : {len(FAILS)}")
        for f in FAILS:
            print("  - " + f)
        raise SystemExit(1)
    print("ECHECS : aucun")


if __name__ == "__main__":
    main()
