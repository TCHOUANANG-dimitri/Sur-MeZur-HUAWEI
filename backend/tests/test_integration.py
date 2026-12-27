"""
Integration securite + patrons : les routes de patrons respectent les regles
sur les fichiers prives, et les modeles experimentaux sont signales.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_integration
"""

import io
import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-integration-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["PROTECTED_DIR"] = f"{_TMP}/protected"
os.environ["DATASET_DIR"] = f"{_TMP}/dataset"
os.environ["AVATAR_OUTPUT_DIR"] = f"{_TMP}/avatars"
os.environ["VISION_ENABLED"] = "false"
os.environ["SURMEZUR_ALLOW_LOCALHOST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.db.base import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ClientProfile, TailorProfile, User  # noqa: E402
from app.services.patrons import catalogue as cat  # noqa: E402
from app.services.user_deletion import delete_user_cascade  # noqa: E402

client = TestClient(app)
FAILS: list[str] = []
FEMME = {"height": 165, "chest": 96, "waist": 78, "hips": 106, "back_length": 40, "shoulder": 37,
         "sleeve_length": 58, "waist_hip_height": 20, "neck": 35, "thigh": 60}


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label, flush=True)
    if not cond:
        FAILS.append(label)


def ok(resp, label: str, code: int = 200):
    good = resp.status_code == code
    check(good, f"{label} -> {resp.status_code}" + ("" if good else f" {resp.text[:300]}"))
    return resp


def make_user(role: str, phone: str) -> tuple[str, dict]:
    with SessionLocal() as db:
        user = User(role=role, phone=phone, full_name=f"Essai {role}", password_hash=hash_password("secu-abc123"))
        db.add(user)
        db.flush()
        if role == "client":
            db.add(ClientProfile(user_id=user.id))
        else:
            db.add(TailorProfile(user_id=user.id, tailor_type="individual", shop_name="Atelier"))
        db.commit()
        uid = user.id
    return uid, {"Authorization": f"Bearer {create_access_token(uid, role)}"}


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 60), (200, 190, 180)).save(buf, "PNG")
    return buf.getvalue()


def pattern(headers: dict, garment: str, base: str, image: bytes | None = None) -> dict:
    files = {"image": ("modele.html", image, "image/png")} if image else None
    created = ok(client.post("/api/tailor/patterns", headers=headers, files=files,
                             data={"garment_type": garment, "base": base, "measurements": json.dumps(FEMME)}),
                 f"demande {base}", 201).json()
    return ok(client.get(f"/api/tailor/patterns/{created['id']}", headers=headers), f"patron {base}").json()


def store_files(pattern_id: str) -> list[str]:
    folder = Path(settings.upload_dir).resolve().parent / "tailor_store" / "patterns"
    return sorted(p.name for p in folder.glob(f"{pattern_id}*"))


def fiabilite_et_photos() -> None:
    """File des analyses (fiabilite) et regles sur les photos (securite)."""
    from app.api.v1 import measurements as measurements_routes
    from app.models.measurements import MeasurementSession

    print("\n== File des analyses et photos privees")
    _, ch = make_user("client", "+237691000011")
    previous = settings.measurement_worker_mode
    settings.measurement_worker_mode = "file"  # l'analyse attend : aucun fil ne tourne ici
    try:
        def session() -> str:
            return ok(client.post("/api/measurements/session", headers=ch,
                                  json={"height_cm": 170, "weight_kg": 65, "gender": "female"}), "session").json()["id"]

        def send(sid: str, side: bytes):
            return client.post(f"/api/measurements/session/{sid}/photos", headers=ch,
                               files={"front": ("f.png", png(), "image/png"), "side": ("s.png", side, "image/png")})

        def private_files() -> list[str]:
            folder = Path(settings.protected_dir) / "measurement_photos"
            return [p.name for p in folder.glob("*")] if folder.exists() else []

        sid = session()
        ok(send(sid, b"<html></html>"), "seconde photo refusee", 415)
        check(private_files() == [], f"la premiere n'est pas gardee {private_files()}")

        genuine = measurements_routes.verifier_photo
        measurements_routes.verifier_photo = lambda chemin, vue: "Vos pieds ne sont pas dans le cadre" if chemin else None
        try:
            ok(send(sid, png()), "controle de pose : photo refusee tout de suite", 422)
        finally:
            measurements_routes.verifier_photo = genuine
        check(private_files() == [], "fichiers refuses effaces du stock prive")

        with SessionLocal() as db:
            row = db.get(MeasurementSession, sid)
            check(row.status == "processing" and row.started_at is None and bool(row.error_message),
                  "refus note sur la session, qui reste ouverte")
        refusee = session()
        measurements_routes.verifier_photo = lambda chemin, vue: "Vos pieds ne sont pas dans le cadre" if chemin else None
        try:
            ok(send(refusee, png()), "seconde session : photo refusee", 422)
        finally:
            measurements_routes.verifier_photo = genuine
        _, ah = make_user("admin", "+237691000012")

        def sante() -> dict:
            return ok(client.get("/api/admin/measure/health", headers=ah), "sante de la mesure").json()

        def journal(statut: str) -> list[str]:
            url = f"/api/admin/tables/measurement-sessions?status={statut}"
            return [r["id"] for r in ok(client.get(url, headers=ah), f"journal {statut}").json()["items"]]

        avant = sante()
        check(avant["refused"] == 2 and avant["failed"] == 2 and avant["success_rate_pct"] == 0.0,
              f"les refus a l'envoi comptent comme des echecs {avant}")
        check(set(journal("refused")) == {sid, refusee} and journal("processing") == [], "journal : « refused » a part")
        detail = ok(client.get(f"/api/admin/measurement-sessions/{refusee}", headers=ah), "detail refusee").json()
        check(detail["status"] == "refused" and "pieds" in detail["error_message"], "detail : statut et message")

        ok(send(sid, png()), "photos acceptees, en file")
        check(journal("refused") == [refusee] and journal("processing") == [sid], "la reprise n'est plus « refusee »")
        with SessionLocal() as db:
            row = db.get(MeasurementSession, sid)
            check(row.error_message is None, "message du refus efface")
            row.status, row.finished_at = "ready", row.started_at  # analyse reussie, simulee
            db.commit()
        apres = sante()
        check(apres["success"] == 1 and apres["refused"] == 1 and apres["success_rate_pct"] == 50.0,
              f"refusee puis reussie = une reussite {apres['success']}/{apres['total']}")
        with SessionLocal() as db:
            row = db.get(MeasurementSession, sid)
            row.status, row.finished_at = "processing", None
            db.commit()
        with SessionLocal() as db:
            row = db.get(MeasurementSession, sid)
            check(row.status == "processing" and row.front_photo_url.startswith("protected://"), "en attente, stock prive")
        r = ok(client.post("/api/me/photos/purge", headers=ch), "suppression pendant l'attente")
        check(r.json().get("deleted") == 2 and private_files() == [], "fichiers effaces")
        with SessionLocal() as db:
            row = db.get(MeasurementSession, sid)
            check(row.status == "failed" and "supprimées" in (row.error_message or ""),
                  f"l'analyse est close, pas bloquee ({row.status})")
    finally:
        settings.measurement_worker_mode = previous
    ok(client.get("/api/health/base"), "controle de la base pour la surveillance")


def modeles_non_publies() -> None:
    """« J'aime » suit la meme regle que la fiche du modele (constat de M4)."""
    from app.models.catalog import Category, GarmentModel, GarmentModelLike

    print("\n== « J'aime » sur un modele non publie")
    author_id, author = make_user("client", "+237691000021")
    _, other = make_user("client", "+237691000022")
    with SessionLocal() as db:
        category = Category(name="Essai j'aime", gender="female")
        db.add(category)
        db.flush()
        ids = {}
        for state, owner in (("pending", author_id), ("hidden", None), ("rejected", author_id), ("published", None)):
            model = GarmentModel(name=f"Secret {state}", category_id=category.id, status=state, created_by=owner)
            db.add(model)
            db.flush()
            ids[state] = model.id
        db.commit()

    def likes(model_id: str) -> int:
        with SessionLocal() as db:
            return db.query(GarmentModelLike).filter(GarmentModelLike.garment_model_id == model_id).count()

    for state in ("pending", "hidden", "rejected"):
        for verb in ("post", "delete"):
            r = getattr(client, verb)(f"/api/models/{ids[state]}/like", headers=other)
            check(r.status_code == 404 and "Secret" not in r.text, f"{verb} {state} par un tiers refuse ({r.status_code})")
        check(likes(ids[state]) == 0, f"aucun « j'aime » enregistre ({state})")
    ok(client.post(f"/api/models/{ids['pending']}/like", headers=author), "l'auteur aime sa proposition en attente")
    ok(client.delete(f"/api/models/{ids['pending']}/like", headers=author), "et retire son « j'aime »")
    ok(client.post(f"/api/models/{ids['published']}/like", headers=other), "modele publie : inchange")
    check(likes(ids["published"]) == 1, "enregistre")
    ok(client.delete(f"/api/models/{ids['published']}/like", headers=other), "retrait : inchange")
    ok(client.post("/api/models/inconnu/like", headers=other), "modele inconnu", 404)


def main() -> None:
    modeles_non_publies()
    fiabilite_et_photos()
    uid, th = make_user("tailor", "+237691000001")
    _, other = make_user("tailor", "+237691000002")
    _, ch = make_user("client", "+237691000003")

    print("\n== Modeles experimentaux signales")
    experimental = [b for b in cat.BASES if b.statut == "experimental"]
    stable = [b for b in cat.BASES if b.statut != "experimental"]
    # Decision du 16/12 : tous les patrons sont marques experimentaux.
    check(bool(experimental) and not stable, f"{len(experimental)} experimentaux, {len(stable)} disponibles")
    listed = ok(client.get("/api/tailor/patterns/catalogue", headers=th), "catalogue").json()
    statuses = {b["id"]: b["statut"] for c in listed["categories"] for b in c["bases"]}
    check(all(statuses.get(b.id) == "experimental" for b in experimental), "statut transmis au tailleur")

    exp = pattern(th, "kaba", "kaba_etages", image=png())
    check(exp["status"] == "ready", f"patron experimental genere ({exp.get('error_message')})")
    check((exp.get("result") or {}).get("base", {}).get("statut") == "experimental", "statut dans le resultat")
    svg = ok(client.get(exp["svg_url"], headers=th), "svg").text
    check("EXPÉRIMENTAL" in svg, "mention sur le dessin (et les PDF, memes lignes de titre)")
    normal = pattern(th, "jupe", "jupe_droite")
    check("EXPÉRIMENTAL" in ok(client.get(normal["svg_url"], headers=th), "svg jupe").text,
          "mention aussi sur un modele de base (tous experimentaux)")

    print("\n== Fichiers de patron : prives, au seul atelier, jamais en cache")
    urls = [exp["svg_url"], exp["image_url"], *(exp["pdf_urls"] or {}).values()]
    check(len(urls) == 5, f"svg, image et trois PDF ({len(urls)})")
    for url in urls:
        r = client.get(url, headers=th)
        check(r.status_code == 200 and r.headers.get("cache-control") == "no-store"
              and r.headers.get("x-content-type-options") == "nosniff",
              f"{url.rsplit('/', 1)[-1]} : atelier, no-store, nosniff ({r.status_code}, {r.headers.get('cache-control')})")
        codes = (client.get(url).status_code, client.get(url, headers=other).status_code,
                 client.get(url, headers=ch).status_code)
        check(codes == (401, 404, 403), f"{url.rsplit('/', 1)[-1]} : anonyme, autre atelier, client {codes}")
    check(client.get(exp["image_url"], headers=th).headers.get("content-type") == "image/png",
          "image de reference servie comme image malgre son nom en .html")
    public = [p for p in Path(settings.upload_dir).rglob("*") if p.is_file()]
    check(not public, f"rien dans le dossier public ({public[:3]})")
    ok(client.post("/api/tailor/patterns", headers=th, data={"garment_type": "jupe", "measurements": json.dumps(FEMME)},
                   files={"image": ("x.png", b"<html><script>1</script>", "image/png")}), "fausse image refusee", 400)

    print("\n== Suppression")
    check(len(store_files(exp["id"])) == 5, f"fichiers presents {store_files(exp['id'])}")
    ok(client.delete(f"/api/tailor/patterns/{exp['id']}", headers=other), "autre atelier ne supprime pas", 404)
    ok(client.delete(f"/api/tailor/patterns/{exp['id']}", headers=th), "suppression", 204)
    check(store_files(exp["id"]) == [], f"plus aucun fichier {store_files(exp['id'])}")
    with SessionLocal() as db:
        delete_user_cascade(db, db.get(User, uid))
        db.commit()
    check(store_files(normal["id"]) == [], "compte supprime : fichiers de patrons effaces")

    print()
    if FAILS:
        print(f"ECHECS : {len(FAILS)}")
        raise SystemExit(1)
    print("ECHECS : aucun")


if __name__ == "__main__":
    main()
