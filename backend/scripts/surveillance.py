"""Surveillance du VPS : prévient quand quelque chose ne va pas. Toutes les 5 minutes par cron.

Contrôles : API qui répond, base joignable, analyses bloquées, taux d'échec des analyses,
disque, mémoire, âge de la dernière sauvegarde. Ni nom, ni numéro, ni mesure dans l'alerte :
elle passe par un service extérieur.

Une alerte part quand un problème apparaît, puis toutes les 6 h tant qu'il dure, et un
message signale sa résolution. Si le VPS tombe, ce script tombe avec lui : il faut aussi une
surveillance EXTÉRIEURE de /api/health/base.

Réglages : ALERTE_URL (reçoit le texte en POST, par exemple https://ntfy.sh/<sujet-secret>),
ALERTE_ETAT (fichier d'état), API_URL, BACKUP_DIR. Sans ALERTE_URL, le texte s'affiche.

    python -m scripts.surveillance            depuis backend/
    python -m scripts.surveillance --test     envoie une alerte d'essai
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ICI = Path(__file__).resolve().parents[1]
if str(ICI) not in sys.path:
    sys.path.insert(0, str(ICI))

BLOQUEE_APRES = timedelta(minutes=15)
FENETRE_ECHECS = timedelta(hours=1)
ECHECS_MIN = 5            # pas d'alerte sur 1 échec sur 2
TAUX_ECHEC_MAX = 0.40
DISQUE_MAX = 0.85
MEMOIRE_LIBRE_MIN = 0.10
SAUVEGARDE_MAX_H = 30     # une sauvegarde par nuit, avec de la marge
RAPPEL = 6 * 3600


def controler_api(url: str) -> str | None:
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=10) as r:
            return None if r.status == 200 else f"l'API répond {r.status}"
    except Exception as exc:  # noqa: BLE001
        return f"l'API ne répond pas ({type(exc).__name__})"


def controler_base() -> dict[str, str]:
    """Base joignable, analyses bloquées, taux d'échec."""
    from sqlalchemy import func

    from app.db.base import SessionLocal
    from app.models.enums import JobStatus
    from app.models.measurements import MeasurementSession as S

    maintenant = datetime.now(timezone.utc)
    pb: dict[str, str] = {}
    try:
        with SessionLocal() as db:
            bloquees = db.query(func.count(S.id)).filter(
                S.status == JobStatus.processing, S.front_photo_url.isnot(None),
                S.started_at < maintenant - BLOQUEE_APRES,
            ).scalar() or 0
            lignes = db.query(S.status, func.count(S.id)).filter(
                S.finished_at >= maintenant - FENETRE_ECHECS,
                S.status.in_([JobStatus.ready, JobStatus.failed]),
            ).group_by(S.status).all()
    except Exception as exc:  # noqa: BLE001
        return {"base": f"base de données injoignable ({type(exc).__name__})"}
    if bloquees:
        pb["bloquees"] = f"{bloquees} analyse(s) en attente depuis plus de 15 min"
    compte = {getattr(s, "value", s): n for s, n in lignes}
    echecs, total = compte.get("failed", 0), compte.get("failed", 0) + compte.get("ready", 0)
    if echecs >= ECHECS_MIN and echecs / total > TAUX_ECHEC_MAX:
        pb["echecs"] = f"{echecs} analyses en échec sur {total} en 1 h"
    return pb


def controler_disque(chemin: str) -> str | None:
    try:
        u = shutil.disk_usage(chemin)
    except OSError:
        return None
    part = u.used / u.total
    return f"disque plein à {part * 100:.0f} %" if part > DISQUE_MAX else None


def controler_memoire() -> str | None:
    try:
        infos = {x.split(":")[0]: int(x.split()[1]) for x in Path("/proc/meminfo").read_text().splitlines()}
    except (OSError, ValueError, IndexError):
        return None   # hors Linux
    part = infos["MemAvailable"] / infos["MemTotal"]
    return f"mémoire disponible : {part * 100:.0f} %" if part < MEMOIRE_LIBRE_MIN else None


def controler_sauvegarde(dossier: str) -> str | None:
    d = Path(dossier)
    if not d.exists():
        return None
    fichiers = list(d.glob("base-*"))
    if not fichiers:
        return "aucune sauvegarde de la base trouvée"
    age = (time.time() - max(f.stat().st_mtime for f in fichiers)) / 3600
    return f"dernière sauvegarde il y a {age:.0f} h" if age > SAUVEGARDE_MAX_H else None


def envoyer(texte: str, url: str | None) -> bool:
    if not url:
        print(texte)
        return True
    try:
        req = urllib.request.Request(url, data=texte.encode("utf-8"), method="POST",
                                     headers={"Title": "Sur-MeZur"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return 200 <= r.status < 300
    except Exception as exc:  # noqa: BLE001
        print(f"alerte non envoyée ({type(exc).__name__}) : {texte}", file=sys.stderr)
        return False


def tourner(problemes: dict[str, str], chemin_etat: Path, url: str | None, maintenant: float) -> list[str]:
    """Décide quoi envoyer et met à jour l'état. -> les messages envoyés."""
    try:
        etat = json.loads(chemin_etat.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        etat = {}
    envois, nouvel = [], {}
    for cle, texte in problemes.items():
        dernier = etat.get(cle)
        if dernier is None or maintenant - dernier >= RAPPEL:
            message = f"⚠ {texte}" if dernier is None else f"⚠ toujours : {texte}"
            nouvel[cle] = maintenant if envoyer(message, url) else (dernier or 0)
            envois.append(message)
        else:
            nouvel[cle] = dernier
    for cle in etat:
        if cle not in problemes:
            message = f"✓ résolu : {cle}"
            envoyer(message, url)
            envois.append(message)
    chemin_etat.parent.mkdir(parents=True, exist_ok=True)
    chemin_etat.write_text(json.dumps(nouvel), encoding="utf-8")
    return envois


def main() -> None:
    url = os.environ.get("ALERTE_URL") or None
    if "--test" in sys.argv:
        ok = envoyer("✓ essai de la surveillance Sur-MeZur", url)
        print("alerte d'essai envoyée" if ok else "échec de l'envoi")
        sys.exit(0 if ok else 1)
    donnees = os.environ.get("SURVEILLANCE_DISQUE", "/srv/surmezur")
    tests = {
        "api": controler_api(os.environ.get("API_URL", "http://127.0.0.1:8000")),
        "disque": controler_disque(donnees if Path(donnees).exists() else "."),
        "memoire": controler_memoire(),
        "sauvegarde": controler_sauvegarde(os.environ.get("BACKUP_DIR", "/srv/surmezur/backups")),
    }
    problemes = {k: v for k, v in tests.items() if v}
    problemes.update(controler_base())
    etat = Path(os.environ.get("ALERTE_ETAT", "/srv/surmezur/backups/surveillance.json"))
    tourner(problemes, etat, url, time.time())


if __name__ == "__main__":
    main()
