"""
Tests de la file des analyses, du contrôle des photos et de la surveillance.
Le calcul de vision est remplacé par un faux : on teste l'organisation, pas les mesures.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_fiabilite
"""

import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

_TMP = tempfile.mkdtemp(prefix="smz-fiabilite-test-")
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
from app.db.base import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ClientProfile, Measurement, User  # noqa: E402
from app.models.enums import JobStatus, MeasurementSource  # noqa: E402
from app.models.measurements import MeasurementSession as S  # noqa: E402
from app.services import measure_queue as Q  # noqa: E402
from app.services.vision import controle_photo as C  # noqa: E402
from scripts import surveillance as V  # noqa: E402

client = TestClient(app)
FAILS: list[str] = []


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


RESULTAT = ({"chest": 90.0}, {"chest": 0.8}, {"stature_m": 1.7}, MeasurementSource.ai)
with SessionLocal() as _db:
    _u = User(phone="+237600000001", full_name="Test", password_hash=hash_password("x"), role="client")
    _db.add(_u)
    _db.flush()
    _p = ClientProfile(user_id=_u.id)
    _db.add(_p)
    _db.commit()
    USER_ID, PROFIL_ID = _u.id, _p.id


def nouvelle(age_min=0, prise_min=None, essais=0, statut=JobStatus.processing, photo="protected://x/f.jpg"):
    maintenant = datetime.now(timezone.utc)
    with SessionLocal() as db:
        s = S(client_id=PROFIL_ID, status=statut, height_cm=170, weight_kg=70, gender="male",
              front_photo_url=photo, side_photo_url=photo, started_at=maintenant - timedelta(minutes=age_min),
              analyse_essais=essais,
              analyse_prise_le=None if prise_min is None else maintenant - timedelta(minutes=prise_min))
        db.add(s)
        db.commit()
        return s.id


def lire(i):
    with SessionLocal() as db:
        s = db.get(S, i)
        db.expunge(s)
        return s


def vider():
    with SessionLocal() as db:
        db.query(S).delete()
        db.query(Measurement).delete()
        db.commit()


print("Prise des sessions")
vider()
a, b = nouvelle(age_min=2), nouvelle(age_min=1)
p1, p2, p3 = Q.prendre_session(), Q.prendre_session(), Q.prendre_session()
check(p1 and p1[0] == a, "la plus ancienne session est prise d'abord")
check(p2 and p2[0] == b, "la suivante ensuite")
check(p3 is None, "une session prise n'est pas reprise tout de suite")
check(lire(a).analyse_essais == 1, "l'essai est compté")

vider()
sans_photo = nouvelle(photo=None)
check(Q.prendre_session() is None, "une session sans photo n'est pas prise")

vider()
for _ in range(10):
    nouvelle()
gagnes, verrou = [], threading.Lock()


def preneur():
    while True:
        try:
            r = Q.prendre_session()
        except Exception:   # SQLite : base verrouillée par un autre thread
            time.sleep(0.02)
            continue
        if r is None:
            return
        with verrou:
            gagnes.append(r[0])


fils = [threading.Thread(target=preneur) for _ in range(6)]
[f.start() for f in fils]
[f.join() for f in fils]
check(len(gagnes) == 10 and len(set(gagnes)) == 10, f"6 preneurs, 10 sessions : aucune prise deux fois ({len(gagnes)} prises)")

print("Reprise après un redémarrage")
vider()
perdue = nouvelle(age_min=20, prise_min=10, essais=1)
recente = nouvelle(age_min=1, prise_min=1, essais=1)
pris = Q.prendre_session()
check(pris and pris[0] == perdue, "une analyse interrompue depuis 10 min est reprise")
check(Q.prendre_session() is None, "une analyse prise il y a 1 min n'est pas reprise")
check(lire(recente).analyse_essais == 1, "elle n'est pas comptée deux fois")

print("Calcul et résultat")
ouvertes = []
vider()
ok_id = nouvelle()


def faux_calcul(photos):
    ouvertes.append(engine.pool.checkedout())
    return RESULTAT


M._measure = faux_calcul
check(Q.traiter_une() is True, "une session est traitée")
s = lire(ok_id)
check(s.status == JobStatus.ready and s.measurement_id, "la session est prête, avec sa mesure")
check(ouvertes == [0], f"aucune connexion à la base n'est gardée pendant le calcul ({ouvertes})")
check(Q.traiter_une() is False, "la file est vide ensuite")

vider()
ecartee = nouvelle()
pris = Q.prendre_session()
with SessionLocal() as db:
    db.get(S, ecartee).analyse_jeton = "autre"
    db.commit()
M._run_measurement_job(ecartee, jeton=pris[1])
s = lire(ecartee)
check(s.status == JobStatus.processing and not s.measurement_id, "le résultat d'une analyse dépassée est écarté")

vider()
sans_jeton = nouvelle()
M._run_measurement_job(sans_jeton)
check(lire(sans_jeton).status == JobStatus.ready, "sans file (modes inline et cron), le calcul fonctionne comme avant")

vider()
echec = nouvelle()


def calcul_refuse(photos):
    raise M.MeasurementFailed("Photos à reprendre")


M._measure = calcul_refuse
Q.traiter_une()
s = lire(echec)
check(s.status == JobStatus.failed and s.error_message == "Photos à reprendre", "l'échec attendu garde son message")

vider()
plante = nouvelle()


def calcul_plante(photos):
    raise RuntimeError("boum")


M._measure = calcul_plante
Q.traiter_une()
s = lire(plante)
check(s.status == JobStatus.failed and "boum" not in (s.error_message or ""), "une erreur technique n'est pas montrée au client")

print("Abandon")
M._measure = faux_calcul
vider()
vu = []
M._measure = lambda p: vu.append(1) or RESULTAT
poison = nouvelle(age_min=30, prise_min=10, essais=settings.measure_max_attempts)
Q.traiter_une()
s = lire(poison)
check(s.status == JobStatus.failed and not vu, f"après {settings.measure_max_attempts} analyses interrompues, la session échoue sans nouveau calcul")
vider()
vieille = nouvelle(age_min=200)
Q.traiter_une()
check(lire(vieille).status == JobStatus.failed and not vu, "une session de plus de 2 h est abandonnée, pas calculée")

print("Limite d'analyses simultanées")
vider()
for _ in range(6):
    nouvelle()
courant, maximum = [0], [0]


def calcul_lent(photos):
    with verrou:
        courant[0] += 1
        maximum[0] = max(maximum[0], courant[0])
    time.sleep(0.15)
    with verrou:
        courant[0] -= 1
    return RESULTAT


M._measure = calcul_lent
settings.measurement_worker_mode, settings.vision_enabled = "file", True
Q.demarrer()
Q.demarrer()
limite = time.time() + 30
while time.time() < limite:
    with SessionLocal() as db:
        if not db.query(S).filter(S.status == JobStatus.processing).count():
            break
    time.sleep(0.2)
settings.vision_enabled = False
with SessionLocal() as db:
    restantes = db.query(S).filter(S.status == JobStatus.processing).count()
check(restantes == 0, "les threads de la file vident 6 sessions")
check(maximum[0] == settings.measure_concurrency, f"jamais plus de {settings.measure_concurrency} analyse à la fois dans le processus ({maximum[0]})")
settings.measurement_worker_mode = "inline"

# Les threads de la file restent actifs jusqu'à la fin du test : on les met au repos.
Q.traiter_une = lambda: False

print("Contrôle des photos")


def pose(nez=1.0, pied=1.0, bas=1500, tete=300, epaules=0.7, h=1600):
    L = [SimpleNamespace(x=600, y=tete, visibility=1.0) for _ in range(33)]
    L[0].visibility = nez
    for k in (27, 28, 29, 30, 31, 32):
        L[k] = SimpleNamespace(x=600, y=bas, visibility=pied)
    for k in (23, 24):
        L[k] = SimpleNamespace(x=600, y=tete + 500, visibility=1.0)
    L[11] = SimpleNamespace(x=600 + epaules * 250, y=tete + 100, visibility=1.0)
    L[12] = SimpleNamespace(x=600 - epaules * 250, y=tete + 100, visibility=1.0)
    return SimpleNamespace(landmarks=L, image_height=h, image_width=1200)


check(C.juger(pose(), "face") is None, "une bonne photo de face passe")
check(C.juger(pose(epaules=0.1), "profil") is None, "une bonne photo de profil passe")
check("personne entière" in C.juger(None, "face"), "personne sur la photo : refus")
check("tête" in C.juger(pose(nez=0.2), "face"), "tête non visible : refus")
check("pieds" in C.juger(pose(pied=0.2), "profil"), "pieds non visibles : refus")
check("pieds" in C.juger(pose(bas=1700), "face"), "pieds sous le bord de l'image : refus")
check("trop loin" in C.juger(pose(bas=600), "face"), "personne trop loin : refus")
check("de profil" in C.juger(pose(epaules=0.1), "face"), "photo de profil envoyée comme photo de face : refus")
check("de face" in C.juger(pose(epaules=0.7), "profil"), "photo de face envoyée comme photo de profil : refus")

settings.vision_enabled = True
_extract, _dispo = C.pose_mod.extract_pose, C.pose_mod.is_available
C.pose_mod.is_available = lambda: True


def extract_plante(*a, **k):
    raise RuntimeError("boum")


C.pose_mod.extract_pose = extract_plante
check(C.verifier(__file__, "face") is None, "si le contrôle plante, la photo passe")
[C._places.acquire() for _ in range(2)]
appels = []
C.pose_mod.extract_pose = lambda *a, **k: appels.append(1)
check(C.verifier(__file__, "face") is None and not appels, "si le serveur est chargé, la photo passe sans attendre")
C._places.release()
C._places.release()
settings.photo_precheck_enabled = False
check(C.verifier(__file__, "face") is None and not appels, "le contrôle peut être désactivé")
settings.photo_precheck_enabled = True
C.pose_mod.extract_pose, C.pose_mod.is_available = _extract, _dispo
settings.vision_enabled = False

print("Route d'envoi des photos")
vider()
JETON = create_access_token(USER_ID, "client")
ENTETES = {"Authorization": f"Bearer {JETON}"}
import io  # noqa: E402

from PIL import Image  # noqa: E402

_tampon = io.BytesIO()
Image.new("RGB", (32, 48), (200, 190, 180)).save(_tampon, "PNG")
PNG = _tampon.getvalue()  # le serveur réécrit les images : il en faut une vraie
FICHIERS = lambda: {"front": ("f.png", PNG, "image/png"), "side": ("s.png", PNG, "image/png")}  # noqa: E731
M.verifier_photo = lambda chemin, vue: "Vos pieds ne sont pas dans le cadre" if vue == "profil" else None
r = client.post("/api/measurements/session", json={"height_cm": 170, "weight_kg": 70, "gender": "male"}, headers=ENTETES)
check(r.status_code == 200, f"création de la session ({r.status_code})")
sid = r.json().get("id")
r = client.post(f"/api/measurements/session/{sid}/photos", files=FICHIERS(), headers=ENTETES)
check(r.status_code == 422 and "pieds" in r.json().get("detail", ""), f"une mauvaise photo est refusée tout de suite ({r.status_code})")
s = lire(sid)
check(s.front_photo_url is None and s.side_photo_url is None, "elle n'entre pas dans la file")
check(not [f for f in Path(settings.protected_dir).rglob("*") if f.is_file()], "ses fichiers sont effacés")

M.verifier_photo = lambda chemin, vue: None
M._measure = lambda p: RESULTAT
r = client.post(f"/api/measurements/session/{sid}/photos", files=FICHIERS(), headers=ENTETES)
check(r.status_code == 200, f"mode inline : la bonne photo est acceptée ({r.status_code})")
check(lire(sid).status == JobStatus.ready, "mode inline : l'analyse tourne comme avant")

settings.measurement_worker_mode = "file"
r = client.post("/api/measurements/session", json={"height_cm": 170, "weight_kg": 70, "gender": "male"}, headers=ENTETES)
sid = r.json()["id"]
with SessionLocal() as db:
    x = db.get(S, sid)
    x.analyse_essais, x.analyse_jeton = 2, "ancien"
    db.commit()
r = client.post(f"/api/measurements/session/{sid}/photos", files=FICHIERS(), headers=ENTETES)
s = lire(sid)
check(r.status_code == 200 and s.status == JobStatus.processing and s.front_photo_url, "mode file : la session attend dans la file")
check(s.analyse_essais == 0 and s.analyse_jeton is None, "reprendre ses photos remet les essais à zéro")
settings.measurement_worker_mode = "inline"

print("Santé")
check(client.get("/api/health").status_code == 200, "/api/health répond")
r = client.get("/api/health/base")
check(r.status_code == 200 and r.json() == {"status": "ok"}, "/api/health/base répond, sans rien de sensible")

print("Surveillance")
vider()
nouvelle(age_min=30)
pb = V.controler_base()
check("bloquees" in pb, "une analyse bloquée est signalée")
vider()
fin = datetime.now(timezone.utc)
with SessionLocal() as db:
    for k in range(10):
        db.add(S(client_id=PROFIL_ID, status=JobStatus.failed if k < 6 else JobStatus.ready, finished_at=fin))
    db.commit()
check("echecs" in V.controler_base(), "6 échecs sur 10 sont signalés")
vider()
with SessionLocal() as db:
    for k in range(10):
        db.add(S(client_id=PROFIL_ID, status=JobStatus.failed if k < 3 else JobStatus.ready, finished_at=fin))
    db.commit()
check(V.controler_base() == {}, "3 échecs sur 10 ne le sont pas")

etat = Path(_TMP) / "etat.json"
envoyes = []
V.envoyer = lambda t, u: envoyes.append(t) or True
V.tourner({"api": "l'API ne répond pas"}, etat, None, 1000.0)
check(len(envoyes) == 1 and "API" in envoyes[0], "un nouveau problème envoie une alerte")
V.tourner({"api": "l'API ne répond pas"}, etat, None, 1300.0)
check(len(envoyes) == 1, "pas de nouvelle alerte 5 minutes après")
V.tourner({"api": "l'API ne répond pas"}, etat, None, 1000.0 + V.RAPPEL)
check(len(envoyes) == 2 and "toujours" in envoyes[1], "rappel au bout de 6 h")
V.tourner({}, etat, None, 1000.0 + V.RAPPEL + 300)
check(len(envoyes) == 3 and "résolu" in envoyes[2], "la résolution est signalée")
check(json.loads(etat.read_text(encoding="utf-8")) == {}, "l'état est vidé")

print()
print("ÉCHECS :", FAILS if FAILS else "aucun")
sys.exit(1 if FAILS else 0)
