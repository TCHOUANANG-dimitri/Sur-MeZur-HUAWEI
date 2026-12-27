"""Controle et nettoyage des images envoyees par les utilisateurs (M5, F-1).

Un fichier recu ne dit rien de fiable sur lui-meme : ni son nom, ni son type
declare. Ici, le TYPE est lu dans les octets et l'image est reecrite par le
serveur, ce qui retire tout ce qui n'est pas des pixels (HTML ajoute a la
suite, commentaires, position GPS et autres metadonnees EXIF).
"""

from __future__ import annotations

import io
import warnings

from fastapi import HTTPException, status

# Extension imposee par le serveur pour chaque type accepte.
EXT_BY_TYPE = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/heic": ".heic",
    "image/heif": ".heif",
}

# Au-dela, decoder l'image couterait des centaines de Mo de memoire. Les
# capteurs « 100 Mpx » restent acceptes ; les bombes de decompression non.
MAX_PIXELS = 110_000_000

_PIL_FORMAT = {"image/jpeg": ("JPEG", "MPO"), "image/png": ("PNG",), "image/webp": ("WEBP",)}

_UNREADABLE = "Photo illisible ou endommagée. Reprenez-la ou choisissez une autre image."


def detect_image_type(head: bytes) -> str | None:
    """Type d'image reconnu dans les premiers octets, sinon `None`."""
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head[4:8] == b"ftyp" and any(b in head[8:16] for b in (b"heic", b"heif", b"mif1")):
        return "image/heif" if b"heif" in head[8:12] else "image/heic"
    return None


def magic_matches(content: bytes, content_type: str) -> bool:
    """Les premiers octets confirment-ils le type declare ?"""
    found = detect_image_type(content[:16])
    if found is None:
        return False
    if content_type in ("image/heic", "image/heif"):
        return found in ("image/heic", "image/heif")
    return found == content_type


def sanitize_image(content: bytes, content_type: str) -> bytes:
    """Reecrit l'image : orientation EXIF appliquee, metadonnees retirees.

    HEIC/HEIF : pas de decodeur installe, le fichier est garde tel quel (il
    n'est servi qu'avec son type image et `nosniff`).
    """
    if content_type not in _PIL_FORMAT:
        return content

    from PIL import Image, ImageOps

    try:
        with warnings.catch_warnings():
            # La limite est verifiee juste apres, avec un message clair.
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content)) as source:
                if source.format not in _PIL_FORMAT[content_type]:
                    raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, _UNREADABLE)
                width, height = source.size
                if width * height > MAX_PIXELS:
                    raise HTTPException(
                        status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Image trop grande (110 mégapixels maximum)"
                    )
                source.load()
                icc = source.info.get("icc_profile")
                image = ImageOps.exif_transpose(source)
                keep = {k: image.info[k] for k in ("transparency",) if k in image.info}
                image.info.clear()
                image.info.update(keep)
                options: dict = {"icc_profile": icc} if icc else {}
                if content_type == "image/jpeg":
                    if image.mode not in ("RGB", "L"):
                        image = image.convert("RGB")
                        options = {}  # le profil ne correspond plus au mode
                    options["quality"] = 92
                    target = "JPEG"
                elif content_type == "image/png":
                    target = "PNG"
                else:
                    options["quality"] = 92
                    target = "WEBP"
                out = io.BytesIO()
                image.save(out, target, **options)
                return out.getvalue()
    except HTTPException:
        raise
    except Image.DecompressionBombError:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Image trop grande (110 mégapixels maximum)")
    except Exception:
        # Pillow leve des exceptions variees sur un fichier abime ou piege.
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, _UNREADABLE)
