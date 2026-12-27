"""
Tests du diagnostic des photos (mission DIAGNOSTIC_PHOTOS_2412.md) : controles, textes, routes d'envoi, causes d'un echec,
avertissements, compteur, partage de la lecture. Points et images SYNTHETIQUES, SQLite jetable, aucune base en ligne.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_diagnostic_photos
"""

import io
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-diag-test-", dir=os.environ.get("SMZ_TMP_TESTS") or None)
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["PROTECTED_DIR"] = f"{_TMP}/protected"
os.environ["DATASET_DIR"] = f"{_TMP}/dataset"
os.environ["AVATAR_OUTPUT_DIR"] = f"{_TMP}/avatars"
os.environ["VISION_ENABLED"] = "false"
os.environ["SURMEZUR_ALLOW_LOCALHOST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.api.v1 import measurements as M  # noqa: E402
from app.api.v1.admin_measure import refus_par_code  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.db.base import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ClientProfile, Measurement, TailorProfile, User  # noqa: E402
from app.models.enums import JobStatus, MeasurementSource  # noqa: E402
from app.models.measurements import MeasurementSession as S  # noqa: E402
from app.models.measurements import PhotoRefus  # noqa: E402
from app.models.tailor_tools import TailorClient  # noqa: E402
from app.services import diagnostic_photos as diag  # noqa: E402
from app.services.vision import controle_photo as C  # noqa: E402
from app.services.vision import partage  # noqa: E402
from app.services.vision import pose as P  # noqa: E402

FAILS: list[str] = []
Base.metadata.create_all(bind=engine)


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def pose(face=True, **ecarts):
    """Points d'une personne debout (image 600 x 1000). `ecarts` : point -> (x, y) ou visibilite."""
    xy = np.zeros((33, 2))
    vis = np.ones(33)
    e = 70 if face else 8

    def paire(i, j, y, dx):
        xy[i], xy[j] = (300 + dx, y), (300 - dx, y)

    for k in range(11):
        xy[k] = (300, 100)
    paire(11, 12, 220, e)
    paire(13, 14, 330, e + (30 if face else 0))
    paire(15, 16, 440, e + (60 if face else 0))
    for i in (17, 19, 21):            # mains : sans elles le cadre de la personne irait jusqu'au coin
        paire(i, i + 1, 460, e + (60 if face else 0))
    paire(23, 24, 470, e * .6)
    paire(25, 26, 700, e * .5)
    paire(27, 28, 900, e * .5)
    paire(29, 30, 925, e * .5)
    paire(31, 32, 940, e * .5)
    for nom, v in ecarts.items():
        i = int(nom[1:])
        if isinstance(v, tuple):
            xy[i] = v
        else:
            vis[i] = v
    return P.PoseResult([P.Landmark(float(x), float(y), 0.0, float(v)) for (x, y), v in zip(xy, vis)], 600, 1000)


codes = lambda ps: {p["code"] for p in ps}  # noqa: E731

print("1. Controles sur les points")
check(C.juger_pose(pose(), "face") == [] and C.juger_pose(pose(False), "profil") == [], "bonne pose : rien")
check(C.juger_position(pose(), "face") == [] and C.juger_position(pose(False), "profil") == [], "bonne pose : aucun avertissement")
check(codes(C.juger_pose(None, "face")) == {"personne_absente"} and C.juger_pose(None, "face")[0]["bloquant"],
      "personne absente de face : bloquant")
check(C.juger_pose(None, "profil") == [{"code": "personne_absente", "photo": "profil", "bloquant": True}],
      "personne non vue de profil : la photo est redemandee")
check(codes(C.juger_pose(pose(p27=0.27, p28=0.27, p29=0.27, p30=0.27, p31=0.27, p32=0.27), "profil")) >= {"pieds_coupes"}
      and codes(C.juger_pose(pose(False, p27=0.27, p28=0.27, p29=0.27, p30=0.27, p31=0.27, p32=0.27), "profil")) == {"pieds_coupes"},
      "pieds caches (0,27) : photo redemandee, le calcul n'aurait pas d'echelle")
check(C.juger_pose(pose(p31=(320, 1025), p32=(280, 1025)), "face") == [], "orteils juste sous le bord : la photo passe")
coupe = pose(p0=0.1, p27=0.1, p28=0.1, p29=0.1, p30=0.1, p31=0.1, p32=0.1)
check(codes(C.juger_pose(coupe, "face")) == {"tete_coupee", "pieds_coupes"}, "toutes les raisons a la fois (tete et pieds)")
check(codes(C.juger_pose(pose(False), "face")) == {"vue_face_attendue"}
      and codes(C.juger_pose(pose(), "profil")) == {"vue_profil_attendue"}, "vues echangees")
colles = pose(p15=(372, 440), p16=(228, 440))
check(codes(C.juger_position(colles, "face")) == {"bras_colles"}, "bras colles (face)")
leves = pose(False, p15=(450, 380), p16=(440, 380))
check(codes(C.juger_position(leves, "profil")) == {"bras_ecartes"}, "bras ecartes (profil)")
penche = pose(p11=(430, 220), p12=(290, 220))
check("corps_penche" in codes(C.juger_position(penche, "face")), "corps penche")
incline = pose(p11=(370, 200), p12=(230, 240))
check("telephone_incline" in codes(C.juger_position(incline, "face")), "telephone incline")
check(not any(p["bloquant"] for p in C.juger_position(colles, "face") + C.juger_position(penche, "face")),
      "positions : jamais bloquantes")

print("2. Lumiere et nettete")
rng = np.random.default_rng(0)
net = rng.integers(90, 210, (1000, 600)).astype(np.uint8)
check(C.juger_image(net, pose(), "face") == [], "image nette et claire : rien")
p = C.juger_image((net // 5).astype(np.uint8), pose(), "face")
check("photo_sombre" in codes(p) and not any(x["bloquant"] for x in p if x["code"] == "photo_sombre"),
      "photo sombre : avertissement")
p = C.juger_image(np.zeros((1000, 600), np.uint8), pose(), "face")
check(any(x["code"] == "photo_sombre" and x["bloquant"] for x in p), "photo noire : bloquante")
p = C.juger_image(np.full((1000, 600), 128, np.uint8), pose(), "face")
check(any(x["code"] == "photo_floue" and x["bloquant"] for x in p), "image sans aucun detail : bloquante")
jour = rng.integers(240, 256, (1000, 600)).astype(np.uint8)
jour[90:950, 200:400] = rng.integers(40, 90, (860, 200)).astype(np.uint8)
check("contre_jour" in codes(C.juger_image(jour, pose(), "face")), "contre-jour")
for bas, haut in ((40, 90), (5, 45)):      # peau foncee, vetements sombres, devant le mur clair demande
    mur = rng.integers(140, 205, (1000, 600)).astype(np.uint8)
    mur[90:950, 200:400] = rng.integers(bas, haut, (860, 200)).astype(np.uint8)
    check(not codes(C.juger_image(mur, pose(), "face")) & {"contre_jour", "photo_sombre"},
          f"personne sombre ({bas}-{haut}) devant un mur clair : aucune alerte de lumiere")

print("3. Textes")
for pour, table in (("client", diag.CLIENT), ("tailleur", diag.TAILLEUR)):
    complets = all(diag.habiller([diag.probleme(c, "face", True)], pour)[0]["message"] for c in table)
    check(complets and set(table) == set(diag.CLIENT), f"{pour} : un titre, un message, un conseil par code")
h = diag.habiller([diag.probleme("tenue_ample", "face", False), diag.probleme("pieds_coupes", "profil", True)], "tailleur")
check(h[0]["code"] == "pieds_coupes" and "votre client" in h[0]["message"] and h[0]["photo"] == "profil",
      "bloquants d'abord, version « votre client »")
check(diag.habiller([]) is None and diag.habiller(None) is None, "rien a dire : champ absent")


def jpeg() -> bytes:
    b = io.BytesIO()
    Image.fromarray(rng.integers(0, 255, (400, 300, 3)).astype(np.uint8)).save(b, "JPEG")
    return b.getvalue()


def compte(role: str, phone: str):
    with SessionLocal() as db:
        u = User(phone=phone, full_name="Test", password_hash=hash_password("x"), role=role)
        db.add(u)
        db.flush()
        if role == "client":
            prof = ClientProfile(user_id=u.id)
        else:
            prof = TailorProfile(user_id=u.id, tailor_type="couturier", shop_name="Atelier test")
        db.add(prof)
        db.commit()
        return u.id, prof.id, {"Authorization": "Bearer " + create_access_token(u.id, role)}


_, PROFIL, ENTETE = compte("client", "+237600000021")
_, TAILLEUR, ENTETE_T = compte("tailor", "+237600000022")
http = TestClient(app)

PHOTOS: dict[str, list] = {"face": [], "profil": []}
C.examiner = M.examiner_photo = lambda chemin, vue: list(PHOTOS[vue])
M.lancer_analyse = lambda *a, **k: None
from app.api.v1 import tailor_space as T  # noqa: E402

T.lancer_analyse = lambda *a, **k: None


def session_client() -> str:
    r = http.post("/api/measurements/session", headers=ENTETE,
                  json={"height_cm": 170, "weight_kg": 70, "gender": "female"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def envoyer(url: str, entete: dict):
    return http.post(url, headers=entete, files={"front": ("f.jpg", jpeg(), "image/jpeg"),
                                                  "side": ("p.jpg", jpeg(), "image/jpeg")})


print("4. Envoi des photos")
sid = session_client()
PHOTOS["face"] = [diag.probleme("pieds_coupes", "face", True)]
PHOTOS["profil"] = [diag.probleme("tete_coupee", "profil", True), diag.probleme("corps_penche", "profil", False)]
r = envoyer(f"/api/measurements/session/{sid}/photos", ENTETE)
corps = r.json()
check(r.status_code == 422 and isinstance(corps["detail"], str) and corps["detail"], "422 : detail reste une chaine")
check({(p["code"], p["photo"]) for p in corps.get("problemes", [])}
      == {("pieds_coupes", "face"), ("tete_coupee", "profil"), ("corps_penche", "profil")},
      "toutes les raisons, chacune sur sa photo")
PHOTOS["face"] = [diag.probleme("vue_face_attendue", "face", True)]
PHOTOS["profil"] = [diag.probleme("vue_profil_attendue", "profil", True)]
r = envoyer(f"/api/measurements/session/{sid}/photos", ENTETE)
check(r.status_code == 422 and codes(r.json()["problemes"]) == {"photos_inversees"}
      and r.json()["detail"].count("Échangez") == 1, "les deux vues fausses : photos echangees")
with SessionLocal() as db:
    check(db.query(PhotoRefus).filter(PhotoRefus.source == "envoi").count() == 4, "compteur : les refus a l'envoi")

PHOTOS["face"] = [diag.probleme("bras_colles", "face", False)]
PHOTOS["profil"] = []
r = envoyer(f"/api/measurements/session/{sid}/photos", ENTETE)
check(r.status_code == 200 and codes(r.json()["problemes"]) == {"bras_colles"}
      and r.json()["problemes"][0]["conseil"], "avertissement : la photo passe, texte rendu")
r = http.get(f"/api/measurements/session/{sid}", headers=ENTETE)
check(codes(r.json()["problemes"]) == {"bras_colles"}, "lecture de la session : problemes")

with SessionLocal() as db:
    c = TailorClient(tailor_id=TAILLEUR, full_name="Client test")
    db.add(c)
    db.commit()
    CID = c.id
r = http.post(f"/api/tailor/clients/{CID}/measure-session", headers=ENTETE_T,
              json={"height_cm": 170, "weight_kg": 70, "gender": "female"})
check(r.status_code == 201, f"tailleur : session ouverte ({r.status_code})")
tsid = r.json().get("id")
PHOTOS["face"] = [diag.probleme("pieds_coupes", "face", True)]
r = envoyer(f"/api/tailor/measure-session/{tsid}/photos", ENTETE_T)
check(r.status_code == 422 and "votre client" in r.json()["detail"] and "votre client" in r.json()["problemes"][0]["message"],
      "tailleur : textes « votre client »")
PHOTOS["face"] = [diag.probleme("bras_colles", "face", False)]
r = envoyer(f"/api/tailor/measure-session/{tsid}/photos", ENTETE_T)
r2 = http.get(f"/api/tailor/measure-session/{tsid}", headers=ENTETE_T)
check(r.status_code == 200 and codes(r2.json()["problemes"]) == {"bras_colles"}
      and "votre client" in r2.json()["problemes"][0]["message"], "tailleur : avertissement a la lecture")

print("5. Causes d'un echec et avertissements de la mesure")
DATA = {"neck": 36.0, "chest": 90.0, "waist": 75.0, "hips": 98.0}


def lancer(front="F.jpg"):
    with SessionLocal() as db:
        s = S(client_id=PROFIL, status=JobStatus.processing, height_cm=170, weight_kg=70, gender="female",
              front_photo_url=front, side_photo_url="P.jpg")
        db.add(s)
        db.commit()
        sid = s.id
    M._run_measurement_job(sid)
    with SessionLocal() as db:
        s = db.get(S, sid)
        m = db.get(Measurement, s.measurement_id) if s.measurement_id else None
        db.expunge_all()
    return s, m


def vider_compteur():
    with SessionLocal() as db:
        db.query(PhotoRefus).delete()
        db.commit()


M._photo_path = lambda url: url
PHOTOS["face"], PHOTOS["profil"] = [], []


def boum(photos):
    raise M.MeasurementFailed(M.MESSAGE_LECTURE, "lecture_impossible", "ValueError")


vider_compteur()
M._measure = boum
s, m = lancer()
check(s.status == "failed" and codes(s.problemes) == {"lecture_impossible"} and s.error_message == M.MESSAGE_LECTURE,
      "notre calcul echoue : cause neutre, jamais une faute")
check("pas forcément votre faute" in s.error_message, "message neutre")
with SessionLocal() as db:
    lignes = db.query(PhotoRefus).all()
    check([(x.code, x.source, x.cause) for x in lignes] == [("lecture_impossible", "analyse", "ValueError")],
          "compteur : cause technique gardee pour l'administration")

PHOTOS["face"] = [diag.probleme("pieds_coupes", "face", True)]
s, m = lancer()
check(codes(s.problemes) == {"pieds_coupes"} and "pieds" in s.error_message, "un defaut franc trouve apres coup est nomme")
PHOTOS["face"] = []


def panne(photos):
    raise M.ServiceIndisponible("panne")


M._measure = panne
ancien_mode = settings.measurement_worker_mode
settings.measurement_worker_mode = "tache"
s, m = lancer()
settings.measurement_worker_mode = ancien_mode
check(codes(s.problemes or []) == {"service_indisponible"}, "panne du service : cause « service_indisponible »")

M._measure = lambda photos: (dict(DATA), {}, None, MeasurementSource.ai)
M.chaine_v4.analyser_pour_session = lambda *a, **k: {"data_v4": {}, "plan_v4": None, "comparaison_v4": {},
                                                    "avertissements": [diag.probleme("tenue_ample", "face", False)]}
s, m = lancer()
check(s.status == "ready" and codes(m.avertissements) == {"tenue_ample"}, "mesure rendue avec son avertissement")
out = M._serialize_for(type("U", (), {"is_guest": False})(), m)
check(out.avertissements and out.avertissements[0]["titre"] == "Vêtement ample" and out.data == DATA,
      "avertissement servi avec la mesure, valeurs inchangees")

with SessionLocal() as db:
    total = refus_par_code(days=30, db=db, _=None)
check(total["codes"].get("lecture_impossible", {}).get("analyse") == 1
      and total["codes"].get("pieds_coupes", {}).get("analyse") == 1, "compteur d'administration par code")

print("6. Un controle qui echoue laisse passer")
import importlib  # noqa: E402

importlib.reload(C)
settings.vision_enabled, settings.photo_precheck_enabled = True, True
P.is_available = lambda: True


def casse(*a, **k):
    raise RuntimeError("panne simulee")


photo = Path(_TMP) / "x.jpg"
photo.write_bytes(jpeg())
P.extract_pose = lambda *a, **k: incline
check("telephone_incline" in codes(C.examiner(str(photo), "face")), "bonne vue : la position est signalee")
check(codes(C.examiner(str(photo), "profil")) & {"vue_profil_attendue", "bras_ecartes", "telephone_incline", "corps_penche"}
      == {"vue_profil_attendue"}, "mauvaise vue : pas de conseil de position en plus")
P.extract_pose = casse
check(C.examiner(str(photo), "face") == [] and C.verifier(str(photo), "face") is None, "controle en erreur : la photo passe")
settings.vision_enabled = False

print("7. Partage de la lecture des photos")


class Faux:
    n = 0

    def set_image(self, image):
        self.n += 1
        self.features, self.original_size, self.input_size = "f", (1, 2), (3, 4)
        self.is_image_set = True


partage.oublier()
a, b = Faux(), Faux()
partage.encoder(a, "cle", None)
partage.encoder(b, "cle", None)
check(a.n == 1 and b.n == 0 and b.features == "f" and b.is_image_set, "une photo n'est encodee qu'une fois")
partage.oublier()
partage.encoder(b, "cle", None)
check(b.n == 1, "apres l'analyse, rien n'est garde")
partage.encoder(a, None, None)
partage.encoder(a, None, None)
check(a.n == 3, "sans empreinte : pas de partage")
check(partage.empreinte(photo) and partage.empreinte(Path(_TMP) / "absent.jpg") is None, "empreinte du contenu")

print()
if FAILS:
    print(f"{len(FAILS)} ECHEC(S) :", *FAILS, sep="\n  - ")
    sys.exit(1)
print("TOUT PASSE")
