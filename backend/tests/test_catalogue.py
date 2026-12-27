"""
Filtres du catalogue (GET /api/models) : favoris, tri par popularite,
categorie et recherche, seuls ou combines, sur une base SQLite jetable.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_catalogue
"""

import os
import re
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-catalogue-test-")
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
from app.models import GarmentModel  # noqa: E402
from app.models.catalog import Category  # noqa: E402

client = TestClient(app)
FAILS: list[str] = []


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def ok(resp, label: str, code: int = 200):
    good = resp.status_code == code
    check(good, f"{label} -> {resp.status_code}" + ("" if good else f" {resp.text[:300]}"))
    return resp


def seed() -> dict:
    with SessionLocal() as db:
        robes = Category(name="Robes", gender="female")
        hauts = Category(name="Haut", gender="male")
        db.add_all([robes, hauts])
        db.flush()
        # Crees du plus ancien au plus recent.
        kaba = GarmentModel(category_id=robes.id, name="Robe kaba", status="published", style_tags=["wax"])
        sirene = GarmentModel(category_id=robes.id, name="Robe sirene", status="published")
        chemise = GarmentModel(category_id=hauts.id, name="Chemise brodee", status="published")
        for m in (kaba, sirene, chemise):
            db.add(m)
            db.flush()
        ids = {"robes": robes.id, "kaba": kaba.id, "sirene": sirene.id, "chemise": chemise.id}
        db.commit()
        return ids


def register(phone: str) -> dict:
    r = ok(client.post("/api/auth/register", json={
        "role": "client", "phone": phone, "full_name": "Cliente", "password": "secu-abc123",
    }), f"inscription {phone}")
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def names(params: str, headers: dict, label: str) -> list[str]:
    r = ok(client.get(f"/api/models?{params}", headers=headers), label)
    return [m["name"] for m in r.json()] if r.status_code == 200 else []


def main() -> None:
    ids = seed()
    a = register("+237633333331")
    b = register("+237633333332")

    print("\n== Coeurs : A aime kaba et sirene, B aime sirene")
    for h, model in ((a, "kaba"), (a, "sirene"), (b, "sirene")):
        ok(client.post(f"/api/models/{ids[model]}/like", headers=h), f"like {model}")

    print("\n== Tri et favoris")
    check(names("sort=popular", a, "plus aimes") == ["Robe sirene", "Robe kaba", "Chemise brodee"],
          "plus aimes : sirene (2), kaba (1), chemise (0)")
    check(set(names("liked_only=true", a, "enregistres")) == {"Robe kaba", "Robe sirene"}, "enregistres de A")
    check(names("liked_only=true&sort=popular", a, "enregistres + plus aimes") == ["Robe sirene", "Robe kaba"],
          "enregistres + plus aimes, dans l'ordre")
    check(names("liked_only=true&sort=popular", b, "enregistres de B + plus aimes") == ["Robe sirene"],
          "enregistres de B seulement")
    check(names("liked_only=true", {}, "enregistres sans compte") == [], "enregistres sans compte : vide")

    print("\n== Categorie et recherche")
    check(set(names(f"category_id={ids['robes']}&liked_only=true&sort=popular", a, "categorie + enregistres + plus aimes"))
          == {"Robe kaba", "Robe sirene"}, "trois filtres combines")
    check(names("q=chemise", a, "recherche par nom") == ["Chemise brodee"], "recherche par nom")
    check(names("q=wax", a, "recherche par etiquette") == ["Robe kaba"], "recherche par etiquette de style")

    liked = {m["name"]: m["liked_by_me"] for m in client.get("/api/models", headers=a).json()}
    check(liked == {"Robe kaba": True, "Robe sirene": True, "Chemise brodee": False}, "liked_by_me exact")

    print("\n== Pagination (offset, limit borne) et vignette")
    tout = names("sort=curated", a, "ordre curated, tout")
    check(len(tout) == 3, "3 modeles publies")
    p1 = names("sort=curated&limit=2", a, "page 1 (limit 2)")
    p2 = names("sort=curated&limit=2&offset=2", a, "page 2 (limit 2, offset 2)")
    check(p1 + p2 == tout and len(p2) == 1, "limit + offset : les pages mises bout a bout redonnent l'ordre complet")
    check(names("sort=curated&offset=5", a, "offset au-dela de la fin") == [], "offset au-dela de la fin : liste vide")
    check(names("sort=curated&limit=100000", a, "limit tres grand") == tout, "limit tres grand : borne, resultat complet")
    check(client.get("/api/models?offset=-1").status_code == 422, "offset negatif refuse (422)")
    check(names("", a, "sans parametre") and set(names("", a, "sans parametre")) == set(tout), "appel sans parametre : inchange")

    from app.core.config import settings  # noqa: E402
    from app.models.reco import GarmentImageMeta  # noqa: E402
    vign = Path(settings.upload_dir) / "vignettes"
    vign.mkdir(parents=True, exist_ok=True)
    nom = f"{ids['kaba']}-abcd1234-360.webp"
    (vign / nom).write_bytes(b"RIFF....WEBP")
    with SessionLocal() as db:
        m = db.get(GarmentModel, ids["kaba"])
        m.photo_url = "/uploads/kaba.jpg"
        db.add(GarmentImageMeta(garment_model_id=m.id, url="/uploads/kaba.jpg", width=800, height=1200,
                                color="#112233", thumb_url=f"/uploads/vignettes/{nom}"))
        db.commit()
    par_nom = {m["name"]: m for m in client.get("/api/models", headers=a).json()}
    check(par_nom["Robe kaba"]["thumb_url"] == f"/uploads/vignettes/{nom}", "thumb_url exposee quand la vignette existe")
    check(par_nom["Robe sirene"]["thumb_url"] is None and par_nom["Chemise brodee"]["thumb_url"] is None,
          "thumb_url nulle sans photo ni vignette")
    (vign / nom).unlink()
    check(client.get("/api/models", headers=a).json()[0].get("thumb_url", 1) is None
          or all(m["thumb_url"] is None for m in client.get("/api/models", headers=a).json()),
          "vignette disparue du disque : thumb_url nulle")
    with SessionLocal() as db:
        db.get(GarmentModel, ids["kaba"]).photo_url = "/uploads/autre.jpg"
        db.commit()
    (vign / nom).write_bytes(b"RIFF....WEBP")
    check(all(m["thumb_url"] is None for m in client.get("/api/models", headers=a).json()),
          "couverture changee depuis le calcul : vignette perimee non exposee")

    for params in ("offset=99999999999999999999", "limit=-1"):
        check(client.get(f"/api/models?{params}").status_code == 422, f"{params} refuse (422), pas d'erreur serveur")

    # Le site vitrine lit le catalogue par une adresse ecrite en dur : elle doit exister
    # (elle visait /api/catalog/models, introuvable : pages de modeles vides, 24/12/2026).
    source = (Path(__file__).resolve().parents[2] / "landing" / "src" / "lib" / "catalogue.ts").read_text(encoding="utf-8")
    chemin = re.search(r"fetch\(`\$\{apiOrigin\(\)\}([^`]+)`", source).group(1)
    check(client.get(chemin).status_code == 200, f"adresse lue par le site vitrine : {chemin}")

    print(f"\n{len(FAILS)} echec(s)")
    for f_ in FAILS:
        print("  -", f_)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
