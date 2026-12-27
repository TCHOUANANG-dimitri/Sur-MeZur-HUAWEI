"""
Tests du branchement de la chaine de mesure 21/27 (services/chaine_v4.py, services/mesures_v4/).
Corps SYNTHETIQUES seulement (aucune photo de personne). Aucune base en ligne : SQLite jetable.

Reglage, enregistrement, serialisation (le calcul de vision est remplace par un faux).

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_chaine_v4
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-chaine-v4-test-", dir=os.environ.get("SMZ_TMP_TESTS") or None)
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["PROTECTED_DIR"] = f"{_TMP}/protected"
os.environ["DATASET_DIR"] = f"{_TMP}/dataset"
os.environ["AVATAR_OUTPUT_DIR"] = f"{_TMP}/avatars"
os.environ.setdefault("VISION_ENABLED", "false")
os.environ["SURMEZUR_ALLOW_LOCALHOST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from types import SimpleNamespace  # noqa: E402

from app.api.v1 import measurements as M  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.base import Base, SessionLocal, engine  # noqa: E402
from app.models import ClientProfile, Measurement, User  # noqa: E402
from app.models.enums import JobStatus, MeasurementSource  # noqa: E402
from app.models.measurements import MeasurementSession as S  # noqa: E402
from app.services import chaine_v4  # noqa: E402
from app.services import platform_settings as PS  # noqa: E402

FAILS: list[str] = []
Base.metadata.create_all(bind=engine)


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def regler(valeur: str) -> None:
    with SessionLocal() as db:
        PS.set_setting(db, "mesures_v4", valeur, None)
        PS.set_setting(db, "mesures_methode", "chaine", None)
        db.commit()
    PS.invalidate()


with SessionLocal() as _db:
    _u = User(phone="+237600000009", full_name="Test", password_hash=hash_password("x"), role="client")
    _db.add(_u)
    _db.flush()
    _p = ClientProfile(user_id=_u.id)
    _db.add(_p)
    _db.commit()
    USER_ID, PROFIL_ID = _u.id, _p.id

DATA_V1 = {
    "neck": 36.0, "chest": 90.0, "waist": 75.0, "hips": 98.0, "biceps": 30.0, "thigh": 55.0,
    "wrist": 17.0, "ankle": 23.0, "shoulder": 41.0, "sleeve_length": 62.0,
    "inseam": 78.0, "back_length": 44.0,
}
RESULTAT = (dict(DATA_V1), {"chest": 0.8}, {"stature_m": 1.7}, MeasurementSource.ai)
PLAN_FAUX = {"version": 1, "sexe": "female", "mesures": [], "vues": {}, "groupes": {}}
V4_FAUX = {"data": {"tour_poitrine": 90.0, "tour_cou": 33.0, "longueur_haut": {"genou": 90.0}, "carrure_dos": None},
           "plan": PLAN_FAUX, "non_fiables": {"carrure_dos": "photo de dos requise"}, "vues": ["face", "profil"],
           "duree_s": 12.3, "pic_memoire_mo": 2100.0}


def nouvelle_session() -> str:
    with SessionLocal() as db:
        s = S(client_id=PROFIL_ID, status=JobStatus.processing, height_cm=170, weight_kg=70, gender="female",
              front_photo_url="F.jpg", side_photo_url="P.jpg")
        db.add(s)
        db.commit()
        return s.id


def mesure_de(session_id: str) -> Measurement:
    with SessionLocal() as db:
        s = db.get(S, session_id)
        m = db.get(Measurement, s.measurement_id)
        db.expunge(m)
        return m


appels = []
M._measure = lambda photos: RESULTAT
M._photo_path = lambda url: url
chaine_v4.analyser = lambda *a, **k: (appels.append(a) or V4_FAUX)

print("1. Reglage et enregistrement")
regler("off")
check(chaine_v4.mode() == "off", "le reglage vaut « off » au depart")
sid = nouvelle_session()
M._run_measurement_job(sid)
m = mesure_de(sid)
check(appels == [], "reglage eteint : la chaine 21/27 n'est pas appelee")
check(len(m.data) == 12 and m.data == DATA_V1, "reglage eteint : les 12 anciennes cles sont enregistrees telles quelles")
check(m.data_v4 is None and m.plan_v4 is None and m.comparaison_v4 is None, "reglage eteint : aucun champ v4")

regler("comparaison")
sid = nouvelle_session()
M._run_measurement_job(sid)
m = mesure_de(sid)
check(len(appels) == 1, "comparaison : la chaine est appelee une fois")
check(m.data == DATA_V1, "comparaison : l'ancien calcul reste enregistre, identique")
check(m.data_v4 == V4_FAUX["data"] and m.plan_v4 == PLAN_FAUX, "comparaison : 21/27 et plan gardes en base")
paires = {p["ancienne"]: p for p in m.comparaison_v4["paires"]}
check(paires["chest"]["meme_definition"] and paires["chest"]["ecart"] == 0.0, "ecart poitrine nul, definition identique")
check(not paires["neck"]["meme_definition"] and paires["neck"]["ecart"] == -3.0, "tour de cou : ecart garde mais definition changee")
check(not paires["inseam"]["meme_definition"] and paires["inseam"]["nouvelle"] is None, "entrejambe : aucun equivalent")
check(m.comparaison_v4["duree_s"] == 12.3 and m.comparaison_v4["pic_memoire_mo"] == 2100.0, "duree et memoire gardees")

client = SimpleNamespace(is_guest=False)
invite = SimpleNamespace(is_guest=True)
out = M._serialize_for(client, m)
check(out.data_v4 is None and out.silhouette is None, "comparaison : rien n'est montre au client")
check("comparaison_v4" not in out.model_dump(), "les ecarts ne sortent jamais par l'API client")

regler("actif")
out = M._serialize_for(client, m)
check(out.data_v4 == V4_FAUX["data"] and out.silhouette == PLAN_FAUX, "actif : 21/27 et silhouette montres au client")
check(out.data == DATA_V1, "actif : les 12 anciennes cles sont toujours servies")
out = M._serialize_for(invite, m)
check(out.data_v4 is None and out.silhouette is None, "actif : jamais pour un compte invite")

print("2. Pannes de la chaine 21/27")
regler("comparaison")


def en_panne(*a, **k):
    raise RuntimeError("panne simulee")


chaine_v4.analyser = en_panne
sid = nouvelle_session()
M._run_measurement_job(sid)
m = mesure_de(sid)
check(m.data == DATA_V1 and m.data_v4 is None, "panne : la mesure reussie est enregistree sans champs v4")
chaine_v4.analyser = lambda *a, **k: None
sid = nouvelle_session()
M._run_measurement_job(sid)
check(mesure_de(sid).data_v4 is None, "aucune personne sur la photo de face : pas de champs v4, pas d'erreur")
regler("off")

print()
print("ECHECS :", FAILS if FAILS else "aucun")
sys.exit(1 if FAILS else 0)
