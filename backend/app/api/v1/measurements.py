import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_db, require_client_or_guest, require_roles
from app.db.base import SessionLocal
from app.models.enums import JobStatus, MeasurementSource
from app.models.measurements import Measurement, MeasurementSession
from app.models.tailor_tools import TailorClientMeasurement
from app.models.users import ClientProfile, User
from app.schemas.measurements import (
    MeasurementOut,
    MeasurementPatchIn,
    MeasurementSessionCreateIn,
    MeasurementSessionOut,
)
from app.services import chaine_v4, diagnostic_photos as diag, measure_queue, mesures_tailleur, vision
from app.services.activity import platform_of
from app.services.measurement_corrections import corriger_mesures
from app.services.notify import notify
from app.services.storage import delete_upload, private_photo_response, save_upload, stored_file
from app.services.vision import partage
from app.services.vision.controle_photo import avertissements as avertissements_photo
from app.services.vision.controle_photo import examiner as examiner_photo
from app.services.vision.controle_photo import verifier as verifier_photo

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/measurements", tags=["measurements"])


@router.get("/capabilities")
def measurement_capabilities():
    """Diagnostic : ce qui est réellement actif dans la chaîne de mesure."""
    return vision.capabilities()


@router.post("/debug/analyze")
def debug_analyze(
    front: UploadFile = File(...),
    side: UploadFile | None = File(None),
    height_cm: float = Form(...),
    weight_kg: float = Form(...),
    gender: str = Form(...),
    # Outil d'inspection interne A4.3 : reserve a l'equipe. Il renvoie
    # l'integralite des predictions et des donnees corporelles brutes ; lui
    # laisser l'acces aux clients/tailleurs exposerait ce que la mesure
    # volontairement masque tant qu'elle n'est pas debloquee.
    user: User = Depends(require_roles("admin")),
):
    """
    Renvoie **toute la trace intermédiaire** de la chaîne de mesure : les 33
    points MediaPipe, l'échelle, les 12 variables du modèle, les prédictions.

    Rien n'est enregistré en base — c'est un outil d'inspection, destiné en
    particulier à mesurer l'écart entre les estimations MediaPipe et de vraies
    mensurations prises au mètre ruban.
    """
    if settings.is_production:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    front_path = save_upload(front, "debug")
    side_path = save_upload(side, "debug") if side is not None else None
    try:
        return vision.analyze_debug(
            front_photo=_photo_path(front_path),
            side_photo=_photo_path(side_path),
            height_cm=height_cm,
            weight_kg=weight_kg,
            gender=gender,
        )
    finally:
        # Outil d'inspection : rien n'est gardé en base, les photos elles-mêmes
        # n'ont donc plus de raison d'exister une fois la trace renvoyée.
        delete_upload(front_path)
        delete_upload(side_path)


def _client_profile(user: User, db: Session) -> ClientProfile:
    profile = db.query(ClientProfile).filter(ClientProfile.user_id == user.id).first()
    if not profile:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client profile not found")
    return profile


def _photo_path(url: str | None) -> str | None:
    """Chemin disque d'une photo de session de mesure.

    Les photos du corps vivent dans `protected_dir` (format conservé
    `protected://mesure/...`), et un reliquat d'avant la migration vit encore
    sous `/uploads/measurement_photos/` tant que le script n'a pas tourné :
    on résout les deux. Toute autre URL renvoie `None` plutôt qu'un chemin.
    """
    return stored_file(url)


class MeasurementFailed(Exception):
    """Échec destiné au client : le message est affiché tel quel dans l'app. `code` : cause
    pour l'écran (diagnostic_photos) ; `cause` : détail technique, administration seulement."""

    def __init__(self, message: str, code: str | None = None, cause: str | None = None):
        super().__init__(message)
        self.code, self.cause = code, cause


class PhotosRefusees(HTTPException):
    """422 à l'envoi : `detail` reste un texte ; `problemes` est ajouté par le gestionnaire (main.py)."""

    def __init__(self, detail: str, problemes: list[dict]):
        super().__init__(status.HTTP_422_UNPROCESSABLE_ENTITY, detail)
        self.problemes = problemes


class ServiceIndisponible(MeasurementFailed):
    """Panne du service de mesure (et non des photos) : en mode « file », la session
    attend la reprise du service au lieu d'échouer, photos gardées (voir `mettre_en_attente`)."""


# Message affiché pendant l'attente ; sert aussi de repère (la session reste « processing »).
MESSAGE_ATTENTE_SERVICE = (
    "Le service de mesure est momentanément indisponible. Vos photos sont gardées : "
    "votre mesure sera calculée dès son retour et nous vous préviendrons."
)


# Échec de NOTRE calcul sur des photos acceptées : jamais présenté comme une faute de la personne
# (une partie des refus vient du calcul, pas des photos).
MESSAGE_LECTURE = diag.texte([diag.probleme("lecture_impossible", "service", True)])

def _measure(session_row: MeasurementSession) -> tuple[dict, dict, dict | None, MeasurementSource]:
    """
    Mesure réelle depuis les photos, ou échec explicite.

    Aucun repli heuristique : produire des chiffres déduits de la seule taille
    donnerait une fiche plausible mais fausse, indiscernable d'une vraie
    mesure — et un vêtement serait taillé dessus. Mieux vaut demander au
    client de reprendre ses photos.
    """
    front = _photo_path(session_row.front_photo_url)
    if not front:
        raise MeasurementFailed(
            "La photo de face n'a pas pu être enregistrée. Reprenez les deux photos."
        )
    if not (session_row.height_cm and session_row.weight_kg and session_row.gender):
        raise MeasurementFailed(
            "Taille, poids et sexe sont nécessaires au calcul. Reprenez le formulaire."
        )

    # Panne de service (dépendance absente, modèle non déployé) : ce n'est pas
    # la faute du client, inutile de lui faire refaire ses photos pour rien.
    caps = vision.capabilities()
    if not caps.get("vision_enabled") or not caps.get("mediapipe", {}).get("available"):
        logger.error(
            "Chaîne de vision indisponible côté serveur : mediapipe=%s, sam=%s",
            caps.get("mediapipe"), caps.get("sam"),
        )
        raise ServiceIndisponible(
            "Le service de mesure est temporairement indisponible. "
            "Réessayez dans quelques minutes."
        )

    try:
        result = vision.run(
            front_photo=front,
            side_photo=_photo_path(session_row.side_photo_url),
            height_cm=session_row.height_cm,
            weight_kg=session_row.weight_kg,
            gender=session_row.gender,
        )
    except Exception as exc:
        logger.exception("Chaîne vision en erreur — session %s", session_row.id)
        raise MeasurementFailed(MESSAGE_LECTURE, "lecture_impossible", type(exc).__name__)

    if result is None:
        logger.warning("Chaîne vision sans résultat — session %s", session_row.id)
        raise MeasurementFailed(MESSAGE_LECTURE, "lecture_impossible", "chaine_sans_resultat")

    logger.info(
        "Mesures obtenues par vision (%s)%s",
        result.source,
        f" — {'; '.join(result.notes)}" if result.notes else "",
    )

    data = _corriger(result, session_row)
    return data, result.confidence, result.features, MeasurementSource.ai


def _corriger(result, session_row: MeasurementSession) -> dict:
    """
    Applique les corrections statistiques validees (voir
    app.services.measurement_corrections) par-dessus la sortie brute du
    pipeline V3/V4. Toute erreur ici degrade silencieusement vers la valeur
    brute plutot que de faire echouer une mesure autrement reussie.
    """
    try:
        sortie = corriger_mesures(result.data, result.features, session_row.gender)
        return dict(sortie["corrige"])
    except Exception:
        logger.exception("Correction statistique en erreur — session %s, valeurs brutes conservees", session_row.id)
        return dict(result.data)


@dataclass(frozen=True)
class _PhotosDeSession:
    """Ce que le calcul lit d'une session, sans objet relié à la base."""

    id: str
    front_photo_url: str | None
    side_photo_url: str | None
    height_cm: float | None
    weight_kg: float | None
    gender: str | None
    outfit: str | None = None


def _causes(photos, code: str) -> list[dict]:
    """Causes à montrer après un échec : un défaut franc des photos s'il y en a un (contrôle à
    l'envoi sauté, serveur chargé…), sinon la cause neutre `code`."""
    if code == "lecture_impossible":
        francs = []
        for url, vue in ((photos.front_photo_url, "face"), (photos.side_photo_url, "profil")):
            francs += [p for p in examiner_photo(_photo_path(url), vue) if p["bloquant"]]
        if francs:
            return francs
    return [diag.probleme(code, "service", True)]


def _profil_non_lu(photos) -> bool:
    """Une photo de profil est la, mais personne n'y est lu : la mesure ne repose que sur la face. La lecture des points
    vient d'etre faite par le calcul : elle n'est pas refaite (vision/partage)."""
    if not photos.side_photo_url:
        return False
    try:
        trouves = examiner_photo(_photo_path(photos.side_photo_url), "profil")
    except Exception:
        logger.exception("Lecture de la photo de profil non vérifiée")
        return False
    return any(p["code"] == "personne_absente" for p in trouves)


def _run_measurement_job(session_id: str, jeton: str | None = None) -> None:
    """Calcule et enregistre une mesure. `jeton` : prise de la file (measure_queue)."""
    with SessionLocal() as db:
        session_row = db.get(MeasurementSession, session_id)
        if not session_row:
            return
        photos = _PhotosDeSession(
            session_row.id, session_row.front_photo_url, session_row.side_photo_url,
            session_row.height_cm, session_row.weight_kg, session_row.gender, session_row.outfit,
        )
    # La connexion est rendue ici, avant un calcul de plusieurs dizaines de secondes :
    # gardée pendant le calcul, dix analyses de front videraient le pool de la base et
    # toutes les autres routes attendraient.
    echec = None
    panne = False
    code: str | None = None
    cause: str | None = None
    v4: dict | None = None
    try:
        resultat = _measure(photos)
        # Chaine 21/27 : reglage « off » par defaut (aucun calcul, aucun import). Jamais bloquante.
        v4 = chaine_v4.analyser_pour_session(
            _photo_path(photos.front_photo_url), _photo_path(photos.side_photo_url),
            photos.height_cm, photos.weight_kg, photos.gender, resultat[0], tenue=photos.outfit,
        )
    except ServiceIndisponible as exc:
        echec = str(exc)
        panne = True
        code = "service_indisponible"
    except MeasurementFailed as exc:
        # Échec attendu : le message est rédigé pour le client, l'app
        # l'affiche tel quel et le renvoie vers l'écran de reprise.
        echec = str(exc)
        code, cause = exc.code, exc.cause
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("Échec inattendu du calcul de mensurations")
        # Pas de détail technique côté client : il n'y peut rien.
        echec = "Une erreur inattendue est survenue pendant l'analyse. Réessayez."
        code, cause = "lecture_impossible", type(exc).__name__

    if echec is not None and not panne:
        # Photos refusées par l'ancien calcul : avec « actif » + « silhouette » seulement (sinon
        # rien n'est fait), la nouvelle méthode peut encore répondre.
        v4 = chaine_v4.secours(
            _photo_path(photos.front_photo_url), _photo_path(photos.side_photo_url),
            photos.height_cm, photos.weight_kg, photos.gender, photos.outfit,
        )
        if v4 is not None:
            resultat = (v4.pop("data_v1"), None, None, MeasurementSource.ai)
            echec = None

    causes: list[dict] = []
    if echec is not None and code:
        causes = _causes(photos, code)
        if causes[0]["code"] != "lecture_impossible" and code == "lecture_impossible":
            echec = diag.texte(causes)[:500]
    sans_profil = echec is None and _profil_non_lu(photos)
    partage.oublier()                      # rien des photos ne reste en mémoire après l'analyse

    with SessionLocal() as db:
        session_row = db.get(MeasurementSession, session_id)
        if not session_row:
            return
        if jeton is not None and session_row.analyse_jeton != jeton:
            # Photos reprises, ou analyse reprise par un autre processus entre-temps.
            logger.info("Résultat dépassé écarté — session %s", session_id)
            return
        if echec is not None:
            if panne and settings.measurement_worker_mode == "file":
                mettre_en_attente(db, session_row)
                return
            _fail_session(db, session_id, echec, causes)
            diag.compter(causes, "analyse", cause)
            return
        try:
            data, confidence, features, source = resultat
            avertis = list(session_row.problemes or []) + list((v4 or {}).get("avertissements") or [])
            plan_v4 = (v4 or {}).get("plan_v4")
            vu = any(p["code"] == "personne_absente" and p["photo"] == "profil" for p in avertis)
            if sans_profil or vu:
                avertis = [p for p in avertis if not (p["code"] == "personne_absente" and p["photo"] == "profil")]
                avertis.append(diag.probleme("profil_non_lu", "profil", False))
                comparaison = (v4 or {}).get("comparaison_v4") or {}
                if comparaison.get("methode") == "chaine" and chaine_v4.mode() == "actif":
                    plan_v4 = chaine_v4.profil_non_lu(plan_v4)
            nouvelles = (v4 or {}).get("data_v1") or {}      # « actif » + « silhouette » seulement
            if nouvelles:
                data = {**data, **nouvelles}
                confidence = {k: c for k, c in confidence.items() if k not in nouvelles} if confidence else confidence
            measurement = Measurement(
                # A2.3 : une session de carnet porte tailor_client_id et n'a
                # pas de fiche client plateforme.
                client_id=(session_row.client_id if not session_row.tailor_client_id else None),
                tailor_client_id=session_row.tailor_client_id,
                source=source,
                version=1,
                height_cm=session_row.height_cm,
                weight_kg=session_row.weight_kg,
                gender=session_row.gender,
                data=data,
                confidence=confidence,
                features=features,
                data_v4=(v4 or {}).get("data_v4"),
                plan_v4=plan_v4,
                comparaison_v4=(v4 or {}).get("comparaison_v4"),
                avertissements=avertis or None,
            )
            db.add(measurement)
            db.flush()
            session_row.measurement_id = measurement.id
            session_row.status = JobStatus.ready
            session_row.error_message = None  # message d'attente du service, s'il y en avait un
            session_row.finished_at = datetime.now(timezone.utc)

            client = None
            if session_row.tailor_client_id:
                # Carnet du tailleur : la mesure alimente la fiche du client.
                db.add(
                    TailorClientMeasurement(
                        tailor_client_id=session_row.tailor_client_id,
                        measurement_id=measurement.id,
                        data=data,
                        source="photo",
                        height_cm=session_row.height_cm,
                        weight_kg=session_row.weight_kg,
                    )
                )
            else:
                client = db.get(ClientProfile, session_row.client_id)
            if client and not client.default_measurement_id:
                client.default_measurement_id = measurement.id
            # L'analyse par vision peut prendre bien plus longtemps que ce que
            # le mobile attend en direct (SAM à froid : jusqu'à plusieurs
            # minutes) : plutôt que de forcer une attente bloquante côté
            # client, on le prévient dès que c'est prêt, qu'il ait attendu ou
            # non l'ait fait.
            if client:
                notify(db, client.user_id, "measurement_ready", {"measurement_id": measurement.id})
            db.commit()
        except Exception:  # pragma: no cover - defensive
            logger.exception("Échec inattendu du calcul de mensurations")
            # Pas de détail technique côté client : il n'y peut rien.
            _fail_session(
                db,
                session_id,
                "Une erreur inattendue est survenue pendant l'analyse. Réessayez.",
            )


def mettre_en_attente(db: Session, session_row: MeasurementSession) -> None:
    """Le service de mesure est en panne : la session reste dans la file avec ses photos.

    Elle est reprise par la file toutes les `measure_claim_timeout_s` secondes (la prise
    est laissée en place, ce qui retarde la reprise), sans compter comme un essai raté, et
    abandonnée seulement après `ATTENTE_SERVICE_MAX` (voir measure_queue). Le client est
    prévenu une fois qu'il peut partir ; la notification « measurement_ready » viendra
    à la fin du calcul. Les photos suivent la conservation générale (90 jours).
    """
    premiere = session_row.error_message != MESSAGE_ATTENTE_SERVICE
    session_row.error_message = MESSAGE_ATTENTE_SERVICE
    session_row.analyse_essais = 0
    if premiere and session_row.client_id:
        client = db.get(ClientProfile, session_row.client_id)
        if client:
            notify(db, client.user_id, "measurement_waiting", {"session_id": session_row.id, "message": MESSAGE_ATTENTE_SERVICE})
    db.commit()


def _fail_session(db: Session, session_id: str, message: str, causes: list[dict] | None = None) -> None:
    """
    Marque la session en échec et prévient le client.

    La notification n'est pas un détail : l'écran de mesure propose « Continuer
    sans attendre — je serai notifié·e ». Sans notification d'échec, un client
    parti attendrait un résultat qui n'arrive jamais.
    """
    db.rollback()
    session_row = db.get(MeasurementSession, session_id)
    if not session_row:
        return
    session_row.status = JobStatus.failed
    session_row.error_message = message
    if causes:
        session_row.problemes = causes + list(session_row.problemes or [])
    session_row.finished_at = datetime.now(timezone.utc)
    client = db.get(ClientProfile, session_row.client_id)
    if client:
        notify(
            db,
            client.user_id,
            "measurement_failed",
            {"session_id": session_id, "message": message},
        )
    db.commit()


def refuser_photos_inutilisables(front_url: str | None, side_url: str | None, pour: str = "client") -> list[dict]:
    """Refuse tout de suite une photo au défaut franc (client ou carnet du tailleur), avec TOUTES
    les raisons des deux photos. Les fichiers sont effacés : la session reste en attente de
    nouvelles photos. Sinon rend les avertissements (la photo passe)."""
    photos = ((_photo_path(front_url), "face"), (_photo_path(side_url), "profil"))
    refus = [verifier_photo(chemin, vue) for chemin, vue in photos]
    avertis: list[dict] = []
    for (chemin, vue), message in zip(photos, refus):
        if not message:
            try:
                avertis += avertissements_photo(chemin, vue)
            except Exception:
                logger.exception("Avertissements de la photo %s non calculés", vue)
    if not any(refus):
        return avertis
    problemes = [p for m in refus if m for p in getattr(m, "problemes", [])] + avertis
    codes = {(p["code"], p["photo"]) for p in problemes}
    if {("vue_face_attendue", "face"), ("vue_profil_attendue", "profil")} <= codes:
        # les deux à la fois : les photos sont échangées (une entrée par photo, même code)
        for p in problemes:
            if p["code"] in ("vue_face_attendue", "vue_profil_attendue"):
                p["code"] = "photos_inversees"
    bloquants = [p for p in problemes if p["bloquant"]]
    detail = diag.texte(bloquants, pour) or " ".join(dict.fromkeys(str(m) for m in refus if m))
    diag.compter(bloquants, "envoi")
    delete_upload(front_url)
    delete_upload(side_url)
    raise PhotosRefusees(detail, diag.habiller(problemes, pour) or [])


def save_photo_pair(front: UploadFile, side: UploadFile | None, folder: str) -> tuple[str, str | None]:
    """Enregistre les deux photos, ou aucune : si la seconde est refusee, la
    premiere est effacee (sans ligne en base, personne ne pourrait la retirer)."""
    front_url = save_upload(front, folder)
    if side is None:
        return front_url, None
    try:
        return front_url, save_upload(side, folder)
    except HTTPException:
        delete_upload(front_url)
        raise


def noter_refus(db: Session, session_row: MeasurementSession, refus: PhotosRefusees) -> None:
    """Envoi refusé avant analyse : noté sur la session, qui reste ouverte à une reprise.

    « Refusée » = processing, sans started_at, avec un message. Une reprise acceptée
    efface le message (preparer_analyse). Sert au taux de réussite de l'admin.
    """
    if session_row.status == JobStatus.processing and session_row.started_at is None:
        session_row.error_message = str(refus.detail)[:500]
        db.commit()


def preparer_analyse(session_row: MeasurementSession) -> None:
    """Remet une session à l'état « en attente », y compris après une reprise de photos."""
    session_row.status = JobStatus.processing
    session_row.error_message = None
    session_row.problemes = None
    # 9.1 : la duree d'une analyse part de l'envoi des photos, pas de la
    # creation de la session (le client peut mettre des minutes a les prendre).
    session_row.started_at = datetime.now(timezone.utc)
    session_row.finished_at = None
    session_row.analyse_prise_le = None
    session_row.analyse_jeton = None
    session_row.analyse_essais = 0


def lancer_analyse(background_tasks: BackgroundTasks, session_id: str) -> None:
    """Lance l'analyse selon le mode de déploiement (voir `measurement_worker_mode`)."""
    if settings.measurement_worker_mode == "file":
        measure_queue.reveiller()
    elif settings.measurement_worker_mode == "cron":
        # O2Switch : processus détaché plutôt que BackgroundTasks, qu'a2wsgi attendrait
        # jusqu'à la fin du calcul en bloquant le worker Passenger. Le scan cron
        # périodique ne sert que de filet de sécurité si ce lancement échoue.
        from app.worker_measurements import spawn_now
        spawn_now(session_id)
    else:
        background_tasks.add_task(_run_measurement_job, session_id)


@router.post("/session", response_model=MeasurementSessionOut)
def create_session(
    payload: MeasurementSessionCreateIn,
    request: Request,
    user: User = Depends(require_client_or_guest),
    db: Session = Depends(get_db),
):
    client = _client_profile(user, db)
    session_row = MeasurementSession(
        client_id=client.id,
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
        gender=payload.gender,
        outfit=payload.outfit,
        status=JobStatus.processing,
        # 9.1 : journal des analyses, par support.
        platform=platform_of(request),
    )
    db.add(session_row)
    db.commit()
    db.refresh(session_row)
    return session_row


@router.post("/session/{session_id}/photos", response_model=MeasurementSessionOut)
def upload_photos(
    session_id: str,
    background_tasks: BackgroundTasks,
    front: UploadFile = File(...),
    side: UploadFile = File(...),
    user: User = Depends(require_client_or_guest),
    db: Session = Depends(get_db),
):
    client = _client_profile(user, db)
    session_row = db.get(MeasurementSession, session_id)
    if not session_row or session_row.client_id != client.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")

    # Reprise de photos (le client rappelle cette route avec la même session) :
    # sans ce nettoyage, chaque nouvelle tentative laissait les anciens
    # fichiers sur disque indéfiniment.
    delete_upload(session_row.front_photo_url)
    delete_upload(session_row.side_photo_url)
    session_row.front_photo_url = None
    session_row.side_photo_url = None
    db.commit()
    front_url, side_url = save_photo_pair(front, side, "measurement_photos")
    try:
        avertis = refuser_photos_inutilisables(front_url, side_url)
    except PhotosRefusees as refus:
        noter_refus(db, session_row, refus)
        raise
    session_row.front_photo_url = front_url
    session_row.side_photo_url = side_url
    preparer_analyse(session_row)
    session_row.problemes = avertis or None
    db.commit()
    db.refresh(session_row)
    lancer_analyse(background_tasks, session_id)
    return session_row


@router.get("/session/{session_id}", response_model=MeasurementSessionOut)
def get_session(
    session_id: str, user: User = Depends(require_client_or_guest), db: Session = Depends(get_db)
):
    client = _client_profile(user, db)
    session_row = db.get(MeasurementSession, session_id)
    # Même vérification que upload_photos : sans elle, n'importe quel client
    # authentifié pouvait lire la session (donc les mesures corporelles) d'un
    # autre en devinant/énumérant son id.
    if not session_row or session_row.client_id != client.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return session_row


@router.get("/session/{session_id}/photos/{view}")
def get_session_photo(
    session_id: str,
    view: str,
    user: User = Depends(require_client_or_guest),
    db: Session = Depends(get_db),
):
    """Photo brute de la session, pour le SEUL propriétaire de la session.

    A4.2 : les photos de corps ne sont plus servies sous /uploads ; cette
    route et la route admin correspondante sont désormais les deux seules
    voies d'accès. La vérification d'appartenance est identique à celle de
    `get_session`."""
    if view not in ("front", "side"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Vue inconnue")
    client = _client_profile(user, db)
    session_row = db.get(MeasurementSession, session_id)
    if not session_row or session_row.client_id != client.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    url = session_row.front_photo_url if view == "front" else session_row.side_photo_url
    path = _photo_path(url)
    if not path:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo absente")
    return private_photo_response(path)


# Mesures laissees lisibles a un invite. Choisies parce que tout le monde les
# connait et peut les verifier d'un coup d'oeil : elles prouvent que l'analyse
# a fonctionne sans rien livrer de ce qui justifie l'inscription.
GUEST_VISIBLE_KEYS = ("chest", "waist", "hips", "shoulder", "inseam")


def _serialize_for(user: User, measurement: Measurement) -> MeasurementOut:
    """Serialisation d'une mesure selon qui la demande.

    Pour un invite, le filtrage se fait ICI, sur le serveur, et non dans le
    navigateur : un flou purement visuel laisserait les valeurs lisibles dans
    les outils de developpement. Les valeurs retenues ne sont donc jamais
    envoyees ; seuls leurs noms le sont, pour que l'interface puisse montrer
    ce qui reste a debloquer.

    `features` et `confidence` sont retires aussi : les largeurs et
    profondeurs brutes permettraient de recalculer les tours manquants.
    """
    out = MeasurementOut.model_validate(measurement)
    # Chaine 21/27 : montree seulement si le reglage serveur est « actif » ET si le compte n'est pas invite.
    # Les ecarts (`comparaison_v4`) ne sortent jamais d'ici : administration seulement.
    montrer_v4 = chaine_v4.mode() == "actif" and not getattr(user, "is_guest", False)
    out = out.model_copy(update={
        "data_v4": measurement.data_v4 if montrer_v4 else None,
        "silhouette": measurement.plan_v4 if montrer_v4 else None,
    })
    if not getattr(user, "is_guest", False):
        return out
    data = measurement.data or {}
    apercu, retenues = (
        mesures_tailleur.apercu_invite(measurement.data_v4, measurement.gender)
        if chaine_v4.mode() == "actif" else (None, [])
    )
    return out.model_copy(
        update={
            "apercu_v4": apercu,
            "locked_keys_v4": retenues,
            "data": {k: v for k, v in data.items() if k in GUEST_VISIBLE_KEYS},
            "locked_keys": [k for k in data if k not in GUEST_VISIBLE_KEYS],
            "features": None,
            "confidence": None,
        }
    )


@router.get("", response_model=list[MeasurementOut])
def list_measurements(
    limit: int = 50,
    offset: int = 0,
    user: User = Depends(require_client_or_guest),
    db: Session = Depends(get_db),
):
    client = _client_profile(user, db)
    rows = (
        db.query(Measurement)
        .filter(Measurement.client_id == client.id)
        .order_by(Measurement.created_at.desc())
        .offset(max(offset, 0))
        .limit(min(max(limit, 1), 100))
        .all()
    )
    return [_serialize_for(user, m) for m in rows]


@router.patch("/{measurement_id}", response_model=MeasurementOut)
def patch_measurement(
    measurement_id: str,
    payload: MeasurementPatchIn,
    user: User = Depends(require_roles("client")),
    db: Session = Depends(get_db),
):
    client = _client_profile(user, db)
    measurement = db.get(Measurement, measurement_id)
    if not measurement or measurement.client_id != client.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Measurement not found")

    merged = dict(measurement.data)
    merged.update(payload.data)
    if payload.data_v4 is not None:
        saisie = mesures_tailleur.valider(payload.data_v4, measurement.gender, measurement.data_v4)
        # Une valeur renvoyee telle quelle reste une estimation (et garde son « a confirmer »).
        changees = {
            k: v for k, v in saisie.items()
            if k in (payload.pris_au_metre or []) or (measurement.data_v4 or {}).get(k) != v
        }
        merged.update(mesures_tailleur.anciennes(saisie))       # meme definition : une seule valeur
        measurement.data_v4 = {**(measurement.data_v4 or {}), **saisie}
        measurement.plan_v4 = mesures_tailleur.plan_mis_a_jour(measurement.plan_v4, changees)
    measurement.data = merged
    if payload.height_cm is not None:
        measurement.height_cm = payload.height_cm
    if measurement.source == MeasurementSource.ai:
        measurement.source = MeasurementSource.mixed
    db.commit()
    db.refresh(measurement)
    return _serialize_for(user, measurement)
