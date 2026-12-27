"""Durees de conservation (decision 10) : photos de mesure 90 jours, journaux 30 jours.

SIMULATION PAR DEFAUT : sans --appliquer, le script compte et n'efface rien.

Usage (depuis backend/, avec les variables d'environnement de l'API) :
    python -m scripts.purger_conservation                       simulation
    python -m scripts.purger_conservation --appliquer           pour de vrai
    options : --photos-jours 90  --journaux-jours 30  --inclure-entrainement

Les photos qu'une personne a acceptees pour l'entrainement du modele
(consentement + usage) sont GARDEES, sauf --inclure-entrainement : decision a
prendre par l'utilisateur. Les mesures ne sont jamais touchees. Rien de
personnel n'est affiche : que des nombres.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.base import SessionLocal  # noqa: E402
from app.services.retention import LOG_DAYS, PHOTO_DAYS, appliquer_conservation  # noqa: E402


def _option(name: str, default: int) -> int:
    if name in sys.argv:
        return int(sys.argv[sys.argv.index(name) + 1])
    return default


def main() -> int:
    photo_days = _option("--photos-jours", PHOTO_DAYS)
    log_days = _option("--journaux-jours", LOG_DAYS)
    if photo_days < 7 or log_days < 7:
        print("Les durees doivent etre d'au moins 7 jours.")
        return 2
    apply = "--appliquer" in sys.argv
    with SessionLocal() as db:
        r = appliquer_conservation(
            db, apply=apply, photo_days=photo_days, log_days=log_days,
            include_training="--inclure-entrainement" in sys.argv,
        )
    mode = "APPLIQUE" if apply else "SIMULATION (rien n'est efface)"
    print(f"Conservation : {mode}")
    print(f"  sessions de mesure avec photos de plus de {photo_days} jours : {r.sessions_with_photos}")
    print(f"  echantillons d'entrainement avec photos : {r.datasets_with_photos} (gardes car consentis : {r.datasets_kept_for_training})")
    print(f"  fichiers prives orphelins : {r.orphan_files}")
    print(f"  fichiers supprimes : {r.files_deleted}, echecs : {r.files_failed}")
    print(f"  connexions de plus de {log_days} jours : {r.login_events}")
    print(f"  sessions d'administration : {r.admin_sessions}")
    print(f"  adresses IP du journal d'audit effacees : {r.audit_ips_cleared}")
    return 1 if r.files_failed else 0


if __name__ == "__main__":
    sys.exit(main())
