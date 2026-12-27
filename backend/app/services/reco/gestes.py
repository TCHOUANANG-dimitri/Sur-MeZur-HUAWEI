"""Les gestes d'une personne : accords, enregistrement, effacement, durée de conservation.

Principes (M4_reco_explication.md § 8) :
- les gestes sont gardés par défaut (réglage `GESTES_PAR_DEFAUT`) ; un refus (`consent_behaviour is False`)
  efface ce qui a été gardé et arrête la collecte ;
- les mesures du corps ne servent au fil qu'après un oui explicite (`consent_measures is True`) ;
- on ne garde que : type, modèle, date, durée (et, pour une recherche, les caractéristiques reconnues et,
  pour ses « recherches récentes » à elle seule, le texte tapé, effaçable seul) ;
- « moins comme celui-ci » est un réglage explicite de la personne : gardé même sans accord de collecte,
  effaçable avec le reste ;
- tout part avec le compte (services/user_deletion.py) et passé la durée de conservation (`purger`).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.catalog import GarmentModel
from app.models.reco import ClientStylePreferences, RecoEvent

from . import reglages as R

TYPES_LOT = {"view", "open", "share", "sew"}


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


def aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def preferences(db: Session, client_id: str, creer: bool = False) -> ClientStylePreferences | None:
    p = db.query(ClientStylePreferences).filter(ClientStylePreferences.client_id == client_id).first()
    if p is None and creer:
        p = ClientStylePreferences(client_id=client_id, occasions=[], ease=[], fabrics=[])
        db.add(p)
        db.flush()
    return p


def accord_gestes(prefs: ClientStylePreferences | None) -> bool:
    """La réponse de la personne ; sans réponse, le réglage par défaut (fil personnel actif)."""
    if prefs is None or prefs.consent_behaviour is None:
        return R.GESTES_PAR_DEFAUT
    return bool(prefs.consent_behaviour)


def accord_mesures(prefs: ClientStylePreferences | None) -> bool:
    """True seulement si la personne a dit oui."""
    if prefs is None or prefs.consent_measures is None:
        return R.MESURES_PAR_DEFAUT
    return bool(prefs.consent_measures)


def enregistrer_lot(db: Session, client_id: str, feed_id: str | None, evenements: list[dict]) -> dict:
    """Enregistre un lot de gestes. Renvoie {accepted, ignored, reason}. Ne lève jamais pour un geste invalide."""
    prefs = preferences(db, client_id)
    if not accord_gestes(prefs):
        return {"accepted": 0, "ignored": len(evenements), "reason": "consent"}
    ids_modeles = {e.get("model_id") for e in evenements if e.get("model_id")}
    publies = {r[0] for r in db.query(GarmentModel.id).filter(
        GarmentModel.id.in_(ids_modeles), GarmentModel.status == "published").all()} if ids_modeles else set()
    deja_vus = {r[0] for r in db.query(RecoEvent.client_event_id).filter(
        RecoEvent.client_id == client_id,
        RecoEvent.client_event_id.in_([e["client_event_id"] for e in evenements if e.get("client_event_id")])).all()} \
        if any(e.get("client_event_id") for e in evenements) else set()
    ajoutes = ignores = 0
    now = maintenant()
    dans_lot: set[str] = set()
    for e in evenements:
        t, mid, cid = e.get("type"), e.get("model_id"), e.get("client_event_id")
        if t not in TYPES_LOT or mid not in publies:
            ignores += 1
            continue
        if cid and (cid in deja_vus or cid in dans_lot):
            ignores += 1   # renvoi d'un lot : déjà compté
            continue
        duree = e.get("duration_ms")
        if t == "view":
            if not isinstance(duree, int) or duree < 0 or duree > R.VUE_MAX_MS:
                ignores += 1
                continue
            # Une ligne par modèle et par jour : la plus longue durée est gardée.
            debut_jour = now.replace(hour=0, minute=0, second=0, microsecond=0)
            existant = (db.query(RecoEvent).filter(
                RecoEvent.client_id == client_id, RecoEvent.type == "view", RecoEvent.garment_model_id == mid,
                RecoEvent.created_at >= debut_jour).first())
            if existant is not None:
                existant.duration_ms = max(existant.duration_ms or 0, duree)
                if cid:
                    dans_lot.add(cid)
                ajoutes += 1
                continue
        else:
            duree = None
        position = e.get("position")
        db.add(RecoEvent(client_id=client_id, type=t, garment_model_id=mid, duration_ms=duree,
                         position=position if isinstance(position, int) and 0 <= position <= 10000 else None,
                         feed_id=(feed_id or None) and feed_id[:36], client_event_id=cid, created_at=now))
        if cid:
            dans_lot.add(cid)
        ajoutes += 1
    db.commit()
    return {"accepted": ajoutes, "ignored": ignores, "reason": None}


def enregistrer_recherche(db: Session, client_id: str, requete: str, attributs: list[tuple[str, str]],
                          pastille: bool = False) -> bool:
    """Une recherche (ou un affinage par pastilles). Sans accord : rien. Doublon sous 60 s : une seule ligne."""
    if not accord_gestes(preferences(db, client_id)):
        return False
    type_ = "chip" if pastille else "search"
    texte = (requete or "").strip()[:80] or None
    since = maintenant() - timedelta(seconds=60)
    attrs = [list(a) for a in attributs]
    recent = (db.query(RecoEvent).filter(RecoEvent.client_id == client_id, RecoEvent.type == type_,
                                          RecoEvent.created_at >= since).order_by(RecoEvent.created_at.desc()).first())
    if recent is not None and recent.query == texte and (recent.attributes or []) == attrs:
        return False
    if not attrs and not texte:
        return False
    db.add(RecoEvent(client_id=client_id, type=type_, query=texte, attributes=attrs, created_at=maintenant()))
    db.commit()
    return True


def recherches_recentes(db: Session, client_id: str, maximum: int = 8) -> list[dict]:
    """Les recherches de cette personne (jamais celles des autres), de la plus récente à la plus ancienne, sans doublon."""
    lignes = (db.query(RecoEvent).filter(RecoEvent.client_id == client_id, RecoEvent.type == "search",
                                          RecoEvent.query.isnot(None)).order_by(RecoEvent.created_at.desc()).limit(60).all())
    vus, sortie = set(), []
    for l in lignes:
        cle = (l.query or "").strip().lower()
        if cle and cle not in vus:
            vus.add(cle)
            sortie.append({"id": l.id, "text": l.query})
        if len(sortie) >= maximum:
            break
    return sortie


def effacer_recherches(db: Session, client_id: str, evenement_id: str | None = None) -> int:
    """Efface le TEXTE des recherches récentes (le goût déjà tiré des caractéristiques n'est pas touché)."""
    q = db.query(RecoEvent).filter(RecoEvent.client_id == client_id, RecoEvent.query.isnot(None))
    if evenement_id:
        q = q.filter(RecoEvent.id == evenement_id)
    n = q.update({RecoEvent.query: None}, synchronize_session=False)
    db.commit()
    return n


def effacer_gouts(db: Session, client_id: str) -> int:
    """Efface TOUS les gestes (vues, ouvertures, partages, recherches, « moins comme celui-ci »). Les enregistrements restent."""
    n = db.query(RecoEvent).filter(RecoEvent.client_id == client_id).delete(synchronize_session=False)
    db.commit()
    return n


def effacer_gouts_sans_reglages(db: Session, client_id: str) -> int:
    """Retrait de l'accord : les gestes gardés sont effacés. « Moins comme celui-ci » reste (réglage explicite)."""
    n = db.query(RecoEvent).filter(RecoEvent.client_id == client_id, RecoEvent.type != "less").delete(synchronize_session=False)
    db.commit()
    return n


def ecartes(db: Session, client_id: str) -> set[str]:
    return {r[0] for r in db.query(RecoEvent.garment_model_id).filter(
        RecoEvent.client_id == client_id, RecoEvent.type == "less", RecoEvent.garment_model_id.isnot(None)).all()}


def ecarter(db: Session, client_id: str, modele_id: str, ecarter_: bool) -> None:
    existant = db.query(RecoEvent).filter(RecoEvent.client_id == client_id, RecoEvent.type == "less",
                                          RecoEvent.garment_model_id == modele_id)
    if ecarter_:
        if existant.first() is None:
            db.add(RecoEvent(client_id=client_id, type="less", garment_model_id=modele_id, created_at=maintenant()))
    else:
        existant.delete(synchronize_session=False)
    db.commit()


def purger(db: Session, maintenant_: datetime | None = None, appliquer: bool = True) -> dict[str, int]:
    """Durées de conservation : gestes 12 mois, vues 90 jours, texte des recherches 90 jours.

    `appliquer=False` (mode essai) : compte seulement, n'efface rien.
    """
    now = maintenant_ or maintenant()
    j = R.CONSERVATION_JOURS
    q_vues = db.query(RecoEvent).filter(RecoEvent.type == "view",
                                        RecoEvent.created_at < now - timedelta(days=j["vue"]))
    # « moins comme celui-ci » est un réglage, pas un geste : il reste tant que la personne ne l'annule pas.
    q_geste = db.query(RecoEvent).filter(RecoEvent.type != "less",
                                         RecoEvent.created_at < now - timedelta(days=j["geste"]))
    q_txt = db.query(RecoEvent).filter(RecoEvent.query.isnot(None),
                                       RecoEvent.created_at < now - timedelta(days=j["recherche_texte"]))
    if not appliquer:
        return {"vues": q_vues.count(), "gestes": q_geste.count(), "textes_de_recherche": q_txt.count()}
    n_vues = q_vues.delete(synchronize_session=False)
    n_geste = q_geste.delete(synchronize_session=False)
    n_txt = q_txt.update({RecoEvent.query: None}, synchronize_session=False)
    db.commit()
    return {"vues": n_vues, "gestes": n_geste, "textes_de_recherche": n_txt}


def compter(db: Session, client_id: str) -> tuple[int, datetime | None]:
    n, premier = db.query(func.count(RecoEvent.id), func.min(RecoEvent.created_at)).filter(
        RecoEvent.client_id == client_id, RecoEvent.type != "less").one()
    return n or 0, premier
