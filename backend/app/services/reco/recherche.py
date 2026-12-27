"""La recherche : comprendre le texte, trouver les modèles, proposer des mots et des pastilles.

Rien ici ne vient des recherches des autres : les mots proposés sortent du vocabulaire du catalogue
(fiches, noms, mots-clés) et de la liste relue `lexique_recherche.json`.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from datetime import date

from . import lexique, reglages as R, texte
from .index import Doc, Index
from .lexique import Element

FAMILLES_PASTILLES = ("rayon", "categorie", "occasion", "tissu", "couleur", "coupe", "longueur", "manches", "encolure", "detail")

# Poids d'un mot trouvé selon l'endroit où il se trouve.
POIDS_CHAMP = {"categorie": 1.0, "nom": 0.9, "tags": 0.8, "desc": 0.5}


@dataclass
class Resultat:
    pertinence: dict[str, float]                   # id -> pertinence 0..1
    elements: list[Element]
    approximatif: bool = False                     # tous les mots ne sont pas là (repli)
    corrections: dict[str, str] = field(default_factory=dict)   # mot tapé -> mot compris

    @property
    def ids(self) -> list[str]:
        return list(self.pertinence)


# --- Comprendre le texte -----------------------------------------------------------------

def _mots_connus_simples() -> dict[str, tuple]:
    return {k: v for k, v in lexique._phrases().items() if " " not in k}


def corriger(elements: list[Element]) -> tuple[list[Element], dict[str, str]]:
    """Un mot libre proche d'un mot connu (« dentele », « kabba ») devient ce mot connu."""
    connus = _mots_connus_simples()
    sortie, corr = [], {}
    for e in elements:
        if e.libre and len(e.texte) >= R.FAUTE_1_A_PARTIR_DE:
            meilleur = None
            for mot, attrs in connus.items():
                n = texte.fautes_permises(e.texte)
                dist = texte.distance(e.texte, mot, n) if n else 99
                if 0 < dist <= n and (meilleur is None or dist < meilleur[0]):
                    meilleur = (dist, mot, attrs)
            if meilleur:
                corr[e.texte] = meilleur[1]
                sortie.append(Element(meilleur[1], meilleur[2]))
                continue
        sortie.append(e)
    return sortie, corr


def _ids_prefixe(index: Index, prefixe: str) -> set[str]:
    i = bisect.bisect_left(index.vocabulaire, prefixe)
    ids: set[str] = set()
    while i < len(index.vocabulaire) and index.vocabulaire[i].startswith(prefixe):
        ids |= index.mots[index.vocabulaire[i]]
        i += 1
    return ids


def _score_mot(index: Index, mot: str, dernier: bool) -> tuple[dict[str, float], str | None]:
    """{id: poids} pour un mot libre ; et le mot compris si c'est une correction de faute."""
    ids = index.mots.get(mot)
    if ids:
        return _ponderer(index, ids, mot), None
    if dernier and len(mot) >= 3:   # le dernier mot est peut-être encore en cours de frappe
        ids = _ids_prefixe(index, mot)
        if ids:
            return _ponderer(index, ids, mot, prefixe=True), None
    n = texte.fautes_permises(mot)
    if n:
        meilleur = None
        for m in index.vocabulaire:
            if abs(len(m) - len(mot)) > n:
                continue
            dist = texte.distance(mot, m, n)
            if 0 < dist <= n and (meilleur is None or (dist, -len(index.mots[m])) < meilleur[0]):
                meilleur = ((dist, -len(index.mots[m])), m)
        if meilleur:
            return _ponderer(index, index.mots[meilleur[1]], meilleur[1], facteur=0.7), meilleur[1]
    return {}, None


def _ponderer(index: Index, ids: set[str], mot: str, prefixe: bool = False, facteur: float = 1.0) -> dict[str, float]:
    """Poids de chaque modèle selon le champ où le mot (ou un mot qui commence ainsi) apparaît."""
    sortie = {}
    for i in ids:
        d = index.docs[i]
        champs = []
        for nom, ens in (("categorie", d.mots_categorie), ("nom", d.mots_nom), ("tags", d.mots_tags), ("desc", d.mots_desc)):
            if (mot in ens) or (prefixe and any(m.startswith(mot) for m in ens)):
                champs.append(POIDS_CHAMP[nom])
        sortie[i] = facteur * (0.8 if prefixe else 1.0) * max(champs, default=0.4)
    return sortie


def _score_terme(index: Index, e: Element) -> dict[str, float]:
    """Modèles qui correspondent à un terme connu : par la fiche (1,0) ou par le texte (0,6 à 1,0)."""
    sortie: dict[str, float] = {}
    for famille, valeur in e.attributs:
        for i in index.ids_valeur(famille, valeur):
            sortie[i] = 1.0
    mots_e = e.texte.split()
    if mots_e:
        communs = set(index.mots.get(mots_e[0], set()))
        for m in mots_e[1:]:
            communs &= index.mots.get(m, set())
        for i in communs:
            d = index.docs[i]
            ps = [POIDS_CHAMP[nom] for nom, ens in (("categorie", d.mots_categorie), ("nom", d.mots_nom),
                                                     ("tags", d.mots_tags), ("desc", d.mots_desc))
                  if all(m in ens for m in mots_e)]
            sortie[i] = max(sortie.get(i, 0.0), 0.6 * max(ps, default=0.5))
    return sortie


def chercher(index: Index, requete: str, genre: str | None = None) -> Resultat:
    """Modèles correspondant au texte, avec leur pertinence (0 à 1). Tous les mots doivent être trouvés ;
    si rien ne sort (2 mots ou plus), on accepte les modèles où il en manque UN, classés plus bas."""
    elements = lexique.comprendre(requete)
    elements, corr = corriger(elements)
    if not elements:
        return Resultat({}, [])
    morceaux: list[dict[str, float]] = []
    for k, e in enumerate(elements):
        if e.libre:
            scores, compris = _score_mot(index, e.texte, dernier=(k == len(elements) - 1))
            if compris:
                corr[e.texte] = compris
        else:
            scores = _score_terme(index, e)
        morceaux.append(scores)

    def autorise(i: str) -> bool:
        d = index.docs[i]
        return genre not in ("female", "male") or d.genre in (genre, "unisex")

    communs = set.intersection(*[set(m) for m in morceaux]) if morceaux else set()
    approximatif = False
    if not communs and len(morceaux) >= 2:
        compte: dict[str, int] = {}
        for m in morceaux:
            for i in m:
                compte[i] = compte.get(i, 0) + 1
        communs = {i for i, n in compte.items() if n >= len(morceaux) - 1}
        approximatif = bool(communs)
    pertinence = {}
    for i in communs:
        if not autorise(i):
            continue
        total = sum(m.get(i, 0.0) for m in morceaux) / len(morceaux)
        pertinence[i] = total * (0.8 if approximatif else 1.0)
    return Resultat(dict(sorted(pertinence.items(), key=lambda kv: (-kv[1], kv[0]))), elements, approximatif, corr)


# --- Pastilles ------------------------------------------------------------------------------

def cle_pastille(famille: str, valeur: str) -> str:
    return f"{famille}:{valeur}"


def etiquette(index: Index, famille: str, valeur: str) -> str:
    if famille == "rayon":
        return index.rayons.get(valeur, valeur)
    return lexique.label(famille, valeur)


def lire_pastilles(cles: list[str], index: Index) -> dict[str, set[str]]:
    """'occasion:fete,tissu:lace' -> {'occasion': {'fete'}, 'tissu': {'lace'}} (clés inconnues ignorées).

    La famille `rayon` désigne une catégorie du catalogue : `rayon:<id de la catégorie>`.
    """
    sortie: dict[str, set[str]] = {}
    for c in cles:
        famille, _, valeur = c.partition(":")
        if famille == "rayon":
            valide = valeur in index.rayons
        else:
            valide = famille in FAMILLES_PASTILLES and valeur in lexique.familles().get(famille, {}).get("valeurs", {})
        if valide:
            sortie.setdefault(famille, set()).add(valeur)
    return sortie


def appliquer(index: Index, ids: list[str] | set[str], actives: dict[str, set[str]]) -> list[str]:
    """OU dans une famille, ET entre familles. Un modèle sans fiche n'a pas la valeur demandée."""
    restants = list(ids)
    for famille, valeurs in actives.items():
        ok: set[str] = set()
        for v in valeurs:
            ok |= index.ids_valeur(famille, v)
        restants = [i for i in restants if i in ok]
    return restants


def pastilles(index: Index, res: Resultat, actives: dict[str, set[str]]) -> tuple[list[dict], list[str]]:
    """(pastilles à afficher, ids filtrés par les pastilles actives)."""
    base = res.ids
    courant = appliquer(index, base, actives)
    n_courant = len(courant)
    impliquees = {(f, v) for e in res.elements for f, v in e.attributs}
    liste: list[dict] = []
    # Actives d'abord, toujours affichées.
    for famille, valeurs in actives.items():
        for v in sorted(valeurs):
            liste.append({"key": cle_pastille(famille, v), "family": famille, "label": etiquette(index, famille, v),
                          "count": n_courant, "active": True})
    # Candidates : valeurs présentes dans les résultats de la recherche.
    par_famille: dict[str, list[dict]] = {}
    for famille in FAMILLES_PASTILLES:
        presentes: dict[str, int] = {}
        for i in base:
            for v in index.docs[i].valeurs(famille):
                presentes[v] = presentes.get(v, 0) + 1
        for v, _ in sorted(presentes.items(), key=lambda kv: (-kv[1], kv[0])):
            if (famille, v) in impliquees or v in actives.get(famille, set()):
                continue
            avec = {f: set(vs) for f, vs in actives.items()}
            avec.setdefault(famille, set()).add(v)
            apres = len(appliquer(index, base, avec))
            if apres == 0 or apres == n_courant:
                continue   # ni page vide, ni pastille qui ne change rien
            par_famille.setdefault(famille, []).append(
                {"key": cle_pastille(famille, v), "family": famille, "label": etiquette(index, famille, v),
                 "count": apres, "active": False})
        if famille in par_famille:
            par_famille[famille].sort(key=lambda p: (-p["count"], p["label"]))
            par_famille[famille] = par_famille[famille][:R.PASTILLES_PAR_FAMILLE]
    # Tour de rôle entre les familles (la famille qui offre le plus gros choix passe en premier).
    ordre = sorted(par_famille, key=lambda f: -par_famille[f][0]["count"])
    rang = 0
    while len(liste) < R.PASTILLES_MAX and any(rang < len(par_famille[f]) for f in ordre):
        for f in ordre:
            if rang < len(par_famille[f]) and len(liste) < R.PASTILLES_MAX:
                liste.append(par_famille[f][rang])
        rang += 1
    return liste, courant


# --- Suggestions et idées --------------------------------------------------------------------

def _nom_famille_kind(famille: str) -> str:
    return {"categorie": "categorie", "occasion": "occasion", "tissu": "tissu", "couleur": "couleur", "coupe": "coupe",
            "longueur": "longueur", "manches": "manches", "encolure": "encolure", "detail": "mot"}.get(famille, "mot")


def _candidats_termes(index: Index) -> list[tuple[str, str, str, tuple[str, ...]]]:
    """[(texte affiché, kind, clé de comparaison, mots de comparaison)] : tout ce qu'on peut proposer."""
    sortie = []
    vus: set[str] = set()
    for famille, f in lexique.familles().items():
        for valeur, v in f["valeurs"].items():
            for brut in [v["label"], *v.get("mots", [])]:
                cle = texte.cle(brut)
                if not cle or cle in vus:
                    continue
                vus.add(cle)
                affiche = brut if brut == v["label"] else brut[:1].upper() + brut[1:]
                sortie.append((affiche, _nom_famille_kind(famille), cle, tuple(cle.split())))
    noms_cat = {d.categorie_nom for d in index.docs.values()}
    for nom in sorted(noms_cat):
        cle = texte.cle(nom)
        if cle and cle not in vus:
            vus.add(cle)
            sortie.append((nom[:1].upper() + nom[1:].lower(), "categorie", cle, tuple(cle.split())))
    tags = {m for d in index.docs.values() for m in d.mots_tags}
    for m in sorted(tags):
        if m not in vus and len(m) >= 3:
            vus.add(m)
            sortie.append((m[:1].upper() + m[1:], "mot", m, (m,)))
    return sortie


def suggerer(index: Index, requete: str, recents: list[str], genre: str | None, limite: int) -> list[dict]:
    q = requete.strip()[:R.LONGUEUR_Q_MAX]
    jetons = texte.mots_norm(q)
    if not jetons:
        return []
    entete_jetons, dernier = jetons[:-1], jetons[-1]
    # Le début tapé, tel que la personne l'a écrit (accents compris).
    brut = q.rstrip()
    debut_affiche = brut[: len(brut) - len(brut.split()[-1])].strip() if len(brut.split()) > 1 else ""
    sortie: list[dict] = []
    deja: set[str] = set()

    def ajouter(texte_final: str, kind: str, recent: bool = False, compte: int | None = None) -> None:
        cle = texte.cle(texte_final)
        if cle in deja:
            return
        if compte is None:
            compte = len(chercher(index, texte_final, genre).pertinence)
        if compte <= 0:
            return
        deja.add(cle)
        sortie.append({"text": texte_final, "kind": kind, "count": compte, "recent": recent})

    # 1) Recherches récentes de la personne qui commencent comme le texte tapé (2 au plus).
    n_recents = 0
    for r in recents:
        if n_recents >= 2:
            break
        if texte.cle(r).startswith(" ".join(jetons)):
            avant = len(sortie)
            ajouter(r, "recent", True)
            n_recents += len(sortie) - avant
    # 2) Mots du vocabulaire qui commencent comme le dernier mot tapé.
    termes = _candidats_termes(index)
    exacts, prefixes, fautes = [], [], []
    for affiche, kind, cle, mots_t in termes:
        # Après un premier mot déjà tapé (« robe r »), on ne propose pas un terme qui répète ce mot
        # (« robe Robe ») ni dont seul le 2e mot commence par la lettre tapée (« robe Col rond »).
        if entete_jetons and (set(mots_t) & set(entete_jetons) or (len(mots_t) > 1 and not mots_t[0].startswith(dernier) and cle != dernier)):
            continue
        if cle == dernier or (len(mots_t) > 1 and cle == " ".join(jetons[-len(mots_t):])):
            exacts.append((affiche, kind, cle))
        elif any(m.startswith(dernier) for m in mots_t) or cle.startswith(dernier):
            prefixes.append((affiche, kind, cle))
        elif len(dernier) >= R.FAUTE_1_A_PARTIR_DE and any(texte.proche(dernier, m) for m in mots_t):
            fautes.append((affiche, kind, cle))
    candidats: list[tuple[int, str, str]] = []
    for groupe, rang in ((exacts, 0), (prefixes, 1), (fautes, 2)):
        for affiche, kind, cle in groupe:
            complet = (debut_affiche + " " + affiche[:1].lower() + affiche[1:]).strip() if debut_affiche else affiche
            n = len(chercher(index, complet, genre).pertinence)
            if n > 0:
                candidats.append((rang * 100000 - n, complet, kind))
    candidats.sort()
    for _, complet, kind in candidats[: max(limite * 2, 12)]:
        if len(sortie) >= limite:
            break
        ajouter(complet, kind)
    # 3) Combinaisons : le meilleur terme + ses meilleures pastilles (« Kaba mariage »).
    if len(jetons) == 1 and candidats and len(sortie) < limite:
        meilleur = candidats[0][1]
        res = chercher(index, meilleur, genre)
        liste, _ = pastilles(index, res, {})
        for p in liste[:2]:
            if len(sortie) >= limite:
                break
            ajouter(f"{meilleur} {p['label'].lower()}", "combinaison")
    return sortie[:limite]


def idees(index: Index, genre: str | None, aujourdhui: date | None = None) -> list[dict]:
    """Mots proposés avant de taper : liste relue, sans modèle publié = sautés ; tourne chaque jour."""
    aujourdhui = aujourdhui or date.today()
    liste = list(lexique.charger().get("idees", []))
    candidats = []
    for mot in liste:
        res = chercher(index, mot, genre)
        if res.pertinence:
            kind = "mot"
            for e in res.elements:
                if e.attributs:
                    kind = _nom_famille_kind(e.attributs[0][0])
            candidats.append({"text": mot[:1].upper() + mot[1:], "kind": kind, "count": len(res.pertinence)})
    if len(candidats) > R.IDEES_NB:
        # On garde les 3 premiers (les plus importants) et on fait tourner les autres chaque jour.
        tete, reste = candidats[:3], candidats[3:]
        d = aujourdhui.toordinal() % len(reste)
        tourne = reste[d:] + reste[:d]
        candidats = tete + tourne
    return candidats[: R.IDEES_NB]
