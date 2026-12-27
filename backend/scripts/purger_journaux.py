"""
M5 / S-21 : les journaux de connexion (adresse IP, navigateur) n'avaient pas
de duree de conservation. Ce script supprime les lignes plus anciennes que N
mois (12 par defaut). Sans --appliquer, il ne fait que compter. Il n'est lance
par aucune tache automatique.

Usage (depuis backend/, avec les variables d'environnement de l'API) :
    python scripts/purger_journaux.py [--mois 12] [--appliquer]
"""

from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.base import SessionLocal  # noqa: E402
from app.models.admin import AdminSession, LoginEvent  # noqa: E402
from app.services.activity import utcnow  # noqa: E402


def main() -> int:
    months = int(sys.argv[sys.argv.index("--mois") + 1]) if "--mois" in sys.argv else 12
    if months < 1:
        print("--mois : au moins 1")
        return 2
    apply = "--appliquer" in sys.argv
    limit = utcnow() - timedelta(days=30 * months)
    with SessionLocal() as db:
        for label, model in (("connexions", LoginEvent), ("sessions administrateur", AdminSession)):
            rows = db.query(model).filter(model.created_at < limit)
            count = rows.count()
            if apply:
                rows.delete(synchronize_session=False)
            print(f"{label} de plus de {months} mois : {count}" + (" supprimee(s)" if apply else ""))
        if apply:
            db.commit()
        else:
            print("Apercu seulement ; --appliquer pour supprimer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
