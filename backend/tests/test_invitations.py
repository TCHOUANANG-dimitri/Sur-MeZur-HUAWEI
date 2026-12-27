"""
Invitation de mesure par lien (tailleur -> personne de son carnet) : jeton non
devinable et non conserve, expiration, revocation, usage unique, accord avant que
le tailleur voie quoi que ce soit, retrait de l'accord, acces refuses.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_invitations
"""

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-invitations-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["PROTECTED_DIR"] = f"{_TMP}/protected"
os.environ["DATASET_DIR"] = f"{_TMP}/dataset"
os.environ["AVATAR_OUTPUT_DIR"] = f"{_TMP}/avatars"
os.environ["VISION_ENABLED"] = "false"
os.environ["SURMEZUR_ALLOW_LOCALHOST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import create_access_token, hash_password  # noqa: E402
from app.db.base import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ClientProfile, Measurement, TailorProfile, User  # noqa: E402
from app.models.misc import Notification  # noqa: E402
from app.models.tailor_tools import MeasureInvite, TailorClient, TailorClientMeasurement  # noqa: E402
from app.services import rate_limit  # noqa: E402

client = TestClient(app)
FAILS: list[str] = []


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def code(resp, want: int, label: str):
    check(resp.status_code == want, f"{label} -> {resp.status_code}" + ("" if resp.status_code == want else f" {resp.text[:200]}"))
    return resp


def mk_user(role, phone, name):
    u = User(role=role, phone=phone, full_name=name, password_hash=hash_password("x"))
    return u


with SessionLocal() as db:
    t1, t2 = mk_user("tailor", "+237600000011", "Tailleur Un"), mk_user("tailor", "+237600000012", "Tailleur Deux")
    c1, c2 = mk_user("client", "+237600000021", "Cliente Une"), mk_user("client", "+237600000022", "Cliente Deux")
    db.add_all([t1, t2, c1, c2])
    db.flush()
    tp1 = TailorProfile(user_id=t1.id, tailor_type="individual", shop_name="Atelier Un", city="Douala")
    tp2 = TailorProfile(user_id=t2.id, tailor_type="individual", shop_name="Atelier Deux", city="Yaounde")
    cp1, cp2 = ClientProfile(user_id=c1.id), ClientProfile(user_id=c2.id)
    db.add_all([tp1, tp2, cp1, cp2])
    db.flush()
    carnet1 = TailorClient(tailor_id=tp1.id, full_name="Mme Secrete Dupont", phone="+237699999999", notes="note privee")
    carnet2 = TailorClient(tailor_id=tp2.id, full_name="Autre fiche")
    db.add_all([carnet1, carnet2])
    m1 = Measurement(client_id=cp1.id, source="ai", version=1, height_cm=170, weight_kg=65, gender="female", data={"chest": 90.0, "waist": 70.0})
    m2 = Measurement(client_id=cp2.id, source="ai", version=1, height_cm=180, weight_kg=80, gender="male", data={"chest": 100.0})
    db.add_all([m1, m2])
    db.commit()
    ID = dict(t1=t1.id, t2=t2.id, c1=c1.id, c2=c2.id, carnet1=carnet1.id, carnet2=carnet2.id, m1=m1.id, m2=m2.id)


def H(uid, role):
    return {"Authorization": f"Bearer {create_access_token(uid, role)}"}


T1, T2, C1, C2 = H(ID["t1"], "tailor"), H(ID["t2"], "tailor"), H(ID["c1"], "client"), H(ID["c2"], "client")


def reset_limit():
    rate_limit._STORE.clear()


def nouvelle(headers=T1, carnet="carnet1", days=7):
    r = client.post("/api/tailor/invites", json={"tailor_client_id": ID[carnet], "days": days}, headers=headers)
    return r


print("== Creation : reservee au tailleur, pour sa propre fiche")
code(client.post("/api/tailor/invites", json={"tailor_client_id": ID["carnet1"]}), 401, "sans compte")
code(client.post("/api/tailor/invites", json={"tailor_client_id": ID["carnet1"]}, headers=C1), 403, "un client ne peut pas inviter")
code(nouvelle(T2, "carnet1"), 404, "un autre tailleur ne peut pas inviter sur ma fiche")
code(client.post("/api/tailor/invites", json={"tailor_client_id": ID["carnet1"], "days": 365}, headers=T1), 422, "duree au-dela de 30 jours refusee")
r = code(nouvelle(), 201, "creation")
inv = r.json()
token = inv["token"]
check(len(token) >= 43, f"jeton long ({len(token)} caracteres)")
check(inv["path"] == f"/invitation/{token}", "le lien contient le jeton")
check(inv["status"] == "pending", "en attente")
with SessionLocal() as db:
    row = db.query(MeasureInvite).first()
    check(token not in (row.token_hash or "") and len(row.token_hash) == 64, "le jeton n'est pas conserve (empreinte seulement)")
    dump = " ".join(str(v) for v in row.__dict__.values())
    check(token not in dump, "nulle part ailleurs dans la ligne")
other = nouvelle().json()["token"]
check(other != token, "jetons differents d'une invitation a l'autre")
lst = code(client.get("/api/tailor/invites", headers=T1), 200, "liste du tailleur").json()
check(all("token" not in i for i in lst), "la liste ne rend jamais les jetons")
check(client.get("/api/tailor/invites", headers=T2).json() == [], "un autre atelier ne voit pas ces invitations")

print("\n== Ce que le lien revele")
code(client.get(f"/api/invites/{token}"), 401, "sans compte")
code(client.get(f"/api/invites/{token}", headers=T1), 403, "un tailleur n'ouvre pas un lien de client")
v = code(client.get(f"/api/invites/{token}", headers=C1), 200, "la personne ouvre le lien").json()
check(set(v) == {"shop_name", "expires_at"} and v["shop_name"] == "Atelier Un", f"seulement l'atelier et la date limite : {sorted(v)}")
texte = client.get(f"/api/invites/{token}", headers=C1).text
check("Secrete" not in texte and "699999999" not in texte and "note privee" not in texte, "rien de la fiche du carnet (nom, telephone, notes)")
code(client.get("/api/invites/jeton-inexistant", headers=C1), 404, "jeton inconnu")
check(client.get("/api/invites/jeton-inexistant", headers=C1).json() == client.get(f"/api/invites/{token}x", headers=C1).json(), "meme reponse pour tout lien inutilisable")

print("\n== Avant l'accord, le tailleur ne voit rien")
with SessionLocal() as db:
    check(db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet1"]).count() == 0, "aucune mesure dans le carnet")

print("\n== Accord : seulement SA mesure")
code(client.post(f"/api/invites/{token}/accept", json={"measurement_id": ID["m2"]}, headers=C1), 404, "la mesure d'une autre personne est refusee")
code(client.post(f"/api/invites/{token}/accept", json={"measurement_id": ID["m1"]}, headers=T1), 403, "un tailleur ne peut pas accepter")
code(client.post(f"/api/invites/{token}/accept", json={"measurement_id": ID["m1"]}), 401, "sans compte")
code(client.post(f"/api/invites/{token}/accept", json={"measurement_id": ID["m1"]}, headers=C1), 200, "accord")
with SessionLocal() as db:
    rows = db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet1"]).all()
    check(len(rows) == 1 and rows[0].data == {"chest": 90.0, "waist": 70.0} and rows[0].source == "invitation", "la mesure rejoint le carnet apres l'accord")
    check(db.query(Notification).filter(Notification.user_id == ID["t1"], Notification.type == "measure_invite_accepted").count() == 1, "le tailleur est prevenu")
code(client.get(f"/api/invites/{token}", headers=C1), 404, "le lien ne sert qu'une fois")
code(client.post(f"/api/invites/{token}/accept", json={"measurement_id": ID["m1"]}, headers=C2), 404, "lien deja utilise : refuse pour un autre compte")
code(client.delete(f"/api/tailor/invites/{inv['id']}", headers=T1), 409, "on ne revoque pas un accord donne (c'est a la personne de le retirer)")

print("\n== Retrait de l'accord par la personne")
mine = code(client.get("/api/invites/mine", headers=C1), 200, "mes partages").json()
check(len(mine) == 1 and mine[0]["shop_name"] == "Atelier Un", "un partage listé")
check(client.get("/api/invites/mine", headers=C2).json() == [], "l'autre compte ne voit pas ce partage")
code(client.delete(f"/api/invites/mine/{mine[0]['id']}", headers=C2), 404, "un autre compte ne peut pas retirer mon accord")
code(client.delete(f"/api/invites/mine/{mine[0]['id']}", headers=C1), 204, "retrait")
with SessionLocal() as db:
    check(db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet1"]).count() == 0, "les mesures quittent le carnet du tailleur")

print("\n== Revocation par le tailleur")
code(client.delete(f"/api/tailor/invites/{inv['id']}", headers=T2), 404, "un autre atelier ne peut pas revoquer")
second = [i for i in client.get("/api/tailor/invites", headers=T1).json() if i["status"] == "pending"][0]
code(client.delete(f"/api/tailor/invites/{second['id']}", headers=T1), 204, "revocation")
code(client.get(f"/api/invites/{other}", headers=C1), 404, "lien revoque : meme reponse qu'un lien inconnu")
code(client.post(f"/api/invites/{other}/accept", json={"measurement_id": ID["m1"]}, headers=C1), 404, "accord refuse sur un lien revoque")
code(client.delete(f"/api/tailor/invites/{second['id']}", headers=T1), 204, "revoquer deux fois : sans effet")

print("\n== Expiration")
r = nouvelle(days=1).json()
with SessionLocal() as db:
    row = db.get(MeasureInvite, r["id"])
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
code(client.get(f"/api/invites/{r['token']}", headers=C1), 404, "lien expire : meme reponse")
code(client.post(f"/api/invites/{r['token']}/accept", json={"measurement_id": ID["m1"]}, headers=C1), 404, "accord refuse sur un lien expire")
check([i for i in client.get("/api/tailor/invites", headers=T1).json() if i["id"] == r["id"]][0]["status"] == "expired", "le tailleur le voit « expire »")

print("\n== Refus par la personne")
r = nouvelle().json()
code(client.post(f"/api/invites/{r['token']}/decline", headers=C2), 200, "la personne refuse")
code(client.get(f"/api/invites/{r['token']}", headers=C2), 404, "plus utilisable apres refus")
with SessionLocal() as db:
    check(db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet1"]).count() == 0, "toujours rien dans le carnet")

print("\n== U-3 : un seul usage garanti (mise a jour conditionnelle)")
import app.api.v1.invitations as inv_api  # noqa: E402

r = nouvelle().json()
with SessionLocal() as db:
    perimee = db.get(MeasureInvite, r["id"])
    db.expunge(perimee)  # copie « lue avant » : encore en attente pour la requete qui va perdre la course
    gagnante = db.get(MeasureInvite, r["id"])
    gagnante.accepted_at = datetime.now(timezone.utc)
    gagnante.accepted_by_user_id = ID["c2"]
    db.commit()
vrai = inv_api._pending_by_token
inv_api._pending_by_token = lambda token, db, request: perimee
try:
    avant = 0
    with SessionLocal() as db:
        avant = db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet1"]).count()
    code(client.post(f"/api/invites/{r['token']}/accept", json={"measurement_id": ID["m1"]}, headers=C1), 404, "la perdante de la course : refusee")
    code(client.post(f"/api/invites/{r['token']}/decline", headers=C1), 404, "refuser un lien deja pris : refuse aussi")
finally:
    inv_api._pending_by_token = vrai
with SessionLocal() as db:
    check(db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet1"]).count() == avant, "rien n'a ete copie par la perdante")
    check(db.get(MeasureInvite, r["id"]).accepted_by_user_id == ID["c2"], "l'invitation reste a la gagnante")

import threading  # noqa: E402

r = nouvelle().json()
res: list[int] = []
barriere = threading.Barrier(2)


def course(h, mid):
    barriere.wait()
    res.append(client.post(f"/api/invites/{r['token']}/accept", json={"measurement_id": mid}, headers=h).status_code)


# deux comptes, une seule invitation, au meme instant
th = [threading.Thread(target=course, args=(C1, ID["m1"])), threading.Thread(target=course, args=(C2, ID["m2"]))]
[t.start() for t in th]
[t.join() for t in th]
check(sorted(res) == [200, 404], f"deux acceptations simultanees : une seule reussit ({res})")
with SessionLocal() as db:
    check(db.query(MeasureInvite).filter(MeasureInvite.id == r["id"], MeasureInvite.accepted_at.isnot(None)).count() == 1, "un seul accord enregistre")

print("\n== U-3 : fiche deja renseignee = confirmation du tailleur avant d'y ajouter")
with SessionLocal() as db:
    db.add(TailorClientMeasurement(tailor_client_id=ID["carnet2"], data={"chest": 80.0}, source="tailor"))
    db.commit()
r2 = client.post("/api/tailor/invites", json={"tailor_client_id": ID["carnet2"]}, headers=T2).json()
a = code(client.post(f"/api/invites/{r2['token']}/accept", json={"measurement_id": ID["m2"]}, headers=C2), 200, "accord sur une fiche qui a deja des mesures").json()
check(a.get("needs_confirmation") is True, "la reponse dit qu'une confirmation est attendue")
with SessionLocal() as db:
    rows = db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet2"]).all()
    check(len(rows) == 1 and rows[0].source == "tailor", "la fiche n'est PAS modifiee avant confirmation")
    check(db.query(Notification).filter(Notification.user_id == ID["t2"], Notification.type == "measure_invite_to_confirm").count() == 1, "le tailleur est prevenu qu'il doit confirmer")
st = [i for i in client.get("/api/tailor/invites", headers=T2).json() if i["id"] == r2["id"]][0]["status"]
check(st == "to_confirm", f"statut « a confirmer » ({st})")
code(client.post(f"/api/tailor/invites/{r2['id']}/confirm", headers=T1), 404, "un autre atelier ne peut pas confirmer")
code(client.post(f"/api/tailor/invites/{r2['id']}/confirm", headers=C2), 403, "un client ne peut pas confirmer")
code(client.post(f"/api/tailor/invites/{r2['id']}/reject", headers=T2), 200, "le tailleur ignore")
with SessionLocal() as db:
    check(db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet2"]).count() == 1, "ignoree : rien n'entre dans la fiche")
code(client.post(f"/api/tailor/invites/{r2['id']}/confirm", headers=T2), 404, "on ne confirme plus une invitation ignoree")
check(r2["id"] not in [x["id"] for x in client.get("/api/invites/mine", headers=C2).json()], "la personne ne voit plus ce partage (non ajoute)")
r3 = client.post("/api/tailor/invites", json={"tailor_client_id": ID["carnet2"]}, headers=T2).json()
code(client.post(f"/api/invites/{r3['token']}/accept", json={"measurement_id": ID["m2"]}, headers=C2), 200, "nouvel accord")
code(client.post(f"/api/tailor/invites/{r3['id']}/confirm", headers=T2), 200, "le tailleur confirme")
with SessionLocal() as db:
    rows = db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet2"]).all()
    check(len(rows) == 2 and {x.source for x in rows} == {"tailor", "invitation"}, "confirmee : la mesure s'ajoute (sans ecraser l'existante)")
code(client.post(f"/api/tailor/invites/{r3['id']}/confirm", headers=T2), 404, "confirmer deux fois : refuse")
mine = [x for x in client.get("/api/invites/mine", headers=C2).json() if x["id"] == r3["id"]]
check(len(mine) == 1 and mine[0]["status"] == "accepted", "visible cote personne, retirable")
code(client.delete(f"/api/invites/mine/{mine[0]['id']}", headers=C2), 204, "la personne retire")
with SessionLocal() as db:
    check(db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet2"], TailorClientMeasurement.source == "invitation").count() == 0, "retrait : la copie part, la mesure du tailleur reste")

print("\n== U-3 : fiche liee a un autre compte")
with SessionLocal() as db:
    db.get(TailorClient, ID["carnet1"]).linked_user_id = ID["c2"]
    db.query(TailorClientMeasurement).filter(TailorClientMeasurement.tailor_client_id == ID["carnet1"]).delete()
    db.commit()
r4 = nouvelle().json()
a = code(client.post(f"/api/invites/{r4['token']}/accept", json={"measurement_id": ID["m1"]}, headers=C1), 200, "autre compte que celui de la fiche").json()
check(a.get("needs_confirmation") is True, "confirmation demandee quand la fiche est liee a quelqu'un d'autre")

print("\n== Limite d'essais par adresse")
reset_limit()
statuts = [client.get(f"/api/invites/essai-{i}", headers=C1).status_code for i in range(65)]
check(statuts.count(404) == 60 and 429 in statuts[60:], f"60 essais puis 429 ({statuts.count(404)} x 404, {statuts.count(429)} x 429)")
reset_limit()

print("\n== Plafond de liens en attente")
codes = [nouvelle().status_code for _ in range(25)]
check(429 in codes and codes.count(201) <= 20, f"au plus 20 liens en attente, puis 429 ({codes.count(201)} crees)")

print(f"\n{len(FAILS)} echec(s)")
for f_ in FAILS:
    print("  -", f_)
sys.exit(1 if FAILS else 0)
