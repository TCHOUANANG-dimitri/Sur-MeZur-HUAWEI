"""Du compte (ou de l'appareil d'un visiteur) au fil, aux résultats de recherche et aux modèles proches.

Trois sources de goût, jamais mélangées sans accord :
- connecté AVEC accord « gestes » : ses gestes gardés par le serveur + ses enregistrements ;
- visiteur, ou connecté sans accord : seulement les petites listes `hint_*` envoyées par l'appareil (rien gardé) ;
- dans tous les cas : « moins comme celui-ci » (réglage explicite) et, s'ils existent, les réponses de l'accueil.
"""

from __future__ import annotations

import base64
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.catalog import GarmentModel, GarmentModelLike
from app.models.measurements import Measurement
from app.models.orders import Order
from app.models.reco import RecoEvent

from . import gestes, gouts, lexique, moteur, recherche, reglages as R
from .gouts import Geste
from .index import Doc, Index
from .moteur import Contexte


@dataclass
class Appareil:
    """Ce que l'appareil d'un visiteur renvoie : jamais enregistré."""
    modeles: list[str] = field(default_factory=list)
    termes: list[str] = field(default_factory=list)
    ecartes: list[str] = field(default_factory=list)


def lire_liste(valeur: str | None, maximum: int, longueur: int = 80) -> list[str]:
    if not valeur:
        return []
    return [x.strip()[:longueur] for x in valeur.split(",") if x.strip()][:maximum]


# --- Curseur ----------------------------------------------------------------------------------

def encoder_curseur(genre: str, graine: str, t: float, offset: int) -> str:
    brut = json.dumps({"v": 1, "k": genre, "s": graine, "t": round(t, 3), "o": offset}, separators=(",", ":"))
    return base64.urlsafe_b64encode(brut.encode()).decode().rstrip("=")


def lire_curseur(curseur: str, genre: str) -> tuple[str, float, int]:
    try:
        brut = base64.urlsafe_b64decode(curseur + "=" * (-len(curseur) % 4)).decode()
        d = json.loads(brut)
        if d.get("v") != 1 or d.get("k") != genre:
            raise ValueError
        graine, t, o = str(d["s"])[:36], float(d["t"]), int(d["o"])
        if o < 0 or o > 100_000:
            raise ValueError
    except Exception:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "cursor_invalid")
    if time.time() - t > R.VALIDITE_CURSEUR_H * 3600 or t > time.time() + 300:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "cursor_expired")
    return graine, t, o


# --- Contexte de la personne -------------------------------------------------------------------

def _jours(d: datetime, t_ref: datetime) -> float:
    return max(0.0, (t_ref - gestes.aware(d)).total_seconds() / 86400.0)


def contexte_pour(db: Session, index: Index, client, genre_param: str | None, appareil: Appareil,
                  graine: str, t_ref: datetime) -> tuple[Contexte, str]:
    """Contexte du calcul et mode (« perso » ou « visiteur »). `t_ref` fige le temps : un fil reste stable."""
    ctx = Contexte(graine=graine, maintenant_jours=t_ref.timestamp() / 86400.0)
    ctx.genre = genre_param if genre_param in ("female", "male") else None
    mode = "visiteur"
    ecartes: set[str] = set()
    if client is not None:
        prefs = gestes.preferences(db, client.id)
        ecartes |= gestes.ecartes(db, client.id)
        if prefs is not None:
            if ctx.genre is None and prefs.gender in ("female", "male"):
                ctx.genre = prefs.gender
            if prefs.occasions or prefs.ease or prefs.fabrics:
                ctx.accueil = {"occasions": prefs.occasions or [], "ease": prefs.ease or [], "fabrics": prefs.fabrics or []}
        mesure = db.query(Measurement).filter(Measurement.client_id == client.id, Measurement.is_active.is_(True)).order_by(
            Measurement.created_at.desc()).first()
        if mesure is not None and ctx.genre is None and mesure.gender in ("female", "male"):
            ctx.genre = mesure.gender
        if gestes.accord_gestes(prefs):
            mode = "perso"
            ctx.gestes = _gestes_du_compte(db, client.id, t_ref)
            aimes = {r[0]: r[1] for r in db.query(GarmentModelLike.garment_model_id, GarmentModelLike.created_at).filter(
                GarmentModelLike.client_id == client.id).all()}
            ctx.aimes = {i for i in aimes if i in index.docs}
            for i, quand in aimes.items():
                if i in index.docs and gestes.aware(quand) <= t_ref:
                    ctx.gestes.append(Geste("like", _jours(quand, t_ref), modele=i, jour=int(gestes.aware(quand).timestamp() // 86400)))
            for oid, quand in db.query(Order.garment_model_id, Order.created_at).filter(
                    Order.client_id == client.id, Order.garment_model_id.isnot(None)).all():
                if oid in index.docs and gestes.aware(quand) <= t_ref:
                    ctx.commandes.add(oid)
                    ctx.gestes.append(Geste("commande", _jours(quand, t_ref), modele=oid, jour=int(gestes.aware(quand).timestamp() // 86400)))
            ctx.noms_aimes = {m.id: m.name for m in db.query(GarmentModel).filter(GarmentModel.id.in_(list(ctx.aimes))).all()} \
                if ctx.aimes else {}
        if gestes.accord_mesures(prefs) and mesure is not None:
            ctx.mesures = {**(mesure.data or {}), "height_cm": mesure.height_cm}
            if ctx.genre is None and mesure.gender in ("female", "male"):
                ctx.genre = mesure.gender
    if mode == "visiteur":
        ctx.visiteur = True
        for i in appareil.modeles[:R.HINT_MAX_MODELES]:
            if i in index.docs:
                ctx.gestes.append(Geste(R.HINT_POINTS_MODELE, R.HINT_JOURS_MODELE, modele=i))
        for t in appareil.termes[:R.HINT_MAX_TERMES]:
            attrs = [a for e in lexique.comprendre(t) for a in e.attributs[:1]]
            if attrs:
                ctx.gestes.append(Geste("recherche", 0.0, attributs=attrs))
        for i in appareil.ecartes[:R.HINT_MAX_MODELES]:
            ecartes.add(i)
            if i in index.docs:
                ctx.gestes.append(Geste("pas_pour_moi", 0.0, modele=i))
    ctx.ecartes = {i for i in ecartes if i in index.docs}
    if client is not None and ctx.ecartes:
        for i in ctx.ecartes:   # le « moins comme celui-ci » d'un compte pèse aussi sur les modèles voisins
            ctx.gestes.append(Geste("pas_pour_moi", 0.0, modele=i))
    return ctx, mode


def _gestes_du_compte(db: Session, client_id: str, t_ref: datetime) -> list[Geste]:
    sortie: list[Geste] = []
    lignes = db.query(RecoEvent).filter(RecoEvent.client_id == client_id, RecoEvent.created_at <= t_ref,
                                        RecoEvent.type != "less").all()
    for l in lignes:
        interne = R.TYPE_API_VERS_INTERNE.get(l.type)
        if interne is None or interne not in R.SIGNAUX:
            continue
        quand = gestes.aware(l.created_at)
        sortie.append(Geste(interne, _jours(quand, t_ref), modele=l.garment_model_id, ms=l.duration_ms or 0,
                            attributs=[tuple(a) for a in (l.attributes or [])], jour=int(quand.timestamp() // 86400)))
    return sortie


# --- Ordre mis en mémoire (pages suivantes rapides) ---------------------------------------------

_ORDRES: dict = {}


def _ordre_en_cache(cle: tuple, calcul):
    now = time.monotonic()
    for k in [k for k, (t, _) in _ORDRES.items() if now - t > R.CACHE_ORDRE_SECONDES]:
        _ORDRES.pop(k, None)
    if cle in _ORDRES:
        return _ORDRES[cle][1]
    if len(_ORDRES) > 300:
        _ORDRES.clear()
    val = calcul()
    _ORDRES[cle] = (now, val)
    return val


def vider_cache() -> None:
    _ORDRES.clear()


# --- Le fil ---------------------------------------------------------------------------------------

def page_fil(db: Session, index: Index, client, genre_param: str | None, appareil: Appareil, limite: int,
             curseur: str | None) -> dict:
    # R-1 : un visiteur sans compte NI indice de gout n'a rien de personnel :
    # sa page est partagee par genre et par tranche de quelques minutes, sans
    # graine tiree au hasard (donc un seul calcul pour tous ces visiteurs).
    visiteur_sans_gout = client is None and not (appareil.modeles or appareil.termes or appareil.ecartes)
    if curseur:
        graine, t, offset = lire_curseur(curseur, "feed")
    elif visiteur_sans_gout:
        t = float(int(time.time() // R.CACHE_ORDRE_SECONDES) * R.CACHE_ORDRE_SECONDES)
        graine = f"anon-{genre_param if genre_param in ('female', 'male') else 'tous'}"
        offset = 0
    else:
        graine, t, offset = str(uuid.uuid4()), time.time(), 0
    t_ref = datetime.fromtimestamp(t, tz=timezone.utc)
    ctx, mode = contexte_pour(db, index, client, genre_param, appareil, graine, t_ref)
    if visiteur_sans_gout:
        cle = ("feed_anon", ctx.genre, round(t, 3), index.construit_le)
    else:
        cle = ("feed", client.id if client else "", ctx.genre, graine, round(t, 3), tuple(appareil.modeles),
               tuple(appareil.termes), tuple(appareil.ecartes), index.construit_le)
    ordre = _ordre_en_cache(cle, lambda: moteur.composer(moteur.noter(index, ctx), index, ctx))
    tranche = ordre[offset:offset + limite]
    detaille = moteur.raisons_de_page(tranche, index, ctx)
    suivant = encoder_curseur("feed", graine, t, offset + limite) if offset + limite < len(ordre) else None
    return {
        "feed_id": graine, "mode": mode, "ctx": ctx,
        "items": [(n.id, raisons, moteur.slot_de(n, dec)) for n, dec, raisons in detaille],
        "next_cursor": suivant,
    }


def page_repli(db: Session, limite: int, curseur: str | None, genre: str | None) -> dict:
    """Si le calcul échoue : ordre simple (ordre choisi par l'équipe, puis les plus récents)."""
    from app.models.catalog import Category
    offset = lire_curseur(curseur, "repli")[2] if curseur else 0
    q = (db.query(GarmentModel.id).join(Category, Category.id == GarmentModel.category_id)
         .filter(GarmentModel.status == "published"))
    if genre in ("female", "male"):
        q = q.filter(Category.gender.in_([genre, "unisex"]))
    ids = [r[0] for r in q.order_by(GarmentModel.sort_order.asc(), GarmentModel.created_at.desc(), GarmentModel.id)
           .offset(offset).limit(limite + 1).all()]
    suivant = encoder_curseur("repli", str(uuid.uuid4()), time.time(), offset + limite) if len(ids) > limite else None
    return {"feed_id": str(uuid.uuid4()), "mode": "repli", "items": [(i, [], None) for i in ids[:limite]], "next_cursor": suivant}


# --- Recherche --------------------------------------------------------------------------------------

def page_recherche(db: Session, index: Index, client, q: str, chips: list[str], genre_param: str | None,
                   appareil: Appareil, limite: int, curseur: str | None) -> dict:
    if curseur:
        graine, t, offset = lire_curseur(curseur, "search")
    else:
        graine, t, offset = str(uuid.uuid4()), time.time(), 0
    t_ref = datetime.fromtimestamp(t, tz=timezone.utc)
    ctx, mode = contexte_pour(db, index, client, genre_param, appareil, graine, t_ref)
    actives = recherche.lire_pastilles(chips, index)
    if q.strip():
        res = recherche.chercher(index, q, ctx.genre)
    else:
        # Exploration par pastilles seules : tous les modèles du genre, pertinence neutre.
        res = recherche.Resultat({i: 0.5 for i in index.ordre_ids if i not in ctx.ecartes
                                  and (ctx.genre not in ("female", "male") or index.docs[i].genre in (ctx.genre, "unisex"))}, [])
    res.pertinence = {i: p for i, p in res.pertinence.items() if i not in ctx.ecartes}
    liste_pastilles, ids = recherche.pastilles(index, res, actives)
    cle = ("search", client.id if client else "", ctx.genre, graine, round(t, 3), q.strip().lower(), tuple(sorted(chips)),
           tuple(appareil.modeles), tuple(appareil.termes), tuple(appareil.ecartes), index.construit_le)

    def calcul():
        docs = [index.docs[i] for i in ids]
        notes = {n.id: n for n in moteur.noter(index, ctx, docs)}
        if not notes:
            return []
        scores = [n.score for n in notes.values()]
        bas, haut = min(scores), max(scores)
        etendue = (haut - bas) or 1.0
        fusion = {i: R.POIDS_PERTINENCE * res.pertinence.get(i, 0.0) + (1 - R.POIDS_PERTINENCE) * (notes[i].score - bas) / etendue
                  for i in notes}
        return [(notes[i], False) for i in sorted(fusion, key=lambda i: (-fusion[i], i))]

    ordre = _ordre_en_cache(cle, calcul)
    tranche = ordre[offset:offset + limite]
    detaille = moteur.raisons_de_page(tranche, index, ctx)
    suivant = encoder_curseur("search", graine, t, offset + limite) if offset + limite < len(ordre) else None
    return {"res": res, "ctx": ctx, "mode": mode, "total": len(ordre), "pastilles": liste_pastilles,
            "items": [(n.id, [], None) for n, _, _ in detaille], "next_cursor": suivant}


def correction_proposee(index: Index, q: str, res: "recherche.Resultat", genre: str | None) -> str | None:
    """Si la recherche a corrigé une faute ou ne donne rien : le texte corrigé (seulement s'il donne des résultats)."""
    if not res.corrections and res.pertinence:
        return None
    mots = q.split()
    if not mots:
        return None
    refait = []
    for m in mots:
        cle = " ".join(recherche.texte.mots_norm(m))
        refait.append(res.corrections.get(cle, m))
    nouveau = " ".join(refait)
    if nouveau.strip().lower() == q.strip().lower():
        return None
    return nouveau if recherche.chercher(index, nouveau, genre).pertinence else None


# --- Modèles proches ----------------------------------------------------------------------------------

def phrases_proches(ref: Doc, d: Doc) -> list[dict]:
    """Pourquoi ce modèle est proche : jusqu'à 2 caractéristiques communes, en mots."""
    ordre = (("tissu", "Même tissu"), ("coupe", "Même coupe"), ("occasion", "Même occasion"),
             ("couleur", "Même couleur"), ("longueur", "Même longueur"), ("categorie", "Même catégorie"))
    raisons = []
    for famille, debut in ordre:
        communs = [v for v in d.valeurs(famille) if v in ref.valeurs(famille)]
        if communs:
            raisons.append({"code": "same_" + famille, "text": f"{debut} : {lexique.label(famille, communs[0]).lower()}",
                            "text_en": None})
        if len(raisons) == 2:
            return raisons
    if not raisons and d.categorie_nom == ref.categorie_nom:
        raisons.append({"code": "same_category", "text": f"Même catégorie : {d.categorie_nom.lower()}", "text_en": None})
    return raisons


def page_proches(db: Session, index: Index, client, modele_id: str, appareil: Appareil, limite: int,
                 curseur: str | None) -> dict:
    ref = index.docs.get(modele_id)
    if ref is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Model not found")
    if curseur:
        graine, t, offset = lire_curseur(curseur, "similar")
    else:
        graine, t, offset = str(uuid.uuid4()), time.time(), 0
    t_ref = datetime.fromtimestamp(t, tz=timezone.utc)
    ctx, _ = contexte_pour(db, index, client, None, appareil, graine, t_ref)
    from .index import ressemblance
    maintenant_j = t_ref.timestamp() / 86400.0
    cle = ("similar", client.id if client else "", modele_id, graine, round(t, 3), tuple(appareil.ecartes), index.construit_le)

    def calcul():
        scores = []
        for d in index.docs.values():
            if d.id == modele_id or d.id in ctx.ecartes:
                continue
            if ref.genre in ("female", "male") and d.genre not in (ref.genre, "unisex"):
                continue
            sim = ressemblance(ref, d)
            age = max(0.0, maintenant_j - d.created_at.timestamp() / 86400.0)
            s = 0.75 * sim + 0.15 * gouts.oubli(age, R.DEMI_VIE_NOUVEAUTE) + 0.10 * d.popularite
            if d.id in ctx.aimes:
                s -= 0.5   # déjà enregistré : repoussé en bas
            scores.append((s, d.id))
        scores.sort(key=lambda x: (-x[0], x[1]))
        return [i for _, i in scores[:R.SIMILAIRES_MAX]]

    ordre = _ordre_en_cache(cle, calcul)
    tranche = ordre[offset:offset + limite]
    suivant = encoder_curseur("similar", graine, t, offset + limite) if offset + limite < len(ordre) else None
    items = [(i, phrases_proches(ref, index.docs[i]), None) for i in tranche]
    return {"items": items, "next_cursor": suivant}
