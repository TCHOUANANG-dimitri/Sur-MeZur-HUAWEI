// Test sans dependance : `node --experimental-strip-types src/components/silhouette/geometrie.test.mts`
// Les pastilles d'une colonne ne se chevauchent jamais et restent dans le cadre.
import { placerPastilles, repartir } from "./geometrie.ts";
import homme from "../../lib/exemples-silhouette/homme.json" with { type: "json" };
import femme from "../../lib/exemples-silhouette/femme.json" with { type: "json" };

let echecs = 0;
const verifie = (ok: boolean, nom: string) => {
  console.log((ok ? "  ok   " : "  ECHEC ") + nom);
  if (!ok) echecs++;
};

const ys = repartir([100, 101, 102, 103, 104], 30, 0, 400);
verifie(ys.every((y, i) => i === 0 || y - ys[i - 1] >= 30 - 1e-9), "repartir : pas de chevauchement");
const bas = repartir([390, 395, 400], 30, 0, 400);
verifie(Math.max(...bas) + 15 <= 400 + 1e-9, "repartir : reste sous la limite basse");

for (const [nom, plan] of [["homme", homme], ["femme", femme]] as const) {
  for (const vue of ["face", "profil", "dos"] as const) {
    const v = (plan.vues as any)[vue];
    if (!v) continue;
    const mesures = new Set(plan.mesures.map((m: any) => m.cle));
    const zones = v.zones.filter((z: any) => mesures.has(z.cle));
    for (const rp of [20, 35, 60]) {
      const { pastilles, cadre } = placerPastilles(v, zones, rp);
      let ok = pastilles.length === zones.length;
      for (const cote of ["gauche", "droite"] as const) {
        const col = pastilles.filter((p) => p.cote === cote).sort((a, b) => a.y - b.y);
        for (let i = 1; i < col.length; i++) if (col[i].y - col[i - 1].y < 2 * rp - 1e-6) ok = false;
      }
      for (const p of pastilles) if (p.x - rp < cadre.x || p.x + rp > cadre.x + cadre.w || p.y - rp < cadre.y || p.y + rp > cadre.y + cadre.h) ok = false;
      verifie(ok, `${nom} ${vue} rayon ${rp} : ${pastilles.length} pastilles, aucune ne se chevauche, toutes dans le cadre`);
    }
  }
}
// Pas de process.exit() ici : sous Windows, quitter de force pendant que la sortie standard (un tube)
// n'est pas encore vidée peut faire planter node (assertion de libuv) après les 20 « ok ».
// On fixe seulement le code de sortie et on laisse le processus se terminer seul.
process.exitCode = echecs ? 1 : 0;
