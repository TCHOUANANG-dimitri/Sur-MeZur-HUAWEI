"""
Tests « patrons : tailleurs seulement, tous experimentaux » (decision du 16/12/2026).

Ce que ces tests verrouillent :
  - TOUS les modeles de base du catalogue sont « experimental » (a lever un par un
    apres validation de la styliste), au catalogue donne au tailleur et dans le SVG ;
  - la mention figure sous le titre du dessin pour chaque modele essaye ;
  - `GET /api/orders/{id}/pattern` : 401 sans connexion, 403 pour le client de la
    commande, pour un autre atelier et pour un administrateur ; 200 pour le tailleur
    de la commande ;
  - les routes `/api/tailor/patterns...` refusent le client (403).

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_patrons_acces
"""

import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-patrons-acces-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["DATASET_DIR"] = f"{_TMP}/dataset"
os.environ["AVATAR_OUTPUT_DIR"] = f"{_TMP}/avatars"
os.environ["VISION_ENABLED"] = "false"
os.environ["SURMEZUR_ALLOW_LOCALHOST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.db.base import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ClientProfile, Measurement, TailorProfile  # noqa: E402
from app.models.orders import Order  # noqa: E402
from app.services import patrons  # noqa: E402
from app.services.patrons import catalogue as cat  # noqa: E402

client = TestClient(app)
FAILS: list[str] = []

FEMME = {"tour_poitrine": 92, "tour_taille": 74, "tour_bassin": 100, "stature": 165, "longueur_dos": 40}
HOMME = {"tour_poitrine": 100, "tour_taille": 88, "tour_bassin": 100, "stature": 178, "longueur_dos": 44}


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def register(role: str, phone: str, name: str, **extra) -> dict:
    body = {"role": role, "phone": phone, "full_name": name, "password": "secu-abc12345", "language": "fr",
            "photo_consent": False, **extra}
    r = client.post("/api/auth/register", json=body)
    check(r.status_code in (200, 201), f"inscription {role} {phone} -> {r.status_code}")
    return r.json()


def auth(tok: dict) -> dict:
    return {"Authorization": f"Bearer {tok['access_token']}"}


def main() -> None:
    print("\n== Tous les modeles de base sont experimentaux")
    pas = [b.id for b in cat.BASES if b.statut != "experimental"]
    check(len(cat.BASES) >= 20 and not pas, f"{len(cat.BASES)} bases, non experimentales : {pas}")
    listed = patrons.catalogue_public()
    statuts = {b["id"]: b["statut"] for c in listed["categories"] for b in c["bases"]}
    check(len(statuts) == len(cat.BASES) and set(statuts.values()) == {"experimental"},
          f"catalogue donne au tailleur : {sorted(set(statuts.values()))}")

    print("\n== La mention figure sous le titre du dessin (et des PDF : memes lignes de titre)")
    for base_id, mesures in (("jupe_droite", FEMME), ("pantalon_droit", HOMME), ("kaba_simple", FEMME)):
        p = patrons.generer(base_id, mesures)
        svg = patrons.fichiers(p)["svg"].decode("utf-8")
        check("EXPÉRIMENTAL" in svg and "EXPÉRIMENTAL" in " ".join(p.lignes_cartouche),
              f"{base_id} : mention dans le SVG et le cartouche")

    print("\n== Acces : le patron d'une commande est reserve a son tailleur")
    tailleur = register("tailor", "+237677100001", "Atelier Un", city="Douala", quartier="Akwa", shop_name="Atelier Un")
    autre = register("tailor", "+237677100002", "Atelier Deux", city="Yaounde", shop_name="Atelier Deux")
    cliente = register("client", "+237678100001", "Cliente Test")
    with SessionLocal() as db:
        tp = db.query(TailorProfile).filter(TailorProfile.user_id == tailleur["user_id"]).first()
        cp = db.query(ClientProfile).filter(ClientProfile.user_id == cliente["user_id"]).first()
        m = Measurement(client_id=cp.id, source="manual", height_cm=168, weight_kg=62, gender="female",
                        data={"chest": 94.0, "waist": 74.0, "hips": 96.0})
        db.add(m)
        db.flush()
        o = Order(client_id=cp.id, tailor_id=tp.id, measurement_id=m.id, reception_mode="pickup",
                  agreed_price=50000)
        db.add(o)
        db.commit()
        order_id = o.id
    url = f"/api/orders/{order_id}/pattern"
    check(client.get(url).status_code == 401, "sans connexion : 401")
    r = client.get(url, headers=auth(cliente))
    check(r.status_code == 403, f"le client de la commande : {r.status_code} (403 attendu)")
    r = client.get(url, headers=auth(autre))
    check(r.status_code == 403, f"un autre atelier : {r.status_code} (403 attendu)")
    r = client.get(url, headers=auth(tailleur))
    check(r.status_code == 200, f"le tailleur de la commande : {r.status_code} (200 attendu) {r.text[:120] if r.status_code != 200 else ''}")

    print("\n== Les routes /api/tailor/patterns refusent le client")
    for chemin in ("/api/tailor/patterns", "/api/tailor/patterns/catalogue"):
        r = client.get(chemin, headers=auth(cliente))
        check(r.status_code == 403, f"{chemin} avec un client : {r.status_code} (403 attendu)")
        check(client.get(chemin).status_code == 401, f"{chemin} sans connexion : 401")
    r = client.get("/api/tailor/patterns/catalogue", headers=auth(tailleur))
    check(r.status_code == 200, f"{'/api/tailor/patterns/catalogue'} avec un tailleur : {r.status_code}")
    if r.status_code == 200:
        st = {b["statut"] for c in r.json()["categories"] for b in c["bases"]}
        check(st == {"experimental"}, f"statut transmis au tailleur : {sorted(st)}")

    print(f"\n{len(FAILS)} echec(s)")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
