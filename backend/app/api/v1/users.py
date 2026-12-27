from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    set_password,
    verify_password,
)
from app.models.admin import AdminSession
from app.models.measurements import MeasurementDataset, MeasurementSession
from app.models.users import ClientProfile, User
from app.schemas.auth import ADMIN_PASSWORD_MIN_LENGTH, PasswordChangeIn
from app.schemas.users import ClientProfileOut, MePatchIn, UserOut
from app.services import rate_limit
from app.services.activity import utcnow
from app.services.photo_purge import FAILED_FR, PurgeResult, purge_rows, record_purge

router = APIRouter(tags=["users"])


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def patch_me(
    payload: MePatchIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


@router.post("/me/password")
def change_password(
    payload: PasswordChangeIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Changer son mot de passe ; obligatoire apres un mot de passe
    provisoire fixe par l'equipe (2.6). Toutes les autres sessions du compte
    sont fermees ; la reponse porte les nouveaux jetons de celle-ci."""
    if user.is_guest:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Créez un compte d'abord")
    rate_limit.ensure_free("pwd_change", user.id)
    if not verify_password(payload.current_password, user.password_hash):
        rate_limit.hit("pwd_change", user.id)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mot de passe actuel incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez un mot de passe différent du précédent")
    if getattr(user.role, "value", user.role) == "admin" and len(payload.new_password) < ADMIN_PASSWORD_MIN_LENGTH:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Un compte administrateur demande au moins {ADMIN_PASSWORD_MIN_LENGTH} caractères",
        )
    set_password(user, payload.new_password)
    user.must_change_password = False
    sid = _session_id(request)
    if sid:
        db.query(AdminSession).filter(
            AdminSession.user_id == user.id, AdminSession.id != sid, AdminSession.revoked_at.is_(None)
        ).update({"revoked_at": utcnow(), "revoked_reason": "password_changed"}, synchronize_session=False)
    db.commit()
    role = getattr(user.role, "value", user.role)
    return {
        "changed": True,
        "access_token": create_access_token(user.id, role, sid, user.token_version),
        "refresh_token": create_refresh_token(user.id, role, sid, user.token_version),
    }


def _session_id(request: Request) -> str | None:
    """Identifiant de session administrateur porte par le jeton de la requete."""
    header = request.headers.get("authorization", "")
    data = decode_token(header[7:]) if header.lower().startswith("bearer ") else None
    return data.get("sid") if data else None


@router.post("/me/photos/purge")
def purge_photos(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Droit à l'effacement : les photos de mesure du compte sont réellement
    supprimées (fichiers puis adresses en base) et le consentement retiré. Les
    mesures chiffrées sont conservées."""
    result = PurgeResult()
    profile = db.query(ClientProfile).filter(ClientProfile.user_id == user.id).first()
    if profile:
        purge_rows(db.query(MeasurementSession).filter(MeasurementSession.client_id == profile.id).all(), result)
        samples = db.query(MeasurementDataset).filter(MeasurementDataset.client_id == profile.id).all()
        purge_rows(samples, result)
        for sample in samples:
            sample.consent = False
            sample.usable_for_training = False
    user.photo_consent = False
    record_purge(db, "user", user.id, user.id, result)
    db.commit()
    if result.failed:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, FAILED_FR)
    return {"purged": True, "deleted": result.deleted}


@router.get("/client-profile/me", response_model=ClientProfileOut)
def get_my_client_profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = db.query(ClientProfile).filter(ClientProfile.user_id == user.id).first()
    return profile
