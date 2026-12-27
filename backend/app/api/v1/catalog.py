import re
import threading
import time

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import String, func, or_
from sqlalchemy.orm import Session, joinedload

from app.core.deps import get_current_user_optional, get_db, require_roles
from app.services import rate_limit
from app.services.storage import save_upload
from app.services import vignettes as _vignettes
from app.models.reco import GarmentImageMeta
from app.services.platform_settings import get_setting as get_platform_setting
from app.models.catalog import Accessory, Category, Fabric, GarmentModel, GarmentModelLike, ReadyToWear
from app.models.enums import VerificationStatus
from app.models.measurements import Measurement
from app.models.users import ClientProfile, TailorProfile, User
from app.schemas.catalog import (
    AccessoryOut,
    CategoryOut,
    CommunityModelIn,
    CompareIn,
    CompareOut,
    FabricOut,
    GarmentModelOut,
    ReadyToWearIn,
    ReadyToWearOut,
)

router = APIRouter(tags=["catalog"])

_COMPARE_TOLERANCE_CM = 3.0
_COMPARE_KEYS = ["chest", "waist", "hips", "shoulder"]

# Plafond d'un `limit` explicite sur GET /models (un appel sans limit reste illimite, comme avant).
_LIMIT_MAX = 500
# Au-dela, la base refuse le nombre et la route repondrait 500.
_OFFSET_MAX = 1_000_000

# C-2 (21/12/2026) : une seule vue comptee par adresse, par modele et par heure,
# en memoire du processus avec une taille bornee. Les robots courants ne comptent pas.
_VUES_TTL_S = 3600
_VUES_MAX = 5000
_VUES: dict[tuple[str, str], float] = {}
_VUES_LOCK = threading.Lock()
_UA_ROBOT = re.compile(
    r"bot|crawler|spider|slurp|bingpreview|facebookexternalhit|yandex|baidu|duckduck|"
    r"semrush|ahrefs|mj12|petal|applebot|headless|curl/|wget/|python-requests|httpx",
    re.I,
)


def _est_robot(user_agent: str) -> bool:
    return bool(_UA_ROBOT.search(user_agent or ""))


def _vue_a_compter(request: Request, model_id: str) -> bool:
    """Vrai si cette lecture doit etre comptee. Ne leve jamais d'exception."""
    try:
        if _est_robot(request.headers.get("user-agent", "")):
            return False
        cle = (rate_limit.client_ip(request), model_id)
        now = time.monotonic()
        with _VUES_LOCK:
            if len(_VUES) >= _VUES_MAX:
                for k in [k for k, t in _VUES.items() if now - t >= _VUES_TTL_S]:
                    _VUES.pop(k, None)
                if len(_VUES) >= _VUES_MAX:
                    _VUES.clear()
            derniere = _VUES.get(cle)
            if derniere is not None and now - derniere < _VUES_TTL_S:
                return False
            _VUES[cle] = now
            return True
    except Exception:
        return False


def _client_profile_or_none(user: User | None, db: Session) -> ClientProfile | None:
    if not user or user.role != "client":
        return None
    return db.query(ClientProfile).filter(ClientProfile.user_id == user.id).first()


def _vignettes_connues(models: list[GarmentModel], db: Session) -> dict[str, str]:
    """Vignette (360 px) deja calculee de la couverture de chaque modele, sans rien calculer :
    meme source que les cartes du fil (`garment_image_meta`). Absente ou perimee : pas de vignette."""
    avec_photo = {m.id: m.photo_url for m in models if m.photo_url}
    if not avec_photo:
        return {}
    try:
        lignes = db.query(GarmentImageMeta).filter(GarmentImageMeta.garment_model_id.in_(list(avec_photo))).all()
        dossier = _vignettes.dossier()
        return {
            l.garment_model_id: l.thumb_url
            for l in lignes
            if l.thumb_url and l.url == avec_photo.get(l.garment_model_id)
            and (dossier / l.thumb_url.rsplit("/", 1)[-1]).is_file()
        }
    except Exception:
        return {}


def _serialize_models(
    models: list[GarmentModel], db: Session, client: ClientProfile | None
) -> list[GarmentModelOut]:
    if not models:
        return []
    model_ids = [m.id for m in models]
    counts = dict(
        db.query(GarmentModelLike.garment_model_id, func.count(GarmentModelLike.id))
        .filter(GarmentModelLike.garment_model_id.in_(model_ids))
        .group_by(GarmentModelLike.garment_model_id)
        .all()
    )
    liked_ids: set[str] = set()
    if client:
        liked_ids = {
            row[0]
            for row in db.query(GarmentModelLike.garment_model_id)
            .filter(GarmentModelLike.client_id == client.id, GarmentModelLike.garment_model_id.in_(model_ids))
            .all()
        }
    thumbs = _vignettes_connues(models, db)
    results = []
    for m in models:
        item = GarmentModelOut.model_validate(m)
        item.thumb_url = thumbs.get(m.id)
        item.like_count = counts.get(m.id, 0)
        item.liked_by_me = m.id in liked_ids
        results.append(item)
    return results


# --- Categories (public) --------------------------------------------------

@router.get("/categories", response_model=list[CategoryOut])
def list_categories(gender: str | None = None, db: Session = Depends(get_db)):
    query = db.query(Category)
    if gender:
        query = query.filter(Category.gender == gender)
    return query.order_by(Category.name).all()


# --- Models ---------------------------------------------------------------

def _compter(db: Session, model_id: str, compteur) -> None:
    """+1 fait par la base (deux visiteurs en même temps comptent bien pour deux), sans toucher à la date de
    modification : sinon chaque visite ferait recalculer l'index du fil et de la recherche."""
    db.query(GarmentModel).filter(GarmentModel.id == model_id).update(
        {compteur: func.coalesce(compteur, 0) + 1, GarmentModel.updated_at: GarmentModel.updated_at},
        synchronize_session=False)
    db.commit()


@router.get("/models", response_model=list[GarmentModelOut])
def list_models(
    category_id: str | None = None,
    gender: str | None = None,
    q: str | None = None,
    sort: str = "recent",
    liked_only: bool = False,
    limit: int | None = Query(None, ge=0),
    offset: int = Query(0, ge=0, le=_OFFSET_MAX),
    highlight: str | None = None,
    mine: bool = False,
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    client = _client_profile_or_none(user, db)
    query = db.query(GarmentModel).options(joinedload(GarmentModel.category))
    if mine:
        # Propositions de l'auteur, quel que soit leur etat de moderation :
        # il doit voir celles qui attendent ou ont ete refusees.
        if not user:
            return []
        query = query.filter(GarmentModel.created_by == user.id)
    else:
        # 4.3 : le catalogue public ne montre que les modeles publies.
        query = query.filter(GarmentModel.status == "published")
    if highlight:
        query = query.filter(GarmentModel.highlight == highlight)
    if category_id:
        query = query.filter(GarmentModel.category_id == category_id)
    if gender:
        query = query.join(Category).filter(Category.gender == gender)
    if q:
        query = query.filter(
            or_(
                GarmentModel.name.ilike(f"%{q}%"),
                GarmentModel.description.ilike(f"%{q}%"),
                GarmentModel.style_tags.cast(String).ilike(f"%{q}%"),
                GarmentModel.category.has(Category.name.ilike(f"%{q}%")),
            )
        )
    if liked_only:
        if not client:
            return []
        # Sous-requete plutot qu'une jointure : le tri « popular » joint deja
        # la table des likes, et deux jointures sans alias faisaient echouer
        # la requete (« Enregistres » + « Les plus aimes »).
        query = query.filter(
            GarmentModel.id.in_(
                db.query(GarmentModelLike.garment_model_id).filter(GarmentModelLike.client_id == client.id)
            )
        )

    if sort == "popular":
        # Nombre de likes en sous-requete correlee : pas de GROUP BY, que
        # PostgreSQL refuse avec la categorie chargee dans la meme requete.
        likes = (
            db.query(func.count(GarmentModelLike.id))
            .filter(GarmentModelLike.garment_model_id == GarmentModel.id)
            .correlate(GarmentModel)
            .scalar_subquery()
        )
        query = query.order_by(likes.desc(), GarmentModel.created_at.desc())
    elif sort == "curated":
        # 4.7 : ordre choisi par l'equipe, puis les plus recents.
        query = query.order_by(GarmentModel.sort_order.asc(), GarmentModel.created_at.desc())
    else:
        query = query.order_by(GarmentModel.created_at.desc())

    if limit:
        limit = min(limit, _LIMIT_MAX)
    if offset or limit:
        # Ordre total quand on pagine : deux modeles de meme rang ne changent pas de page.
        query = query.order_by(GarmentModel.id)
    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)

    return _serialize_models(query.all(), db, client)


@router.get("/models/{model_id}", response_model=GarmentModelOut)
def get_model(
    model_id: str,
    request: Request,
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    model = (
        db.query(GarmentModel)
        .options(joinedload(GarmentModel.category))
        .filter(GarmentModel.id == model_id)
        .first()
    )
    if not model:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Model not found")
    is_author = user is not None and model.created_by == user.id
    is_admin = user is not None and user.role == "admin"
    if model.status != "published" and not (is_author or is_admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Model not found")
    if not (is_author or is_admin) and _vue_a_compter(request, model.id):
        # 4.8 : nombre de consultations de la fiche (C-2 : une fois par adresse,
        # par modele et par heure ; une erreur du compteur ne casse pas la lecture).
        try:
            _compter(db, model.id, GarmentModel.view_count)
            db.refresh(model)
        except Exception:
            db.rollback()
    client = _client_profile_or_none(user, db)
    return _serialize_models([model], db, client)[0]


@router.post("/models/{model_id}/select", status_code=status.HTTP_204_NO_CONTENT)
def select_model(model_id: str, request: Request, db: Session = Depends(get_db)):
    """4.8 : le modele a ete retenu dans une fiche de mesures. Anonyme
    possible : la fiche se prepare aussi sans compte. Au-dela de la limite par
    adresse, l'appel est ignore sans erreur (compteur non gonflable)."""
    ip = rate_limit.client_ip(request)
    if rate_limit.is_full("model_select", ip):
        return
    rate_limit.hit("model_select", ip)
    model = db.get(GarmentModel, model_id)
    if model and model.status == "published":
        _compter(db, model.id, GarmentModel.select_count)


@router.post("/models", response_model=GarmentModelOut, status_code=status.HTTP_201_CREATED)
def create_community_model(
    payload: CommunityModelIn,
    user: User = Depends(require_roles("client")),
    db: Session = Depends(get_db),
):
    """Modele propose par un client, verse au catalogue commun.

    La colonne `created_by` existait deja sur GarmentModel sans qu'aucune
    route ne la renseigne : seul l'admin pouvait creer un modele. Elle porte
    ici l'auteur, ce qui permet de distinguer le catalogue officiel des
    propositions de la communaute et de n'autoriser l'ajout de photos qu'a
    l'auteur (voir upload_community_model_photos).

    Le prix est volontairement absent du schema d'entree : un modele est
    confectionne sur mesure et son tarif se negocie avec le tailleur.
    """
    if not db.get(Category, payload.category_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categorie introuvable")
    # 4.3 : une proposition attend la decision de l'equipe avant d'apparaitre
    # dans le catalogue public.
    model = GarmentModel(**payload.model_dump(), created_by=user.id, status="pending")
    db.add(model)
    db.commit()
    db.refresh(model)
    client = _client_profile_or_none(user, db)
    return _serialize_models([model], db, client)[0]


@router.post("/models/{model_id}/photos", response_model=GarmentModelOut)
def upload_community_model_photos(
    model_id: str,
    files: list[UploadFile] = File(...),
    user: User = Depends(require_roles("client")),
    db: Session = Depends(get_db),
):
    """Ajout de photos par l'AUTEUR du modele uniquement.

    Sans ce controle, n'importe quel client pourrait deposer des images sur
    le modele d'un autre, ou sur le catalogue officiel (dont `created_by` est
    nul) — c'est la route d'ecriture la plus exposee de ce module.
    """
    model = db.get(GarmentModel, model_id)
    if not model:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Model not found")
    if model.created_by != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Ce modele n'est pas le votre")

    saved = [save_upload(f, "garment-models") for f in files if f is not None]
    if not saved:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Aucun fichier recu")
    model.photos = list(model.photos or []) + saved
    if not model.photo_url:
        model.photo_url = model.photos[0]
    db.commit()
    db.refresh(model)
    client = _client_profile_or_none(user, db)
    return _serialize_models([model], db, client)[0]


def _model_visible_to(model_id: str, user: User, db: Session) -> GarmentModel:
    """Meme regle que la fiche : un modele non publie (en attente, refuse,
    masque) n'existe que pour son auteur et l'equipe."""
    model = (
        db.query(GarmentModel)
        .options(joinedload(GarmentModel.category))
        .filter(GarmentModel.id == model_id)
        .first()
    )
    if not model or (model.status != "published" and model.created_by != user.id and user.role != "admin"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Model not found")
    return model


@router.post("/models/{model_id}/like", response_model=GarmentModelOut)
def like_model(
    model_id: str,
    user: User = Depends(require_roles("client")),
    db: Session = Depends(get_db),
):
    model = _model_visible_to(model_id, user, db)
    client = db.query(ClientProfile).filter(ClientProfile.user_id == user.id).first()
    existing = (
        db.query(GarmentModelLike)
        .filter(GarmentModelLike.client_id == client.id, GarmentModelLike.garment_model_id == model_id)
        .first()
    )
    if not existing:
        db.add(GarmentModelLike(client_id=client.id, garment_model_id=model_id))
        db.commit()
    return _serialize_models([model], db, client)[0]


@router.delete("/models/{model_id}/like", response_model=GarmentModelOut)
def unlike_model(
    model_id: str,
    user: User = Depends(require_roles("client")),
    db: Session = Depends(get_db),
):
    model = _model_visible_to(model_id, user, db)
    client = db.query(ClientProfile).filter(ClientProfile.user_id == user.id).first()
    db.query(GarmentModelLike).filter(
        GarmentModelLike.client_id == client.id, GarmentModelLike.garment_model_id == model_id
    ).delete()
    db.commit()
    return _serialize_models([model], db, client)[0]


# --- Fabrics / accessories ------------------------------------------------

@router.get("/fabrics", response_model=list[FabricOut])
def list_fabrics(type: str | None = None, db: Session = Depends(get_db)):
    query = db.query(Fabric)
    if type:
        query = query.filter(Fabric.type == type)
    return query.all()


@router.get("/accessories", response_model=list[AccessoryOut])
def list_accessories(db: Session = Depends(get_db)):
    return db.query(Accessory).all()


# --- Ready-to-wear --------------------------------------------------------

@router.post("/ready-to-wear", response_model=ReadyToWearOut)
def create_ready_to_wear(
    payload: ReadyToWearIn,
    user: User = Depends(require_roles("tailor")),
    db: Session = Depends(get_db),
):
    tailor = db.query(TailorProfile).filter(TailorProfile.user_id == user.id).first()
    if not tailor:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tailor profile not found")
    # A2.1 : quand la verification est desactivee, le statut du profil (resté
    # "pending" par defaut pour les nouveaux comptes) ne bloque plus rien.
    verification_requise = bool((get_platform_setting("features") or {}).get("tailor_verification", False))
    if verification_requise and tailor.verification_status != VerificationStatus.approved:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Seuls les tailleurs vérifiés peuvent publier du prêt-à-porter.",
        )
    item = ReadyToWear(tailor_id=tailor.id, **payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("/ready-to-wear/mine", response_model=list[ReadyToWearOut])
def list_my_ready_to_wear(
    user: User = Depends(require_roles("tailor")),
    db: Session = Depends(get_db),
):
    """The tailor's own stock — unlike the public listing this also returns
    out-of-stock items, since that's what the management screen edits."""
    tailor = db.query(TailorProfile).filter(TailorProfile.user_id == user.id).first()
    if not tailor:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tailor profile not found")
    return (
        db.query(ReadyToWear)
        .filter(ReadyToWear.tailor_id == tailor.id)
        .order_by(ReadyToWear.created_at.desc())
        .all()
    )


@router.post("/ready-to-wear/{item_id}/photos", response_model=ReadyToWearOut)
def upload_ready_to_wear_photos(
    item_id: str,
    files: list[UploadFile] = File(...),
    user: User = Depends(require_roles("tailor")),
    db: Session = Depends(get_db),
):
    tailor = db.query(TailorProfile).filter(TailorProfile.user_id == user.id).first()
    item = db.get(ReadyToWear, item_id)
    if not item or not tailor or item.tailor_id != tailor.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")

    saved = [save_upload(f, "ready-to-wear") for f in files if f is not None]
    if not saved:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No file received")

    item.photos = list(item.photos or []) + saved
    if not item.photo_url:
        item.photo_url = item.photos[0]
    db.commit()
    db.refresh(item)
    return item


@router.delete("/ready-to-wear/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ready_to_wear(
    item_id: str,
    user: User = Depends(require_roles("tailor")),
    db: Session = Depends(get_db),
):
    tailor = db.query(TailorProfile).filter(TailorProfile.user_id == user.id).first()
    item = db.get(ReadyToWear, item_id)
    if not item or not tailor or item.tailor_id != tailor.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    db.delete(item)
    db.commit()


@router.get("/ready-to-wear", response_model=list[ReadyToWearOut])
def list_ready_to_wear(tailor_id: str | None = None, db: Session = Depends(get_db)):
    query = db.query(ReadyToWear).filter(
        ReadyToWear.in_stock.is_(True), ReadyToWear.moderation_status == "published"
    )
    if tailor_id:
        query = query.filter(ReadyToWear.tailor_id == tailor_id)
    return query.all()


@router.get("/ready-to-wear/{item_id}", response_model=ReadyToWearOut)
def get_ready_to_wear(item_id: str, db: Session = Depends(get_db)):
    item = db.get(ReadyToWear, item_id)
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    return item


@router.post("/compare", response_model=CompareOut)
def compare_measurements(
    payload: CompareIn,
    user: User = Depends(require_roles("client")),
    db: Session = Depends(get_db),
):
    """Moteur 'Comparer' (CDC §4.6): matches client measurements against a
    ready-to-wear item's measurements within a tolerance. Seulement avec SES
    propres mesures : les ecarts revelent les mensurations."""
    measurement = db.get(Measurement, payload.measurement_id)
    item = db.get(ReadyToWear, payload.ready_to_wear_id)
    profile = db.query(ClientProfile).filter(ClientProfile.user_id == user.id).first()
    if measurement and (not profile or measurement.client_id != profile.id):
        measurement = None
    if not measurement or not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Measurement or item not found")

    deltas: dict[str, float] = {}
    match = True
    for key in _COMPARE_KEYS:
        client_val = measurement.data.get(key)
        item_val = item.item_measurements.get(key)
        if client_val is None or item_val is None:
            continue
        delta = round(abs(client_val - item_val), 1)
        deltas[key] = delta
        if delta > _COMPARE_TOLERANCE_CM:
            match = False

    message = (
        "Correspondance trouvée : vous pouvez acheter directement."
        if match
        else "Pas de correspondance exacte : une commande personnalisée est recommandée."
    )
    return CompareOut(match=match, deltas=deltas, message=message)
