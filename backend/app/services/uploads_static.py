"""Montage statique de `/uploads` (M5, F-1).

Rien de ce dossier ne doit pouvoir s'executer dans le navigateur : seules des
images sortent, avec un type choisi ici, `nosniff` et une politique de bac a
sable. Les dessins de patrons (C-1, 21/12/2026) ne sont plus ici : ils vivent
dans le stockage prive et sortent par GET /api/orders/{id}/pattern/svg.

Seuls les dossiers du CATALOGUE sont publics (liste blanche). Tout le reste est
introuvable, quelle que soit l'ecriture de l'adresse (`//`, `/./`, majuscules,
point final sous Windows).
"""

from __future__ import annotations

import os

from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from app.core.config import settings
from app.services import catalogue_masque, catalogue_recadre
from app.services.images import detect_image_type
from app.services.storage import PROTECTED_SUBDIRS

TYPE_BY_EXT = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".jfif": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".heic": "image/heic",
    ".heif": "image/heif",
}
# Anciens envois sans extension parlante : le type se lit alors dans le fichier.
_SNIFFED_EXT = {"", ".bin", ".blob"}
# Dossiers des photos de la galerie et de leurs vignettes (soumis au masquage).
_DOSSIERS_GALERIE = frozenset({"femme", "homme", "vignettes", "male", "female", "unisex"})

# Dossiers publics : photos du catalogue, du pret-a-porter, textures de tissus ;
# `homme`, `femme`… viennent de import_gallery_images.py.
PUBLIC_DIRS = frozenset(
    {"garment-models", "ready-to-wear", "fabrics", "models", "vignettes",
     "homme", "femme", "male", "female", "unisex"}
)


def is_public_dir(name: str) -> bool:
    extra = {d.strip().lower() for d in settings.public_upload_extra_dirs.split(",") if d.strip()}
    lower = name.lower()
    return lower not in PROTECTED_SUBDIRS and (lower in PUBLIC_DIRS or lower in extra)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    "Content-Disposition": "inline",
}


def split_path(path: str) -> list[str]:
    return [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]


def served_type(parts: list[str], full_path: str) -> str | None:
    """Type sous lequel servir un fichier de `/uploads`, `None` s'il ne doit pas sortir."""
    ext = os.path.splitext(parts[-1])[1].lower()
    if ext in TYPE_BY_EXT:
        return TYPE_BY_EXT[ext]
    if ext in _SNIFFED_EXT:
        try:
            with open(full_path, "rb") as handle:
                return detect_image_type(handle.read(16))
        except OSError:
            return None
    return None


class SecureUploads(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        parts = split_path(path)
        if len(parts) < 2 or ".." in parts:
            raise HTTPException(404)
        if parts[0].lower() in PROTECTED_SUBDIRS:
            raise HTTPException(403)
        if not is_public_dir(parts[0]):
            raise HTTPException(404)
        try:
            if catalogue_masque.normaliser_chemin(path) in catalogue_masque.chemins_masques():
                # Image masquee du catalogue (decisions du 16/12/2026) : le fichier
                # reste sur le disque mais ne sort plus, meme si l'adresse est connue.
                raise HTTPException(404)
            if catalogue_masque.vignette_interdite(path):
                # Vignette d'un modele non publie : refusee comme l'image elle-meme.
                raise HTTPException(404)
        except catalogue_masque.MasqueIndisponible:
            # Liste des masques jamais lue (base indisponible au demarrage) : on ne
            # sert RIEN du catalogue photo plutot que tout montrer.
            if parts[0].lower() in _DOSSIERS_GALERIE:
                raise HTTPException(503, headers={"Retry-After": "5"})
        recadre = catalogue_recadre.fichier_recadre(path)
        if recadre is not None:
            # Visage coupe (decision du 16/12/2026) : l'adresse d'origine sert la
            # version recadree ; l'original n'est jamais servi.
            media = served_type([recadre.name], str(recadre))
            if media is None:
                raise HTTPException(404)
            response = FileResponse(recadre, media_type=media, stat_result=os.stat(recadre))
            for name, value in SECURITY_HEADERS.items():
                response.headers[name] = value
            return response
        response = await super().get_response(path, scope)
        if response.status_code not in (200, 206, 304):
            return response
        full_path, _ = self.lookup_path(path)
        media_type = served_type(parts, str(full_path))
        if media_type is None:
            raise HTTPException(404)
        if response.status_code != 304:
            response.headers["content-type"] = media_type
        for name, value in SECURITY_HEADERS.items():
            response.headers[name] = value
        return response
