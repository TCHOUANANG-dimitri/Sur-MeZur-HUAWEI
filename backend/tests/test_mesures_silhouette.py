"""
Tests de la methode « le corps qui tient dans la silhouette » et de son branchement (services/mesures_silhouette,
services/chaine_v4.py). Corps DESSINES ou SYNTHETIQUES seulement. SQLite jetable, aucune base en ligne.

  1 a 4 : toujours (masques dessines, aucune vision) ;
  5     : avec SMZ_TESTS_VISION=1 (lourd : MediaPipe + SAM, sous le verrou), images synthetiques de pipeline_v4.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_mesures_silhouette
"""

import copy
import json
import os
import sys
import tempfile
import time
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-silhouette-test-", dir=os.environ.get("SMZ_TMP_TESTS") or None)
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["PROTECTED_DIR"] = f"{_TMP}/protected"
os.environ["DATASET_DIR"] = f"{_TMP}/dataset"
os.environ["AVATAR_OUTPUT_DIR"] = f"{_TMP}/avatars"
os.environ.setdefault("VISION_ENABLED", "false")
os.environ["SURMEZUR_ALLOW_LOCALHOST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from types import SimpleNamespace  # noqa: E402

from pydantic import ValidationError  # noqa: E402

from app.api.v1 import measurements as M  # noqa: E402
from app.api.v1.admin_security import _validate  # noqa: E402
from app.api.v1.tailor_space import TailorMeasureSessionIn  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.base import Base, SessionLocal, engine  # noqa: E402
from app.models import ClientProfile, Measurement, User  # noqa: E402
from app.models.enums import JobStatus, MeasurementSource  # noqa: E402
from app.models.measurements import MeasurementSession as S  # noqa: E402
from app.schemas.measurements import MeasurementSessionCreateIn  # noqa: E402
from app.services import chaine_v4  # noqa: E402
from app.services import platform_settings as PS  # noqa: E402

FAILS: list[str] = []
Base.metadata.create_all(bind=engine)


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def regler(v4: str, methode: str = "chaine") -> None:
    with SessionLocal() as db:
        PS.set_setting(db, "mesures_v4", v4, None)
        PS.set_setting(db, "mesures_methode", methode, None)
        db.commit()
    PS.invalidate()


print("0. Reglages par defaut")
check(PS.DEFAULTS["mesures_v4"] == "actif" and PS.DEFAULTS["mesures_methode"] == "silhouette", "defauts : actif et silhouette")
check(chaine_v4.mode() == "actif" and chaine_v4.methode() == "silhouette", "base neuve : la nouvelle methode est servie")

print("1. Reglage eteint : rien de plus n'est importe")
regler("off")
check(chaine_v4.analyser_pour_session("F.jpg", "P.jpg", 170, 70, "female", {}, tenue="fitted") is None
      and chaine_v4.secours("F.jpg", "P.jpg", 170, 70, "female") is None, "reglage eteint : ni analyse ni secours")
check(not any(n.startswith("app.services.mesures_silhouette") for n in sys.modules),
      "reglage eteint : la methode silhouette n'est pas importee")

import numpy as np  # noqa: E402

from app.services.mesures_silhouette import estimation as E  # noqa: E402
from app.services.mesures_silhouette import fusion, service  # noqa: E402
from app.services.mesures_silhouette import lecture as L  # noqa: E402
from app.services.mesures_v4.definitions import mesures_du_sexe  # noqa: E402


def prives(texte: str | None) -> None:
    """Pose ou retire un fichier de decalages prives, dans le dossier jetable : celui de ce poste, s'il existe, n'est jamais lu ici."""
    E.PRIVES = Path(_TMP) / "decalages_prives.json"
    E.PRIVES.unlink(missing_ok=True)
    if texte is not None:
        E.PRIVES.write_text(texte, encoding="utf-8")
    for f in (E.decalages_prives, E.calibrage, fusion.reglages):
        f.cache_clear()


prives(None)


def dessin(vue: str, taille: float = 170.0, gras: float = 1.0, habit: float = 0.0, cmpx: float = 0.2):
    """Corps dessine (rectangles empiles) et ses 33 points. `habit` : cm de tissu ajoutes de chaque cote."""
    H, W = 1000, 600
    sol, cx = 950.0, 300.0
    y = lambda h: int(round(sol - h * taille / cmpx))  # noqa: E731
    m = np.zeros((H, W), bool)
    # (bas, haut, largeur face cm, epaisseur profil cm) en fraction de la taille
    for bas, haut, large, epais in ((0.0, 0.30, 24, 16), (0.30, 0.48, 31, 19), (0.48, 0.58, 34, 23),
                                    (0.58, 0.66, 28, 20), (0.66, 0.78, 32, 23), (0.78, 0.84, 38, 19), (0.84, 1.0, 15, 18)):
        demi = ((large if vue != "profil" else epais) * gras + 2 * habit) / 2 / cmpx
        m[y(haut):y(bas), int(cx - demi):int(cx + demi)] = True
    lm = np.zeros((33, 4))
    lm[:, 3] = 1.0
    ecart = 18 / cmpx if vue != "profil" else 0.0

    def poser(i, j, h, e=1.0):
        lm[i, :2] = cx - ecart * e, y(h)
        lm[j, :2] = cx + ecart * e, y(h)

    lm[0, :2] = cx + (8 if vue == "profil" else 0), y(0.93)
    poser(7, 8, 0.935, 0.3)
    poser(11, 12, 0.82)
    poser(13, 14, 0.63, 1.5)
    poser(15, 16, 0.48, 1.7)
    poser(23, 24, 0.52, 0.55)
    poser(25, 26, 0.29, 0.5)
    poser(27, 28, 0.05, 0.45)
    poser(29, 30, 0.015, 0.45)
    poser(31, 32, 0.0, 0.5)
    if vue == "profil":
        lm[31:33, 0] += 40
    return m, lm, cmpx


def lectures(vues=("face", "profil"), taille=170.0, gras=1.0, habit=0.0, image=False):
    out = {}
    for v in vues:
        m, lm, cmpx = dessin(v, taille, gras, habit)
        r = L.lire_masque(m, lm, cmpx, taille, v)
        if image and r is not None:
            r["image"] = {"masque": m, "points": lm, "cm_par_px": cmpx}
        out[v] = r
    return out


print("2. Lecture et calcul")
lec = lectures()
check(all(L.controler(lec[v], v) is None for v in lec), "corps dessine lisible de face et de profil")
larg = L.largeurs(lec["face"])
check(abs(float(np.median(larg)) - 31) < 3.5, f"largeur lue de face coherente ({float(np.median(larg)):.1f} cm)")
m, lm, cmpx = dessin("face")
check(L.controler(L.lire_masque(np.zeros_like(m), lm, cmpx, 170, "face"), "face") is not None, "masque vide : refuse")
lm2 = lm.copy()
lm2[27:, 3] = 0.0
check(L.lire_masque(m, lm2, cmpx, 170, "face") is None, "pieds non visibles : refuse")

for sexe, n in (("male", 21), ("female", 27)):
    cles = {d.cle for d in mesures_du_sexe(sexe)}
    r2 = E.mesurer(lec, 170, 70, sexe)
    r3 = E.mesurer(lectures(("face", "profil", "dos")), 170, 70, sexe)
    for nom, r in (("2 photos", r2), ("3 photos", r3)):
        check(set(r["data"]) == cles and len(cles) == n and all(v is not None for v in r["data"].values()),
              f"{sexe}, {nom} : les {n} mesures sont rendues")
    check(r2["vues"] == 2 and r3["vues"] == 3, f"{sexe} : nombre de photos reconnu")
    check(set(r2["marges"]) == cles and all(v > 0 for v in r2["marges"].values()) and set(r2["au_metre"]) == cles,
          f"{sexe} : une marge et un « au metre » par mesure")
    d = r2["data"]
    check(60 < d["tour_taille"] < 110 and 75 < d["tour_bassin"] < 125, f"{sexe} : tours vraisemblables")
    cal = E.calibrage()["F" if sexe == "female" else "H"]
    check(all(r["au_metre"][r["calculs"][k]] == (r["erreurs"][r["calculs"][k]] > 3.5) for j in ("2", "3")
              for k, r in cal[j]["mesures"].items() for r in [dict(r, calculs={k: r["calcul"]})]),
          f"{sexe} : « au metre » quand l'erreur moyenne depasse 3,5 cm")

tenues = {t: E.mesurer(lec, 170, 70, "female", t)["data"] for t in E.TENUES}
check(E.mesurer(lec, 170, 70, "female", None)["data"] == tenues["usual"]
      and E.mesurer(lec, 170, 70, "female", "autre")["data"] == tenues["usual"], "tenue absente ou inconnue : « usual »")
for t in ("fitted", "loose"):
    check(tenues[t] != tenues["usual"], f"tenue « {t} » : calcul different de « usual »")
    check(max(abs(tenues[t][k] - tenues["usual"][k]) for k in ("tour_poitrine", "tour_taille", "tour_bassin")) < 6,
          f"tenue « {t} » : ecart avec « usual » reste borne sur les trois tours")
large = E.mesurer(lectures(habit=3.0), 170, 70, "female", "fitted")["data"]
usuel = E.mesurer(lectures(habit=3.0), 170, 70, "female", "usual")["data"]
check(abs(large["tour_taille"] - usuel["tour_taille"]) < 6, "« fitted » declare a tort avec un habit ample : ecart borne")
gros = E.mesurer(lectures(gras=1.25), 170, 95, "female")["data"]
check(gros["tour_taille"] > tenues["usual"]["tour_taille"] + 8, "corps plus fort : tour de taille nettement plus grand")
# lecture directe de la chaine actuelle : aucune mesure ne s'en sert dans cette edition, le chemin est essaye avec un reglage fabrique
cal = copy.deepcopy(E.calibrage())
regle = cal["H"]["2"]["mesures"]["tour_cou"]
regle["calcul"] = "directe"
for champ, v in (("decalages", -1.5), ("marges", 1.0), ("au_metre", False)):
    regle[champ]["directe"] = v
h = E.mesurer(lec, 170, 70, "male", directes={"tour_cou": 40.0}, cal=cal)
check(h["data"]["tour_cou"] == 38.5 and h["calculs"]["tour_cou"] == "directe", "lecture directe recalee quand elle existe")
sans = E.mesurer(lec, 170, 70, "male", cal=cal)
check(sans["calculs"]["tour_cou"] == regle["repli"], "sans la chaine actuelle : repli sur la silhouette")
# EDITION HUAWEI : aucun chiffre tire de personnes. Le fichier facultatif des decalages prives est essaye avec des valeurs inventees
check(all("corps virtuels" in json.loads((E.ICI / f).read_text(encoding="utf-8")).get("origine", "") for f in ("calibrage.json", "calibrage_fusion.json"))
      and not (E.ICI / "calibrage_reseau.json").exists(), "reglages : origine « corps virtuels » ecrite dans les fichiers")
regles = [r for s in "FH" for v in "23" for r in E.calibrage()[s][v]["mesures"].values()]
check(not any(set(r) & {"n", "personnes"} for r in [E.calibrage()[s][v] for s in "FH" for v in "23"] + regles)
      and all(x == 0 for r in regles for x in r["decalages"].values()), "reglages : ni effectif ni decalage appris sur des personnes")
avant = E.mesurer(lec, 170, 70, "female")["data"]
essai = {"methode": {s: copy.deepcopy(E.calibrage()[s]) for s in "FH"}}
for r in essai["methode"]["F"]["2"]["mesures"].values():
    r["decalages"] = dict.fromkeys(r["decalages"], 2.0)
prives(json.dumps(essai))
apres = E.mesurer(lec, 170, 70, "female")["data"]
check(all(abs(b - a - 2) < .11 for k in avant for a, b in ([(avant[k]["genou"], apres[k]["genou"])] if isinstance(avant[k], dict) else [(avant[k], apres[k])])),
      "decalages prives poses : appliques a chaque mesure")
prives("{")
check(E.mesurer(lec, 170, 70, "female")["data"] == avant, "decalages prives illisibles : ignores")
prives(None)
check(E.decalages_prives() == {} and E.mesurer(lec, 170, 70, "female")["data"] == avant, "decalages prives absents : corps virtuels seulement")

print("3. Saisie : champ outfit et reglage")
base_ok = dict(height_cm=170, weight_kg=70, gender="female")
for schema in (MeasurementSessionCreateIn, TailorMeasureSessionIn):
    check(schema(**base_ok).outfit is None and schema(**base_ok, outfit="fitted").outfit == "fitted",
          f"{schema.__name__} : outfit facultatif")
    try:
        schema(**base_ok, outfit="serre")
        check(False, f"{schema.__name__} : valeur invalide refusee")
    except ValidationError:
        check(True, f"{schema.__name__} : valeur invalide refusee")
check(_validate("mesures_methode", "silhouette") == "silhouette", "reglage : « silhouette » accepte")
try:
    _validate("mesures_methode", "actif")
    check(False, "reglage : autre valeur refusee")
except ValueError:
    check(True, "reglage : autre valeur refusee")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import create_access_token  # noqa: E402
from app.main import app  # noqa: E402

with SessionLocal() as _db:
    _u = User(phone="+237600000019", full_name="Test", password_hash=hash_password("x"), role="client")
    _db.add(_u)
    _db.flush()
    _p = ClientProfile(user_id=_u.id)
    _db.add(_p)
    _db.commit()
    USER_ID, PROFIL_ID = _u.id, _p.id

from app.core.deps import require_client_or_guest  # noqa: E402

app.dependency_overrides[require_client_or_guest] = lambda: SimpleNamespace(id=USER_ID, is_guest=False)
http = TestClient(app)
rep = http.post("/api/measurements/session", json=dict(base_ok, outfit="serre"))
check(rep.status_code == 422, f"route de session : outfit invalide -> 422 (recu {rep.status_code})")
rep = http.post("/api/measurements/session", json=dict(base_ok, outfit="loose"))
check(rep.status_code == 200, f"route de session : outfit valide accepte ({rep.status_code})")
if rep.status_code == 200:
    with SessionLocal() as db:
        check(db.get(S, rep.json()["id"]).outfit == "loose", "outfit enregistre sur la session")
app.dependency_overrides.clear()

print("4. Branchement dans la tache de mesure")
DATA_V1 = {"neck": 36.0, "chest": 90.0, "waist": 75.0, "hips": 98.0, "biceps": 30.0, "thigh": 55.0, "wrist": 17.0,
           "ankle": 23.0, "shoulder": 41.0, "sleeve_length": 62.0, "inseam": 78.0, "back_length": 44.0}
PLAN_CHAINE = {"version": 1, "sexe": "female", "taille_cm": 170, "groupes": {}, "vues": {},
               "mesures": [{"numero": i + 1, "cle": d.cle, "libelle": d.libelle, "groupe": "taille", "vues": [], "valeur": 1.0}
                           for i, d in enumerate(mesures_du_sexe("female"))]}
V4_FAUX = {"data": {"tour_poitrine": 90.0, "tour_cou": 33.0}, "plan": PLAN_CHAINE, "non_fiables": {},
           "vues": ["face", "profil"], "duree_s": 1.0, "pic_memoire_mo": 100.0}


def nouvelle_session(tenue=None) -> str:
    with SessionLocal() as db:
        s = S(client_id=PROFIL_ID, status=JobStatus.processing, height_cm=170, weight_kg=70, gender="female",
              front_photo_url="F.jpg", side_photo_url="P.jpg", outfit=tenue)
        db.add(s)
        db.commit()
        return s.id


def lancer(tenue=None):
    sid = nouvelle_session(tenue)
    M._run_measurement_job(sid)
    with SessionLocal() as db:
        s = db.get(S, sid)
        m = db.get(Measurement, s.measurement_id) if s.measurement_id else None
        db.expunge_all()
    return s, m


def echec_ancien(photos):
    raise M.MeasurementFailed("photos refusees")


BON = lambda photos: (dict(DATA_V1), {}, None, MeasurementSource.ai)  # noqa: E731
M._photo_path = lambda url: url
M._measure = BON
appels = []
chaine_v4.analyser = lambda *a, **k: (appels.append("chaine") or V4_FAUX)
tenues_lues = []
lecture_vraie = L.lire_photo
L.lire_photo = lambda chemin, taille, vue: lectures((vue,), taille, image=True)[vue]
analyser_vrai = service.analyser


def analyser_temoin(*a):
    tenues_lues.append(a[6])
    return analyser_vrai(*a)


service.analyser = analyser_temoin

regler("off", "silhouette")
s, m = lancer("fitted")
check(appels == [] and tenues_lues == [] and m.data == DATA_V1 and m.data_v4 is None,
      "mesures_v4 = off, methode silhouette : resultats identiques a avant, aucun calcul")
M._measure = echec_ancien
s, m = lancer()
check(s.status == "failed" and m is None and tenues_lues == [], "off : echec de l'ancien calcul inchange")

M._measure = BON
regler("actif", "chaine")
s, m = lancer("fitted")
check(tenues_lues == [] and m.data_v4 == V4_FAUX["data"] and m.plan_v4 == PLAN_CHAINE and "methode" not in m.comparaison_v4,
      "methode chaine : comme avant")
M._measure = echec_ancien
s, m = lancer()
check(s.status == "failed" and m is None and tenues_lues == [], "methode chaine : echec de l'ancien calcul inchange")

M._measure = BON
regler("actif", "silhouette")
s, m = lancer("fitted")
check(tenues_lues == ["fitted"], "la tenue de la session arrive jusqu'au calcul")
MEMES = {a: n for a, (n, meme, _) in chaine_v4.CORRESPONDANCE.items() if meme}
check(len(m.data_v4) == 27 and all(m.data[a] == m.data_v4[n] for a, n in MEMES.items() if m.data_v4.get(n) is not None),
      "actif + silhouette : 27 mesures ; les anciennes cles de meme definition prennent les nouvelles valeurs")
check(set(m.data) == set(DATA_V1) and all(m.data[a] == DATA_V1[a] for a in DATA_V1 if a not in MEMES),
      "actif + silhouette : les autres anciennes cles sont inchangees")
anciennes = {p["ancienne"]: p["valeur_ancienne"] for p in m.comparaison_v4["paires"]}
check(all(anciennes[a] == DATA_V1[a] for a in DATA_V1), "les anciennes valeurs restent dans la comparaison")
check(all("marge" in x and "au_metre" in x and x["valeur"] is not None for x in m.plan_v4["mesures"])
      and PLAN_CHAINE["mesures"][0]["valeur"] == 1.0, "plan de la chaine repris avec les nouvelles valeurs, marge et au_metre")
check(m.comparaison_v4["methode"] == "silhouette", "methode notee pour l'administration")
out = M._serialize_for(SimpleNamespace(is_guest=False), m)
check(out.data_v4 == m.data_v4 and out.silhouette == m.plan_v4, "servi au client")
json.dumps(m.plan_v4)

M._measure = echec_ancien
chaine_v4.analyser = lambda *a, **k: None
s, m = lancer()
check(s.status == "ready" and m is not None and len(m.data_v4) == 27, "ancien calcul en echec : la methode repond")
check(set(m.data) == {"chest", "waist", "hips", "biceps", "wrist", "sleeve_length", "height_total"},
      "anciennes cles : seulement celles de meme definition")
check(all(m.data[a] == m.data_v4[chaine_v4.CORRESPONDANCE[a][0]] for a in m.data if a != "height_total"),
      "anciennes cles : valeurs de la nouvelle methode")
p = m.plan_v4
check(len(p["mesures"]) == 27 and set(p["vues"]) == {"face", "profil"} and p["vues"]["face"]["contour"].startswith("M")
      and len(p["vues"]["face"]["zones"]) >= 10 and len(p["vues"]["profil"]["zones"]) >= 2,
      "sans la chaine : contour et emplacements lus sur les photos, de face et de profil")
zones = [(n, z) for n, v in p["vues"].items() for z in v["zones"]]
check(all(set(z) == {"cle", "numero", "kind", "ancre", "geo"} for _, z in zones)
      and all(x["numero"] == z["numero"] for _, z in zones for x in p["mesures"] if x["cle"] == z["cle"]),
      "emplacements au format de la chaine, memes numeros que la liste")
check(all(set(x["vues"]) == {n for n, z in zones if z["cle"] == x["cle"]} for x in p["mesures"]),
      "chaque mesure de la liste dit sur quelles vues elle est dessinee")
texte = json.dumps(p)
check("jpg" not in texte and "image" not in texte and "data:" not in texte, "le plan ne contient aucune image")

# Rien d'invente : genoux non vus -> pas de trait pour ce qui les demande, la valeur reste dans la liste.
from app.services.mesures_silhouette import emplacements  # noqa: E402

val = {k: (v["genou"] if isinstance(v, dict) else v) for k, v in E.mesurer(lectures(), 170, 70, "female")["data"].items()}
complet = emplacements.construire(lectures(image=True), 170, 70, "female", val)
cache = lectures(image=True)
cache["face"]["image"]["points"] = cache["face"]["image"]["points"].copy()
cache["face"]["image"]["points"][[25, 26], 3] = 0.1
t0 = time.time()
partiel = emplacements.construire(cache, 170, 70, "female", val)
check(time.time() - t0 < 1.0, "emplacements : moins d'une seconde")
cles = lambda pl: {z["cle"] for v in pl["vues"].values() for z in v["zones"]}  # noqa: E731
genoux = {"tour_cuisse", "hauteur_cuisse", "longueur_jupe"}
check(genoux & cles(complet) and not genoux & cles(partiel), "genoux non vus : ces traits sont retires")
check(len(partiel["mesures"]) == 27 and all(x["valeur"] is not None for x in partiel["mesures"] if x["cle"] in genoux),
      "la valeur reste dans la liste")
vrai = emplacements.construire
emplacements.construire = lambda *a: (_ for _ in ()).throw(RuntimeError("panne simulee"))
s2, m2 = lancer()
emplacements.construire = vrai
check(s2.status == "ready" and m2.plan_v4["vues"]["face"]["zones"] == [] and len(m2.data_v4) == 27,
      "emplacements en panne : contour seul, la mesure reussit")

regler("comparaison", "silhouette")
s, m = lancer()
check(s.status == "failed" and m is None, "comparaison : pas de secours, l'echec reste")
M._measure, chaine_v4.analyser = BON, lambda *a, **k: V4_FAUX
s, m = lancer()
check(m.data == DATA_V1 and len(m.data_v4) == 27, "comparaison + silhouette : anciennes valeurs inchangees")
M._measure, chaine_v4.analyser = echec_ancien, lambda *a, **k: None

regler("actif", "silhouette")
service.analyser = lambda *a: (_ for _ in ()).throw(RuntimeError("panne simulee"))
s, m = lancer()
check(s.status == "failed" and m is None and s.error_message == "photos refusees",
      "panne de la methode apres un echec : message d'origine")
M._measure = BON
chaine_v4.analyser = lambda *a, **k: V4_FAUX
s, m = lancer()
check(s.status == "ready" and m.data == DATA_V1 and m.data_v4 == V4_FAUX["data"]
      and m.comparaison_v4["methode"] == "chaine", "panne de la methode : la mesure reussit, valeurs de la chaine")
chaine_v4.analyser = lambda *a, **k: None
s, m = lancer()
check(s.status == "ready" and m.data == DATA_V1 and m.data_v4 is None, "panne des deux : la mesure reussit sans champs v4")
service.analyser = analyser_temoin
L.lire_photo = lambda *a: None
s, m = lancer()
check(s.status == "ready" and m.data == DATA_V1 and m.data_v4 is None, "photos illisibles pour la methode : mesure conservee")
# Profil sans personne detectee : mesure de face seule, signalee, tout au metre.
M.examiner_photo = lambda chemin, vue: ([{"code": "personne_absente", "photo": "profil", "bloquant": False}]
                                       if vue == "profil" else [])
chaine_v4.analyser = lambda *a, **k: V4_FAUX
s, m = lancer()
check(s.status == "ready" and [p["code"] for p in m.avertissements] == ["profil_non_lu"]
      and m.data == DATA_V1 and all(x["au_metre"] for x in m.plan_v4["mesures"]) and "au_metre" not in PLAN_CHAINE["mesures"][0],
      "profil non lu : mesure signalee « profil_non_lu », tout a verifier au metre")
M._measure, chaine_v4.analyser = echec_ancien, lambda *a, **k: None
s, m = lancer()
check(s.status == "failed" and m is None, "profil non lu et ancien calcul en echec : rien n'est invente")
M._measure = BON
M.examiner_photo = lambda chemin, vue: []
L.lire_photo = lecture_vraie
service.analyser = analyser_vrai
regler("off")

PIPE = Path(r"donnees_locales/pipeline_v4")
if os.environ.get("SMZ_TESTS_VISION") == "1":
    print("5. Vision complete sur images synthetiques (MediaPipe + SAM)")
    corps = {d["id"]: d for d in map(json.loads, open(PIPE / "synthetique" / "population" / "corps_recalcule.jsonl",
                                                      encoding="utf-8"))}
    ecarts, temps = [], []
    for i in (10, 639, 500, 1):
        fichiers = {v: PIPE / "synthetique" / "images" / f"{i}_{v}.jpg" for v in ("face", "profil")}
        if not all(f.exists() for f in fichiers.values()):
            check(False, f"#{i} : images synthetiques trouvees")
            continue
        c = corps[i]
        t0 = time.time()
        r = service.analyser(fichiers["face"], fichiers["profil"], None, c["taille_cm"], c["poids_kg"], c["sexe"])
        temps.append(time.time() - t0)
        if r is None:
            check(False, f"#{i} : la methode repond")
            continue
        check(all(v is not None for v in r["data"].values()), f"#{i} : {len(r['data'])} mesures en {temps[-1]:.1f} s")
        ecarts.append([abs(r["data"][k] - c["verite"][k]) for k in ("tour_poitrine", "tour_taille", "tour_bassin")])
    if ecarts:
        # Quatre corps seulement : un coup d'oeil, pas une precision.
        print("  ecart brut aux verites synthetiques (poitrine/taille/bassin, cm) :", np.mean(ecarts, 0).round(1))
        print(f"  temps par mesure : {np.mean(temps):.1f} s ; pic memoire : {chaine_v4._pic_memoire_mo()} Mo")

if os.environ.get("SMZ_TESTS_VISION") == "1":
    print("6. Image de profil vide (vision reelle)")
    from PIL import Image

    from app.core.config import settings
    from app.services.vision import controle_photo as C

    vide = Path(_TMP) / "vide.jpg"
    Image.new("RGB", (900, 1200), (180, 180, 180)).save(vide)
    settings.vision_enabled, settings.photo_precheck_enabled = True, True
    pf, pp = C.examiner(str(vide), "face"), C.examiner(str(vide), "profil")
    check(any(p["code"] == "personne_absente" and p["bloquant"] for p in pf), "image vide de face : refusee")
    check(any(p["code"] == "personne_absente" and p["bloquant"] for p in pp), "image vide de profil : refusee")
    face = PIPE / "synthetique" / "images" / "10_face.jpg"
    check(service.analyser(face, vide, None, 170, 70, "female") is None, "profil vide : la methode ne repond pas")
    M.examiner_photo = C.examiner
    check(M._profil_non_lu(SimpleNamespace(side_photo_url=str(vide))), "profil vide : la mesure sera signalee")
    settings.vision_enabled = False

print()
if FAILS:
    print(f"{len(FAILS)} ECHEC(S) :", *FAILS, sep="\n  - ")
    sys.exit(1)
print("TOUT PASSE")
