"""Vignettes du fil (360 px, WebP) sous `uploads/vignettes/`.

Nom : `{id du modele}-{empreinte du fichier source}-360.webp`. L'empreinte change
des que l'image source change (recadrage d'un visage, remplacement) : l'ancienne
vignette n'est alors plus reconnue et le fil en refait une. Masquer un modele
supprime ses vignettes ; `/uploads` refuse en plus toute vignette d'un modele
non publie (services/uploads_static.py).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from app.core.config import settings

LARGEUR = 360


def dossier() -> Path:
    return Path(settings.upload_dir) / "vignettes"


def empreinte(source: Path) -> str:
    st = source.stat()
    return hashlib.sha1(f"{st.st_mtime_ns}-{st.st_size}".encode()).hexdigest()[:8]


def nom(modele_id: str, stamp: str) -> str:
    return f"{modele_id}-{stamp}-{LARGEUR}.webp"


def url(modele_id: str, stamp: str) -> str:
    return f"/uploads/vignettes/{nom(modele_id, stamp)}"


def supprimer(modele_id: str) -> int:
    """Supprime toutes les vignettes (toute empreinte, ancien nom compris) d'un modele."""
    d = dossier()
    n = 0
    if d.is_dir() and modele_id and "/" not in modele_id and "\\" not in modele_id and ".." not in modele_id:
        for f in d.glob(f"{modele_id}-*"):
            f.unlink(missing_ok=True)
            n += 1
    return n


def modele_de(chemin_relatif: str) -> str | None:
    """`vignettes/<id>-...webp` -> id du modele (36 caracteres), sinon None."""
    parts = [p for p in str(chemin_relatif).replace("\\", "/").split("/") if p not in ("", ".")]
    if len(parts) == 2 and parts[0].lower() == "vignettes" and len(parts[1]) > 36:
        return parts[1][:36].lower()
    return None
