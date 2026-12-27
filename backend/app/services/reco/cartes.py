"""Les cartes de modèles envoyées à l'écran (objet `Card` du contrat), avec dimensions d'image réservées d'avance.

Les cartes sont toujours reconstruites depuis la base : un modèle qui n'est plus publié disparaît même si
l'index en mémoire ne l'a pas encore su.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.catalog import Category, GarmentModel, GarmentModelLike
from app.models.reco import GarmentImageMeta

log = logging.getLogger(__name__)

DESCRIPTION_MAX = 200
MESURES_PAR_REQUETE = 3       # photos mesurées au plus par appel ; le gros du travail est fait en fond (`prechauffer`)
_MESURE_EN_COURS = threading.Lock()   # une seule demande à la fois fabrique des petites images, les autres n'attendent pas
RETENTER_APRES_H = 6          # une photo introuvable est ré-essayée au bout de 6 h


def _chemin_upload(url: str) -> Path | None:
    """Fichier du disque pour une adresse `/uploads/...`, sans jamais sortir du dossier des envois."""
    if not url.startswith("/uploads/"):
        return None
    # Visage coupe (catalogue_recadre) : on mesure et on reduit la version recadree, jamais l'original.
    from app.services import catalogue_recadre
    recadre = catalogue_recadre.fichier_recadre(url)
    if recadre is not None:
        return recadre
    racine = catalogue_recadre.dossier_absolu(str(settings.upload_dir))
    chemin = (racine / url[len("/uploads/"):]).resolve()
    try:
        chemin.relative_to(racine)
    except ValueError:
        return None
    return chemin if chemin.is_file() else None


from app.services import vignettes as _vignettes

LARGEUR_VIGNETTE = _vignettes.LARGEUR   # px : assez net pour deux colonnes sur un telephone, 10 a 25 Ko en WebP


def mesurer_image(url: str, modele_id: str | None = None) -> tuple[int | None, int | None, str | None, str | None]:
    """(largeur, hauteur, couleur moyenne #rrggbb, adresse de la vignette) ; des None si le fichier est illisible.

    La vignette (360 px de large, WebP) est écrite sous `uploads/vignettes/` en même temps : l'image est déjà ouverte.
    Son nom porte l'empreinte du fichier source : une image remplacée ou recadrée à la même adresse en refait une.
    """
    chemin = _chemin_upload(url)
    if chemin is None:
        return None, None, None, None
    try:
        from PIL import Image
        with Image.open(chemin) as im:
            largeur, hauteur = im.size
            vignette = None
            if modele_id:
                vignette = _ecrire_vignette(im, modele_id, _vignettes.empreinte(chemin))
            im.draft("RGB", (32, 32))     # JPEG : décodage réduit, beaucoup plus rapide
            petit = im.convert("RGB").resize((1, 1), Image.BOX)
            r, g, b = petit.getpixel((0, 0))
        return int(largeur), int(hauteur), f"#{r:02x}{g:02x}{b:02x}", vignette
    except Exception:
        return None, None, None, None


def _ecrire_vignette(im, modele_id: str, stamp: str) -> str | None:
    try:
        from PIL import Image
        _vignettes.supprimer(modele_id)      # les anciennes (autre empreinte, ancien nom) ne restent pas servies
        if im.width <= LARGEUR_VIGNETTE:
            return None          # déjà légère : on sert l'original
        dossier = _vignettes.dossier()
        dossier.mkdir(parents=True, exist_ok=True)
        copie = im.copy()
        copie.draft("RGB", (LARGEUR_VIGNETTE * 2, LARGEUR_VIGNETTE * 4))
        copie = copie.convert("RGB")
        hauteur = max(1, round(copie.height * LARGEUR_VIGNETTE / copie.width))
        copie = copie.resize((LARGEUR_VIGNETTE, hauteur), Image.LANCZOS)
        copie.save(dossier / _vignettes.nom(modele_id, stamp), "WEBP", quality=72, method=4)
        return _vignettes.url(modele_id, stamp)
    except Exception:
        return None


def _aware(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def assurer_mesures(db: Session, modeles: list[GarmentModel], limite: int = MESURES_PAR_REQUETE) -> dict[str, GarmentImageMeta]:
    """Dimensions de couverture des modèles donnés, mesurées et gardées au premier besoin."""
    ids = [m.id for m in modeles]
    lignes = {l.garment_model_id: l for l in db.query(GarmentImageMeta).filter(GarmentImageMeta.garment_model_id.in_(ids)).all()}
    maintenant = datetime.now(timezone.utc)
    mesures_faites = 0
    try:
        for m in modeles:
            if not m.photo_url:
                continue
            ligne = lignes.get(m.id)
            a_refaire = ligne is None or ligne.url != m.photo_url
            perimee = False
            if ligne is not None and not a_refaire and ligne.thumb_url:
                # Vignette absente (modele masque puis republie) ou d'une autre version de l'image : a refaire.
                chemin = _chemin_upload(m.photo_url)
                if chemin is None or not ligne.thumb_url.endswith(f"-{_vignettes.empreinte(chemin)}-{LARGEUR_VIGNETTE}.webp") \
                        or not (_vignettes.dossier() / ligne.thumb_url.rsplit("/", 1)[-1]).is_file():
                    a_refaire = perimee = True
            if ligne is not None and not a_refaire and ligne.width is None:
                age = maintenant - (_aware(ligne.updated_at) or maintenant)
                a_refaire = age.total_seconds() > RETENTER_APRES_H * 3600
            if not a_refaire:
                continue
            occupe = mesures_faites >= limite or (not mesures_faites and not _MESURE_EN_COURS.acquire(blocking=False))
            if occupe:             # pas cette fois : la carte sert la photo d'origine en attendant
                if perimee:
                    lignes[m.id] = SimpleNamespace(width=ligne.width, height=ligne.height, color=ligne.color, thumb_url=None)
                continue
            mesures_faites += 1
            w, h, couleur, vignette = mesurer_image(m.photo_url, m.id)
            if ligne is None:
                ligne = GarmentImageMeta(garment_model_id=m.id, url=m.photo_url)
                db.add(ligne)
                lignes[m.id] = ligne
            ligne.url, ligne.width, ligne.height, ligne.color, ligne.thumb_url = m.photo_url, w, h, couleur, vignette
            ligne.updated_at = maintenant
        if mesures_faites:
            try:
                db.commit()
            except IntegrityError:
                # L'autre processus de l'API vient de mesurer la meme photo : on prend sa ligne.
                db.rollback()
                lignes = {l.garment_model_id: l for l in db.query(GarmentImageMeta).filter(GarmentImageMeta.garment_model_id.in_(ids)).all()}
    finally:
        if mesures_faites:
            _MESURE_EN_COURS.release()
    return lignes


def prechauffer(pause: float = 0.2) -> int:
    """Fabrique les petites images manquantes du catalogue publié, une par une, pour qu'aucun visiteur ne les attende."""
    from app.db.base import SessionLocal
    faites = 0
    with SessionLocal() as db:
        ids = [r[0] for r in db.query(GarmentModel.id).filter(GarmentModel.status == "published", GarmentModel.photo_url.isnot(None)).all()]
    random.shuffle(ids)            # deux processus ne font pas les memes en meme temps
    for i in ids:
        with SessionLocal() as db:
            m = db.get(GarmentModel, i)
            avant = db.query(GarmentImageMeta.updated_at).filter(GarmentImageMeta.garment_model_id == i).scalar()
            if m is None:
                continue
            assurer_mesures(db, [m], 1)
            if db.query(GarmentImageMeta.updated_at).filter(GarmentImageMeta.garment_model_id == i).scalar() != avant:
                faites += 1
                time.sleep(pause)      # laisse la place aux visiteurs
    return faites


def prechauffer_en_fond() -> None:
    def travail() -> None:
        try:
            time.sleep(20)             # le demarrage d'abord
            log.info("petites images du catalogue : %s fabriquées", prechauffer())
        except Exception:
            log.exception("petites images du catalogue : préparation interrompue")
    threading.Thread(target=travail, name="petites-images", daemon=True).start()


def construire(db: Session, ordre: list[tuple[str, list[dict], str | None]], client_id: str | None) -> list[dict]:
    """ordre = [(id, raisons, slot)] ; renvoie les cartes dans le même ordre, sans les modèles non publiés."""
    if not ordre:
        return []
    ids = [i for i, _, _ in ordre]
    lignes = (db.query(GarmentModel, Category).join(Category, Category.id == GarmentModel.category_id)
              .filter(GarmentModel.id.in_(ids), GarmentModel.status == "published").all())
    par_id = {m.id: (m, c) for m, c in lignes}
    mesures = assurer_mesures(db, [m for m, _ in lignes])
    likes = dict(db.query(GarmentModelLike.garment_model_id, func.count(GarmentModelLike.id))
                 .filter(GarmentModelLike.garment_model_id.in_(ids)).group_by(GarmentModelLike.garment_model_id).all())
    aimes: set[str] = set()
    if client_id:
        aimes = {r[0] for r in db.query(GarmentModelLike.garment_model_id).filter(
            GarmentModelLike.client_id == client_id, GarmentModelLike.garment_model_id.in_(ids)).all()}
    cartes = []
    for i, raisons, slot in ordre:
        if i not in par_id:
            continue
        m, c = par_id[i]
        meta = mesures.get(i)
        image = None
        if m.photo_url:
            image = {"url": m.photo_url, "width": meta.width if meta else None, "height": meta.height if meta else None,
                     "color": (meta.color if meta and meta.color else m.thumbnail_color),
                     "thumb_url": meta.thumb_url if meta else None}
        desc = (m.description or None)
        if desc and len(desc) > DESCRIPTION_MAX:
            desc = desc[:DESCRIPTION_MAX - 1].rstrip() + "…"
        cartes.append({
            "id": m.id, "name": m.name, "name_en": m.name_en, "description": desc,
            "description_en": (m.description_en[:DESCRIPTION_MAX] if m.description_en else None),
            "category": {"id": c.id, "name": c.name, "gender": c.gender},
            "image": image, "like_count": likes.get(i, 0), "liked_by_me": i in aimes,
            "style_tags": [t for t in (m.style_tags or []) if isinstance(t, str)][:12],
            "reasons": raisons, "slot": slot,
        })
    return cartes
