"""Durées de conservation de la recommandation (à lancer chaque nuit, avec `purger_conservation.py`).

    gestes (ouvertures, partages, recherches...) : 12 mois
    vues au défilement                             : 90 jours
    texte des recherches                           : 90 jours (le goût tiré des caractéristiques reste, comme tout geste, 12 mois)
    « moins comme celui-ci »                       : conservé tant que la personne ne l'annule pas (c'est un réglage)

SIMULATION PAR DÉFAUT (R-5) : sans --appliquer, le script compte et n'efface rien.

    cd backend
    ./venv/Scripts/python.exe -m scripts.purger_reco              simulation
    ./venv/Scripts/python.exe -m scripts.purger_reco --appliquer  pour de vrai
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy.orm import Session  # noqa: E402

from app.db.base import engine  # noqa: E402
from app.services.reco import gestes  # noqa: E402


def main() -> int:
    appliquer = "--appliquer" in sys.argv
    with Session(engine) as db:
        out = gestes.purger(db, appliquer=appliquer)
    mode = "APPLIQUE" if appliquer else "SIMULATION (rien n'est efface)"
    print(f"Purge de la recommandation : {mode}")
    print("  " + ", ".join(f"{k} {v}" for k, v in out.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
