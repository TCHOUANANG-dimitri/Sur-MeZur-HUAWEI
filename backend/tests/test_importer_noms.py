"""Noms du catalogue releves sur les images : propositions seulement, vrais noms et descriptions gardes, mots-cles appliques."""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-noms-")
os.environ.update(DATABASE_URL=f"sqlite:///{_TMP}/t.db", UPLOAD_DIR=f"{_TMP}/u", PROTECTED_DIR=f"{_TMP}/p", VISION_ENABLED="false",
                  SURMEZUR_ALLOW_LOCALHOST="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.v1.admin_catalog import _apply_ai  # noqa: E402
from app.db.base import Base, SessionLocal, engine  # noqa: E402
from app.models import GarmentModel  # noqa: E402
from app.models.catalog import Category  # noqa: E402
from scripts.importer_noms_catalogue import importer, lire, surs  # noqa: E402

FAILS = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


noms = lire()
check(len(noms) == 302 and len({x["nom_fr"] for x in noms.values()}) == 302, "302 noms, aucun double")
check(len(surs(noms)) == 276, "--surs : 276 noms surs, les 26 a verifier restent de cote")
Base.metadata.create_all(bind=engine)
with SessionLocal() as db:
    c = Category(name="Bas", gender="female")
    db.add(c)
    db.flush()
    u = "/uploads/femme/bas/bas-%04d.jpg"
    db.add_all([
        GarmentModel(name="Bas 0001", description="Ma description", category_id=c.id, photo_url=u % 1),
        GarmentModel(name="Jupe Mariam", category_id=c.id, photo_url=u % 2),
        GarmentModel(name="Bas 0003", category_id=c.id, photo_url=u % 3, ai_status="rejected"),
        GarmentModel(name="Bas 9999", category_id=c.id, photo_url=u % 9999),
    ])
    db.commit()
    attendu = {"proposes": 1, "vrai_nom_garde": 1, "deja_traite": 1, "sans_ligne": 1}
    check(importer(db, noms, False) == attendu, "essai a blanc : bons comptes")
    m = db.query(GarmentModel).filter_by(photo_url=u % 1).one()
    check(m.ai_status is None, "essai a blanc : rien n'est ecrit")
    check(importer(db, noms, True) == attendu and importer(db, noms, True) == attendu, "relancable")
    db.refresh(m)
    check(m.name == "Bas 0001" and m.ai_status == "proposed", "le nom public ne change pas avant la relecture")
    _apply_ai(m)
    check(m.name == noms[u % 1]["nom_fr"] and m.description == "Ma description", "applique : nouveau nom, description gardee")
    check("jupe" in m.style_tags, "applique : mots-cles pour la recherche")
print("\nECHECS :", FAILS or "aucun")
sys.exit(1 if FAILS else 0)
