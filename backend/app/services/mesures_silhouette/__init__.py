"""
Methode « le corps qui tient dans la silhouette » (24/12/2026).

Photos (face + profil, dos facultatif) -> silhouettes du corps ENTIER (lecture.py) -> parmi 1 000 mannequins 3D du meme
sexe ramenes a la taille et au poids de la personne, moyenne de ceux qui tiennent dans la silhouette (estimation.py).

Methode par defaut depuis le 25/12/2026. Lue seulement si le reglage `mesures_v4` n'est pas « off » ET si `mesures_methode` vaut « silhouette »
(voir services/chaine_v4.py). Rien ici n'est importe sinon.

LIMITES : reglee sur un petit groupe de volontaires ; les reglages de tenue « fitted » et « loose » n'ont ete essayes que
sur des mannequins habilles par calcul ; les marges sont celles de ce petit groupe.
"""
