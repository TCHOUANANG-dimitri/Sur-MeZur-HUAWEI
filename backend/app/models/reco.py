"""Tables de la recommandation (fil, recherche, gestes). Voir M4_reco_explication.md § 9.

Quatre tables seulement :
- `garment_model_attributes` : la fiche d'un modele rangee en colonnes propres
  (coupe, longueur, tissu...), avec son origine (vision, dossier, admin) ;
- `garment_image_meta` : dimensions et couleur moyenne de la photo de
  couverture, pour reserver la place dans la grille avant le chargement ;
- `client_style_preferences` : reponses de l'accueil et DEUX accords separes ;
- `reco_events` : les gestes (vue, ouverture, partage, « faire coudre »,
  recherche, pastille, « moins comme celui-ci »). Le « j'aime » reste dans
  `garment_model_likes` : il n'est pas double ici.

Donnees personnelles : minimum necessaire, effacement avec le compte
(services/user_deletion.py), duree limitee (services/reco/conservation.py).
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import IDMixin, TimestampMixin, utcnow


class GarmentModelAttributes(Base, IDMixin, TimestampMixin):
    __tablename__ = "garment_model_attributes"

    garment_model_id: Mapped[str] = mapped_column(ForeignKey("garment_models.id"), unique=True, index=True)
    # Valeurs de la fiche vision (voir services/patrons/vision.py, SCHEMA_V2).
    # Une colonne vide = « inconnu » : le modele reste visible, il est juste
    # moins bien range.
    category_seen: Mapped[str | None] = mapped_column(String(24), nullable=True)
    silhouette: Mapped[str | None] = mapped_column(String(16), nullable=True)
    length: Mapped[str | None] = mapped_column(String(16), nullable=True)
    waist: Mapped[str | None] = mapped_column(String(20), nullable=True)
    neckline: Mapped[str | None] = mapped_column(String(20), nullable=True)
    sleeves: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sleeve_style: Mapped[str | None] = mapped_column(String(16), nullable=True)
    fabric: Mapped[str | None] = mapped_column(String(20), nullable=True)
    colors: Mapped[list] = mapped_column(JSON, default=list)
    occasions: Mapped[list] = mapped_column(JSON, default=list)
    details: Mapped[list] = mapped_column(JSON, default=list)
    # vision | admin | dossier (deduit du dossier du catalogue)
    source: Mapped[str] = mapped_column(String(10), default="vision")
    validated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class GarmentImageMeta(Base, IDMixin, TimestampMixin):
    __tablename__ = "garment_image_meta"

    garment_model_id: Mapped[str] = mapped_column(ForeignKey("garment_models.id"), unique=True, index=True)
    # Adresse de l'image mesuree : si la couverture change, la mesure est refaite.
    url: Mapped[str] = mapped_column(String(500))
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    color: Mapped[str | None] = mapped_column(String(9), nullable=True)
    # Version reduite (360 px de large) servie sous /uploads/vignettes/ : plus legere sur reseau lent.
    thumb_url: Mapped[str | None] = mapped_column(String(500), nullable=True)


class ClientStylePreferences(Base, IDMixin, TimestampMixin):
    __tablename__ = "client_style_preferences"

    client_id: Mapped[str] = mapped_column(ForeignKey("client_profiles.id"), unique=True, index=True)
    gender: Mapped[str | None] = mapped_column(String(8), nullable=True)
    occasions: Mapped[list] = mapped_column(JSON, default=list)
    ease: Mapped[list] = mapped_column(JSON, default=list)
    fabrics: Mapped[list] = mapped_column(JSON, default=list)
    # None = la personne n'a pas encore repondu : RIEN n'est collecte.
    consent_behaviour: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    consent_behaviour_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_measures: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    consent_measures_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecoEvent(Base, IDMixin):
    """Un geste. Ni position, ni appareil, ni photo : type, modele, date, duree.

    `query` (texte tape) n'est gardee que pour les « recherches recentes » de
    la personne elle-meme ; elle peut etre effacee seule (`DELETE
    /me/searches`) sans retirer le goût qui en a ete tire (`attributes`).
    """

    __tablename__ = "reco_events"
    __table_args__ = (
        UniqueConstraint("client_id", "client_event_id", name="uq_reco_client_event"),
        Index("ix_reco_events_client_date", "client_id", "created_at"),
    )

    client_id: Mapped[str] = mapped_column(ForeignKey("client_profiles.id"))
    # view | open | share | sew | search | chip | less
    type: Mapped[str] = mapped_column(String(12))
    garment_model_id: Mapped[str | None] = mapped_column(ForeignKey("garment_models.id"), nullable=True)
    # Recherche ou pastille : [["categorie","kaba"],["occasion","ceremonie"]]
    attributes: Mapped[list | None] = mapped_column(JSON, nullable=True)
    query: Mapped[str | None] = mapped_column(String(80), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    feed_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    client_event_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
