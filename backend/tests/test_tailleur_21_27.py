"""
Mesures 21/27 du cote tailleur (cadre TAILLEUR_21_27_2512) : contrat serveur.
Fiche du carnet, saisie au metre, invitation (silhouette seulement avec accord), lien public
(jamais de silhouette), visiteur sans compte, patrons. Donnees FICTIVES, SQLite jetable, aucune photo.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_tailleur_21_27
"""

import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

_TMP = tempfile.mkdtemp(prefix="smz-tailleur-2127-test-")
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
from app.api.v1 import tailor_space as TS  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.db.base import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ClientProfile, Measurement, TailorProfile, User  # noqa: E402
from app.models.tailor_tools import TailorClient, TailorPatternRequest  # noqa: E402
from app.services import mesures_tailleur, patrons, rate_limit  # noqa: E402
from app.services import platform_settings as PS  # noqa: E402
from app.services.collecte_protocol import mesures_du_sexe  # noqa: E402

client = TestClient(app)
FAILS: list[str] = []


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def code(resp, want: int, label: str):
    check(resp.status_code == want, f"{label} -> {resp.status_code}" + ("" if resp.status_code == want else f" {resp.text[:300]}"))
    return resp


def regler(valeur: str) -> None:
    with SessionLocal() as db:
        PS.set_setting(db, "mesures_v4", valeur, None)
        db.commit()
    PS.invalidate()


ANCIENNES = {"neck": 36.0, "chest": 90.0, "waist": 75.0, "hips": 98.0, "biceps": 30.0, "thigh": 55.0,
             "wrist": 17.0, "ankle": 23.0, "shoulder": 41.0, "sleeve_length": 62.0, "inseam": 78.0, "back_length": 44.0}
V4 = {k: 40.0 for k in mesures_du_sexe("female")}
V4.update({"tour_poitrine": 92.0, "tour_dessus_poitrine": 88.0, "tour_dessous_poitrine": 78.0, "tour_taille": 76.0,
           "tour_bassin": 100.0, "tour_cou": 34.0,
           "longueur_jupe": {"genou": 60.0, "cheville": 98.0}, "longueur_pantalon": 102.0})
PLAN = {"version": 1, "sexe": "female", "taille_cm": 170, "groupes": {},
        "mesures": [{"numero": 1, "cle": "tour_cou", "libelle": "Tour de cou", "groupe": "haut", "valeur": 34.0,
                     "vues": ["face"], "au_metre": True, "marge": 2.0},
                    {"numero": 2, "cle": "tour_poitrine", "libelle": "Tour de poitrine", "groupe": "poitrine",
                     "valeur": 92.0, "vues": ["face"]}],
        "vues": {"face": {"contour": [[0, 0], [1, 1]], "zones": {}}}}

with SessionLocal() as db:
    def u(role, phone, nom, **kw):
        x = User(role=role, phone=phone, full_name=nom, password_hash=hash_password("x"), **kw)
        db.add(x)
        db.flush()
        return x

    t = u("tailor", "+237600000031", "Tailleur Essai")
    c = u("client", "+237600000041", "Cliente Essai")
    c2 = u("client", "+237600000042", "Cliente Deux")
    tp = TailorProfile(user_id=t.id, tailor_type="individual", shop_name="Atelier Essai", city="Douala")
    cp, cp2 = ClientProfile(user_id=c.id), ClientProfile(user_id=c2.id)
    db.add_all([tp, cp, cp2])
    db.flush()
    carnet = TailorClient(tailor_id=tp.id, full_name="Fiche Essai", gender="femme")
    db.add(carnet)
    nouvelle = Measurement(client_id=cp.id, source="ai", version=2, height_cm=170, weight_kg=65, gender="female",
                           data=dict(ANCIENNES), data_v4=dict(V4), plan_v4=PLAN)
    vieille = Measurement(client_id=cp2.id, source="ai", version=1, height_cm=165, weight_kg=60, gender="female",
                          data=dict(ANCIENNES))
    db.add_all([nouvelle, vieille])
    db.commit()
    ID = dict(t=t.id, c=c.id, c2=c2.id, carnet=carnet.id, neuve=nouvelle.id, vieille=vieille.id, tp=tp.id)


def H(uid, role):
    return {"Authorization": f"Bearer {create_access_token(uid, role)}"}


T, C, C2 = H(ID["t"], "tailor"), H(ID["c"], "client"), H(ID["c2"], "client")
BASE = f"/api/tailor/clients/{ID['carnet']}"


def fiche():
    return client.get(BASE, headers=T).json()


def config():
    return client.get("/api/public/config").json()


def partager(headers, mesure, **corps):
    rate_limit._STORE.clear()
    jeton = client.post("/api/tailor/invites", json={"tailor_client_id": ID["carnet"]}, headers=T).json()["token"]
    r = client.post(f"/api/invites/{jeton}/accept", json={"measurement_id": mesure, **corps}, headers=headers)
    code(r, 200, "partage accepte")
    if r.json().get("needs_confirmation"):
        inv = [i for i in client.get("/api/tailor/invites", headers=T).json() if i["status"] in ("accepted", "to_confirm")]
        ident = inv[0]["id"]
        code(client.post(f"/api/tailor/invites/{ident}/confirm", headers=T), 200, "confirme par le tailleur")


print("== Reglage eteint : rien ne change")
regler("off")
check(config().get("mesures_21_27") is False, "config publique : mesures_21_27 faux")
code(client.post(f"{BASE}/measurements", json={"data_v4": {"tour_cou": 34}}, headers=T), 422, "saisie 21/27 refusee")
m = code(client.post(f"{BASE}/measurements", json={"data": {"chest": 90, "waist": 70}}, headers=T), 201, "saisie ancienne").json()
check(m["data"] == {"chest": 90.0, "waist": 70.0}, "les anciennes cles sont enregistrees comme avant")
check(m["data_v4"] is None and m["silhouette"] is None and m["avertissements"] is None, "les trois champs sont null")
code(client.post(f"{BASE}/measurements", json={"data": {}}, headers=T), 400, "saisie vide refusee comme avant")
regler("comparaison")
partager(C, ID["neuve"], silhouette_vue=True)
m = fiche()["measurements"][0]
check(config().get("mesures_21_27") is False, "comparaison : config fausse")
check(m["data_v4"] is None and m["silhouette"] is None, "comparaison : rien de 21/27 chez le tailleur")

print("\n== Actif : fiche du carnet")
regler("actif")
check(config().get("mesures_21_27") is True, "config publique : mesures_21_27 vrai")
# La ligne creee en « comparaison » n'a pas de copie : les valeurs viennent de la mesure liee.
m = fiche()["measurements"][0]
check(m["data_v4"] == V4 and m["silhouette"] == PLAN, "invitation avec accord : valeurs et silhouette")
partager(C, ID["neuve"])
m = fiche()["measurements"][0]
check(m["data_v4"] == V4, "invitation sans mention de la silhouette : les valeurs")
check(m["silhouette"] is None, "invitation sans mention : pas de silhouette")
partager(C2, ID["vieille"], silhouette_vue=True)
m = fiche()["measurements"][0]
check(m["data"] == ANCIENNES and m["data_v4"] is None and m["silhouette"] is None,
      "ancien calcul (12 seulement) : affichage inchange")

print("\n== Actif : saisie au metre")


def saisir(data_v4, **corps):
    return client.post(f"{BASE}/measurements", json={"data_v4": data_v4, **corps}, headers=T)


m = code(saisir({"tour_poitrine": 93.04, "tour_cou": 35, "longueur_jupe": {"genou": 61}}, height_cm=170), 201, "saisie 21/27").json()
check(m["data_v4"] == {"tour_poitrine": 93.0, "tour_cou": 35.0, "longueur_jupe": {"genou": 61.0}}, "data_v4 garde")
check(m["data"] == {"chest": 93.0}, f"seules les anciennes cles de meme definition sont remplies : {m['data']}")
check(m["silhouette"] is None, "saisie au metre : pas de silhouette")
m = code(saisir({"tour_taille": 80}, data={"chest": 50, "waist": 60}), 201, "les deux formats ensemble").json()
check(m["data"] == {"chest": 50.0, "waist": 80.0}, "meme definition : la valeur 21/27 l'emporte, jamais deux valeurs")
r = code(saisir({"tour_de_rien": 10}), 422, "cle inconnue")
check("inconnues" in r.json()["detail"], f"message clair : {r.json()['detail']}")
r = code(saisir({"tour_poitrine": 500}), 422, "hors bornes")
check("entre" in r.json()["detail"], f"message clair : {r.json()['detail']}")
code(saisir({"longueur_jupe": 60}), 422, "longueur_jupe sans arret")
code(saisir({"longueur_jupe": {"nombril": 60}}), 422, "arret inconnu")
code(saisir({}), 422, "saisie 21/27 vide")
code(saisir({"tour_cou": "abc"}), 422, "texte")
r = client.post(f"{BASE}/measurements", json={"data": {"chest": 90}}, headers=T)
check(r.status_code == 201 and r.json()["data_v4"] is None, "l'ancien format a 12 reste accepte")
with SessionLocal() as db:
    db.get(TailorClient, ID["carnet"]).gender = "homme"
    db.commit()
code(saisir({"tour_dessous_poitrine": 80}), 422, "mesure de femme sur une fiche homme")
with SessionLocal() as db:
    db.get(TailorClient, ID["carnet"]).gender = "femme"
    db.commit()

print("\n== Ce qui est pris au metre, ce qui reste estime")
with SessionLocal() as db:
    plan = {**PLAN, "mesures": PLAN["mesures"]}
    db.get(Measurement, ID["neuve"]).plan_v4 = plan
    db.commit()
partager(C, ID["neuve"], silhouette_vue=True)
m = fiche()["measurements"][0]
check(m["pris_au_metre"] == [] and m["a_confirmer"] == ["tour_cou"], f"partage : rien au metre, cou a confirmer ({m['pris_au_metre']}, {m['a_confirmer']})")
# Comme l'application : tout est renvoye, une seule valeur changee. Plusieurs estimations factices sont
# hors bornes (40 partout) : renvoyees telles quelles, elles ne doivent pas bloquer l'enregistrement.
m = code(saisir({**V4, "tour_poitrine": 95}), 201, "saisie qui renvoie les estimations").json()
check(m["pris_au_metre"] == ["tour_poitrine"], f"seule la valeur changee est prise au metre : {m['pris_au_metre']}")
check(m["a_confirmer"] == ["tour_cou"], "le cou estime garde son « a confirmer »")
par = {x["cle"]: x for x in (m["silhouette"] or {}).get("mesures", [])}
check(par.get("tour_cou", {}).get("au_metre") is True, "la silhouette reste, avec « a confirmer »")
check(par.get("tour_poitrine", {}).get("valeur") == 95.0 and par["tour_poitrine"].get("au_metre") is False, "la valeur au metre est sur le dessin")
m = code(saisir({**V4, "tour_poitrine": 95}, pris_au_metre=["tour_cou"]), 201, "meme valeur, declaree prise au metre").json()
check(set(m["pris_au_metre"]) == {"tour_cou", "tour_poitrine"} and m["a_confirmer"] == [], f"cou pris au metre, poitrine le reste : {m['pris_au_metre']}")
par = {x["cle"]: x for x in (m["silhouette"] or {}).get("mesures", [])}
check(par["tour_cou"].get("au_metre") is False, "plus de « a confirmer » sur le cou")
regler("off")
m = fiche()["measurements"][0]
check(m["pris_au_metre"] is None and m["a_confirmer"] is None and m["data_v4"] is None, "eteint : null")
regler("actif")
inv = [i for i in client.get("/api/invites/mine", headers=C).json() if i["status"] != "withdrawn"]
for i in inv:
    client.delete(f"/api/invites/mine/{i['id']}", headers=C)
m = fiche()["measurements"][0]
check(set(m["data_v4"] or {}) == {"tour_cou", "tour_poitrine"} and m["silhouette"] is None,
      f"accord retire : les estimations et la silhouette partent, le pris au metre reste ({sorted(m['data_v4'] or {})})")

print("\n== Lien public : valeurs seulement")
code(saisir({"tour_poitrine": 94}), 201, "derniere saisie")
jeton = client.post(f"{BASE}/share", headers=T).json()["url"]
pub = code(client.get(jeton), 200, "lien public").json()
check(pub["measurements"][0]["data_v4"] == {"tour_poitrine": 94.0}, "data_v4 sur le lien public")
partager(C, ID["neuve"], silhouette_vue=True)
txt = client.get(jeton).text
check("silhouette" not in txt and "contour" not in txt, "aucune silhouette sur le lien public")
regler("off")
check(client.get(jeton).json()["measurements"][0]["data_v4"] is None, "eteint : null sur le lien public")
regler("actif")

print("\n== Patrons : valeurs 21/27 presentes")
vus: list[dict] = []
_generer = patrons.generer


def espion(base, mesures, *a, **k):
    vus.append(dict(mesures))
    return _generer(base, mesures, *a, **k)


def patron():
    with SessionLocal() as db:
        r = TailorPatternRequest(tailor_id=ID["tp"], tailor_client_id=ID["carnet"], garment_type="jupe",
                                 engine=patrons.MOTEUR, status="processing",
                                 result={"demande": {"base": "jupe_droite", "genre": "femme", "style": None}})
        db.add(r)
        db.commit()
        rid = r.id
    TS._run_pattern_job(rid)
    with SessionLocal() as db:
        r = db.get(TailorPatternRequest, rid)
        return r.status, r.result


patrons.generer = espion
statut, res = patron()
check(statut == "ready", f"patron genere ({statut} {str(res)[:200]})")
check(vus and vus[-1].get("tour_dessous_poitrine") == 78.0 and vus[-1].get("longueur_jupe") == 60.0,
      "actif : les cles 21/27 (au genou) arrivent au moteur")
regler("off")
statut, res = patron()
check("tour_dessous_poitrine" not in vus[-1] and vus[-1].get("chest") == 90.0, "eteint : les anciennes cles seulement")
patrons.generer = _generer
regler("actif")
check("longueur_jupe" not in mesures_tailleur.pour_le_patron({"longueur_jupe": {"cheville": 98}, "tour_cou": 500}),
      "patron : sans valeur au genou, ou hors bornes, la cle est laissee de cote")

print("\n== Visiteur sans compte et modification par le client")
with SessionLocal() as db:
    mesure = db.get(Measurement, ID["neuve"])
    db.expunge(mesure)
invite = SimpleNamespace(is_guest=True)
out = M._serialize_for(invite, mesure)
check(out.data_v4 is None and out.silhouette is None, "invite : ni data_v4 ni silhouette")
check(len(out.apercu_v4) == 11 and len(out.locked_keys_v4) == 16, f"invitee : 11 visibles sur 27 ({len(out.apercu_v4)}/{len(out.locked_keys_v4)})")
check(not set(out.apercu_v4) & set(out.locked_keys_v4), "les valeurs retenues ne partent pas")
r = code(client.patch(f"/api/measurements/{ID['neuve']}", json={"data_v4": {"tour_cou": 34}}, headers=C), 200, "valeur inchangee").json()
check(r["silhouette"]["mesures"][0].get("au_metre") is True, "client : une valeur inchangee garde son « a confirmer »")
r = code(client.patch(f"/api/measurements/{ID['neuve']}", json={"data_v4": {"tour_cou": 37}}, headers=C), 200, "saisie du client").json()
check(r["data_v4"]["tour_cou"] == 37.0 and r["data"]["neck"] == 36.0 and r["data"]["chest"] == 90.0, "data_v4 mis a jour ; neck (definition differente) inchange")
cou = r["silhouette"]["mesures"][0]
check(cou["valeur"] == 37.0 and not cou.get("au_metre") and "marge" not in cou, "le dessin porte la valeur saisie")
code(client.patch(f"/api/measurements/{ID['neuve']}", json={"data_v4": {"tour_cou": 500}}, headers=C), 422, "hors bornes")
code(client.patch(f"/api/measurements/{ID['neuve']}", json={"data_v4": {"tour_cou": 36}}, headers=C2), 404, "pas la mesure d'un autre")
r = code(client.patch(f"/api/measurements/{ID['vieille']}", json={"data": {"chest": 91}}, headers=C2), 200, "ancien format").json()
check(r["data"]["chest"] == 91.0 and r["data_v4"] is None, "ancienne mesure a 12 : inchangee dans sa forme")

print()
print("ECHECS :", FAILS if FAILS else "aucun")
sys.exit(1 if FAILS else 0)
