import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.v1.order_helpers import get_order_or_404, require_order_participant
from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.models.catalog import GarmentModel
from app.models.enums import PaymentPhase, PaymentStatus
from app.models.measurements import Measurement
from app.models.misc import Pattern
from app.models.payments import Payment
from app.models.users import TailorProfile, User
from app.schemas.misc import PatternOut
from app.services.mock_ai import generate_pattern_svg
from app.services.platform_settings import get_setting as get_platform_setting

router = APIRouter(prefix="/orders/{order_id}/pattern", tags=["patterns"])


def require_order_tailor(
    order_and_user: tuple = Depends(require_order_participant), db: Session = Depends(get_db)
):
    """Decision du 16/12/2026 : les patrons ne sont accessibles qu'aux tailleurs (modeles
    experimentaux). Le client de la commande, un autre atelier ou un administrateur : 403."""
    order, user = order_and_user
    tailor = db.query(TailorProfile).filter(TailorProfile.user_id == user.id).first()
    if tailor is None or order.tailor_id != tailor.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Patrons reserves au tailleur de la commande")
    return order, user


def _fichier_patron(order_id: str) -> str | None:
    """Chemin du dessin d'une commande : stockage prive, ou ancien emplacement
    public tant que le script de deplacement n'a pas tourne."""
    for chemin in (os.path.join(settings.protected_dir, "patterns", f"{order_id}.svg"),
                   os.path.join(settings.upload_dir, "patterns", f"{order_id}.svg")):
        if os.path.isfile(chemin):
            return chemin
    return None


@router.get("/svg")
def get_pattern_svg(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """C-1 + decision du 16/12/2026 : le dessin du patron est reserve au TAILLEUR de la
    commande (modeles experimentaux). Client, autre atelier, administrateur : 403 ;
    404 si la commande n'existe pas."""
    order = get_order_or_404(order_id, db)
    tailor = db.query(TailorProfile).filter(TailorProfile.user_id == user.id).first()
    if tailor is None or order.tailor_id != tailor.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Patrons reserves au tailleur de la commande")
    chemin = _fichier_patron(order.id)
    if chemin is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pattern not found")
    return FileResponse(
        chemin,
        media_type="image/svg+xml",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                 "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"},
    )


@router.get("", response_model=PatternOut)
def get_pattern(
    order_and_user: tuple = Depends(require_order_tailor), db: Session = Depends(get_db)
):
    order, _ = order_and_user

    # RG-07: le patron n'est transmis qu'après validation + versement des 70 %.
    # Depuis A2.2 (plus d'argent dans la plateforme), cette condition ne
    # s'applique plus tant que `features.payments=false`.
    pays_enabled = bool((get_platform_setting("features") or {}).get("payments", False))
    if pays_enabled:
        deposit_paid = (
            db.query(Payment)
            .filter(
                Payment.order_id == order.id,
                Payment.phase == PaymentPhase.deposit_70,
                Payment.status == PaymentStatus.paid,
            )
            .first()
        )
        if not deposit_paid:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pattern released only after the deposit is paid")

    existing = db.query(Pattern).filter(Pattern.order_id == order.id).first()
    if existing:
        return existing

    measurement = db.get(Measurement, order.measurement_id)
    category = "top"
    if order.garment_model_id:
        model = db.get(GarmentModel, order.garment_model_id)
        if model:
            category = model.category.value if hasattr(model.category, "value") else model.category

    svg_url, tech_sheet = generate_pattern_svg(order.id, category, measurement.data if measurement else {})
    pattern = Pattern(
        order_id=order.id,
        svg_url=svg_url,
        pdf_url=None,
        tech_sheet=tech_sheet,
        source="freesewing",
        sent_at=datetime.now(timezone.utc),
    )
    db.add(pattern)
    db.commit()
    db.refresh(pattern)
    return pattern
