"""Invitation de mesure par lien, du tailleur vers une personne de son carnet.

Principes (decision de l'utilisateur, 16/12/2026) :
  - jeton aleatoire non devinable (32 octets), jamais conserve : seule son
    empreinte SHA-256 l'est ; le lien n'est montre qu'a la creation ;
  - le lien expire (7 jours par defaut, 30 au plus), le tailleur le revoque, il
    ne sert qu'une fois ;
  - la personne donne son accord AVANT que le tailleur voie quoi que ce soit :
    ses mesures ne rejoignent le carnet qu'apres « accepter », et elle peut
    retirer son accord ensuite (les mesures partagees sont alors retirees) ;
  - le lien ne revele rien d'autre : un lien inconnu, expire, revoque ou deja
    utilise repond la meme chose (404) ; avant l'accord, la personne ne voit que
    le nom de l'atelier, jamais le nom, le telephone ni les notes de la fiche
    du carnet ; le tailleur ne voit jamais de photo (seulement les mesures).
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_roles
from app.models.measurements import Measurement
from app.models.tailor_tools import MeasureInvite, TailorClient, TailorClientMeasurement
from app.models.users import ClientProfile, TailorProfile, User
from app.services import mesures_tailleur, rate_limit
from app.services.notify import notify

router = APIRouter(tags=["invitations"])

DEFAULT_DAYS = 7
MAX_DAYS = 30
MAX_PENDING = 20
_NOT_FOUND = "Lien invalide ou expiré"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: datetime | None) -> datetime | None:
    if d is not None and d.tzinfo is None:  # SQLite rend des dates sans fuseau
        return d.replace(tzinfo=timezone.utc)
    return d


def _state(inv: MeasureInvite) -> str:
    if inv.revoked_at:
        return "revoked"
    if inv.withdrawn_at:
        return "withdrawn"
    if inv.accepted_at:
        if inv.rejected_at:
            return "rejected"
        return "accepted" if inv.confirmed_at else "to_confirm"
    if inv.declined_at:
        return "declined"
    if _aware(inv.expires_at) < _now():
        return "expired"
    return "pending"


def _tailor(user: User, db: Session) -> TailorProfile:
    tp = db.query(TailorProfile).filter(TailorProfile.user_id == user.id).first()
    if not tp:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profil tailleur introuvable")
    return tp


def _client(user: User, db: Session) -> ClientProfile:
    profile = db.query(ClientProfile).filter(ClientProfile.user_id == user.id).first()
    if not profile:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profil client introuvable")
    return profile


def _pending_by_token(token: str, db: Session, request: Request) -> MeasureInvite:
    """Le lien ne se devine pas : au-dela de 60 essais par heure et par adresse,
    429 ; tout lien inutilisable repond pareil (pas de fuite sur son etat)."""
    rate_limit.check("invite_ip", rate_limit.client_ip(request), request)
    inv = db.query(MeasureInvite).filter(MeasureInvite.token_hash == _hash(token)).first()
    if inv is None or _state(inv) != "pending":
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    return inv


# --- Cote tailleur ------------------------------------------------------------


class InviteIn(BaseModel):
    tailor_client_id: str
    days: int = Field(DEFAULT_DAYS, ge=1, le=MAX_DAYS)


def _out(inv: MeasureInvite, client: TailorClient | None) -> dict:
    return {
        "id": inv.id,
        "tailor_client_id": inv.tailor_client_id,
        "client_name": client.full_name if client else None,
        "status": _state(inv),
        "expires_at": _aware(inv.expires_at).isoformat(),
        "created_at": _aware(inv.created_at).isoformat() if inv.created_at else None,
        "accepted_at": _aware(inv.accepted_at).isoformat() if inv.accepted_at else None,
    }


@router.post("/tailor/invites", status_code=status.HTTP_201_CREATED)
def create_invite(
    payload: InviteIn,
    user: User = Depends(require_roles("tailor")),
    db: Session = Depends(get_db),
):
    """Cree un lien d'invitation pour une personne de SON carnet. Le jeton n'est
    renvoye qu'ici, une seule fois."""
    tp = _tailor(user, db)
    client = db.get(TailorClient, payload.tailor_client_id)
    if not client or client.tailor_id != tp.id or not client.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client introuvable")
    pending = [i for i in db.query(MeasureInvite).filter(MeasureInvite.tailor_id == tp.id).all() if _state(i) == "pending"]
    if len(pending) >= MAX_PENDING:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de liens en cours : révoquez-en avant d'en créer.")
    token = secrets.token_urlsafe(32)
    inv = MeasureInvite(
        token_hash=_hash(token),
        tailor_id=tp.id,
        tailor_client_id=client.id,
        expires_at=_now() + timedelta(days=payload.days),
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return {**_out(inv, client), "token": token, "path": f"/invitation/{token}"}


@router.get("/tailor/invites")
def list_invites(user: User = Depends(require_roles("tailor")), db: Session = Depends(get_db)):
    tp = _tailor(user, db)
    rows = db.query(MeasureInvite).filter(MeasureInvite.tailor_id == tp.id).order_by(MeasureInvite.created_at.desc()).limit(100).all()
    names = {c.id: c for c in db.query(TailorClient).filter(TailorClient.id.in_({r.tailor_client_id for r in rows}))} if rows else {}
    return [_out(r, names.get(r.tailor_client_id)) for r in rows]


@router.delete("/tailor/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invite(invite_id: str, user: User = Depends(require_roles("tailor")), db: Session = Depends(get_db)):
    """Revoque un lien en attente. Un lien d'un autre atelier : 404."""
    tp = _tailor(user, db)
    inv = db.get(MeasureInvite, invite_id)
    if not inv or inv.tailor_id != tp.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation introuvable")
    if inv.accepted_at and not inv.withdrawn_at:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette personne a déjà partagé ses mesures.")
    if not inv.revoked_at:
        inv.revoked_at = _now()
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Cote personne invitee (compte client) -----------------------------------


@router.get("/invites/mine")
def my_shares(user: User = Depends(require_roles("client")), db: Session = Depends(get_db)):
    """Mesures que la personne a acceptees de partager (et peut retirer)."""
    rows = (
        db.query(MeasureInvite)
        .filter(MeasureInvite.accepted_by_user_id == user.id, MeasureInvite.accepted_at.isnot(None), MeasureInvite.withdrawn_at.is_(None), MeasureInvite.rejected_at.is_(None))
        .order_by(MeasureInvite.accepted_at.desc())
        .all()
    )
    shops = {t.id: t.shop_name for t in db.query(TailorProfile).filter(TailorProfile.id.in_({r.tailor_id for r in rows}))} if rows else {}
    return [{"id": r.id, "shop_name": shops.get(r.tailor_id), "accepted_at": _aware(r.accepted_at).isoformat(), "status": _state(r)} for r in rows]


@router.delete("/invites/mine/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_share(invite_id: str, user: User = Depends(require_roles("client")), db: Session = Depends(get_db)):
    """Retire l'accord : les mesures partagees quittent le carnet du tailleur."""
    inv = db.get(MeasureInvite, invite_id)
    if not inv or inv.accepted_by_user_id != user.id or not inv.accepted_at:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Partage introuvable")
    if not inv.withdrawn_at:
        db.query(TailorClientMeasurement).filter(
            TailorClientMeasurement.tailor_client_id == inv.tailor_client_id,
            TailorClientMeasurement.measurement_id == inv.shared_measurement_id,
            TailorClientMeasurement.source == "invitation",
        ).delete(synchronize_session=False)
        mesures_tailleur.oublier_partage(db, inv.tailor_client_id, inv.shared_measurement_id)
        inv.withdrawn_at = _now()
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/invites/{token}")
def view_invite(
    token: str,
    request: Request,
    user: User = Depends(require_roles("client")),
    db: Session = Depends(get_db),
):
    """Ce que la personne voit avant de decider : le nom de l'atelier et la date
    limite. Rien sur la fiche du carnet, rien d'autre sur le tailleur."""
    inv = _pending_by_token(token, db, request)
    tp = db.get(TailorProfile, inv.tailor_id)
    return {"shop_name": tp.shop_name if tp else None, "expires_at": _aware(inv.expires_at).isoformat()}


class AcceptIn(BaseModel):
    measurement_id: str
    # Vrai quand l'ecran d'accord a dit que la silhouette sans visage est partagee avec les mesures.
    # Absent (anciennes versions) : le tailleur ne recoit que les valeurs.
    silhouette_vue: bool = False


@router.post("/invites/{token}/accept")
def accept_invite(
    token: str,
    payload: AcceptIn,
    request: Request,
    user: User = Depends(require_roles("client")),
    db: Session = Depends(get_db),
):
    """Accord de la personne : la mesure choisie (la sienne) rejoint le carnet du
    tailleur. Sans cet appel, le tailleur ne voit rien.

    Un seul usage garanti : le lien est consomme par UNE mise a jour conditionnelle
    (`WHERE accepted_at IS NULL ...`), deux acceptations simultanees ne peuvent
    donc pas reussir toutes les deux. Le lien n'est pas lie a une personne : si la
    fiche du carnet contient deja des mesures (ou est liee a un autre compte), la
    mesure n'y entre qu'apres confirmation du tailleur."""
    inv = _pending_by_token(token, db, request)
    client = _client(user, db)
    m = db.get(Measurement, payload.measurement_id)
    if not m or m.client_id != client.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mesure introuvable")
    fiche = db.get(TailorClient, inv.tailor_client_id)
    a_confirmer = bool(
        db.query(TailorClientMeasurement.id).filter(TailorClientMeasurement.tailor_client_id == inv.tailor_client_id).first()
        or (fiche is not None and fiche.linked_user_id and fiche.linked_user_id != user.id)
    )
    now = _now()
    pris = db.execute(
        update(MeasureInvite)
        .where(
            MeasureInvite.id == inv.id,
            MeasureInvite.accepted_at.is_(None),
            MeasureInvite.declined_at.is_(None),
            MeasureInvite.revoked_at.is_(None),
            MeasureInvite.withdrawn_at.is_(None),
            MeasureInvite.expires_at > now,
        )
        .values(
            accepted_at=now,
            accepted_by_user_id=user.id,
            shared_measurement_id=m.id,
            silhouette_ok=payload.silhouette_vue,
            confirmed_at=None if a_confirmer else now,
        )
        .execution_options(synchronize_session=False)
    )
    if pris.rowcount != 1:
        db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    if not a_confirmer:
        _copier_mesure(db, inv.tailor_client_id, m, payload.silhouette_vue)
        if fiche is not None and not fiche.linked_user_id:
            fiche.linked_user_id = user.id
    tp = db.get(TailorProfile, inv.tailor_id)
    if tp:
        notify(
            db,
            tp.user_id,
            "measure_invite_to_confirm" if a_confirmer else "measure_invite_accepted",
            {"tailor_client_id": inv.tailor_client_id},
        )
    db.commit()
    return {"ok": True, "needs_confirmation": a_confirmer}


def _copier_mesure(db: Session, tailor_client_id: str, m: Measurement, silhouette_ok: bool) -> None:
    db.add(
        TailorClientMeasurement(
            tailor_client_id=tailor_client_id,
            measurement_id=m.id,
            data=dict(m.data or {}),
            data_v4=dict(m.data_v4) if m.data_v4 and mesures_tailleur.actif() else None,
            silhouette_ok=silhouette_ok,
            source="invitation",
            height_cm=m.height_cm,
            weight_kg=m.weight_kg,
            note="Partagée par la personne elle-même, avec son accord.",
        )
    )


def _a_confirmer(inv_id: str, user: User, db: Session) -> MeasureInvite:
    tp = _tailor(user, db)
    inv = db.get(MeasureInvite, inv_id)
    if not inv or inv.tailor_id != tp.id or _state(inv) != "to_confirm":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation introuvable")
    return inv


@router.post("/tailor/invites/{invite_id}/confirm")
def confirm_share(invite_id: str, user: User = Depends(require_roles("tailor")), db: Session = Depends(get_db)):
    """Le tailleur accepte que la mesure partagee rejoigne une fiche qui en avait deja."""
    inv = _a_confirmer(invite_id, user, db)
    m = db.get(Measurement, inv.shared_measurement_id) if inv.shared_measurement_id else None
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation introuvable")
    now = _now()
    pris = db.execute(
        update(MeasureInvite)
        .where(MeasureInvite.id == inv.id, MeasureInvite.confirmed_at.is_(None), MeasureInvite.rejected_at.is_(None), MeasureInvite.withdrawn_at.is_(None))
        .values(confirmed_at=now)
        .execution_options(synchronize_session=False)
    )
    if pris.rowcount != 1:
        db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation introuvable")
    _copier_mesure(db, inv.tailor_client_id, m, bool(inv.silhouette_ok))
    db.commit()
    return {"ok": True}


@router.post("/tailor/invites/{invite_id}/reject")
def reject_share(invite_id: str, user: User = Depends(require_roles("tailor")), db: Session = Depends(get_db)):
    """Le tailleur n'ajoute pas la mesure partagee : rien n'entre dans la fiche."""
    inv = _a_confirmer(invite_id, user, db)
    pris = db.execute(
        update(MeasureInvite)
        .where(MeasureInvite.id == inv.id, MeasureInvite.confirmed_at.is_(None), MeasureInvite.rejected_at.is_(None))
        .values(rejected_at=_now())
        .execution_options(synchronize_session=False)
    )
    if pris.rowcount != 1:
        db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation introuvable")
    db.commit()
    return {"ok": True}


@router.post("/invites/{token}/decline")
def decline_invite(
    token: str,
    request: Request,
    user: User = Depends(require_roles("client")),
    db: Session = Depends(get_db),
):
    inv = _pending_by_token(token, db, request)
    now = _now()
    pris = db.execute(
        update(MeasureInvite)
        .where(MeasureInvite.id == inv.id, MeasureInvite.accepted_at.is_(None), MeasureInvite.declined_at.is_(None), MeasureInvite.revoked_at.is_(None))
        .values(declined_at=now)
        .execution_options(synchronize_session=False)
    )
    if pris.rowcount != 1:
        db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    db.commit()
    return {"ok": True}
