# Sur-MeZur, édition Huawei

**De deux photos au vêtement africain sur mesure.** Application pour les tailleurs et leurs clients au Cameroun,
avec un réseau de neurones entraîné et exécuté avec **Huawei MindSpore**.

*In short: the client takes two photos and gives height, weight and sex. The application returns 27 body measurements for a
woman or 21 for a man, and the tailor gets a sewing pattern at the client's size. A small neural network, trained and run
with Huawei MindSpore, gives a second opinion on the measurements.*

## Ce que fait l'application

| Pour | Fonctions |
|---|---|
| Le client | mesures à partir de deux photos, catalogue de modèles africains, recherche, commande auprès d'un tailleur |
| Le tailleur | carnet de clients, mesures par photo ou au mètre, invitation à distance, commandes, patrons à la taille du client |
| L'équipe | catalogue, utilisateurs, réglages, statistiques, sécurité |

L'application est en français et en anglais.

## La place de Huawei MindSpore

L'application découpe la silhouette sur les deux photos et se sert de la taille connue comme échelle. Deux calculs estiment
ensuite le corps, et leurs résultats sont réunis : la méthode « silhouette » pour 75 %, le réseau MindSpore pour 25 %.

| Fichier | Rôle |
|---|---|
| `backend/scripts/entrainer_reseau_mindspore.py` | entraîne un réseau par sexe, sur un ordinateur sans carte graphique |
| `backend/ml/donnees_mannequins/` | environ 1 000 corps virtuels par sexe : contours, taille, poids, repères |
| `backend/app/services/mesures_silhouette/moteur_mindspore.py` | exécute le réseau avec MindSpore, dans un programme à part |
| `backend/app/services/mesures_silhouette/reseau.py` | appelle MindSpore ; s'il est absent, refait le même calcul avec NumPy |
| `backend/tests/test_reseau_mindspore.py` | vérifie que les deux moteurs donnent les mêmes mesures |

**Résultat.** Sur des corps virtuels habillés que le réseau n'avait jamais vus, l'erreur moyenne passe de 1,94 à 1,79 cm pour les
femmes et de 1,86 à 1,67 cm pour les hommes.

**Limite.** De vraies personnes sont plus difficiles à mesurer que des corps virtuels. Lors de nos premiers essais, le réseau
seul n'a pas fait mieux que la première méthode : il ne sert donc que de second avis.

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

Le réglage se change dans Administration › Réglages : éteint, comparaison ou actif.

## Refaire l'entraînement

```bash
cd backend
../ms_env/bin/python scripts/entrainer_reseau_mindspore.py
```

L'entraînement ne lit que les corps virtuels fournis. Un corps sur huit n'est jamais montré au réseau : c'est sur ceux-là que
l'erreur est calculée.

## Tests

Chaque fichier de `backend/tests` se lance seul, sur une base jetable :

```bash
cd backend
python -m tests.test_reseau_mindspore
python -m tests.test_mesures_silhouette
python -m tests.test_patrons
```

## Ce que ce dépôt ne contient pas

- Aucune photo, fiche ou mesure de vraie personne.
- Aucun mot de passe, aucune clé, aucun réglage de serveur.
- Aucune photo du catalogue : le catalogue est donc vide après l'installation.

Les patrons sont encore « expérimentaux » : le tailleur les vérifie avant de couper.

Les composants repris d'autres projets, et leurs licences, sont listés dans [LICENCES_TIERS.md](LICENCES_TIERS.md).
