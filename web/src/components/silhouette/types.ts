/**
 * Plan d'affichage des mesures sur la silhouette (format de
 * pipeline_v4/affichage_mesures/construire_layout.py, version 1).
 *
 * Ce que contient un plan, et ce qu'il ne contient JAMAIS : le contour du
 * corps détouré, la position et la forme de chaque zone mesurée, le numéro,
 * le libellé et la valeur de chaque mesure. Aucune photo, aucune URL
 * d'image, aucun trait du visage : la tête est remplacée à l'affichage par
 * un ovale neutre (voir MesuresSilhouette.tsx).
 */

export type VueNom = "face" | "profil" | "dos";
export type GroupeId = "haut" | "poitrine" | "taille" | "jambes";

export interface PlanMesure {
  numero: number;
  /** Clé de la chaîne 21/27 (ex. `tour_poitrine`, `longueur_dos`). */
  cle: string;
  libelle: string;
  groupe: GroupeId;
  /** cm ; `null` si la chaîne n'a rien lu. */
  valeur: number | null;
  vues: VueNom[];
  /** Raison, si la chaîne juge la mesure non fiable : jamais de chiffre dans ce cas. */
  non_fiable?: string;
  /** Facultatif (nouvelle méthode) : incertitude en cm. Le chiffre n'est pas affiché. */
  marge?: number;
  /** Facultatif : vrai si la mesure est trop incertaine et doit être confirmée au mètre. */
  au_metre?: boolean;
}

/** Géométrie d'une zone, en pixels de la photo d'origine (même repère que `contour`). */
export interface ZoneGeo {
  x0?: number; x1?: number; y?: number; y1?: number; ry?: number; oblique?: boolean;
  fleche?: number;
  points?: [number, number][];
  x?: number; y0?: number; ref0?: number; ref1?: number;
}

export type ZoneKind = "tour" | "ligne" | "profondeur" | "arc" | "polyligne" | "cote_v";

export interface PlanZone {
  cle: string;
  numero: number;
  kind: ZoneKind;
  ancre: [number, number];
  geo: ZoneGeo;
}

export interface PlanVue {
  /** [x0, y0, x1, y1] du corps. */
  boite: [number, number, number, number];
  largeur: number;
  hauteur: number;
  /** Chemin SVG du contour extérieur. */
  contour: string;
  /** [x, y, rayon] de la tête, pour la remplacer par un ovale. */
  tete?: [number, number, number];
  zones: PlanZone[];
}

export interface PlanMesures {
  version: number;
  sexe: "male" | "female";
  taille_cm?: number;
  groupes: Record<GroupeId, string>;
  mesures: PlanMesure[];
  vues: Partial<Record<VueNom, PlanVue>>;
}
