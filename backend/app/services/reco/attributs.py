"""La fiche d'un modèle, rangée par familles : ce que le fil et la recherche savent de lui.

Trois sources, de la plus sûre à la moins sûre :
1. `garment_model_attributes` (corrigée par l'équipe, ou rangée à partir de la vision) ;
2. la proposition de la vision (`GarmentModel.ai_suggestion["fiche"]`) quand elle existe et n'est pas refusée ;
3. à défaut, le NOM de la catégorie du catalogue (« Kaba », « Robe de soirée ») : très pauvre, juste le type.

Un modèle sans fiche reste visible partout : il est simplement noté sur sa popularité et sa nouveauté,
et trouvé par son nom, sa description et sa catégorie.
"""

from __future__ import annotations

from . import lexique, texte

INCONNU = {None, "", "unknown", "not_applicable", "other", "none_visible"}

# colonne de la table -> famille
COLONNES_VERS_FAMILLES = {
    "category_seen": "categorie", "silhouette": "coupe", "length": "longueur", "waist": "taille",
    "neckline": "encolure", "sleeves": "manches", "sleeve_style": "manches_style", "fabric": "tissu",
}
# clé de la fiche de vision -> famille
FICHE_VERS_FAMILLES = {
    "category": "categorie", "silhouette": "coupe", "length": "longueur", "waist": "taille",
    "neckline": "encolure", "sleeves": "manches", "sleeve_style": "manches_style", "fabric": "tissu",
}
FAMILLES_RANGEES = ("categorie", "occasion", "coupe", "tissu", "couleur", "longueur", "manches", "encolure",
                    "detail", "taille", "manches_style")
# Détails retenus comme mots-clés de recherche (les autres de la fiche n'aident pas à chercher).
DETAILS_UTILES = {"embroidery", "ruffles", "side_slit", "pleats", "yoke"}


def _liste(valeur) -> list[str]:
    if isinstance(valeur, (list, tuple)):
        return [v for v in valeur if isinstance(v, str) and v not in INCONNU]
    if valeur is None or (isinstance(valeur, str) and valeur in INCONNU):
        return []
    return [valeur]


def _ranger(brut: dict) -> dict[str, list[str]]:
    """Dictionnaire {famille: [valeurs]} ; tout ce qui est inconnu est retiré."""
    a: dict[str, list[str]] = {}
    for famille, valeur in brut.items():
        vals = _liste(valeur)
        if famille == "occasion":
            vals = [lexique.alias_occasion(v) for v in vals]
        if vals:
            a[famille] = list(dict.fromkeys(vals))
    # Manches bouffantes ou à volants : aussi un détail cherchable.
    detail = list(a.get("detail", []))
    if "puffed" in a.get("manches_style", []):
        detail.append("puffed")
    if "ruffled" in a.get("manches_style", []) and "ruffles" not in detail:
        detail.append("ruffles")
    if detail:
        a["detail"] = [d for d in dict.fromkeys(detail) if d in DETAILS_UTILES or d == "puffed"]
        if not a["detail"]:
            del a["detail"]
    return a


def depuis_ligne(ligne) -> dict[str, list[str]]:
    brut: dict = {famille: getattr(ligne, col) for col, famille in COLONNES_VERS_FAMILLES.items()}
    brut["couleur"] = ligne.colors or []
    brut["occasion"] = ligne.occasions or []
    brut["detail"] = ligne.details or []
    return _ranger(brut)


def depuis_fiche(fiche: dict, occasion: str | None = None) -> dict[str, list[str]]:
    brut: dict = {famille: fiche.get(cle) for cle, famille in FICHE_VERS_FAMILLES.items()}
    brut["couleur"] = fiche.get("colors") or []
    brut["occasion"] = [occasion] if occasion else []
    brut["detail"] = [d for d in (fiche.get("construction_details") or []) if d in DETAILS_UTILES]
    return _ranger(brut)


def depuis_dossier(nom_categorie: str) -> dict[str, list[str]]:
    dossiers = {k: v for k, v in lexique.charger().get("dossiers", {}).items() if not k.startswith("_")}
    return _ranger(dossiers.get(" ".join(texte.mots(nom_categorie)), {}))


def attributs_du_modele(modele, nom_categorie: str, ligne=None) -> tuple[dict[str, list[str]], str]:
    """(attributs, source) ; source = admin | vision | dossier | aucune."""
    if ligne is not None:
        a = depuis_ligne(ligne)
        if a:
            return a, ligne.source
    sugg = getattr(modele, "ai_suggestion", None)
    statut = getattr(modele, "ai_status", None)
    if isinstance(sugg, dict) and isinstance(sugg.get("fiche"), dict) and statut != "rejected":
        a = depuis_fiche(sugg["fiche"], sugg.get("occasion"))
        if a:
            return a, "vision"
    a = depuis_dossier(nom_categorie)
    return a, ("dossier" if a else "aucune")
