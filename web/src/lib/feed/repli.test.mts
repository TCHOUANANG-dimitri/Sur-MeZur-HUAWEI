// Test sans dependance : `node --experimental-strip-types src/lib/feed/repli.test.mts`
import { debutDuCurseur, paramsPage, tranche, TAILLE_PAGE_REPLI } from "./repli.ts";

let echecs = 0;
const verifie = (ok: boolean, nom: string) => {
  console.log((ok ? "  ok   " : "  ECHEC ") + nom);
  if (!ok) echecs++;
};

// Faux catalogue de 45 modeles ; la route pagine comme la vraie (`limit` + `offset`).
const catalogue = Array.from({ length: 45 }, (_, i) => `m${i + 1}`);
const route = (p: { limit: number; offset: number }) => catalogue.slice(p.offset, p.offset + p.limit);

const vus: string[] = [];
let cursor: string | null = null;
const demandes: string[] = [];
for (let i = 0; i < 6; i++) {
  const debut = debutDuCurseur(cursor);
  const p = paramsPage(debut);
  demandes.push(`${p.limit}@${p.offset}`);
  const t = tranche(route(p), debut);
  vus.push(...t.items);
  cursor = t.next_cursor;
  if (!cursor) break;
}
verifie(vus.length === 45 && new Set(vus).size === 45, "3 pages : les 45 modeles, une fois chacun, dans l'ordre");
verifie(JSON.stringify(vus) === JSON.stringify(catalogue), "ordre du catalogue respecte");
verifie(JSON.stringify(demandes) === '["21@0","21@20","21@40"]', "chaque page demande 21 modeles a partir de son debut (jamais le catalogue entier ni le debut redemande)");
verifie(cursor === null, "fin du catalogue : plus de curseur");
verifie(tranche(route(paramsPage(0)), 0).items.length === TAILLE_PAGE_REPLI && tranche(route(paramsPage(0)), 0).next_cursor === "repli:20", "page pleine avec suite : curseur repli:20");
verifie(tranche(catalogue.slice(0, 20), 0).next_cursor === null, "catalogue de 20 pile : pas de page vide en plus");
verifie(tranche(catalogue.slice(0, 10), 0).next_cursor === null, "catalogue court : pas de curseur");
verifie(paramsPage(40, 10).limit === 11 && paramsPage(40, 10).offset === 40, "taille personnalisee (10) : limit 11, offset 40");
verifie(debutDuCurseur(null) === 0 && debutDuCurseur("abc123") === 0 && debutDuCurseur("repli:x") === 0 && debutDuCurseur("repli:-5") === 0, "curseur du vrai fil ou invalide : on repart du debut");
process.exit(echecs ? 1 : 0);
