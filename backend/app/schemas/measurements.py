from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import JobStatus, MeasurementSource
from app.services.diagnostic_photos import habiller
from app.schemas.common import ORMModel

ALLOWED_GENDERS = ("female", "male")


class MeasurementSessionCreateIn(BaseModel):
    """All three are required: the measurement estimator is driven by height,
    weight and sex, so letting any of them through empty silently degrades
    every measurement derived from the session."""

    height_cm: float = Field(..., gt=50, lt=260)
    weight_kg: float = Field(..., gt=20, lt=400)
    gender: str
    # Tenue portée sur les photos : près du corps, habituelle (défaut si absent) ou ample.
    # Autre valeur = 422. Lue seulement par la méthode « silhouette » (services/chaine_v4.py).
    outfit: Literal["fitted", "usual", "loose"] | None = None

    @field_validator("gender")
    @classmethod
    def _known_gender(cls, v: str) -> str:
        if v not in ALLOWED_GENDERS:
            raise ValueError(f"gender must be one of {', '.join(ALLOWED_GENDERS)}")
        return v


class MeasurementSessionOut(ORMModel):
    id: str
    status: JobStatus
    measurement_id: str | None
    height_cm: float | None
    error_message: str | None
    # Facultatif : [{code, photo, bloquant, titre, message, conseil}].
    problemes: list[dict] | None = None

    @field_validator("problemes", mode="before")
    @classmethod
    def _textes(cls, v):
        return habiller(v)


class MeasurementOut(ORMModel):
    id: str
    client_id: str | None = None
    tailor_client_id: str | None = None
    source: MeasurementSource
    version: int
    height_cm: float
    weight_kg: float | None
    gender: str | None
    data: dict
    # Entrées brutes (squelette MediaPipe + silhouette SAM) données au modèle
    # pour prédire `data`. Colonne DB déjà peuplée par le pipeline (voir
    # vision/pipeline.py::run) mais jamais exposée jusqu'ici — ajoutée pour
    # que le client puisse afficher aussi ces mesures intermédiaires.
    features: dict | None
    confidence: dict | None
    is_active: bool
    # Mesures calculees mais retenues par le serveur, pour un compte invite :
    # leurs noms sont connus du client (il les affiche floutees), leurs
    # valeurs ne quittent jamais le serveur. Vide pour un client inscrit.
    locked_keys: list[str] = []
    # Chaine 21/27, compte invite (reglage « actif ») : la meme part visible qu'avec les 12, le reste retenu
    # par le serveur (noms seulement).
    apercu_v4: dict | None = None
    locked_keys_v4: list[str] = []
    # Chaine 21/27 : renseignes SEULEMENT quand le reglage serveur `mesures_v4` est « actif »
    # et que le compte n'est pas invite (voir measurements.py::_serialize_for).
    data_v4: dict | None = None
    silhouette: dict | None = None
    # Meme forme que `problemes` de la session : la mesure est rendue, mais a lire avec prudence.
    avertissements: list[dict] | None = None

    @field_validator("avertissements", mode="before")
    @classmethod
    def _textes(cls, v):
        return habiller(v)


class MeasurementPatchIn(BaseModel):
    data: dict = Field(default_factory=dict)
    # Saisie au metre 21/27 du client (reglage « actif » seulement).
    data_v4: dict | None = None
    pris_au_metre: list[str] | None = Field(None, max_length=40)
    # Mêmes bornes qu'à la création (MeasurementSessionCreateIn) : sans elles,
    # rien n'empêchait un PATCH de fixer une taille à 0 ou négative.
    height_cm: float | None = Field(None, gt=50, lt=260)


class AvatarCreateIn(BaseModel):
    measurement_id: str
    skin_tone_hex: str = "#C68863"


class AvatarOut(ORMModel):
    id: str
    client_id: str
    measurement_id: str
    gltf_url: str | None
    morph_weights: dict | None
    skin_tone_hex: str
    name: str | None = None
    status: JobStatus
