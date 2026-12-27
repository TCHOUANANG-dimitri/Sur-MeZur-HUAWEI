"""Le catalogue publié, gardé en mémoire sous une forme prête à chercher et à noter.

Seuls les modèles `published` y entrent. L'index est relu quand l'empreinte du
catalogue change (nombre de modèles publiés, dernière modification) ou après
`CACHE_INDEX_SECONDES`. Les cartes affichées sont toujours reconstruites depuis
la base (voir `cartes.py`), qui revérifie « publié » : l'index ne sert qu'à
choisir et ordonner.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.catalog import Category, GarmentModel, GarmentModelLike
from app.models.reco import GarmentModelAttributes

from . import attributs, lexique, reglages as R, texte


@dataclass
class Doc:
    id: str
    categorie_id: str
    genre: str                              # female | male | unisex
    categorie_nom: str
    attrs: dict[str, list[str]]
    source: str                             # admin | vision | dossier | aucune
    created_at: datetime
    sort_order: int
    mots_nom: frozenset[str]
    mots_tags: frozenset[str]
    mots_desc: frozenset[str]
    mots_categorie: frozenset[str]
    vues: int = 0
    selections: int = 0
    likes: int = 0
    popularite: float = 0.0
    # Pour la ressemblance : famille -> ensemble de valeurs
    sim: dict[str, frozenset[str]] = field(default_factory=dict)

    def valeurs(self, famille: str) -> list[str]:
        if famille == "rayon":      # la catégorie du catalogue (Kaba, Robe de soirée...), pas la fiche de vision
            return [self.categorie_id]
        return self.attrs.get(famille, [])


@dataclass
class Index:
    docs: dict[str, Doc]
    ordre_ids: list[str]                                    # tous les ids, du plus récent au plus ancien
    mots: dict[str, set[str]]                               # mot normalisé -> ids (nom, tags, description, catégorie)
    valeurs: dict[tuple[str, str], set[str]]                # (famille, valeur) -> ids
    vocabulaire: list[str]                                  # mots présents, triés (préfixes, fautes)
    rayons: dict[str, str] = field(default_factory=dict)    # id de catégorie du catalogue -> nom
    empreinte: tuple = ()
    construit_le: float = 0.0

    def ids_valeur(self, famille: str, valeur: str) -> set[str]:
        return self.valeurs.get((famille, valeur), set())


_CACHE: dict = {"cle": None, "index": None}
_RECALCUL = threading.Lock()


def invalider() -> None:
    _CACHE["cle"] = None
    _CACHE["index"] = None


def _empreinte(db: Session) -> tuple:
    n, dernier = db.query(func.count(GarmentModel.id), func.max(GarmentModel.updated_at)).filter(
        GarmentModel.status == "published").one()
    a, a_dernier = db.query(func.count(GarmentModelAttributes.id), func.max(GarmentModelAttributes.updated_at)).one()
    return (id(db.get_bind()), n, str(dernier), a, str(a_dernier))


def _aware(d: datetime | None) -> datetime:
    if d is None:
        return datetime.now(timezone.utc)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def construire(db: Session) -> Index:
    lignes = {a.garment_model_id: a for a in db.query(GarmentModelAttributes).all()}
    likes = dict(db.query(GarmentModelLike.garment_model_id, func.count(GarmentModelLike.id))
                 .group_by(GarmentModelLike.garment_model_id).all())
    modeles = (db.query(GarmentModel, Category)
               .join(Category, Category.id == GarmentModel.category_id)
               .filter(GarmentModel.status == "published")
               .order_by(GarmentModel.created_at.desc(), GarmentModel.id).all())
    docs: dict[str, Doc] = {}
    mots: dict[str, set[str]] = {}
    valeurs: dict[tuple[str, str], set[str]] = {}
    rayons: dict[str, str] = {}
    for m, c in modeles:
        attrs, source = attributs.attributs_du_modele(m, c.name, lignes.get(m.id))
        tags = " ".join(str(t) for t in (m.style_tags or []) if isinstance(t, (str, int)))
        d = Doc(
            id=m.id, categorie_id=c.id, genre=c.gender, categorie_nom=c.name, attrs=attrs, source=source,
            created_at=_aware(m.created_at), sort_order=m.sort_order or 0,
            mots_nom=frozenset(texte.mots_norm(f"{m.name or ''} {m.name_en or ''}")),
            mots_tags=frozenset(texte.mots_norm(tags)),
            mots_desc=frozenset(texte.mots_norm(f"{m.description or ''} {m.description_en or ''}")),
            mots_categorie=frozenset(texte.mots_norm(c.name)),
            vues=m.view_count or 0, selections=m.select_count or 0, likes=likes.get(m.id, 0),
        )
        d.sim = {f: frozenset(attrs.get(f, [])) for f in R.POIDS_SIMILITUDE}
        if not d.sim["categorie"]:
            # Sans fiche : le dossier du catalogue sert de « catégorie » pour la ressemblance.
            d.sim["categorie"] = frozenset({"dossier:" + texte.cle(c.name)})
        docs[m.id] = d
        rayons[c.id] = c.name
        valeurs.setdefault(("rayon", c.id), set()).add(m.id)
        for ensemble in (d.mots_nom, d.mots_tags, d.mots_desc, d.mots_categorie):
            for mot in ensemble:
                mots.setdefault(mot, set()).add(m.id)
        for famille, vals in attrs.items():
            for v in vals:
                valeurs.setdefault((famille, v), set()).add(m.id)
    _popularite(docs)
    return Index(docs=docs, ordre_ids=[m.id for m, _ in modeles], mots=mots, valeurs=valeurs,
                 vocabulaire=sorted(mots), rayons=rayons, construit_le=time.monotonic())


def _popularite(docs: dict[str, Doc]) -> None:
    """Taux lissé : (réactions + m x moyenne) / (vues + m), ramené entre 0 et 1.

    réactions = « j'aime » + 2 x « retenu dans une fiche de mesures ». Le lissage évite qu'un modèle vu
    2 fois et aimé 1 fois passe devant tous les autres. Attention : `vues` compte les ouvertures de fiche
    (gonflables) et `selections` est anonyme : à remplacer par des personnes distinctes (reco_events).
    """
    if not docs:
        return
    vues = sum(d.vues for d in docs.values()) or 1
    reactions = {k: d.likes + 2 * d.selections for k, d in docs.items()}
    mu = sum(reactions.values()) / vues
    brut = {k: (reactions[k] + R.LISSAGE_POPULARITE * mu) / (d.vues + R.LISSAGE_POPULARITE) for k, d in docs.items()}
    haut = max(brut.values()) or 1.0
    for k, d in docs.items():
        d.popularite = brut[k] / haut


def obtenir(db: Session) -> Index:
    """L'index à jour (relu si le catalogue a changé ou si le cache est trop vieux)."""
    emp = _empreinte(db)
    idx = _CACHE["index"]
    if idx is not None and _CACHE["cle"] == emp and time.monotonic() - idx.construit_le < R.CACHE_INDEX_SECONDES:
        return idx
    # Un seul recalcul à la fois : si un autre appel relit déjà un catalogue INCHANGÉ (cache trop vieux), on sert
    # l'index présent. Si le catalogue a changé, on attend le nouveau : un modèle masqué ne doit pas ressortir.
    if not _RECALCUL.acquire(blocking=idx is None or _CACHE["cle"] != emp):
        return idx
    try:
        frais = _CACHE["index"]
        if frais is not None and frais is not idx and _CACHE["cle"] == emp:
            return frais
        idx = construire(db)
        idx.empreinte = emp
        _CACHE["cle"], _CACHE["index"] = emp, idx
        return idx
    finally:
        _RECALCUL.release()


def ressemblance(a: Doc, b: Doc) -> float:
    """Ressemblance 0..1 entre deux modèles (familles communes, pondérées)."""
    total = 0.0
    for famille, w in R.POIDS_SIMILITUDE.items():
        va, vb = a.sim.get(famille), b.sim.get(famille)
        if va and vb:
            total += w * len(va & vb) / len(va | vb)
    return total
