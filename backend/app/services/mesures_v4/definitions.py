"""
Les mesures du tailleur (liste convenue le 30/10/2026, définitions révisées le
21/11/2026), et la façon dont le pipeline v4 obtient chacune.

Les définitions suivent le métier (couture, modélisme) et, pour les repères, l'ISO 8559-1 et
ANSUR II : voir Marketing/recherche/mesures_couture/comparaison_definitions.md. Révision du
21/11/2026 : hauteur de poitrine depuis le point d'épaule côté cou ; « taille devant / dos »
devenues deux LONGUEURS (longueur_devant, longueur_dos) ; « longueur d'épaule » = une épaule,
l'ancienne mesure pointe à pointe devient largeur_epaules ; carrure à mi-hauteur d'emmanchure ;
genou = milieu de la rotule ; manche bras plié.

Méthodes :
  prod        sortie de la production telle quelle (modèles + corrections v3)
  ansur       régression Ridge entraînée sur ANSUR II comme la prod (train_v3)
  geometrie   lue sur les repères MediaPipe et les silhouettes, sans modèle
  dos         demande la photo de dos
  a_venir     pas de méthode fiable aujourd'hui (lot C : modèle synthétique)

Statuts de validation :
  valide      mesurée contre le ruban
  a_calibrer  méthode en place, jamais confrontée au ruban du tailleur
  experimental méthode fragile (zone poitrine, vêtement), à confirmer d'abord
                sur corps synthétiques
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Mesure:
    cle: str
    libelle: str
    definition: str
    methode: str
    statut: str
    sexes: tuple[str, ...] = ("male", "female")


MESURES: tuple[Mesure, ...] = (
    # --- Tours -------------------------------------------------------------
    Mesure("tour_poitrine", "Tour de poitrine", "horizontal, au plus fort (sur les pointes chez la femme)",
           "prod", "valide"),
    Mesure("tour_cou", "Tour de cou", "à la base du cou", "ansur", "a_calibrer"),
    Mesure("tour_taille", "Tour de taille", "au creux, le plus fin du buste", "prod", "valide"),
    Mesure("longueur_devant", "Longueur devant (taille devant)",
           "du creux du cou à la taille, par le milieu du devant (ISO : front neck point to waist)",
           "geometrie", "experimental"),
    Mesure("longueur_dos", "Longueur dos (taille dos)",
           "de la bosse de la nuque (C7) à la taille, le long de la colonne (ISO : back neck point to waist)",
           "geometrie", "experimental"),
    Mesure("tour_bassin", "Tour de bassin", "au plus fort des fesses", "prod", "valide"),
    Mesure("tour_cuisse", "Tour de mi-cuisse", "à mi-chemin entre l'entrejambe et le genou (ISO : mid-thigh girth)",
           "geometrie", "a_calibrer"),
    Mesure("tour_cheville", "Passage du pied", "boucle talon + cou-de-pied (ANSUR : heel-ankle circumference), pas le tour de cheville minimal", "ansur", "a_calibrer"),
    Mesure("tour_biceps", "Tour de biceps", "bras plié à 90°, poing serré, au plus fort (ANSUR : biceps circumference, flexed)", "prod", "valide"),
    Mesure("tour_poignet", "Tour de poignet", "sur l'os", "prod", "valide"),
    Mesure("tour_dessus_poitrine", "Tour de dessus de poitrine", "horizontal, juste sous les aisselles",
           "geometrie", "experimental", ("female",)),
    Mesure("tour_dessous_poitrine", "Tour de dessous de poitrine", "sous les seins", "geometrie",
           "experimental", ("female",)),
    # --- Largeurs ------------------------------------------------------------
    Mesure("carrure_devant", "Carrure devant",
           "d'une emmanchure à l'autre, par devant, à mi-hauteur entre le haut de l'épaule et le dessous de bras",
           "prod", "a_calibrer"),
    Mesure("carrure_dos", "Carrure dos",
           "d'une emmanchure à l'autre, dans le dos, à mi-hauteur entre le haut de l'épaule et le dessous de bras",
           "dos", "a_calibrer", ("female",)),
    Mesure("ecart_poitrine", "Écart de poitrine", "écart entre les seins (pointe à pointe)", "a_venir",
           "experimental", ("female",)),
    # --- Longueurs -----------------------------------------------------------
    Mesure("largeur_epaules", "Largeur d'épaules",
           "pointe d'épaule à pointe d'épaule, par le dos (ISO : across back shoulder width, through the back neck point)",
           "geometrie", "a_calibrer"),
    Mesure("longueur_epaule", "Longueur d'épaule",
           "du point d'épaule côté cou à la pointe d'épaule, UNE épaule (ISO : shoulder length)",
           "geometrie", "a_calibrer"),
    Mesure("longueur_manche", "Longueur de manche",
           "pointe d'épaule → os du poignet, bras plié, ruban par le coude", "prod", "valide"),
    Mesure("longueur_pantalon", "Longueur de pantalon", "sur le côté, taille → cheville", "geometrie",
           "a_calibrer"),
    Mesure("longueur_haut", "Longueur du haut", "haut de l'épaule près du cou, par devant → arrêt choisi",
           "geometrie", "a_calibrer", ("male",)),
    Mesure("longueur_jupe", "Longueur de jupe", "bassin → arrêt choisi", "geometrie", "a_calibrer",
           ("female",)),
    # --- Hauteurs ------------------------------------------------------------
    Mesure("hauteur_poitrine", "Hauteur de poitrine",
           "point d'épaule côté cou → pointe de poitrine (ISO : side neck point to bust point)",
           "geometrie", "experimental"),
    Mesure("hauteur_bassin", "Hauteur de bassin", "taille → bassin", "geometrie", "a_calibrer"),
    Mesure("hauteur_cuisse", "Hauteur de cuisse", "niveau du tour de cuisse → genou", "geometrie",
           "a_calibrer"),
    Mesure("hauteur_genou", "Hauteur de genou", "taille → milieu de la rotule, sur le côté", "geometrie", "a_calibrer", ("male",)),
    Mesure("hauteur_braguette", "Hauteur de braguette", "ruban devant, taille → entrejambe (ISO : front crotch length)", "geometrie",
           "a_calibrer"),
    Mesure("hauteur_dessus_poitrine", "Hauteur dessus de poitrine", "pointe → ligne du dessus de poitrine",
           "geometrie", "experimental", ("female",)),
    Mesure("hauteur_dessous_poitrine", "Hauteur dessous de poitrine", "pointe → ligne du dessous de poitrine",
           "geometrie", "experimental", ("female",)),
    Mesure("hauteur_fessier", "Hauteur fessier", "taille → pli sous les fesses", "geometrie", "experimental",
           ("female",)),
)

PAR_CLE = {m.cle: m for m in MESURES}

# Arrêts proposés pour les longueurs « jusqu'à l'arrêt choisi » (haut, jupe).
ARRETS = ("taille", "bassin", "mi_cuisse", "genou", "mi_mollet", "cheville")


def mesures_du_sexe(sexe: str) -> list[Mesure]:
    s = "female" if (sexe or "").lower().startswith(("f", "w")) else "male"
    return [m for m in MESURES if s in m.sexes]
