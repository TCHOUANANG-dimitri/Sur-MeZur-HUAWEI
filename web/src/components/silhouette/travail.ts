/**
 * Logique pure de l'écran de travail « mesures sur la silhouette » (aucun DOM) :
 * quelles zones, quelle vue, quelle mesure vient après quelle autre.
 * Testée à part (travail.test.mts). Les calculs de mesure, les positions des
 * traits et les numéros restent ceux de la chaîne (M1) : rien n'est recalculé ici.
 */

import type { GroupeId, PlanMesure, PlanMesures, PlanZone, VueNom } from "./types";

export const VUES: VueNom[] = ["face", "profil", "dos"];
const GROUPES: GroupeId[] = ["haut", "poitrine", "taille", "jambes"];

/** Noms trop longs pour une ligne à 360 px. */
const ALIAS: Record<string, string> = {
  "Tour de dessus de poitrine": "Tour dessus poitrine",
  "Tour de dessous de poitrine": "Tour dessous poitrine",
  "Hauteur dessus de poitrine": "Hauteur dessus poitrine",
  "Hauteur dessous de poitrine": "Hauteur dessous poitrine",
};

export function libelleCourt(m: PlanMesure): string {
  const l = m.libelle.replace(/ \(.*\)/, "");
  return ALIAS[l] ?? l;
}

/**
 * D'où à où : pour les longueurs qui ne partent pas d'où l'on croit (la jupe part
 * du bassin, pas de la taille). Sans cette mention, le tissu serait coupé trop court.
 */
export function trajet(m: PlanMesure): [string, string] | null {
  const autreArret = m.libelle.includes(" · ");          // « Longueur de jupe · cheville »
  if (m.cle === "longueur_jupe") return autreArret ? ["depuis le bassin", "from the hip"] : ["du bassin au genou", "hip to knee"];
  if (m.cle === "longueur_haut") return autreArret ? ["depuis l'épaule", "from the shoulder"] : ["de l'épaule au genou", "shoulder to knee"];
  if (m.cle === "hauteur_cuisse") return ["de la mi-cuisse au genou", "mid-thigh to knee"];
  return null;
}

/** Une mesure sans chiffre, ou jugée non fiable : à prendre au mètre. */
export function estNf(m: PlanMesure): boolean {
  return !!m.non_fiable || m.valeur === null;
}

/**
 * Mesure chiffrée mais à confirmer au mètre : le serveur le dit (`au_metre`), ou
 * donne une marge sans se prononcer. Sans ces champs, rien ne change.
 */
export function aConfirmer(m: PlanMesure): boolean {
  if (estNf(m)) return false;
  return m.au_metre === true || (m.au_metre === undefined && typeof m.marge === "number");
}

/** Zones affichées : femme = 4 ; homme = Haut, Buste et taille, Jambes (8 lignes au plus chacune). */
export function zonesDuPlan(plan: PlanMesures): GroupeId[] {
  return plan.sexe === "male" ? ["haut", "taille", "jambes"] : GROUPES;
}

export function zoneDe(plan: PlanMesures, m: PlanMesure): GroupeId {
  return plan.sexe === "male" && m.groupe === "poitrine" ? "taille" : m.groupe;
}

/** Ordre de la fiche : le numéro de la mesure. */
export function ordreFiche(plan: PlanMesures): PlanMesure[] {
  return plan.mesures.slice().sort((a, b) => a.numero - b.numero);
}

export function mesuresDeZone(plan: PlanMesures, zone: GroupeId): PlanMesure[] {
  return ordreFiche(plan).filter((m) => zoneDe(plan, m) === zone);
}

/** Traits de la zone qui se dessinent sur la vue donnée. */
export function zonesDansVue(plan: PlanMesures, vue: VueNom, zone: GroupeId): PlanZone[] {
  const v = plan.vues[vue];
  if (!v) return [];
  const parCle = new Map(plan.mesures.map((m) => [m.cle, m]));
  return v.zones.filter((z) => {
    const m = parCle.get(z.cle);
    return !!m && zoneDe(plan, m) === zone;
  });
}

/** Vue qui montre le plus de traits de la zone (face si égalité ou rien). */
export function meilleureVue(plan: PlanMesures, zone: GroupeId): VueNom {
  let meilleure: VueNom = "face";
  let max = -1;
  for (const v of VUES) {
    if (!plan.vues[v]) continue;
    const n = zonesDansVue(plan, v, zone).length;
    if (n > max) { max = n; meilleure = v; }
  }
  return max > 0 ? meilleure : "face";
}

/** Garde la vue courante si elle montre la mesure ; sinon la première vue qui la montre. */
export function vuePourMesure(plan: PlanMesures, cle: string, courante: VueNom): VueNom {
  const m = plan.mesures.find((x) => x.cle === cle);
  if (!m) return courante;
  if (plan.vues[courante]?.zones.some((z) => z.cle === cle)) return courante;
  for (const v of m.vues) {
    if (plan.vues[v]?.zones.some((z) => z.cle === cle)) return v;
  }
  return courante;
}

/**
 * Mesure voisine dans l'ordre de la fiche, en faisant le tour (27 › 1, 1 ‹ 27).
 * Sans mesure choisie : › ouvre la première de la zone, ‹ la dernière avant elle.
 */
export function voisine(plan: PlanMesures, courante: string | null, zone: GroupeId, delta: 1 | -1): PlanMesure {
  const ord = ordreFiche(plan);
  const i = courante ? ord.findIndex((m) => m.cle === courante) : -1;
  if (i >= 0) return ord[(i + delta + ord.length) % ord.length];
  const premier = ord.findIndex((m) => zoneDe(plan, m) === zone);
  const p = premier < 0 ? 0 : premier;
  return delta > 0 ? ord[p] : ord[(p - 1 + ord.length) % ord.length];
}

/** Titre court de zone. */
export function titreZone(plan: PlanMesures, zone: GroupeId, fr: boolean): string {
  if (plan.sexe === "male" && zone === "taille") return fr ? "Buste et taille" : "Bust and waist";
  const T: Record<GroupeId, [string, string]> = {
    haut: ["Haut", "Top"],
    poitrine: ["Poitrine", "Bust"],
    taille: ["Taille", "Waist"],
    jambes: ["Jambes", "Legs"],
  };
  return fr ? T[zone][0] : T[zone][1];
}
