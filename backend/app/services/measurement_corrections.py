"""
Corrections statistiques de l'ancien calcul (V3/V4) produit par `app.services.vision.pipeline.run()`.

EDITION HUAWEI : aucune correction n'est fournie. Celles de l'application principale ont ete reglees sur de vraies personnes ;
leurs coefficients ne sont pas dans cette copie. L'ancien calcul rend donc ses valeurs brutes. Il ne sert que de secours : les 21 ou
27 mesures affichees viennent de la methode « silhouette » (services/mesures_silhouette).

Usage :
    from app.services.measurement_corrections import corriger_mesures

    resultat = corriger_mesures(mesures_brutes, features, gender)
    # resultat["corrige"][mesure] : valeur apres correction (ou brute, si
    # aucune correction fiable trouvee pour cette mesure/ce sexe)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Confiance = Literal["haute", "moyenne", "aucune_correction", "non_resolu"]


@dataclass(frozen=True)
class CorrectionLineaire:
    """calc_corrige = coefs . [features] + ordonnee (mode 'direct')
    ou       calc_corrige = calc_brut + (coefs . [features] + ordonnee) (mode 'correction')."""

    features: tuple[str, ...]
    coefs: tuple[float, ...]
    ordonnee: float
    mode: Literal["direct", "correction"]
    confiance: Confiance
    origine: str

    def appliquer(self, calc_brut: float, valeurs_features: dict[str, float]) -> float:
        try:
            x = [valeurs_features[f] for f in self.features]
        except KeyError:
            return calc_brut  # feature manquante : pas de correction, valeur brute renvoyee
        lineaire = sum(c * v for c, v in zip(self.coefs, x)) + self.ordonnee
        if self.mode == "direct":
            return lineaire
        return calc_brut + lineaire


def _bmi(f: dict[str, float]) -> float:
    return f["weight_kg"] / (f["stature_m"] / 100.0) ** 2


@dataclass(frozen=True)
class CorrectionBMI:
    """Regression (OLS ou Theil-Sen, deja resolue) : reel = pente*BMI + ordonnee."""

    pente: float
    ordonnee: float
    confiance: Confiance
    origine: str

    def appliquer(self, calc_brut: float, valeurs_features: dict[str, float]) -> float:
        return self.pente * _bmi(valeurs_features) + self.ordonnee


# Vides dans cette edition (voir le docstring du module). Meme forme que dans l'application principale.
CORRECTIONS_UNIVERSELLES: dict[str, CorrectionLineaire] = {}
CORRECTIONS_HOMMES: dict[str, CorrectionLineaire | CorrectionBMI] = {}

# Mesures sans correction fiable trouvee -- valeur brute renvoyee telle quelle.
NON_CORRIGEES = {"back_length"}
# Femmes : chest/hips/waist jamais corrigees.
NON_CORRIGEES_FEMMES = {"chest", "hips", "waist"}


def _appliquer_correction_universelle(mesure: str, calc_brut: float, features: dict[str, float]) -> tuple[float, Confiance, str]:
    corr = CORRECTIONS_UNIVERSELLES.get(mesure)
    if corr is None:
        return calc_brut, "aucune_correction", "--"
    feats = dict(features)
    feats["__calc__"] = calc_brut
    return corr.appliquer(calc_brut, feats), corr.confiance, corr.origine


def _appliquer_correction_sexe(mesure: str, calc_brut: float, features: dict[str, float], gender: str) -> tuple[float, Confiance, str]:
    is_male = (gender or "").lower().startswith("m")
    if not is_male:
        if mesure in NON_CORRIGEES_FEMMES:
            return calc_brut, "non_resolu", "--"
        return calc_brut, "aucune_correction", "--"
    corr = CORRECTIONS_HOMMES.get(mesure)
    if corr is None:
        return calc_brut, "aucune_correction", "--"
    return corr.appliquer(calc_brut, features), corr.confiance, corr.origine


def corriger_mesures(mesures_brutes: dict[str, float], features: dict[str, float], gender: str) -> dict:
    """
    Applique toutes les corrections statistiques validees aux mesures deja
    calculees par le pipeline V3/V4 de production. N'a pas besoin d'acces
    aux photos ni au repere de pose -- fonctionne uniquement a partir de la
    sortie standard de `vision.run()` (`.data` et `.features`).
    """
    corrige: dict[str, float] = {}
    confiance: dict[str, Confiance] = {}
    origine: dict[str, str] = {}

    for mesure, valeur in mesures_brutes.items():
        if mesure == "height_total":
            corrige[mesure] = valeur
            continue
        if mesure in NON_CORRIGEES:
            corrige[mesure] = valeur
            confiance[mesure] = "aucune_correction"
            origine[mesure] = "--"
            continue
        if mesure in CORRECTIONS_HOMMES or mesure in NON_CORRIGEES_FEMMES:
            v, c, o = _appliquer_correction_sexe(mesure, valeur, features, gender)
            corrige[mesure] = round(v, 1)
            confiance[mesure] = c
            origine[mesure] = o
            continue
        if mesure in CORRECTIONS_UNIVERSELLES:
            v, c, o = _appliquer_correction_universelle(mesure, valeur, features)
            corrige[mesure] = round(v, 1)
            confiance[mesure] = c
            origine[mesure] = o
            continue
        # Sans correction validee (inseam, shoulder, wrist...) : valeur brute
        corrige[mesure] = valeur
        confiance[mesure] = "aucune_correction"
        origine[mesure] = "--"

    return {"corrige": corrige, "confiance": confiance, "origine": origine}
