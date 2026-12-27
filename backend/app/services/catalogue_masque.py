"""Masquage reversible d'images du catalogue (decisions du 16/12/2026).

Un modele masque est un modele a l'etat « hidden » (le meme etat que le
masquage fait par l'equipe : jamais dans l'API publique, ni sur la fiche, ni
au « j'aime ») dont `rejection_reason` commence par `image_masquee:` suivi des
motifs (filigrane, capture, doublon, petite, visage, enseigne).  Aucun fichier n'est
supprime ni deplace.

La liste vit dans `backend/data/catalogue_masque.json` : cle = genre/dossier de
categorie/nom sans extension (ex. `femme/robe-de-soiree/robe_de_soiree-0016`),
indifferente a l'extension (.jfif, .jpg) et a la graphie du dossier.

  - a l'import (scripts/import_gallery_images.py) : un modele de la liste est
    cree masque ; un modele deja importe est aligne sur la liste ;
  - reversible : retirer une cle de la liste puis relancer l'alignement, ou
    `lever()` pour tout republier ; un modele republie a la main depuis
    l'administration redevient public jusqu'au prochain alignement.

Le fichier lui-meme n'est plus servi par /uploads tant que le modele est masque
(`chemins_masques`), pour qu'une adresse connue ne contourne pas le masquage.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.catalog import GarmentModel
from app.services import vignettes

logger = logging.getLogger("surmezur.catalogue_masque")

PREFIXE = "image_masquee:"
FICHIER = Path(__file__).resolve().parents[2] / "data" / "catalogue_masque.json"


def cle_depuis_chemin(chemin: str | None) -> str | None:
    """`/uploads/femme/robe-de-soiree/x-0016.jpg` -> `femme/robe-de-soiree/x-0016`."""
    if not chemin:
        return None
    parts = [p for p in str(chemin).replace("\\", "/").split("/") if p not in ("", ".")]
    if parts and parts[0].lower() == "uploads":
        parts = parts[1:]
    if len(parts) != 3:
        return None
    genre, dossier, fichier = parts
    stem = fichier.rsplit(".", 1)[0] if "." in fichier else fichier
    dossier = dossier.lower().replace(" ", "-").replace("_", "-")
    return f"{genre.lower()}/{dossier}/{stem}"


def charger(fichier: Path | None = None) -> dict[str, list[str]]:
    """{cle: [motifs]} ; vide si le fichier est absent."""
    chemin = fichier or FICHIER
    if not chemin.is_file():
        return {}
    data = json.loads(chemin.read_text(encoding="utf-8"))
    out: dict[str, list[str]] = {}
    for motif, cles in (data.get("motifs") or {}).items():
        for cle in cles:
            out.setdefault(cle.lower(), []).append(motif)
    return out


def est_masque(model: GarmentModel) -> bool:
    return (model.status == "hidden") and (model.rejection_reason or "").startswith(PREFIXE)


def motif_texte(motifs: list[str]) -> str:
    return PREFIXE + ",".join(sorted(set(motifs)))


def aligner(db: Session, masque: dict[str, list[str]] | None = None, *, appliquer: bool = True) -> dict:
    """Aligne les modeles importes sur la liste. Renvoie les compteurs.

    - modele publie dont la cle est dans la liste -> masque ;
    - modele masque par ce mecanisme dont la cle n'y est plus -> republie ;
    - modele masque dont les motifs changent -> motifs mis a jour.
    Les modeles masques ou refuses pour une autre raison (equipe, proposition
    d'un client en attente...) ne sont jamais modifies.
    """
    masque = charger() if masque is None else masque
    compteurs = {"masques": 0, "republies": 0, "motifs_changes": 0, "inchanges": 0}
    for m in db.query(GarmentModel).all():
        cle = cle_depuis_chemin(m.photo_url)
        if cle is None:
            continue
        motifs = masque.get(cle)
        if motifs:
            if m.status == "published" and m.created_by is None:
                if appliquer:
                    m.status = "hidden"
                    m.rejection_reason = motif_texte(motifs)
                    vignettes.supprimer(m.id)
                compteurs["masques"] += 1
            elif est_masque(m):
                if m.rejection_reason != motif_texte(motifs):
                    if appliquer:
                        m.rejection_reason = motif_texte(motifs)
                    compteurs["motifs_changes"] += 1
                else:
                    compteurs["inchanges"] += 1
        elif est_masque(m):
            if appliquer:
                m.status = "published"
                m.rejection_reason = None
            compteurs["republies"] += 1
    if appliquer:
        compteurs["vignettes_refaites"] = _rafraichir_vignettes(db)
        db.flush()
        invalider()
    return compteurs


def _rafraichir_vignettes(db: Session) -> int:
    """Vignettes d'images remplacees ou recadrees a la meme adresse : on supprime l'ancienne (qui montrait
    peut-etre encore un visage) ; le fil en refait une depuis la version actuelle a la prochaine liste."""
    from app.models.reco import GarmentImageMeta
    from app.services.reco.cartes import _chemin_upload

    n = 0
    for m in db.query(GarmentModel).filter(GarmentModel.photo_url.isnot(None)).all():
        ligne = db.query(GarmentImageMeta).filter(GarmentImageMeta.garment_model_id == m.id).first()
        chemin = _chemin_upload(m.photo_url)
        a_jour = (
            ligne is not None and chemin is not None and ligne.thumb_url
            and ligne.thumb_url.endswith(f"-{vignettes.empreinte(chemin)}-{vignettes.LARGEUR}.webp")
        )
        if a_jour or (ligne is None and not (vignettes.dossier().is_dir() and any(vignettes.dossier().glob(f"{m.id}-*")))):
            continue
        vignettes.supprimer(m.id)
        if ligne is not None:
            db.delete(ligne)
        n += 1
    return n


def lever(db: Session, motif: str | None = None) -> int:
    """Republie les modeles masques par ce mecanisme (tous, ou un motif)."""
    n = 0
    for m in db.query(GarmentModel).filter(GarmentModel.status == "hidden").all():
        if not est_masque(m):
            continue
        motifs = m.rejection_reason[len(PREFIXE):].split(",")
        if motif is None or motif in motifs:
            m.status = "published"
            m.rejection_reason = None
            n += 1
    db.flush()
    invalider()
    return n


# --- Fichiers non servis par /uploads ---------------------------------------

class MasqueIndisponible(RuntimeError):
    """La liste des images masquees n'a jamais pu etre lue (base indisponible)."""


_CACHE: dict = {"t": 0.0, "chemins": frozenset(), "non_publies": frozenset(), "charge": False, "essai": 0.0}
_LOCK = threading.Lock()
_DUREE = 30.0
_RETRY = 3.0


def invalider() -> None:
    _CACHE["t"] = 0.0


def _etat(session_factory=None) -> None:
    """Relit la base au plus toutes les 30 s. Base illisible : on garde la derniere liste connue ;
    si elle n'a JAMAIS ete lue (demarrage), `MasqueIndisponible` : l'appelant ne sert rien de douteux."""
    now = time.monotonic()
    if _CACHE["t"] and now - _CACHE["t"] < _DUREE:
        return
    with _LOCK:
        if _CACHE["t"] and now - _CACHE["t"] < _DUREE:
            return
        if not _CACHE["charge"] and _CACHE["essai"] and now - _CACHE["essai"] < _RETRY:
            raise MasqueIndisponible("liste des images masquees non lue")
        if session_factory is None:
            from app.db.base import SessionLocal as session_factory  # import tardif : evite un cycle
        chemins: set[str] = set()
        try:
            with session_factory() as db:
                rows = (
                    db.query(GarmentModel.photo_url, GarmentModel.photos)
                    .filter(GarmentModel.status == "hidden", GarmentModel.rejection_reason.like(PREFIXE + "%"))
                    .all()
                )
                non_publies = frozenset(
                    str(r[0]).lower() for r in db.query(GarmentModel.id).filter(GarmentModel.status != "published").all()
                )
        except Exception:
            logger.exception("Liste des images masquees illisible")
            _CACHE["essai"] = now
            if not _CACHE["charge"]:
                raise MasqueIndisponible("liste des images masquees non lue")
            return          # derniere liste connue
        for photo_url, photos in rows:
            for url in [photo_url, *(photos or [])]:
                if url:
                    chemins.add(normaliser_chemin(url))
        _CACHE.update(t=now, chemins=frozenset(chemins), non_publies=non_publies, charge=True)


def chemins_masques(session_factory=None) -> frozenset[str]:
    """Chemins relatifs (minuscules, sans `/uploads/`) des images de modeles masques.
    Leve `MasqueIndisponible` si la liste n'a jamais pu etre lue."""
    _etat(session_factory)
    return _CACHE["chemins"]


def vignette_interdite(chemin: str, session_factory=None) -> bool:
    """Vrai pour `vignettes/<id>-...` quand le modele n'est pas publie (masque, refuse, en attente, supprime
    de la liste publique)."""
    from app.services import vignettes
    modele = vignettes.modele_de(chemin)
    if modele is None:
        return False
    _etat(session_factory)
    return modele in _CACHE["non_publies"]


def normaliser_chemin(chemin: str) -> str:
    parts = [p for p in str(chemin).replace("\\", "/").split("/") if p not in ("", ".")]
    if parts and parts[0].lower() == "uploads":
        parts = parts[1:]
    return "/".join(parts).lower()
