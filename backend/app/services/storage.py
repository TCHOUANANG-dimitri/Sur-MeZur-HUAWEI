import os
import uuid

from fastapi import HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.core.config import settings
from app.services.images import EXT_BY_TYPE, detect_image_type, magic_matches, sanitize_image

# Toutes les routes qui appellent save_upload() envoient des photos (mesures,
# vérification tailleur, prêt-à-porter) : aucune n'attend un autre type de
# fichier. Le type est vérifié dans les octets, l'image est réécrite et
# l'extension est choisie par le serveur (voir services/images.py) : rien de ce
# que l'appelant a écrit dans le nom du fichier n'est conservé.

# Une photo de téléphone compressée dépasse rarement quelques Mo ; 20 Mo laisse
# une marge confortable sans permettre à une requête de remplir le disque.
_MAX_UPLOAD_BYTES = 20 * 1024 * 1024

# Dossiers dont le contenu est PRIVÉ (photos de corps des clients et des
# clients du carnet des tailleurs, photos de litiges, pièces d'identité,
# analyses de débogage) : ils sont écrits dans `protected_dir`, hors de
# `/uploads`, et ne sortent que par des routes qui vérifient le droit de voir.
PROTECTED_SUBDIRS = {"measurement_photos", "tailor_measurements", "disputes", "verification", "debug"}

PROTECTED_PREFIX = "protected://"


def save_upload(file: UploadFile, subdir: str) -> str:
    if file.content_type not in EXT_BY_TYPE:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Type de fichier non autorisé : {file.content_type or 'inconnu'}",
        )

    # Lire une seule fois, jusqu'à MAX+1 octets : suffisant pour détecter un
    # dépassement sans jamais charger un flux arbitrairement grand en mémoire.
    content = file.file.read(_MAX_UPLOAD_BYTES + 1)
    if len(content) > _MAX_UPLOAD_BYTES:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Fichier trop volumineux (max {_MAX_UPLOAD_BYTES // (1024 * 1024)} Mo)",
        )
    if not magic_matches(content, file.content_type):
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "Le contenu du fichier ne correspond pas au type déclaré",
        )
    content = sanitize_image(content, file.content_type)

    private = subdir in PROTECTED_SUBDIRS
    root = settings.protected_dir if private else settings.upload_dir
    target_dir = os.path.join(root, subdir)
    os.makedirs(target_dir, exist_ok=True)
    name = f"{uuid.uuid4().hex}{EXT_BY_TYPE[file.content_type]}"
    path = os.path.join(target_dir, name)
    with open(path, "wb") as out:
        out.write(content)
    if private:
        return f"{PROTECTED_PREFIX}{subdir}/{name}"
    return f"/uploads/{subdir}/{name}"


def protected_path(url: str | None, subdir: str | None = None) -> str | None:
    """Chemin disque d'un fichier privé stocké sous `protected_dir`.

    Accepte les deux formes conservées en base :
    - `protected://<dossier>/<nom>` (nouveau format, hors /uploads) ;
    - `/uploads/<dossier>/<nom>` (ancien format, avant la migration).

    Ne prend que le NOM DE FICHIER (`os.path.basename`), jamais l'URL telle
    quelle : aucun `../` ni chemin absolu ne peut sortir du dossier attendu.
    Retourne `None` quand la forme est inconnue ou que le dossier ne figure pas
    parmi les sous-dossiers privés.
    """
    parts = _private_parts(url, subdir)
    if parts is None:
        return None
    return os.path.join(settings.protected_dir, *parts)


def _private_parts(url: str | None, subdir: str | None = None) -> tuple[str, str] | None:
    """(dossier privé, nom de fichier) d'une adresse conservée en base."""
    if not url:
        return None
    folder = subdir
    name = None
    if url.startswith(PROTECTED_PREFIX):
        rest = url[len(PROTECTED_PREFIX):]
        if "/" in rest:
            folder, _, name = rest.partition("/")
    elif "/uploads/" in url or "/uploads/" in f"/{url}":
        relative = url.split("/uploads/", 1)[-1]
        if "/" in relative:
            folder, _, name = relative.partition("/")
    if not folder or folder not in PROTECTED_SUBDIRS or not name:
        return None
    name = os.path.basename(name)
    if name in ("", ".", ".."):
        return None
    return folder, name


def _private_candidates(url: str | None) -> list[tuple[str, str]]:
    """(chemin, racine) possibles d'un fichier privé : stock protégé, puis
    ancien emplacement sous /uploads tant que la migration n'a pas tourné."""
    parts = _private_parts(url)
    if parts is None:
        return []
    return [(os.path.join(root, *parts), root) for root in (settings.protected_dir, settings.upload_dir)]


def _file_candidates(url: str | None) -> list[tuple[str, str]]:
    """Tous les emplacements ou le fichier d'une adresse peut se trouver."""
    candidates = _private_candidates(url)
    if not candidates and url and "/uploads/" in url:
        relative = url.split("/uploads/", 1)[-1]
        candidates = [(os.path.join(settings.upload_dir, relative), settings.upload_dir)]
    return candidates


def upload_exists(url: str | None) -> bool:
    return any(os.path.isfile(path) for path, _ in _file_candidates(url))


def erase_upload(url: str | None) -> bool:
    """Supprime le fichier et CONFIRME qu'il n'est plus sur le disque."""
    delete_upload(url)
    return not upload_exists(url)


def tailor_store_dir() -> str:
    """Dossier prive de l'espace tailleur (patrons, photos de modeles)."""
    return os.path.join(os.path.dirname(os.path.abspath(settings.upload_dir)), "tailor_store")


def stored_file(url: str | None) -> str | None:
    """Chemin disque existant d'un fichier privé, sinon `None`."""
    return next((path for path, _ in _private_candidates(url) if os.path.isfile(path)), None)


def private_photo_response(path: str) -> FileResponse:
    """Photo privée, à n'appeler qu'APRÈS le contrôle du droit de la voir :
    jamais mise en cache (ni navigateur partagé, ni proxy), type lu dans le
    fichier, jamais interprétée autrement."""
    with open(path, "rb") as handle:
        media_type = detect_image_type(handle.read(16)) or "image/jpeg"
    return FileResponse(
        path,
        media_type=media_type,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


def delete_upload(url: str | None) -> None:
    """Supprime le fichier correspondant à une URL renvoyée par `save_upload`.

    Silencieux si `url` est vide ou ne pointe ni sous `upload_dir` ni sous
    `protected_dir` : appelé avant un ré-upload (remplacement de photo) ou en
    nettoyage, jamais sur un chemin qu'on ne contrôle pas.
    """
    for path, root in _file_candidates(url):
        _remove_safe(path, root)


def _remove_safe(path: str, root: str) -> None:
    try:
        if os.path.commonpath([os.path.abspath(path), os.path.abspath(root)]) == os.path.abspath(root):
            os.remove(path)
    except (OSError, ValueError):
        pass
