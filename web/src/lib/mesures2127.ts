/**
 * Les mesures 21 (homme) / 27 (femme) côté site : clé, sexes, zone, libellé et consigne au mètre.
 * Ordre et numéros : backend/app/services/collecte_protocol.py::MESURES_TAILLEUR ; libellés français :
 * mesures_v4/definitions.py ; consignes : landing/src/data/measures.ts.
 */

import { tr } from "@/lib/i18n";
import type { GroupeId, PlanMesure, PlanMesures } from "@/components/silhouette/types";

/** Valeurs 21/27 : clé → cm, ou clé → {arrêt: cm} pour la longueur du haut et de jupe. */
export type ValeursV4 = Record<string, number | Record<string, number> | null>;
export type Sexe = "male" | "female";

export interface Mesure2127 {
  cle: string;
  sexes: Sexe[];
  groupe: GroupeId;
  fr: string;
  en: string;
  aideFr: string;
  aideEn: string;
}

const HF: Sexe[] = ["male", "female"];
const H: Sexe[] = ["male"];
const F: Sexe[] = ["female"];

export const MESURES_2127: Mesure2127[] = [
  { cle: "tour_cou", sexes: HF, groupe: "haut",
    fr: "Tour de cou", en: "Neck",
    aideFr: "Autour du bas du cou, là où il rejoint les épaules : au-dessus du creux entre les clavicules, et sur la bosse de la nuque.",
    aideEn: "Around the base of the neck where it meets the shoulders: above the hollow between the collarbones and over the bump at the nape." },
  { cle: "largeur_epaules", sexes: HF, groupe: "haut",
    fr: "Largeur d'épaules", en: "Shoulder width",
    aideFr: "Dans le dos, d'une pointe d'épaule à l'autre, en passant juste sous la bosse de la nuque.",
    aideEn: "Across the back, from one shoulder tip to the other, passing just below the bump at the nape." },
  { cle: "longueur_epaule", sexes: HF, groupe: "haut",
    fr: "Longueur d'épaule", en: "Shoulder length",
    aideFr: "Une seule épaule : sur le dessus, du bas du cou jusqu'à la pointe de l'épaule.",
    aideEn: "One shoulder only: along the top, from the base of the neck to the shoulder tip." },
  { cle: "carrure_devant", sexes: HF, groupe: "haut",
    fr: "Carrure devant", en: "Across front",
    aideFr: "Devant, d'un pli du bras à l'autre, à mi-hauteur entre le haut de l'épaule et l'aisselle.",
    aideEn: "At the front, from one arm crease to the other, halfway between the top of the shoulder and the armpit." },
  { cle: "carrure_dos", sexes: F, groupe: "haut",
    fr: "Carrure dos", en: "Across back",
    aideFr: "Dans le dos, d'un pli du bras à l'autre, à mi-hauteur entre le haut de l'épaule et l'aisselle.",
    aideEn: "At the back, from one arm crease to the other, halfway between the top of the shoulder and the armpit." },
  { cle: "longueur_manche", sexes: HF, groupe: "haut",
    fr: "Longueur de manche", en: "Sleeve length",
    aideFr: "Main sur la hanche, bras plié : de la pointe de l'épaule à l'os du poignet, en passant par le coude.",
    aideEn: "Hand on hip, arm bent: from the shoulder tip to the wrist bone, over the elbow." },
  { cle: "tour_biceps", sexes: HF, groupe: "haut",
    fr: "Tour de biceps", en: "Biceps",
    aideFr: "Bras plié à angle droit, poing serré : autour de l'endroit le plus gros.",
    aideEn: "Arm bent at a right angle, fist clenched: around the thickest point." },
  { cle: "tour_poignet", sexes: HF, groupe: "haut",
    fr: "Tour de poignet", en: "Wrist",
    aideFr: "Autour du poignet, sur l'os qui dépasse.",
    aideEn: "Around the wrist, over the protruding bone." },
  { cle: "tour_poitrine", sexes: HF, groupe: "poitrine",
    fr: "Tour de poitrine", en: "Chest / bust",
    aideFr: "À l'endroit le plus fort, bien horizontal : sur la pointe des seins chez la femme (avec le soutien-gorge habituel).",
    aideEn: "At the fullest point, tape level: over the bust points for women (with the usual bra)." },
  { cle: "tour_dessus_poitrine", sexes: F, groupe: "poitrine",
    fr: "Tour de dessus de poitrine", en: "Upper bust",
    aideFr: "Horizontal, juste sous les aisselles, au-dessus des seins.",
    aideEn: "Level, just under the armpits, above the breasts." },
  { cle: "tour_dessous_poitrine", sexes: F, groupe: "poitrine",
    fr: "Tour de dessous de poitrine", en: "Under bust",
    aideFr: "Juste sous les seins, là où passe la bande du soutien-gorge.",
    aideEn: "Just below the breasts, where the bra band sits." },
  { cle: "ecart_poitrine", sexes: F, groupe: "poitrine",
    fr: "Écart de poitrine", en: "Bust point distance",
    aideFr: "En ligne droite, d'une pointe de sein à l'autre.",
    aideEn: "In a straight line, from one bust point to the other." },
  { cle: "hauteur_poitrine", sexes: HF, groupe: "poitrine",
    fr: "Hauteur de poitrine", en: "Bust height",
    aideFr: "Du point d'épaule côté cou jusqu'à la pointe de la poitrine.",
    aideEn: "From the neck end of the shoulder down to the bust point (nipple for men)." },
  { cle: "hauteur_dessus_poitrine", sexes: F, groupe: "poitrine",
    fr: "Hauteur dessus de poitrine", en: "Bust point to upper bust",
    aideFr: "De la pointe du sein, en remontant tout droit jusqu'à la ligne du dessus de poitrine.",
    aideEn: "From the bust point straight up to the upper bust line." },
  { cle: "hauteur_dessous_poitrine", sexes: F, groupe: "poitrine",
    fr: "Hauteur dessous de poitrine", en: "Bust point to under bust",
    aideFr: "De la pointe du sein, en descendant jusqu'au pli sous le sein.",
    aideEn: "From the bust point down to the crease under the breast." },
  { cle: "tour_taille", sexes: HF, groupe: "taille",
    fr: "Tour de taille", en: "Waist",
    aideFr: "À l'endroit le plus fin du buste, ventre relâché.",
    aideEn: "At the narrowest part of the torso, stomach relaxed." },
  { cle: "longueur_devant", sexes: HF, groupe: "taille",
    fr: "Longueur devant (taille devant)", en: "Front length",
    aideFr: "Du creux à la base du cou jusqu'à la taille, par le milieu du devant.",
    aideEn: "From the hollow at the base of the neck to the waist, down the middle of the front." },
  { cle: "longueur_dos", sexes: HF, groupe: "taille",
    fr: "Longueur dos (taille dos)", en: "Back length",
    aideFr: "De la bosse de la nuque jusqu'à la taille, le long de la colonne.",
    aideEn: "From the bump at the nape down to the waist, along the spine." },
  { cle: "tour_bassin", sexes: HF, groupe: "taille",
    fr: "Tour de bassin", en: "Hips",
    aideFr: "Pieds joints, au plus fort des fesses, bien horizontal.",
    aideEn: "Feet together, around the fullest part of the buttocks, tape level." },
  { cle: "hauteur_bassin", sexes: HF, groupe: "taille",
    fr: "Hauteur de bassin", en: "Waist to hip",
    aideFr: "Sur le côté, de la taille jusqu'à la hauteur du tour de bassin.",
    aideEn: "Down the side, from the waist to the level of the hip measurement." },
  { cle: "hauteur_fessier", sexes: F, groupe: "taille",
    fr: "Hauteur fessier", en: "Waist to seat",
    aideFr: "Dans le dos, de la taille jusqu'au pli sous la fesse.",
    aideEn: "At the back, from the waist to the crease under the buttock." },
  { cle: "hauteur_braguette", sexes: HF, groupe: "taille",
    fr: "Hauteur de braguette", en: "Front rise",
    aideFr: "Devant, de la taille jusqu'à l'entrejambe ; la personne tient elle-même le bout du ruban.",
    aideEn: "At the front, from the waist to the crotch; the person holds the end of the tape themselves." },
  { cle: "longueur_haut", sexes: H, groupe: "jambes",
    fr: "Longueur du haut", en: "Top length",
    aideFr: "Du haut de l'épaule, contre le cou, par devant jusqu'à l'arrêt choisi (souvent le milieu du genou).",
    aideEn: "From the top of the shoulder beside the neck, down the front to the chosen point (often mid-knee)." },
  { cle: "longueur_jupe", sexes: F, groupe: "jambes",
    fr: "Longueur de jupe", en: "Skirt length",
    aideFr: "Sur le côté, de la hauteur du tour de bassin jusqu'à l'arrêt choisi (souvent le milieu du genou).",
    aideEn: "Down the side, from hip level to the chosen point (often mid-knee)." },
  { cle: "longueur_pantalon", sexes: HF, groupe: "jambes",
    fr: "Longueur de pantalon", en: "Trouser length",
    aideFr: "Sur le côté, de la taille à l'os de la cheville, pieds nus.",
    aideEn: "Down the side, from the waist to the ankle bone, barefoot." },
  { cle: "tour_cuisse", sexes: HF, groupe: "jambes",
    fr: "Tour de mi-cuisse", en: "Mid-thigh",
    aideFr: "Autour de la cuisse, à mi-chemin entre l'entrejambe et le genou.",
    aideEn: "Around the thigh, halfway between the crotch and the knee." },
  { cle: "hauteur_cuisse", sexes: HF, groupe: "jambes",
    fr: "Hauteur de cuisse", en: "Mid-thigh to knee",
    aideFr: "Sur le côté, du niveau du tour de mi-cuisse jusqu'au milieu du genou.",
    aideEn: "Down the side, from mid-thigh level to the middle of the knee." },
  { cle: "hauteur_genou", sexes: H, groupe: "jambes",
    fr: "Hauteur de genou", en: "Waist to knee",
    aideFr: "Sur le côté, de la taille jusqu'au milieu de la rotule.",
    aideEn: "Down the side, from the waist to the middle of the kneecap." },
  { cle: "tour_cheville", sexes: HF, groupe: "jambes",
    fr: "Passage du pied", en: "Heel-to-ankle loop",
    aideFr: "Une boucle sous le talon et sur le pli devant la cheville : la place pour passer le bas d'un pantalon.",
    aideEn: "A loop under the heel and over the front crease of the ankle: the room a trouser hem needs." },
];

/** Longueurs « jusqu'à l'arrêt choisi ». */
export const A_ARRETS = ["longueur_haut", "longueur_jupe"];
export const ARRETS: Record<string, [string, string]> = {
  taille: ["taille", "waist"],
  bassin: ["bassin", "hips"],
  mi_cuisse: ["mi-cuisse", "mid-thigh"],
  genou: ["genou", "knee"],
  mi_mollet: ["mi-mollet", "mid-calf"],
  cheville: ["cheville", "ankle"],
};

const GROUPES: Record<GroupeId, [string, string]> = {
  haut: ["Cou, épaules, bras", "Neck, shoulders, arms"],
  poitrine: ["Poitrine", "Bust"],
  taille: ["Taille et bassin", "Waist and hips"],
  jambes: ["Longueurs et jambes", "Lengths and legs"],
};

export const PAR_CLE = new Map(MESURES_2127.map((m) => [m.cle, m]));

export const mesuresDuSexe = (s: Sexe) => MESURES_2127.filter((m) => m.sexes.includes(s));

export function sexeDe(genre: string | null | undefined, valeurs?: ValeursV4 | null): Sexe {
  if (genre === "male" || genre === "homme") return "male";
  if (genre === "female" || genre === "femme") return "female";
  return Object.keys(valeurs ?? {}).some((k) => PAR_CLE.get(k)?.sexes.join() === "male") ? "male" : "female";
}

export const libelle = (cle: string) => {
  const m = PAR_CLE.get(cle);
  return m ? tr(m.fr, m.en) : cle;
};

/** Plan sans silhouette (saisie au mètre, lien public) : les valeurs présentes, rangées et numérotées. */
export function planDepuisValeurs(
  valeurs: ValeursV4,
  sexe: Sexe,
  tailleCm?: number | null,
  aConfirmer?: string[] | null,
): PlanMesures {
  const mesures: PlanMesure[] = [];
  mesuresDuSexe(sexe).forEach((d, i) => {
    const brut = valeurs[d.cle];
    if (brut === undefined) return;
    let nom = tr(d.fr, d.en);
    let valeur: number | null = typeof brut === "number" ? brut : null;
    if (brut && typeof brut === "object") {
      const arret = "genou" in brut ? "genou" : Object.keys(brut)[0];
      valeur = brut[arret] ?? null;
      // « · arrêt » et non des parenthèses : les libellés courts retirent les parenthèses.
      if (arret && arret !== "genou") nom = `${nom} · ${tr(...(ARRETS[arret] ?? [arret, arret]))}`;
    }
    mesures.push({ numero: i + 1, cle: d.cle, libelle: nom, groupe: d.groupe, valeur, vues: [], au_metre: aConfirmer?.includes(d.cle) ?? false });
  });
  const groupes = Object.fromEntries(Object.entries(GROUPES).map(([g, n]) => [g, tr(...n)])) as PlanMesures["groupes"];
  return { version: 1, sexe, taille_cm: tailleCm || undefined, groupes, mesures, vues: {} };
}

/** D'où viennent les valeurs d'une ligne du carnet : « au mètre » seulement si tout y a été pris. */
export function origineMesure(m: { source: string; data_v4?: ValeursV4 | null; pris_au_metre?: string[] | null }): string {
  if (m.source !== "manual") return tr("par photo", "photo");
  const total = Object.keys(m.data_v4 ?? {}).length;
  const pris = m.pris_au_metre?.length ?? total;
  if (!total || pris >= total) return tr("au mètre", "tape");
  return tr(`${pris} au mètre, ${total - pris} estimées`, `${pris} by tape, ${total - pris} estimated`);
}

/** Le plan du serveur est en français : libellés traduits quand le site est en anglais. */
export function localiserPlan(plan: PlanMesures): PlanMesures {
  if (tr("fr", "en") === "fr") return plan;
  return {
    ...plan,
    groupes: Object.fromEntries(Object.entries(GROUPES).map(([g, n]) => [g, n[1]])) as PlanMesures["groupes"],
    mesures: plan.mesures.map((m) => ({ ...m, libelle: PAR_CLE.get(m.cle)?.en ?? m.libelle })),
  };
}
