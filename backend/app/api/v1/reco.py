"""Fil de modèles, recherche guidée, modèles proches, gestes (M4). Contrat : Coordination/FIL_ET_RECHERCHE.md.

Les seules routes qui ÉCRIVENT des gestes sont `POST /feed/events`, `POST /models/{id}/less` et la recherche
(pour une personne connectée qui a dit oui). Le « j'aime » reste dans `catalog.py`.
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from datetime import timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user_optional, get_db, require_roles
from app.models.catalog import GarmentModel
from app.models.reco import GarmentModelAttributes
from app.models.users import ClientProfile, User
from app.services import audit, rate_limit
from app.services.reco import attributs, cartes, fil, gestes, gouts, index as idx, lexique, recherche, reglages as R

log = logging.getLogger("surmezur.reco")
router = APIRouter(tags=["reco"])
admin_router = APIRouter(prefix="/admin", tags=["reco-admin"], dependencies=[Depends(require_roles("admin"))])


def _client(user: User | None, db: Session) -> ClientProfile | None:
    if not user or user.role != "client" or getattr(user, "is_guest", False):
        return None
    return db.query(ClientProfile).filter(ClientProfile.user_id == user.id).first()


def _client_requis(user: User = Depends(require_roles("client")), db: Session = Depends(get_db)) -> ClientProfile:
    c = db.query(ClientProfile).filter(ClientProfile.user_id == user.id).first()
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profil client introuvable")
    return c


# R-1 : au plus CALCULS_SIMULTANES_MAX classements de visiteurs sans compte en cours
# a la fois, par processus. Un visiteur attend jusqu'a ATTENTE_PLAFOND_S qu'une place
# se libere, puis recoit 503 avec Retry-After s'il n'en a pas, sans lancer le calcul.
# Un utilisateur connecte n'est jamais refuse ni retenu par ce plafond (sa limite
# par compte suffit). La place est toujours rendue, meme si le calcul leve une erreur.
CALCULS_SIMULTANES_MAX = 2
ATTENTE_PLAFOND_S = 3.0
_PLACES_VISITEURS = threading.BoundedSemaphore(CALCULS_SIMULTANES_MAX)


@contextmanager
def _plafond_calculs(user: User | None):
    if user is not None:
        yield
        return
    if not _PLACES_VISITEURS.acquire(timeout=ATTENTE_PLAFOND_S):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Le service est momentanément chargé. Réessayez dans un instant.",
            headers={"Retry-After": "5"},
        )
    try:
        yield
    finally:
        _PLACES_VISITEURS.release()


def _limiter(request: Request, user: User | None, regle: str = "reco_read") -> None:
    if user is None:
        # R-1 : un visiteur sans compte a sa propre limite, plus basse.
        rate_limit.check("reco_read_anon", rate_limit.client_ip(request), request)
    else:
        rate_limit.check(regle, user.id, request)


def _sans_cache(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


def _genre(g: str | None) -> str | None:
    if g is None or g == "":
        return None
    if g not in ("female", "male"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "gender doit valoir female ou male")
    return g


def _appareil(hint_models: str | None, hint_terms: str | None, hint_less: str | None) -> fil.Appareil:
    return fil.Appareil(modeles=fil.lire_liste(hint_models, R.HINT_MAX_MODELES, 36),
                        termes=fil.lire_liste(hint_terms, R.HINT_MAX_TERMES, 60),
                        ecartes=fil.lire_liste(hint_less, R.HINT_MAX_MODELES, 36))


def _cartes(db: Session, items, client: ClientProfile | None) -> list[dict]:
    return cartes.construire(db, items, client.id if client else None)


# --- Le fil -------------------------------------------------------------------------------------

@router.get("/feed")
def get_feed(
    request: Request, response: Response,
    limit: int = Query(R.LIMITE_DEFAUT, ge=1, le=R.LIMITE_MAX), cursor: str | None = None, gender: str | None = None,
    hint_models: str | None = None, hint_terms: str | None = None, hint_less: str | None = None,
    user: User | None = Depends(get_current_user_optional), db: Session = Depends(get_db),
):
    _limiter(request, user)
    _sans_cache(response)
    client, genre = _client(user, db), _genre(gender)
    with _plafond_calculs(user):
        try:
            index = idx.obtenir(db)
            page = fil.page_fil(db, index, client, genre, _appareil(hint_models, hint_terms, hint_less), limit, cursor)
        except HTTPException:
            raise
        except Exception:
            log.exception("fil : calcul impossible, repli sur l'ordre simple")
            page = fil.page_repli(db, limit, cursor, genre)
    return {"feed_id": page["feed_id"], "mode": page["mode"], "items": _cartes(db, page["items"], client),
            "next_cursor": page["next_cursor"]}


# --- Recherche ----------------------------------------------------------------------------------

@router.get("/search/ideas")
def get_ideas(request: Request, response: Response, gender: str | None = None,
              user: User | None = Depends(get_current_user_optional), db: Session = Depends(get_db)):
    _limiter(request, user)
    _sans_cache(response)
    client = _client(user, db)
    recents = gestes.recherches_recentes(db, client.id) if client and gestes.accord_gestes(gestes.preferences(db, client.id)) else []
    return {"recent": recents, "ideas": recherche.idees(idx.obtenir(db), _genre(gender))}


@router.get("/search/suggest")
def get_suggestions(request: Request, response: Response, q: str = Query(..., min_length=1, max_length=R.LONGUEUR_Q_MAX),
                    limit: int = Query(8, ge=1, le=R.SUGGESTIONS_MAX), gender: str | None = None,
                    user: User | None = Depends(get_current_user_optional), db: Session = Depends(get_db)):
    _limiter(request, user)
    _sans_cache(response)
    client = _client(user, db)
    recents = ([r["text"] for r in gestes.recherches_recentes(db, client.id, 20)]
               if client and gestes.accord_gestes(gestes.preferences(db, client.id)) else [])
    return {"q": q, "suggestions": recherche.suggerer(idx.obtenir(db), q, recents, _genre(gender), limit)}


@router.get("/search")
def get_search(
    request: Request, response: Response,
    q: str = Query("", max_length=R.LONGUEUR_Q_MAX), chips: str | None = None,
    limit: int = Query(R.LIMITE_DEFAUT, ge=1, le=R.LIMITE_MAX), cursor: str | None = None, gender: str | None = None,
    src: str | None = Query(None, pattern="^(typed|suggest|recent|idea|chip)$"),
    hint_models: str | None = None, hint_terms: str | None = None, hint_less: str | None = None,
    user: User | None = Depends(get_current_user_optional), db: Session = Depends(get_db),
):
    liste_chips = fil.lire_liste(chips, 24, 64)
    if not q.strip() and not liste_chips:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "q ou chips est requis")
    _limiter(request, user)
    _sans_cache(response)
    client, genre = _client(user, db), _genre(gender)
    with _plafond_calculs(user):
        index = idx.obtenir(db)
        page = fil.page_recherche(db, index, client, q, liste_chips, genre, _appareil(hint_models, hint_terms, hint_less),
                                  limit, cursor)
    res = page["res"]
    # Geste de recherche : première page seulement, et seulement avec accord.
    if client is not None and not cursor:
        attrs = [a for e in res.elements for a in e.attributs[:1]]
        actives = recherche.lire_pastilles(liste_chips, index)
        if src == "chip" and actives:
            gestes.enregistrer_recherche(db, client.id, "", [(f, v) for f, vs in actives.items() for v in sorted(vs)], pastille=True)
        elif q.strip() and not (liste_chips and src is None):
            gestes.enregistrer_recherche(db, client.id, q, attrs)
    total = page["total"]
    return {"q": q, "total": total, "items": _cartes(db, page["items"], client), "next_cursor": page["next_cursor"],
            "chips": page["pastilles"] if total or liste_chips else [],
            "did_you_mean": fil.correction_proposee(index, q, res, genre) if q.strip() else None}


@router.get("/models/{model_id}/similar")
def get_similar(model_id: str, request: Request, response: Response,
                limit: int = Query(R.LIMITE_DEFAUT, ge=1, le=R.LIMITE_MAX), cursor: str | None = None,
                hint_less: str | None = None,
                user: User | None = Depends(get_current_user_optional), db: Session = Depends(get_db)):
    _limiter(request, user)
    _sans_cache(response)
    client = _client(user, db)
    index = idx.obtenir(db)
    page = fil.page_proches(db, index, client, model_id, _appareil(None, None, hint_less), limit, cursor)
    return {"items": _cartes(db, page["items"], client), "next_cursor": page["next_cursor"]}


# --- Gestes -------------------------------------------------------------------------------------

class GesteIn(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    client_event_id: str | None = Field(None, min_length=8, max_length=36)
    type: str = Field(..., max_length=12)
    model_id: str | None = Field(None, max_length=36)
    duration_ms: int | None = None      # hors bornes : l'événement est ignoré, pas le lot
    position: int | None = None


class LotIn(BaseModel):
    feed_id: str | None = Field(None, max_length=36)
    events: list[GesteIn] = Field(..., min_length=1, max_length=R.EVENEMENTS_PAR_LOT_MAX)


@router.post("/feed/events")
def post_events(payload: LotIn, request: Request, user: User = Depends(require_roles("client")),
                client: ClientProfile = Depends(_client_requis), db: Session = Depends(get_db)):
    rate_limit.check("reco_events", user.id, request)
    return gestes.enregistrer_lot(db, client.id, payload.feed_id, [e.model_dump() for e in payload.events])


def _modele_publie(db: Session, model_id: str) -> GarmentModel:
    m = db.get(GarmentModel, model_id)
    if m is None or m.status != "published":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Model not found")
    return m


@router.post("/models/{model_id}/less")
def less_like_this(model_id: str, client: ClientProfile = Depends(_client_requis), db: Session = Depends(get_db)):
    _modele_publie(db, model_id)
    gestes.ecarter(db, client.id, model_id, True)
    fil.vider_cache()
    return {"ok": True}


@router.delete("/models/{model_id}/less")
def undo_less(model_id: str, client: ClientProfile = Depends(_client_requis), db: Session = Depends(get_db)):
    gestes.ecarter(db, client.id, model_id, False)
    fil.vider_cache()
    return {"ok": True}


# --- Réglages et transparence ----------------------------------------------------------------------

class StyleIn(BaseModel):
    gender: str | None = Field(None, pattern="^(female|male)$")
    occasions: list[str] | None = Field(None, max_length=6)
    ease: list[str] | None = Field(None, max_length=3)
    fabrics: list[str] | None = Field(None, max_length=5)
    consent_behaviour: bool | None = None
    consent_measures: bool | None = None


def _style_out(p) -> dict:
    return {"gender": p.gender if p else None, "occasions": (p.occasions if p else []) or [],
            "ease": (p.ease if p else []) or [], "fabrics": (p.fabrics if p else []) or [],
            "consent_behaviour": p.consent_behaviour if p else None,
            "consent_measures": p.consent_measures if p else None,
            # Ce qui s'applique vraiment, défaut compris : c'est ce que l'écran des réglages doit montrer.
            "behaviour_active": gestes.accord_gestes(p), "measures_active": gestes.accord_mesures(p)}


@router.get("/me/style")
def get_style(client: ClientProfile = Depends(_client_requis), db: Session = Depends(get_db)):
    return _style_out(gestes.preferences(db, client.id))


@router.put("/me/style")
def put_style(payload: StyleIn, client: ClientProfile = Depends(_client_requis), db: Session = Depends(get_db)):
    champs = payload.model_fields_set
    p = gestes.preferences(db, client.id, creer=True)
    for nom, permises in (("occasions", R.ACCUEIL_OCCASIONS), ("ease", R.ACCUEIL_AISANCE), ("fabrics", R.ACCUEIL_TISSUS)):
        if nom in champs and getattr(payload, nom) is not None:
            valeurs = getattr(payload, nom)
            if any(v not in permises for v in valeurs):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{nom} : valeur inconnue")
            setattr(p, nom, list(dict.fromkeys(valeurs)))
    if "gender" in champs:
        p.gender = payload.gender
    now = gestes.maintenant()
    if "consent_behaviour" in champs and payload.consent_behaviour is not None:
        p.consent_behaviour, p.consent_behaviour_at = payload.consent_behaviour, now
        if payload.consent_behaviour is False:
            gestes.effacer_gouts_sans_reglages(db, client.id)
    if "consent_measures" in champs and payload.consent_measures is not None:
        p.consent_measures, p.consent_measures_at = payload.consent_measures, now
    db.commit()
    fil.vider_cache()
    return _style_out(p)


@router.get("/me/taste")
def get_taste(client: ClientProfile = Depends(_client_requis), db: Session = Depends(get_db)):
    prefs = gestes.preferences(db, client.id)
    accord = gestes.accord_gestes(prefs)
    index = idx.obtenir(db)
    ctx, _ = fil.contexte_pour(db, index, client, None, fil.Appareil(), "taste", gestes.maintenant())
    profil = gouts.profil_de_gout(ctx.gestes, index.docs) if accord else gouts.profil_de_gout([], index.docs)
    from app.services.reco import reglages
    familles = []
    for f in gouts.description_du_gout(profil):
        familles.append({"family": f["famille"], "label": lexique.label_famille(f["famille"]),
                         "items": [{"label": reglages.PHRASES_GOUT.get(f["famille"], {}).get(v, lexique.label(f["famille"], v).lower()),
                                    "strength": s} for v, s in f["valeurs"]]})
    n, premier = gestes.compter(db, client.id)
    return {"consent_behaviour": prefs.consent_behaviour if prefs else None, "confidence": round(profil.confiance, 2),
            "families": familles, "events_count": n,
            "oldest_event_at": gestes.aware(premier).astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if premier else None}


@router.delete("/me/taste", status_code=status.HTTP_204_NO_CONTENT)
def delete_taste(client: ClientProfile = Depends(_client_requis), db: Session = Depends(get_db)):
    gestes.effacer_gouts(db, client.id)
    fil.vider_cache()


@router.delete("/me/searches", status_code=status.HTTP_204_NO_CONTENT)
def delete_searches(client: ClientProfile = Depends(_client_requis), db: Session = Depends(get_db)):
    gestes.effacer_recherches(db, client.id)


@router.delete("/me/searches/{search_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_search(search_id: str, client: ClientProfile = Depends(_client_requis), db: Session = Depends(get_db)):
    gestes.effacer_recherches(db, client.id, search_id)


# --- Administration : corriger la fiche d'un modèle -------------------------------------------------

# R-4 : plafonds de longueur (champs seuls : taille de leur colonne ; listes :
# 12 elements au plus de 32 caracteres). Un champ plus long est refuse (422).
_Element = Annotated[str, Field(max_length=32)]


class FicheIn(BaseModel):
    category_seen: str | None = Field(None, max_length=24)
    silhouette: str | None = Field(None, max_length=16)
    length: str | None = Field(None, max_length=16)
    waist: str | None = Field(None, max_length=20)
    neckline: str | None = Field(None, max_length=20)
    sleeves: str | None = Field(None, max_length=16)
    sleeve_style: str | None = Field(None, max_length=16)
    fabric: str | None = Field(None, max_length=20)
    colors: list[_Element] | None = Field(None, max_length=12)
    occasions: list[_Element] | None = Field(None, max_length=12)
    details: list[_Element] | None = Field(None, max_length=12)


@admin_router.get("/models/{model_id}/attributes")
def admin_get_attributes(model_id: str, db: Session = Depends(get_db)):
    m = db.get(GarmentModel, model_id)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Model not found")
    ligne = db.query(GarmentModelAttributes).filter(GarmentModelAttributes.garment_model_id == model_id).first()
    c = m.category
    attrs, source = attributs.attributs_du_modele(m, c.name if c else "", ligne)
    return {"model_id": model_id, "source": source, "attributes": attrs}


@admin_router.put("/models/{model_id}/attributes")
def admin_put_attributes(model_id: str, payload: FicheIn, request: Request, db: Session = Depends(get_db),
                         admin: User = Depends(require_roles("admin"))):
    m = db.get(GarmentModel, model_id)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Model not found")
    ligne = db.query(GarmentModelAttributes).filter(GarmentModelAttributes.garment_model_id == model_id).first()
    if ligne is None:
        # On part de ce que la vision avait proposé : la correction ne perd rien.
        base = attributs.attributs_du_modele(m, m.category.name if m.category else "")[0]
        ligne = GarmentModelAttributes(garment_model_id=model_id)
        for col, famille in attributs.COLONNES_VERS_FAMILLES.items():
            v = base.get(famille)
            setattr(ligne, col, v[0] if v else None)
        ligne.colors, ligne.occasions, ligne.details = base.get("couleur", []), base.get("occasion", []), base.get("detail", [])
        db.add(ligne)
    for champ in payload.model_fields_set:
        setattr(ligne, champ, getattr(payload, champ))
    ligne.source, ligne.validated_by, ligne.validated_at = "admin", admin.id, gestes.maintenant()
    audit.record(db, admin, "model.attributes", "model", model_id,
                 details={"champs": sorted(payload.model_fields_set)}, request=request)
    db.commit()
    idx.invalider()
    fil.vider_cache()
    return {"model_id": model_id, "source": "admin", "attributes": attributs.depuis_ligne(ligne)}
