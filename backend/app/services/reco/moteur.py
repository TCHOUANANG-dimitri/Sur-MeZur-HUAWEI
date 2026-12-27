"""La note de chaque modèle, puis l'ordre du fil (M4_reco_explication.md §§ 4, 5, 7).

    note = w_intérêt x intérêt + w_morpho x morphologie + 0,10 x popularité + 0,10 x nouveauté
           + renouvellement (un peu de hasard, graine du fil) - fatigue - déjà enregistré

Chaque ligne du calcul est gardée dans `Note` : c'est ce qui permet d'écrire le « parce que » avec
les vrais chiffres, et de tout vérifier dans les tests.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field

from . import gouts, morphologie, reglages as R
from .gouts import Geste, Profil
from .index import Doc, Index, ressemblance


@dataclass
class Contexte:
    """Tout ce que le moteur sait de la personne pour CE fil."""
    genre: str | None = None                 # female | male | None (les deux)
    gestes: list[Geste] = field(default_factory=list)
    aimes: set[str] = field(default_factory=set)       # modèles enregistrés (« j'aime »)
    ecartes: set[str] = field(default_factory=set)     # « moins comme celui-ci » : jamais montrés
    commandes: set[str] = field(default_factory=set)   # déjà commandés : pas reproposés dans le fil
    accueil: dict | None = None                         # réponses de l'accueil
    mesures: dict | None = None                         # seulement avec l'accord « utiliser mes mesures »
    graine: str = ""
    maintenant_jours: float = 0.0
    visiteur: bool = False                              # pas d'accord : goût tiré des seuls `hint_*` de l'appareil
    noms_aimes: dict[str, str] = field(default_factory=dict)


@dataclass
class Note:
    id: str
    score: float
    G: float
    O: float
    c: float
    interet: float
    M: float
    P: float
    N: float
    parts: dict
    poids: dict
    fatigue: float
    deja_aime: float
    g_details: list
    o_raisons: list
    regles: list
    age: float
    renouvellement: float


def _hasard(graine: str, cle: str) -> float:
    return (zlib.crc32(f"{graine}:{cle}".encode("utf-8")) & 0xFFFFFFFF) / 0xFFFFFFFF


def score_accueil(d: Doc, accueil: dict | None) -> tuple[float, list[str]]:
    """Ce que la personne a DIT à l'inscription (0..1). Question sautée = ignorée."""
    if not accueil:
        return 0.0, []
    total, poids_total, raisons = 0.0, 0.0, []
    questions = (
        ("occasion", set(accueil.get("occasions") or []), set(d.valeurs("occasion"))),
        ("aisance", set().union(*[R.AISANCE_VERS_COUPE[a] for a in (accueil.get("ease") or []) if a in R.AISANCE_VERS_COUPE]),
         set(d.valeurs("coupe"))),
        ("tissu", set(accueil.get("fabrics") or []), set(d.valeurs("tissu"))),
    )
    for nom, voulu, vu in questions:
        if not voulu:
            continue
        poids = R.POIDS_ACCUEIL[nom]
        poids_total += poids
        commun = voulu & vu
        if commun:
            total += poids
            premier = sorted(commun)[0]
            if nom == "occasion":
                raisons.append(("onboarding_occasion", f"Vous cherchez {R.PHRASES_GOUT['occasion'].get(premier, premier)}"))
            elif nom == "tissu":
                raisons.append(("onboarding_fabric", f"Vous avez dit aimer {R.PHRASES_GOUT['tissu'].get(premier, premier)}"))
            else:
                raisons.append(("onboarding_ease", "Coupé comme vous aimez le porter"))
    return (total / poids_total if poids_total else 0.0), raisons


def candidats(index: Index, ctx: Contexte) -> list[Doc]:
    """Filtres stricts AVANT tout calcul : modèle publié (l'index n'en contient pas d'autre), bon genre, non écarté."""
    out = []
    for i in index.ordre_ids:
        d = index.docs[i]
        if i in ctx.ecartes or i in ctx.commandes:
            continue
        if ctx.genre in ("female", "male") and d.genre not in (ctx.genre, "unisex"):
            continue
        out.append(d)
    return out


def noter(index: Index, ctx: Contexte, cand: list[Doc] | None = None) -> list[Note]:
    cand = candidats(index, ctx) if cand is None else cand
    profil: Profil = gouts.profil_de_gout(ctx.gestes, index.docs)
    regles = morphologie.charger_regles()
    traits = morphologie.indicateurs(ctx.mesures or {}, ctx.genre, regles) if (ctx.mesures and ctx.genre) else {}

    poids = dict(R.POIDS)
    poids["interet"] += R.TRANSFERT_MORPHO * profil.confiance
    poids["morpho"] -= R.TRANSFERT_MORPHO * profil.confiance
    # Sans mesures (ou sans accord), le poids « morpho » est redistribué : le score reste sur 1.
    if not traits:
        poids.pop("morpho")
        facteur = 1 / sum(poids.values())
        poids = {k: v * facteur for k, v in poids.items()}
        poids["morpho"] = 0.0

    # Un seul passage sur les gestes : vues récentes et modèles ayant eu une réaction.
    vues_recentes: dict[str, float] = {}
    reagis: set[str] = set(ctx.aimes)
    for g in ctx.gestes:
        if g.type == "vue" and g.modele:
            vues_recentes[g.modele] = vues_recentes.get(g.modele, 0.0) + gouts.oubli(g.age_jours, R.DEMI_VIE_FATIGUE)
        elif g.type in ("like", "fiche", "envoi_tailleur", "partage") and g.modele:
            reagis.add(g.modele)

    notes = []
    for d in cand:
        G, g_details = gouts.score_gout(d, profil)
        O, o_raisons = score_accueil(d, ctx.accueil)
        c = profil.confiance
        interet = c * G + (1 - c) * O
        M, regles_ok = morphologie.score_morpho(d, traits, ctx.genre, regles) if traits else (0.0, [])
        age = max(0.0, ctx.maintenant_jours - (d.created_at.timestamp() / 86400.0)) if ctx.maintenant_jours else 0.0
        N = gouts.oubli(age, R.DEMI_VIE_NOUVEAUTE)
        fatigue = 0.0 if d.id in reagis else min(R.FATIGUE_MAX, R.FATIGUE_PAR_VUE * vues_recentes.get(d.id, 0.0))
        deja = R.MALUS_DEJA_ENREGISTRE if d.id in ctx.aimes else 0.0
        hasard = R.RENOUVELLEMENT * _hasard(ctx.graine, d.id)
        parts = {
            "interet": poids["interet"] * interet,
            "morpho": poids["morpho"] * M,
            "popularite": poids["popularite"] * d.popularite,
            "nouveaute": poids["nouveaute"] * N,
        }
        notes.append(Note(
            id=d.id, score=sum(parts.values()) + hasard - fatigue - deja, G=G, O=O, c=c, interet=interet, M=M,
            P=d.popularite, N=N, parts=parts, poids=poids, fatigue=fatigue, deja_aime=deja, g_details=g_details,
            o_raisons=o_raisons, regles=regles_ok, age=age, renouvellement=hasard))
    notes.sort(key=lambda n: (-n.score, n.id))
    return notes


# --- Le « parce que » ------------------------------------------------------------------

def pourquoi(n: Note, index: Index, ctx: Contexte, maximum: int = 2,
             deja: dict[str, int] | None = None) -> list[dict]:
    """Au plus 2 raisons, les plus fortes, tirées des vrais chiffres du calcul (jamais inventées)."""
    deja = deja or {}
    raisons: list[tuple[float, str, str]] = []   # (force, code, phrase)
    gout_pts = n.poids["interet"] * n.c * n.G
    verbe = "Parce que vous avez regardé" if ctx.visiteur else "Parce que vous aimez"
    if n.id in ctx.aimes:
        raisons.append((1.0, "saved", "Dans vos modèles enregistrés"))
    elif gout_pts > 0.03 and n.g_details:
        d = index.docs[n.id]
        proche = max((a for a in ctx.aimes if a != n.id and a in index.docs),
                     key=lambda a: ressemblance(d, index.docs[a]), default=None)
        if proche and ressemblance(d, index.docs[proche]) >= 0.6 and proche in ctx.noms_aimes:
            raisons.append((gout_pts, "similar_saved",
                            f"Dans le style de « {ctx.noms_aimes[proche]} » que vous avez enregistré"))
        else:
            famille, valeur, _ = n.g_details[0]
            raisons.append((gout_pts, "taste_" + famille,
                            f"{verbe} {R.PHRASES_GOUT.get(famille, {}).get(valeur, valeur)}"))
    accueil_pts = n.poids["interet"] * (1 - n.c) * n.O
    if accueil_pts > 0.04 and n.o_raisons:
        code, phrase = n.o_raisons[0]
        meme_sujet = bool(raisons and phrase.split()[-1] == raisons[-1][2].split()[-1])  # « ... de fête » deux fois
        if not meme_sujet:
            raisons.append((accueil_pts, code, phrase))
    if n.parts["morpho"] > 0.03 and n.regles:
        raisons.append((n.parts["morpho"], "style_rule", n.regles[0]["phrase"]))
    if n.P >= 0.75:
        raisons.append((n.parts["popularite"] * 0.5, "popular", "Très apprécié en ce moment"))
    if n.age <= 14 and ctx.maintenant_jours:
        raisons.append((n.parts["nouveaute"] * 0.5, "new", "Nouveau dans le catalogue"))
    # Une phrase déjà montrée deux fois dans la page passe après les autres.
    raisons.sort(key=lambda x: (deja.get(x[2], 0) >= 2, -x[0]))
    return [{"code": code, "text": phrase, "text_en": None} for _, code, phrase in raisons[:maximum]]


# --- L'ordre du fil ----------------------------------------------------------------------

def composer(notes: list[Note], index: Index, ctx: Contexte) -> list[tuple[Note, bool]]:
    """Ordre complet du fil : [(note, est_une_découverte)].

    Les `FENETRE_MELANGE` meilleurs sont choisis un par un : note - lambda x ressemblance avec ceux déjà choisis ;
    une place sur `PLACE_DECOUVERTE` est une « découverte » (le meilleur modèle d'une catégorie pas encore montrée).
    Le reste suit dans l'ordre des notes.
    """
    fenetre = notes[:R.FENETRE_MELANGE]
    reste = notes[R.FENETRE_MELANGE:]
    restants = list(fenetre)
    fil: list[tuple[Note, bool]] = []
    montrees: list[Doc] = []
    cats_montrees: set[str] = set()
    gouts_forts = {x.g_details[0][1] for x in fenetre if x.g_details and x.g_details[0][0] == "categorie"}

    def categorie(d: Doc) -> str:
        v = d.valeurs("categorie")
        return v[0] if v else "dossier:" + d.categorie_nom

    while restants:
        place = len(fil) + 1
        choix, decouverte = None, False
        if place % R.PLACE_DECOUVERTE == 0:
            neufs = [r for r in restants if categorie(index.docs[r.id]) not in (cats_montrees | gouts_forts)]
            if neufs:
                # La fatigue fait tourner les découvertes : on ne repropose pas toujours la même.
                choix = max(neufs, key=lambda r: (0.5 * r.M + 0.25 * r.P + 0.25 * r.N - 3 * r.fatigue + r.renouvellement, r.id))
                decouverte = True
        if choix is None:
            def valeur(r: Note) -> float:
                d = index.docs[r.id]
                proche = max((ressemblance(d, x) for x in montrees), default=0.0)
                return r.score - R.LAMBDA_DIVERSITE * proche
            choix = max(restants, key=lambda r: (valeur(r), r.score, r.id))
        restants.remove(choix)
        d = index.docs[choix.id]
        montrees.append(d)
        cats_montrees.add(categorie(d))
        fil.append((choix, decouverte))
    return fil + [(n, False) for n in reste]


def slot_de(n: Note, decouverte: bool) -> str | None:
    if decouverte:
        return "decouverte"
    if n.interet > 0.05:
        return "perso"
    if n.age <= 14 and n.age > 0:
        return "nouveau"
    return None


def raisons_de_page(ordre: list[tuple[Note, bool]], index: Index, ctx: Contexte) -> list[tuple[Note, bool, list[dict]]]:
    """Ajoute le « parce que » à chaque élément d'une page, sans répéter trop la même phrase."""
    deja: dict[str, int] = {}
    sortie = []
    for n, decouverte in ordre:
        if decouverte:
            raisons = [{"code": "discovery", "text": "Pour découvrir autre chose", "text_en": None}] + \
                pourquoi(n, index, ctx, 1, deja)
        else:
            raisons = pourquoi(n, index, ctx, 2, deja)
        for r in raisons:
            deja[r["text"]] = deja.get(r["text"], 0) + 1
        sortie.append((n, decouverte, raisons))
    return sortie
