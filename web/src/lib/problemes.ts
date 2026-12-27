/**
 * Pourquoi une photo est refusee ou peu sure, et quoi faire.
 *
 * Le serveur envoie des `problemes` (refus) ou des `avertissements` (mesure
 * rendue) : {code, photo, bloquant, titre, message, conseil}. L'application a
 * ses textes FR/EN par `code` ; un code inconnu retombe sur ceux du serveur,
 * et a defaut sur le message neutre. On parle du vetement, de la position ou
 * de la photo, jamais du corps de la personne.
 */

import { tr } from "@/lib/i18n";

export type PhotoEnCause = "face" | "profil" | "infos" | "service";

export interface Probleme {
  code: string;
  photo: PhotoEnCause;
  bloquant: boolean;
  titre?: string;
  message?: string;
  conseil?: string;
}

const PHOTOS: PhotoEnCause[] = ["face", "profil", "infos", "service"];

/** Ne garde que les entrees exploitables : un serveur inattendu ne casse rien. */
export function lireProblemes(brut: unknown): Probleme[] {
  if (!Array.isArray(brut)) return [];
  return brut.flatMap((p) => {
    if (!p || typeof p !== "object" || typeof p.code !== "string") return [];
    const photo = PHOTOS.includes(p.photo) ? (p.photo as PhotoEnCause) : "service";
    return [{ code: p.code, photo, bloquant: p.bloquant === true, titre: texte(p.titre), message: texte(p.message), conseil: texte(p.conseil) }];
  });
}

const texte = (v: unknown) => (typeof v === "string" && v ? v : undefined);

/** Vue de face attendue ET vue de profil attendue : les deux photos sont inversees.
 *  Bloquantes d'abord, trois raisons au plus. */
export function raisonsAAfficher(liste: Probleme[]): Probleme[] {
  let l = liste;
  const inversees =
    l.some((p) => p.code === "photos_inversees") ||
    (l.some((p) => p.code === "vue_face_attendue") && l.some((p) => p.code === "vue_profil_attendue"));
  if (inversees) {
    l = [
      { code: "photos_inversees", photo: "face" as const, bloquant: true },
      ...l.filter((p) => !["photos_inversees", "vue_face_attendue", "vue_profil_attendue"].includes(p.code)),
    ];
  }
  return [...l].sort((a, b) => Number(b.bloquant) - Number(a.bloquant)).slice(0, 3);
}

/** Avertissements annonces sans « ces mesures sont moins sures ». */
export const SANS_RESERVE = ["tenue_ample", "profil_non_lu"];

type Textes = { titre: string; message: string; conseil: string };

/** `client` : un tailleur mesure quelqu'un, on parle de « votre client ». */
export function textesProbleme(p: Probleme, client = false): Textes {
  const t = (titre: [string, string], message: [string, string], conseil: [string, string]): Textes => ({
    titre: tr(...titre),
    message: tr(...message),
    conseil: tr(...conseil),
  });
  const qui = (vous: [string, string], lui: [string, string]) => (client ? lui : vous);

  switch (p.code) {
    case "personne_absente":
      return t(
        ["Personne non visible", "No one visible"],
        ["Nous ne voyons personne sur cette photo.", "We can't see anyone in this photo."],
        qui(
          p.photo === "profil"
            ? ["Tournez-vous de côté, l'épaule vers le téléphone, en entier dans le cadre.", "Turn sideways, shoulder towards the phone, fully in frame."]
            : ["Placez-vous face au téléphone, en entier dans le cadre.", "Stand facing the phone, fully in frame."],
          p.photo === "profil"
            ? ["Placez votre client de côté, l'épaule vers le téléphone, en entier dans le cadre.", "Have your client stand sideways, shoulder towards the phone, fully in frame."]
            : ["Placez votre client face au téléphone, en entier dans le cadre.", "Have your client stand facing the phone, fully in frame."],
        ),
      );
    case "tete_coupee":
      return t(
        ["La tête est coupée", "The head is cut off"],
        ["Le haut de la tête sort de la photo.", "The top of the head is outside the photo."],
        ["Reculez ou relevez le téléphone : de la tête aux pieds dans le cadre.", "Move the phone back or tilt it up: head to toe in frame."],
      );
    case "pieds_coupes":
      return t(
        ["Les pieds ne se voient pas", "The feet are not visible"],
        ["Les pieds sont cachés ou coupés par le bas de la photo.", "The feet are hidden, or cut off by the bottom of the photo."],
        ["Dégagez les pieds, puis reculez ou baissez le téléphone.", "Clear the space around the feet, then move the phone back or tilt it down."],
      );
    case "trop_loin":
      return t(
        ["Photo prise de trop loin", "Taken from too far"],
        qui(["Vous apparaissez trop petit sur la photo.", "You appear too small in the photo."], ["Votre client apparaît trop petit sur la photo.", "Your client appears too small in the photo."]),
        ["Placez le téléphone à 2,5–3 m, en entier dans le cadre.", "Set the phone 2.5–3 m away, fully in frame."],
      );
    case "vue_face_attendue":
      return t(
        ["Il faut une photo de face", "A front photo is needed"],
        ["Cette photo n'est pas prise de face.", "This photo is not taken from the front."],
        qui(["Tournez-vous face au téléphone.", "Turn to face the phone."], ["Demandez à votre client de se tourner face au téléphone.", "Ask your client to face the phone."]),
      );
    case "vue_profil_attendue":
      return t(
        ["Il faut une photo de profil", "A side photo is needed"],
        ["Cette photo n'est pas prise de profil.", "This photo is not taken from the side."],
        qui(["Mettez une épaule vers le téléphone.", "Turn one shoulder to the phone."], ["Demandez à votre client de mettre une épaule vers le téléphone.", "Ask your client to turn one shoulder to the phone."]),
      );
    case "photos_inversees":
      return t(
        ["Les deux photos sont inversées", "The two photos are swapped"],
        ["La photo de profil est à la place de la photo de face.", "The side photo is where the front photo should be."],
        ["Échangez-les, sans rien reprendre.", "Swap them, no need to retake anything."],
      );
    case "photo_sombre":
      return t(
        ["Photo sombre", "Dark photo"],
        ["La photo manque de lumière.", "The photo is too dark."],
        ["Placez-vous près d'une fenêtre ou allumez la lumière.", "Move near a window or turn on the light."],
      );
    case "photo_floue":
      return t(
        ["Photo floue", "Blurry photo"],
        ["La photo n'est pas nette.", "The photo is not sharp."],
        ["Posez le téléphone et utilisez le retardateur.", "Set the phone down and use the timer."],
      );
    case "contre_jour":
      return t(
        ["Contre-jour", "Backlight"],
        ["La lumière vient de derrière.", "The light comes from behind."],
        ["La fenêtre ou la lampe doit être devant la personne, pas derrière.", "The window or lamp should be in front of the person, not behind."],
      );
    case "bras_colles":
      return t(
        ["Bras trop près", "Arms too close"],
        ["De face, les bras touchent le buste.", "From the front, the arms touch the torso."],
        qui(["Écartez les bras d'environ 45°.", "Hold your arms out at about 45°."], ["Demandez à votre client d'écarter les bras d'environ 45°.", "Ask your client to hold their arms out at about 45°."]),
      );
    case "bras_ecartes":
      return t(
        ["Bras écartés de profil", "Arms out in the side photo"],
        ["De profil, les bras doivent rester le long du corps.", "From the side, the arms should stay by the sides."],
        qui(["Laissez les bras pendre le long du corps.", "Let your arms hang by your sides."], ["Demandez à votre client de laisser les bras le long du corps.", "Ask your client to let their arms hang by their sides."]),
      );
    case "corps_penche":
      return t(
        ["Posture penchée", "Leaning posture"],
        qui(["Vous n'êtes pas bien droit sur la photo.", "You are not standing straight in the photo."], ["Votre client n'est pas bien droit sur la photo.", "Your client is not standing straight in the photo."]),
        ["Se tenir droit, regard devant soi.", "Stand straight, looking ahead."],
      );
    case "telephone_incline":
      return t(
        ["Téléphone penché", "Phone tilted"],
        ["Le téléphone n'était pas bien droit.", "The phone was not held straight."],
        ["Posez-le bien droit, à hauteur de poitrine.", "Set it upright, at chest height."],
      );
    case "tenue_ample":
      // Simple conseil : une tenue ample n'annonce pas à elle seule une erreur.
      return {
        titre: tr(...qui(["Votre vêtement semble ample", "Your clothes look loose"], ["Le vêtement de votre client semble ample", "Your client's clothes look loose"])),
        message: "",
        conseil: tr("Avec une tenue près du corps, le résultat peut être plus juste.", "With close-fitting clothes, the result may be more accurate."),
      };
    case "profil_non_lu":
      return t(
        ["Photo de profil non lue", "Side photo not read"],
        ["Nous n'avons pas pu lire la photo de profil.", "We couldn't read the side photo."],
        ["Reprenez-la pour un résultat plus juste.", "Retake it for a more accurate result."],
      );
    case "infos_a_verifier":
      return t(
        ["Vérifiez la taille et le poids saisis", "Check the height and weight entered"],
        ["Les valeurs saisies ne semblent pas correspondre aux photos.", "The values entered don't seem to match the photos."],
        ["Corrigez-les si besoin, puis relancez.", "Correct them if needed, then run again."],
      );
    case "service_indisponible":
      return t(
        ["Service de mesure indisponible", "Measurement service unavailable"],
        ["Ce n'est pas à cause de vos photos.", "This is not because of your photos."],
        ["Réessayez dans quelques minutes.", "Try again in a few minutes."],
      );
    case "lecture_impossible":
      return neutre();
    default: {
      const n = neutre();
      return { titre: p.titre ?? n.titre, message: p.message ?? n.message, conseil: p.conseil ?? n.conseil };
    }
  }
}

function neutre(): Textes {
  return {
    titre: tr("Nous n'avons pas réussi à lire ces photos", "We couldn't read these photos"),
    message: tr("La lecture n'a pas abouti.", "The reading did not succeed."),
    conseil: tr("Relancez l'analyse. Si cela se répète, reprenez les photos.", "Run the analysis again. If it happens again, retake the photos."),
  };
}
