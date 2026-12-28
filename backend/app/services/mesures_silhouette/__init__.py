"""
Methode « le corps qui tient dans la silhouette » (24/12/2026).

Photos (face + profil, dos facultatif) -> silhouettes du corps ENTIER (lecture.py) -> parmi 1 000 mannequins 3D du meme
sexe ramenes a la taille et au poids de la personne, moyenne de ceux qui tiennent dans la silhouette (estimation.py).

Methode par defaut depuis le 25/12/2026. Lue seulement si le reglage `mesures_v4` n'est pas « off » ET si `mesures_methode` vaut « silhouette »
(voir services/chaine_v4.py). Rien ici n'est importe sinon.

EDITION HUAWEI : tous les reglages (marges, choix par mesure, fusion) viennent de CORPS VIRTUELS habilles par calcul
(scripts/calibrer_fusion.py). Aucun chiffre ne vient d'une personne. Les marges valent donc pour des corps virtuels ; la precision
sur de vraies personnes n'est pas publiee.
"""
