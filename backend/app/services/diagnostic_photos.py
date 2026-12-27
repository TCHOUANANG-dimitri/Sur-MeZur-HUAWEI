"""
Pourquoi une photo est refusee ou peu sure : codes, textes et calculs (mission DIAGNOSTIC_PHOTOS_2412.md).

Principes : on n'accuse pas la personne a tort (cause incertaine -> « lecture_impossible », neutre) ; on ne bloque qu'un
defaut franc ; on parle du vetement et de la position, jamais du corps ni du poids de la personne.

En base on ne garde que {code, photo, bloquant} ; les textes sont ajoutes a la sortie, pour le client ou pour le tailleur.
`refus_photos` compte les refus par code (ni photo, ni personne).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

PHOTOS = ("face", "profil", "infos", "service")
_DE = {"face": "de face", "profil": "de profil"}

# code -> (titre, message, conseil). {nom} : « de face » / « de profil ».
CLIENT = {
    "personne_absente": ("Personne non détectée", "Nous ne voyons pas une personne entière sur la photo {nom}.",
                         "Reprenez-la, seul·e, de la tête aux pieds, devant un fond dégagé et bien éclairé."),
    "tete_coupee": ("Tête non visible", "Votre tête n'est pas bien visible sur la photo {nom}.", "Reprenez-la, de la tête aux pieds."),
    "pieds_coupes": ("Pieds non visibles", "Vos pieds sont cachés ou hors du cadre sur la photo {nom}.",
                     "Dégagez vos pieds, reculez un peu et reprenez-la."),
    "trop_loin": ("Vous êtes trop loin", "Vous êtes trop loin sur la photo {nom}.",
                  "Rapprochez-vous : le corps doit bien remplir la hauteur."),
    "vue_face_attendue": ("Photo de face attendue", "La photo de face semble prise de profil.",
                          "Placez-vous face au téléphone et reprenez-la."),
    "vue_profil_attendue": ("Photo de profil attendue", "La photo de profil semble prise de face.",
                            "Tournez-vous, l'épaule vers le téléphone, et reprenez-la."),
    "photos_inversees": ("Photos échangées", "Les photos de face et de profil semblent échangées.",
                         "Échangez les deux photos."),
    "photo_sombre": ("Photo sombre", "La photo {nom} est sombre.", "Placez-vous face à la lumière et reprenez-la."),
    "photo_floue": ("Photo floue", "La photo {nom} semble floue.",
                    "Essuyez l'objectif, posez le téléphone et restez immobile."),
    "contre_jour": ("Contre-jour", "La lumière vient de derrière vous sur la photo {nom}.",
                    "Tournez le dos à un mur plutôt qu'à une fenêtre ou au soleil."),
    "bras_colles": ("Bras près du corps", "Sur la photo de face, vos bras sont collés au corps.",
                    "Écartez-les un peu, mains à une largeur de main des hanches."),
    "bras_ecartes": ("Bras écartés", "Sur la photo de profil, vos bras sont écartés.", "Laissez-les le long du corps."),
    "corps_penche": ("Position penchée", "Vous semblez penché·e sur la photo {nom}.", "Tenez-vous droit·e, les deux pieds à plat."),
    "telephone_incline": ("Téléphone penché", "La photo {nom} semble penchée.",
                          "Tenez le téléphone bien droit, à hauteur de poitrine."),
    "tenue_ample": ("Vêtement ample", "Votre vêtement semble ample.",
                    "Avec une tenue près du corps, le résultat peut être plus juste."),
    "profil_non_lu": ("Profil non lu", "Nous n'avons pas pu lire la photo de profil : les mesures viennent de la photo "
                      "de face seule.", "Elles sont moins sûres : reprenez la photo de profil, ou vérifiez au mètre."),
    "infos_a_verifier": ("Informations à vérifier", "La taille ou le poids saisis ne semblent pas correspondre aux photos.",
                         "Vérifiez la taille et le poids saisis."),
    "lecture_impossible": ("Lecture impossible", "Nous n'avons pas réussi à calculer vos mesures à partir de ces photos.",
                           "Ce n'est pas forcément votre faute : réessayez avec une tenue près du corps et tout le corps "
                           "visible, ou faites prendre vos mesures au mètre."),
    "service_indisponible": ("Service indisponible", "Le service de mesure est momentanément indisponible.",
                             "Réessayez dans quelques minutes."),
}

_CLIENT_A_REFAIRE = {   # « votre client » : version du tailleur
    "tete_coupee": ("Tête non visible", "La tête de votre client n'est pas bien visible sur la photo {nom}.",
                    "Reprenez-la, de la tête aux pieds."),
    "pieds_coupes": ("Pieds non visibles", "Les pieds de votre client sont cachés ou hors du cadre sur la photo {nom}.",
                     "Dégagez ses pieds, reculez un peu et reprenez-la."),
    "trop_loin": ("Client trop loin", "Votre client est trop loin sur la photo {nom}.",
                  "Rapprochez-vous : son corps doit bien remplir la hauteur."),
    "personne_absente": ("Personne non détectée", "Nous ne voyons pas une personne entière sur la photo {nom}.",
                         "Photographiez votre client seul, de la tête aux pieds, devant un fond dégagé et bien éclairé."),
    "vue_face_attendue": ("Photo de face attendue", "La photo de face semble prise de profil.",
                          "Placez votre client face au téléphone et reprenez-la."),
    "vue_profil_attendue": ("Photo de profil attendue", "La photo de profil semble prise de face.",
                            "Faites tourner votre client, l'épaule vers le téléphone, et reprenez-la."),
    "photo_sombre": ("Photo sombre", "La photo {nom} est sombre.", "Placez votre client face à la lumière et reprenez-la."),
    "photo_floue": ("Photo floue", "La photo {nom} semble floue.",
                    "Essuyez l'objectif, tenez le téléphone immobile et reprenez-la."),
    "contre_jour": ("Contre-jour", "La lumière vient de derrière votre client sur la photo {nom}.",
                    "Placez-le devant un mur plutôt que devant une fenêtre ou le soleil."),
    "bras_colles": ("Bras près du corps", "Sur la photo de face, les bras de votre client sont collés au corps.",
                    "Demandez-lui de les écarter un peu."),
    "bras_ecartes": ("Bras écartés", "Sur la photo de profil, les bras de votre client sont écartés.",
                     "Demandez-lui de les laisser le long du corps."),
    "corps_penche": ("Position penchée", "Votre client semble penché sur la photo {nom}.",
                     "Demandez-lui de se tenir droit, les deux pieds à plat."),
    "tenue_ample": ("Vêtement ample", "Le vêtement de votre client semble ample.",
                    "Avec une tenue près du corps, le résultat peut être plus juste."),
    "infos_a_verifier": ("Informations à vérifier", "La taille ou le poids saisis ne semblent pas correspondre aux photos.",
                         "Vérifiez la taille et le poids de votre client."),
    "lecture_impossible": ("Lecture impossible", "Nous n'avons pas réussi à calculer les mesures à partir de ces photos.",
                           "Ce n'est pas forcément la faute des photos : réessayez avec une tenue près du corps et tout le "
                           "corps visible, ou prenez les mesures au mètre."),
}
TAILLEUR = {**CLIENT, **_CLIENT_A_REFAIRE}


def probleme(code: str, photo: str, bloquant: bool) -> dict:
    return {"code": code, "photo": photo, "bloquant": bloquant}


def habiller(problemes: list | None, pour: str = "client") -> list[dict] | None:
    """Ajoute titre, message et conseil ; les bloquants d'abord. None s'il n'y a rien."""
    if not problemes:
        return None
    textes = TAILLEUR if pour == "tailleur" else CLIENT
    out = []
    for p in sorted(problemes, key=lambda p: not p.get("bloquant")):
        t = textes.get(p.get("code"))
        if t is None:
            continue
        titre, message, conseil = (x.format(nom=_DE.get(p.get("photo"), "")) for x in t)
        out.append({"code": p["code"], "photo": p["photo"], "bloquant": bool(p["bloquant"]), "titre": titre,
                    "message": message, "conseil": conseil})
    return out or None


def texte(problemes: list[dict], pour: str = "client") -> str:
    """Texte unique lisible (`detail` des anciennes versions)."""
    vus: list[str] = []
    for p in habiller(problemes, pour) or []:
        t = f"{p['message']} {p['conseil']}"
        if t not in vus:
            vus.append(t)
    return " ".join(vus)


def compter(problemes: list[dict], source: str, cause: str | None = None) -> None:
    """Compteur des refus (administration). Ne fait jamais echouer l'appelant."""
    try:
        from app.db.base import SessionLocal
        from app.models.measurements import PhotoRefus

        with SessionLocal() as db:
            for p in problemes:
                if p.get("bloquant"):
                    db.add(PhotoRefus(code=p["code"], photo=p["photo"], source=source, cause=(cause or "")[:200] or None))
            db.commit()
    except Exception:
        logger.exception("Refus non compté")
