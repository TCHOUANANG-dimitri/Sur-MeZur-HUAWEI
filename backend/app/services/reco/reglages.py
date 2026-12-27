"""Tous les réglages de la recommandation, au même endroit, lisibles et commentés.

STATUT : PROVISOIRE. Ces chiffres sont des choix raisonnés de départ, pas des
mesures (voir RAPPORTS/M4_reco_explication.md, § 11). On les ajuste avec les
premiers utilisateurs. Les règles de style (morphologie -> coupe) sont dans
`regles_style_provisoires.json` et attendent l'avis d'une styliste ; les mots
de la recherche sont dans `lexique_recherche.json`.

Aucun autre fichier ne contient de « nombre magique » de la recommandation.
"""

from __future__ import annotations

# --- Les gestes : points, demi-vie (jours) ---------------------------------------
# Un geste vaut `points`, puis perd la moitié de sa valeur tous les `demi_vie` jours.
SIGNAUX: dict[str, tuple[float, float]] = {
    "commande": (8.0, 180.0),        # (pas encore branché : les commandes ne portent pas de modèle du catalogue)
    "envoi_tailleur": (5.0, 120.0),  # « Faire coudre ce modèle »
    "like": (4.0, 90.0),             # enregistrer
    "partage": (3.0, 60.0),
    "recherche": (2.0, 7.0),         # besoin du moment
    "pastille": (1.5, 7.0),          # affiner une recherche : un mot en plus qui précise le besoin
    "fiche": (1.0, 21.0),            # fiche ouverte
    "vue": (0.8, 14.0),              # carte regardée au défilement (points au maximum)
    "pas_pour_moi": (-4.0, 90.0),    # « moins de modèles comme celui-ci »
}
# Correspondance avec les types de l'API (contrat de FIL_ET_RECHERCHE.md).
TYPE_API_VERS_INTERNE = {
    "view": "vue", "open": "fiche", "share": "partage", "sew": "envoi_tailleur",
    "search": "recherche", "chip": "pastille", "less": "pas_pour_moi",
}

VUE_MIN_MS = 1500        # en dessous : on a seulement fait défiler, aucun point
VUE_PLEINE_MS = 8000     # au-dessus : points au maximum
VUE_MAX_MS = 60_000      # borne acceptée à l'envoi

# Familles qui portent le goût, et leur importance (somme = 1).
FAMILLES_GOUT: dict[str, float] = {
    "categorie": 0.30, "occasion": 0.20, "coupe": 0.15, "tissu": 0.15, "couleur": 0.12, "longueur": 0.08,
}
K_PRUDENCE = 4.0         # plus il est grand, plus il faut de preuves pour croire à un goût
K_CONFIANCE = 10.0       # confiance = preuves / (preuves + K_CONFIANCE)

# --- La note finale ----------------------------------------------------------------
POIDS = {"interet": 0.55, "morpho": 0.25, "popularite": 0.10, "nouveaute": 0.10}
TRANSFERT_MORPHO = 0.10  # quand la confiance monte de 0 à 1, jusqu'à 0,10 passe de « morpho » à « intérêt »
FATIGUE_PAR_VUE = 0.03   # un modèle montré sans réaction perd ce montant par vue récente...
FATIGUE_MAX = 0.15       # ... jusqu'à ce plafond
DEMI_VIE_FATIGUE = 3.0   # jours
MALUS_DEJA_ENREGISTRE = 0.25
DEMI_VIE_NOUVEAUTE = 30.0
LISSAGE_POPULARITE = 50.0  # le « +50 » qui empêche un modèle vu 2 fois et aimé 1 fois de passer devant tous

# --- Le mélange --------------------------------------------------------------------
LAMBDA_DIVERSITE = 0.20  # 0 = aucun mélange, 1 = que de la variété
PLACE_DECOUVERTE = 5     # une place sur 5 (5, 10, 15...)
FENETRE_MELANGE = 150    # le mélange de variété porte sur les 150 meilleurs ; au-delà, ordre des notes
RENOUVELLEMENT = 0.05    # petite part de hasard (graine du fil) : le fil change d'une visite à l'autre
POIDS_SIMILITUDE = {"categorie": 0.4, "coupe": 0.2, "tissu": 0.15, "couleur": 0.15, "occasion": 0.1}

# --- Visiteurs (aucune donnée gardée : le téléphone renvoie sa petite liste) -----------
HINT_MAX_MODELES = 20
HINT_MAX_TERMES = 5
HINT_POINTS_MODELE = "fiche"      # un modèle vu récemment compte comme une fiche ouverte
HINT_JOURS_MODELE = 0.0           # « aujourd'hui »

# --- Recherche -----------------------------------------------------------------------
PASTILLES_MAX = 12
PASTILLES_PAR_FAMILLE = 4
SUGGESTIONS_MAX = 10
LONGUEUR_Q_MAX = 60
FAUTE_1_A_PARTIR_DE = 4   # lettres : une faute tolérée
FAUTE_2_A_PARTIR_DE = 9   # lettres : deux fautes tolérées
POIDS_PERTINENCE = 0.6    # recherche : 60 % pertinence du texte, 40 % goût et nouveauté
IDEES_NB = 8

# --- Fil, pages, curseur ---------------------------------------------------------------
LIMITE_DEFAUT, LIMITE_MAX = 20, 40
SIMILAIRES_MAX = 100
VALIDITE_CURSEUR_H = 24
CACHE_ORDRE_SECONDES = 300   # l'ordre calculé d'un fil est gardé 5 min en mémoire (pages suivantes rapides)
CACHE_INDEX_SECONDES = 60    # le catalogue en mémoire est relu au plus toutes les minutes

# --- Vie privée : durées de conservation ------------------------------------------------
CONSERVATION_JOURS = {"geste": 365, "vue": 90, "recherche_texte": 90}
EVENEMENTS_PAR_LOT_MAX = 50

# Valeurs fermées de l'accueil.
ACCUEIL_OCCASIONS = ("ceremonie", "fete", "soiree", "bureau", "quotidien", "vendredi")
ACCUEIL_AISANCE = ("pres", "aise", "ample")
ACCUEIL_TISSUS = ("wax_print", "bazin", "lace", "satin", "plain_cotton")
AISANCE_VERS_COUPE = {"pres": {"fitted"}, "aise": {"straight", "a_line"}, "ample": {"loose", "flared", "tiered"}}
# Poids des trois questions de l'accueil (somme = 1).
POIDS_ACCUEIL = {"occasion": 0.5, "aisance": 0.25, "tissu": 0.25}

# Décision de l'utilisateur (17/12/2026) : le fil est personnel par défaut. Les gestes (vues, recherches, « j'aime »)
# sont gardés tant que la personne n'a pas refusé ; un refus les efface et arrête la collecte.
GESTES_PAR_DEFAUT = True
# Les mesures du corps, bien plus sensibles, ne servent au fil qu'après un oui explicite.
MESURES_PAR_DEFAUT = False

# Phrases du « parce que » (choix de la valeur, au pluriel naturel).
PHRASES_GOUT = {
    "categorie": {"kaba": "les kabas", "boubou": "les boubous", "agbada": "les agbadas", "dress": "les robes",
                  "skirt": "les jupes", "shirt": "les chemises", "kaftan_tunic": "les tuniques",
                  "trousers": "les pantalons", "top": "les hauts"},
    "occasion": {"ceremonie": "les tenues de cérémonie", "fete": "les tenues de fête", "soiree": "les tenues de soirée",
                 "bureau": "les tenues de bureau", "quotidien": "les tenues de tous les jours",
                 "vendredi": "les tenues du vendredi"},
    "tissu": {"wax_print": "le pagne (wax)", "bazin": "le bazin", "lace": "la dentelle", "satin": "le satin",
              "plain_cotton": "le coton uni", "sequins": "les tissus pailletés", "denim": "le jean", "knit": "la maille"},
    "coupe": {"flared": "les coupes évasées", "a_line": "les coupes trapèze", "straight": "les coupes droites",
              "fitted": "les coupes ajustées", "loose": "les coupes amples", "tiered": "les modèles à étages"},
    "couleur": {"blue": "le bleu", "red": "le rouge", "green": "le vert", "white": "le blanc", "black": "le noir",
                "purple": "le violet", "gold": "le doré", "orange": "l'orange", "yellow": "le jaune", "pink": "le rose",
                "brown": "le marron", "beige": "le beige", "cream": "le crème", "burgundy": "le bordeaux",
                "navy": "le bleu marine", "grey": "le gris", "silver": "l'argenté", "multicolor": "le multicolore"},
    "longueur": {"floor": "les longueurs jusqu'au sol", "ankle": "les longueurs cheville", "knee": "les longueurs genou",
                 "midi": "les longueurs mi-mollet", "hip": "les hauts courts", "thigh": "les longueurs mi-cuisse"},
}
