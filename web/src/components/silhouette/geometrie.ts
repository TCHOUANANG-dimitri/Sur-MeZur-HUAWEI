/**
 * Calculs purs de mise en page des pastilles numérotées (aucun DOM) : testés
 * à part, car c'est ici que se joue la lisibilité à 390 px.
 */

import type { PlanVue, PlanZone } from "./types";

export interface Pastille {
  cle: string;
  numero: number;
  /** Point de la zone sur le corps (repère de la photo). */
  ancre: [number, number];
  /** Centre de la pastille, dans la colonne de gauche ou de droite. */
  x: number;
  y: number;
  cote: "gauche" | "droite";
}

export interface Cadre {
  /** viewBox : x, y, largeur, hauteur. */
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Les têtes sont remplacées par un ovale : on coupe le contour sous le menton. */
export function coupeSousMenton(tete: [number, number, number] | undefined): number | null {
  return tete ? tete[1] + tete[2] * 0.95 : null;
}

/** Point où poser le trait de liaison : le bout de la zone tourné vers sa colonne. */
export function ancreCote(z: PlanZone, cote: "gauche" | "droite"): [number, number] {
  const o = z.geo;
  if ((z.kind === "tour" || z.kind === "ligne" || z.kind === "profondeur" || z.kind === "arc") && o.x0 !== undefined && o.x1 !== undefined) {
    const pts: [number, number][] = o.oblique && o.y1 !== undefined ? [[o.x0, o.y ?? 0], [o.x1, o.y1]] : [[o.x0, o.y ?? 0], [o.x1, o.y ?? 0]];
    const p = pts.reduce((a, b) => ((cote === "gauche" ? b[0] < a[0] : b[0] > a[0]) ? b : a));
    return [p[0], p[1] + (z.kind === "arc" ? -6 : 0)];
  }
  return z.ancre;
}

/** Répartit des pastilles de hauteur `h` dans une colonne, sans chevauchement, au plus près de leur cible. */
export function repartir(cibles: number[], h: number, haut: number, bas: number): number[] {
  const ordre = cibles.map((c, i) => ({ c, i })).sort((a, b) => a.c - b.c);
  const ys: number[] = new Array(cibles.length);
  let y = haut;
  for (const it of ordre) {
    ys[it.i] = Math.max(it.c - h / 2, y);
    y = ys[it.i] + h;
  }
  if (y > bas) {
    let limite = bas;
    for (let k = ordre.length - 1; k >= 0; k--) {
      const i = ordre[k].i;
      ys[i] = Math.min(ys[i], limite - h);
      limite = ys[i];
    }
    let min = haut;
    for (const it of ordre) {
      ys[it.i] = Math.max(ys[it.i], min);
      min = ys[it.i] + h;
    }
  }
  return ys.map((v) => v + h / 2);
}

/**
 * Place les pastilles de la vue : colonne de gauche ou de droite selon la
 * position de la zone par rapport à l'axe du corps, colonnes équilibrées, puis
 * répartition verticale sans chevauchement.
 *
 * @param rp  rayon d'une pastille, en unités du repère de la photo
 */
export function placerPastilles(vue: PlanVue, zones: PlanZone[], rp: number): { pastilles: Pastille[]; cadre: Cadre } {
  const [bx0, by0, bx1, by1] = vue.boite;
  const centre = (bx0 + bx1) / 2;
  const marge = rp * 3.2;
  const pas = rp * 2 + rp * 0.5;
  const G: PlanZone[] = [];
  const D: PlanZone[] = [];
  for (const z of zones) (z.ancre[0] < centre ? G : D).push(z);
  const eq = (A: PlanZone[], B: PlanZone[]) => {
    while (A.length - B.length > 2) {
      let k = 0;
      A.forEach((z, j) => {
        if (Math.abs(z.ancre[0] - centre) < Math.abs(A[k].ancre[0] - centre)) k = j;
      });
      B.push(A.splice(k, 1)[0]);
    }
  };
  eq(G, D);
  eq(D, G);
  const haut = by0 - rp;
  const bas = Math.max(by1 + rp, haut + Math.max(G.length, D.length) * pas);
  const xg = bx0 - marge;
  const xd = bx1 + marge;
  const out: Pastille[] = [];
  const colonne = (L: PlanZone[], cote: "gauche" | "droite") => {
    const ys = repartir(L.map((z) => ancreCote(z, cote)[1]), pas, haut, bas);
    L.forEach((z, i) => out.push({ cle: z.cle, numero: z.numero, ancre: ancreCote(z, cote), x: cote === "gauche" ? xg : xd, y: ys[i], cote }));
  };
  colonne(G, "gauche");
  colonne(D, "droite");
  const x = xg - rp * 1.6;
  const w = xd + rp * 1.6 - x;
  return { pastilles: out, cadre: { x, y: haut - rp * 0.6, w, h: bas - haut + rp * 1.2 } };
}
