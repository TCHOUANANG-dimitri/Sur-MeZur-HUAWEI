# Sur-MeZur, édition Huawei

**De deux photos au vêtement africain sur mesure.** Application pour les tailleurs et leurs clients au Cameroun,
avec un réseau de neurones entraîné et exécuté avec **Huawei MindSpore**.

*In short: the client takes two photos and gives height, weight and sex. The application returns 27 body measurements for a
woman or 21 for a man, each with the margin of the calculation, and the tailor gets a sewing pattern at the client's size. Small neural networks
trained with Huawei MindSpore read the silhouette and state their own uncertainty; a Bayesian fusion, also computed with MindSpore,
combines them with two other estimates. All settings and results in this repository come from virtual bodies only.*

## Ce que fait l'application

| Pour | Fonctions |
|---|---|
| Le client | mesures à partir de deux photos, catalogue de modèles africains, recherche, commande auprès d'un tailleur |
| Le tailleur | carnet de clients, mesures par photo ou au mètre, invitation à distance, commandes, patrons à la taille du client |
| L'équipe | catalogue, utilisateurs, réglages, statistiques, sécurité |

L'application est en français et en anglais.

## La place de Huawei MindSpore

L'application découpe la silhouette sur les deux photos et se sert de la taille connue comme échelle. Trois calculs donnent ensuite
chacun une valeur **et** une incertitude pour chaque mesure :

1. **la taille et le poids** seuls, le point de départ ;
2. **les corps virtuels** qui tiennent dans la silhouette ;
3. **le réseau MindSpore**, qui lit la silhouette et annonce lui-même de combien il peut se tromper.

La **fusion bayésienne**, calculée elle aussi avec MindSpore, les réunit : le calcul le plus sûr pèse le plus. Aucun ne pèse plus de
60 %, et l'erreur que les trois font ensemble est ajoutée à la marge. Le résultat est une valeur avec la **marge du calcul**.

| Fichier | Rôle |
|---|---|
| `backend/scripts/entrainer_reseau_mindspore.py` | entraîne six petits réseaux par sexe, sur un ordinateur sans carte graphique |
| `backend/scripts/calibrer_fusion.py` | règle la fusion et la contrôle, sur des corps virtuels gardés à part |
| `backend/ml/donnees_mannequins/` | environ 1 000 corps virtuels par sexe : contours, taille, poids, repères |
| `backend/app/services/mesures_silhouette/moteur_mindspore.py` | exécute les réseaux et la fusion avec MindSpore, dans un programme à part |
| `backend/app/services/mesures_silhouette/fusion.py` | la fusion expliquée ; le même calcul en NumPy sert de contrôle |
| `backend/tests/test_reseau_mindspore.py` | vérifie que les deux calculs donnent les mêmes mesures |

Sans MindSpore, ou s'il tombe en panne, la méthode des corps virtuels répond seule et la mesure réussit quand même.

**Résultats, sur des corps virtuels seulement.** 125 corps de femmes et 124 corps d'hommes que ni le réseau ni le réglage n'avaient vus, habillés par calcul avec les
défauts de lecture d'une vraie photo. Erreur moyenne en cm :

| Deux photos | Taille + poids seuls | Méthode « silhouette » | Réseau seul | Ancien mélange à 25 % | **Fusion** |
|---|---|---|---|---|---|
| Femmes, 27 mesures | 2,02 | 1,97 | 1,82 | 1,90 | **1,85** |
| Hommes, 21 mesures | 2,00 | 1,87 | 1,67 | 1,80 | **1,72** |
| Femmes, défauts de photo 1,7 fois plus forts | 2,02 | 2,13 | 1,86 | 2,02 | **1,90** |
| Hommes, défauts de photo 1,7 fois plus forts | 2,00 | 1,95 | 1,69 | 1,85 | **1,74** |

Par rapport à la méthode seule, la fusion baisse l'erreur de 0,12 cm pour les femmes (6 %) et de 0,15 cm pour les hommes (8 %). Les intervalles à 95 % vont de 0,09 à 0,15 cm et de 0,12 à 0,18 cm.
La marge tient sa promesse sur ces corps : la vraie mesure y tombe dans 70 % des cas, et dans le double de la marge dans 95 % des cas
(attendu : 68 % et 95 %).

**Limites.** Ces chiffres ne disent pas l'erreur sur une vraie personne, qui est plus difficile à mesurer qu'un corps virtuel.
**Aucune validation sur de vraies personnes n'est publiée : là, le gain de la fusion reste à démontrer.** La marge est celle du calcul,
constatée sur des corps virtuels ; ce n'est pas une marge d'erreur sur une vraie personne. Un mètre ruban et un corps 3D ne mesurent pas tout à
fait pareil : cet écart habituel n'est pas corrigé ici. Sur ces corps, le réseau seul fait un peu mieux que la fusion (1,82 et 1,67 cm). Nous gardons la fusion : le réseau a appris sur des corps du même genre, et une vraie photo est plus difficile.

**Pas essayé.** Huawei Cloud (ModelArts, MaaS) et MindSpore Lite : ce dépôt ne s'en sert pas.

## Installer

Il faut Python 3.11 et Node.js 20 ou plus récent.

**1. L'API**

```bash
cd backend
python -m venv venv
source venv/bin/activate              # Windows : venv\Scripts\activate
pip install -r requirements.txt
python -m app.seed                    # crée le compte administrateur et affiche son mot de passe une seule fois
python -m uvicorn app.main:app --port 8000
```

La lecture des photos demande des modules en plus :

```bash
pip install -r requirements-vision.txt
pip install --no-deps -r requirements-mediapipe.txt
```

**2. L'application web**, dans un autre terminal

```bash
cd web
npm ci
npm run dev                           # http://localhost:3000
```

**3. MindSpore**, dans son propre environnement, car il ne peut pas partager celui de l'API

```bash
python -m venv ms_env
ms_env/bin/pip install mindspore==2.8.0 scipy          # Windows : ms_env\Scripts\pip
export SMZ_MINDSPORE_PYTHON=$PWD/ms_env/bin/python     # à définir avant de lancer l'API
```

Un seul réglage choisit le calcul, dans Administration › Réglages : `mesures_reseau` = `actif` (la fusion bayésienne, d'origine), `comparaison`
(la méthode des corps virtuels répond, la fusion est calculée à côté) ou `off` (la méthode des corps virtuels seule).

**Facultatif.** Qui a mesuré des personnes au mètre ruban, avec leur accord, peut poser ses propres décalages dans
`backend/app/services/mesures_silhouette/decalages_prives.json` (la forme est décrite dans `estimation.py`). Ce fichier est ignoré par git.
Sans lui, tout vient des corps virtuels.

## Refaire l'entraînement et le réglage

```bash
cd backend
../ms_env/bin/python scripts/entrainer_reseau_mindspore.py     # quelques minutes par sexe
python scripts/calibrer_fusion.py --ecrire                     # environ 3 minutes, avec le Python de l'API
```

Ces deux programmes ne lisent que les corps virtuels fournis. Deux corps sur huit ne sont jamais montrés aux réseaux : un pour régler
la fusion, un pour calculer l'erreur ci-dessus.

## Tests

Chaque fichier de `backend/tests` se lance seul, sur une base jetable :

```bash
cd backend
python -m tests.test_reseau_mindspore
python -m tests.test_mesures_silhouette
python -m tests.test_patrons
```

## Ce que ce dépôt ne contient pas

- Aucune photo, fiche ou mesure de vraie personne, et aucune moyenne ni aucun réglage de mesure tiré de volontaires.
- Aucun mot de passe, aucune clé, aucun réglage de serveur.
- Aucune photo du catalogue : le catalogue est donc vide après l'installation.

Les patrons sont encore « expérimentaux » : le tailleur les vérifie avant de couper.

Les composants repris d'autres projets, et leurs licences, sont listés dans [LICENCES_TIERS.md](LICENCES_TIERS.md).
