from collections.abc import Generator

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_token, token_is_current
from app.db.base import SessionLocal
from app.models.users import User

bearer_scheme = HTTPBearer(auto_error=False)

# Ce qu'un administrateur sans double authentification peut encore appeler
# quand l'equipe l'exige : sa fiche, son mot de passe, la mise en place.
_WITHOUT_2FA = ("/api/admin/me", "/api/me", "/api/auth/")
TWO_FACTOR_REQUIRED_FR = (
    "La double authentification est obligatoire : activez-la dans Administration > Mon compte."
)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _after_auth(db: Session, user: User, payload: dict, request: Request | None) -> None:
    """Controles et traces communs a toute requete authentifiee :
    session administrateur (13.5) puis activite (14.3)."""
    # Import local : ces services importent eux-memes des modeles, et ce
    # module est importe tres tot (par tous les routeurs).
    from app.services import activity
    from app.services.platform_settings import get_setting

    if user.role == "admin" and not user.totp_enabled and request is not None:
        # Exigence d'equipe : l'administrateur sans double authentification se
        # connecte toujours, mais ne peut que la mettre en place (aucun
        # verrouillage possible).
        if not request.url.path.startswith(_WITHOUT_2FA) and get_setting("admin_2fa_required", db):
            raise HTTPException(status.HTTP_403_FORBIDDEN, TWO_FACTOR_REQUIRED_FR)

    sid = payload.get("sid")
    if sid and user.role == "admin":
        error = activity.check_admin_session(
            db, sid, user, request, int(get_setting("admin_idle_minutes", db) or 0)
        )
        if error:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, error)
    if not activity.is_background(request):
        activity.touch(db, user, request)


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    payload = decode_token(creds.credentials)
    if not payload or payload.get("type") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user = db.get(User, payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found or inactive")
    if not token_is_current(payload, user):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expirée : reconnectez-vous")
    _after_auth(db, user, payload, request)
    return user


def get_current_user_optional(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """Like get_current_user, but returns None instead of raising -- for
    endpoints that are browsable anonymously but personalize when logged in
    (e.g. GET /models' liked_by_me)."""
    if creds is None:
        return None
    payload = decode_token(creds.credentials)
    if not payload or payload.get("type") != "access":
        return None
    user = db.get(User, payload["sub"])
    if not user or not user.is_active or not token_is_current(payload, user):
        return None
    try:
        _after_auth(db, user, payload, request)
    except HTTPException:
        return None
    return user


def require_roles(*roles: str):
    def _checker(user: User = Depends(get_current_user)) -> User:
        # Un compte invite porte le role "client" pour reutiliser la chaine de
        # mesure telle quelle, mais il ne doit RIEN pouvoir faire d'autre :
        # ni avatar, ni essayage, ni commande, ni modele communautaire. Le
        # refus se fait ici, une fois pour toutes, plutot que route par route
        # ou un oubli ouvrirait une breche. Les seules routes ouvertes aux
        # invites passent par `require_client_or_guest`.
        if getattr(user, "is_guest", False):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Creez un compte pour acceder a cette fonctionnalite"
            )
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role permissions")
        return user

    return _checker


def require_client_or_guest(user: User = Depends(get_current_user)) -> User:
    """Client inscrit OU invite. Reservee a la prise de mesure : c'est le seul
    parcours que la version web ouvre avant l'inscription."""
    if user.role != "client":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role permissions")
    return user
