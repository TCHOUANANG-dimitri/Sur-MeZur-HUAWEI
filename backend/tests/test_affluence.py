"""Affluence : ce qui faisait attendre tout le monde a l'essai des 100 utilisateurs (25/12/2026).

Petites images fabriquees en fond et une demande a la fois, deux processus sur la meme photo, compteur de vues qui ne
relance pas l'index, un seul recalcul a la fois, liste des tailleurs sur une seule connexion."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-affluence-")
os.environ.update(DATABASE_URL=f"sqlite:///{_TMP}/t.db", UPLOAD_DIR=f"{_TMP}/u", PROTECTED_DIR=f"{_TMP}/p", DATASET_DIR=f"{_TMP}/d",
                  AVATAR_OUTPUT_DIR=f"{_TMP}/a", VISION_ENABLED="false", SURMEZUR_ALLOW_LOCALHOST="1", ENV="development")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import event  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.base import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import GarmentModel, TailorProfile, User  # noqa: E402
from app.models.catalog import Category  # noqa: E402
from app.models.reco import GarmentImageMeta  # noqa: E402
from app.services import platform_settings  # noqa: E402
from app.services.reco import cartes, index  # noqa: E402

FAILS = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
with SessionLocal() as db:
    c = Category(name="Robe d'essai", gender="female")
    db.add(c)
    db.flush()
    for i in range(8):
        Image.new("RGB", (900, 1200), (20 * i, 90, 120)).save(Path(settings.upload_dir) / f"r{i}.jpg")
        db.add(GarmentModel(name=f"Robe {i}", category_id=c.id, status="published", photo_url=f"/uploads/r{i}.jpg"))
    for i in range(12):
        u = User(role="tailor", phone=f"+2376900200{i:02d}", full_name=f"T{i}", password_hash="x", is_active=True)
        db.add(u)
        db.flush()
        db.add(TailorProfile(user_id=u.id, tailor_type="individual", shop_name=f"A{i}", city="Douala", verification_status="approved"))
    db.commit()


def metas():
    with SessionLocal() as db:
        return db.query(GarmentImageMeta).count()


client = TestClient(app)
r = client.get("/api/feed?gender=female")
check(r.status_code == 200 and metas() <= cartes.MESURES_PAR_REQUETE, f"une visite fabrique au plus {cartes.MESURES_PAR_REQUETE} petites images ({metas()})")
check(all(x["image"]["url"] for x in r.json()["items"]), "les autres cartes gardent leur photo d'origine")

avant = metas()
with cartes._MESURE_EN_COURS:
    debut = time.perf_counter()
    r = client.get("/api/feed?gender=female")
    check(r.status_code == 200 and metas() == avant, "si une demande en fabrique deja, les autres n'attendent pas")

# Deux processus mesurent la meme photo : la ligne apparait entre la lecture et l'enregistrement.
with SessionLocal() as db:
    faits = {x[0] for x in db.query(GarmentImageMeta.garment_model_id).all()}
    m = next(x for x in db.query(GarmentModel).all() if x.id not in faits)
    vrai = cartes.mesurer_image

    def pendant(url, mid=None):
        with SessionLocal() as autre:
            autre.add(GarmentImageMeta(garment_model_id=mid, url=url, width=11, height=22, color="#000000"))
            autre.commit()
        return vrai(url, mid)
    cartes.mesurer_image = pendant
    try:
        lignes = cartes.assurer_mesures(db, [m])
        check(lignes[m.id].width == 11, "deux processus sur la meme photo : pas d'erreur 500")
    finally:
        cartes.mesurer_image = vrai
check(not cartes._MESURE_EN_COURS.locked(), "le tour est toujours rendu")

n = cartes.prechauffer(pause=0)
check(metas() == 8 and n > 0 and cartes.prechauffer(pause=0) == 0, f"preparation en fond : tout le catalogue, une seule fois ({n})")
r = client.get("/api/feed?gender=female").json()["items"]
check(sum(bool(x["image"]["thumb_url"]) for x in r) >= 7, "les cartes servent les petites images")
Path(settings.upload_dir, "vignettes").exists() and [f.unlink() for f in Path(settings.upload_dir, "vignettes").glob("*.webp")]
with cartes._MESURE_EN_COURS:
    r = client.get("/api/feed?gender=female").json()["items"]
check(not any(x["image"]["thumb_url"] for x in r), "petite image disparue : photo d'origine, jamais une adresse morte")

# Vues : comptees par la base, sans recalcul de l'index.
with SessionLocal() as db:
    mid = db.query(GarmentModel.id).first()[0]
    index.obtenir(db)
    e = index._CACHE["index"]
    index.obtenir(db)
    check(index._CACHE["index"] is e, "catalogue inchange : meme index")
    date = db.get(GarmentModel, mid).updated_at
v = client.get(f"/api/models/{mid}").json()
with SessionLocal() as db:
    m = db.get(GarmentModel, mid)
    check(m.view_count == 1 and m.updated_at == date, "une visite compte 1 et ne change pas la date de modification")
    index.obtenir(db)
    check(index._CACHE["index"] is e, "une visite de fiche ne fait pas recalculer l'index")
    m.name = "Robe renommee"
    db.commit()
    check(index.obtenir(db) is not e, "un modele modifie est bien relu")
    m.status = "hidden"
    db.commit()
    check(mid not in index.obtenir(db).docs, "un modele masque sort de l'index")

# Un seul recalcul quand dix demandes arrivent ensemble sur un cache vide.
index.invalider()
appels, vrai_c = [], index.construire


def lent(db):
    appels.append(1)
    time.sleep(0.3)
    return vrai_c(db)


def lire():
    with SessionLocal() as db:
        index.obtenir(db)


index.construire = lent
fils = [threading.Thread(target=lire) for _ in range(6)]
[f.start() for f in fils]
[f.join() for f in fils]
index.construire = vrai_c
check(len(appels) == 1, f"six demandes ensemble : un seul recalcul ({len(appels)})")

pris = {"dehors": 0, "max": 0}


@event.listens_for(engine, "checkout")
def _sortie(*_):
    pris["dehors"] += 1
    pris["max"] = max(pris["max"], pris["dehors"])


@event.listens_for(engine, "checkin")
def _retour(*_):
    pris["dehors"] -= 1


platform_settings._cache.clear()
r = client.get("/api/tailors")
check(r.status_code == 200 and len(r.json()) == 12 and pris["max"] == 1, f"liste des tailleurs : une seule connexion a la base ({pris['max']})")

# Guichet (26/12/2026) : petit pool, beaucoup de demandes a la fois. Sans guichet, blocage de 30 s puis erreurs 500.
import asyncio  # noqa: E402

import httpx  # noqa: E402

from app.core.guichet import Guichet, places_du_pool  # noqa: E402

check(places_du_pool(engine.pool) == engine.pool.size() + engine.pool._max_overflow - 2, "guichet : deux connexions gardees en reserve")


async def ensemble(cible, n, chemin):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=cible), base_url="http://t") as c:
        return await asyncio.gather(*(c.get(chemin, headers={"X-Forwarded-For": f"10.9.{i // 200}.{i % 200}"}) for i in range(n)))


platform_settings._cache.clear()
pris["max"] = 0
t0 = time.monotonic()
rep = asyncio.run(ensemble(app, 200, "/api/categories"))
check([r.status_code for r in rep].count(200) == 200, f"200 demandes ensemble : toutes servies en {time.monotonic() - t0:.1f} s")
check(pris["max"] <= engine.pool.size() + engine.pool._max_overflow, f"jamais plus de connexions que le pool ({pris['max']})")

suivi = {"en_cours": 0, "max": 0}


async def lente(scope, receive, send):
    suivi["en_cours"] += 1
    suivi["max"] = max(suivi["max"], suivi["en_cours"])
    await asyncio.sleep(0.2)
    suivi["en_cours"] -= 1
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})
    await asyncio.sleep(0.5)        # suite en fond : ne doit retenir personne


t0 = time.monotonic()
rep = asyncio.run(ensemble(Guichet(lente, places=3, attente_max=5), 9, "/api/x"))
check(suivi["max"] == 3 and all(r.status_code == 200 for r in rep), f"au plus 3 a la fois ({suivi['max']})")
rep = asyncio.run(ensemble(Guichet(lente, places=1, attente_max=0.1), 3, "/api/x"))
codes = sorted(r.status_code for r in rep)
check(codes == [200, 503, 503] and all(r.headers.get("retry-after") == "5" and r.json()["detail"] for r in rep if r.status_code == 503),
      f"trop d'attente : 503 clair, sans blocage ({codes})")
rep = asyncio.run(ensemble(Guichet(lente, places=1, attente_max=0.1), 4, "/uploads/x"))
check(all(r.status_code == 200 for r in rep), "les images ne passent pas par le guichet")


print("\nECHECS :", FAILS or "aucun")
sys.exit(1 if FAILS else 0)
