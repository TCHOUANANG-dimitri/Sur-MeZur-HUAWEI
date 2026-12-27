// Test sans dependance : `node --experimental-strip-types src/components/silhouette/travail.test.mts`
// Logique de l'ecran de travail : zones (8 lignes au plus), parcours ‹ › dans l'ordre de la fiche, vue qui suit la mesure.
import { estNf, libelleCourt, mesuresDeZone, meilleureVue, ordreFiche, voisine, vuePourMesure, zoneDe, zonesDuPlan } from "./travail.ts";
import homme from "../../lib/exemples-silhouette/homme.json" with { type: "json" };
import femme from "../../lib/exemples-silhouette/femme.json" with { type: "json" };
import aMesurer from "../../lib/exemples-silhouette/femme-a-mesurer.json" with { type: "json" };

let echecs = 0;
const verifie = (ok: boolean, nom: string) => {
  console.log((ok ? "  ok   " : "  ECHEC ") + nom);
  if (!ok) echecs++;
};

for (const [nom, plan, nbZones, nbMesures] of [["femme", femme, 4, 27], ["homme", homme, 3, 21]] as const) {
  const p = plan as any;
  const zones = zonesDuPlan(p);
  verifie(zones.length === nbZones, `${nom} : ${nbZones} zones`);
  verifie(zones.every((z) => mesuresDeZone(p, z).length >= 1 && mesuresDeZone(p, z).length <= 8), `${nom} : chaque zone a 1 a 8 lignes`);
  verifie(zones.reduce((n, z) => n + mesuresDeZone(p, z).length, 0) === nbMesures, `${nom} : les zones couvrent les ${nbMesures} mesures, sans doublon`);

  // parcours › depuis rien : toutes les mesures, une fois, dans l'ordre de la fiche, puis retour au debut
  let cle: string | null = null;
  const vues: string[] = [];
  for (let i = 0; i < nbMesures; i++) {
    const m = voisine(p, cle, "haut", 1);
    vues.push(m.cle);
    cle = m.cle;
  }
  const ordre = ordreFiche(p).map((m) => m.cle);
  verifie(JSON.stringify(vues) === JSON.stringify(ordre), `${nom} : › parcourt les ${nbMesures} mesures dans l'ordre de la fiche`);
  verifie(voisine(p, cle, "haut", 1).cle === ordre[0], `${nom} : › apres la derniere revient a la premiere`);
  verifie(voisine(p, ordre[0], "haut", -1).cle === ordre[nbMesures - 1], `${nom} : ‹ avant la premiere va a la derniere`);

  // chaque mesure se dessine sur au moins une vue, et la vue choisie la montre
  let ok = true;
  for (const m of p.mesures) {
    const v = vuePourMesure(p, m.cle, "face");
    if (!p.vues[v]?.zones.some((z: any) => z.cle === m.cle)) ok = false;
    if (zoneDe(p, m) !== m.groupe && !(p.sexe === "male" && m.groupe === "poitrine")) ok = false;
  }
  verifie(ok, `${nom} : la vue choisie pour chaque mesure la dessine`);
  verifie(["face", "profil", "dos"].includes(meilleureVue(p, "haut")), `${nom} : vue de repos de la zone Haut`);
}

const nf = (aMesurer as any).mesures.filter(estNf);
verifie(nf.length === 1 && nf[0].valeur === null, "femme-a-mesurer : 1 mesure a reprendre (carrure dos), sans chiffre");
verifie((femme as any).mesures.every((m: any) => !estNf(m)), "femme : aucune mesure a reprendre");
verifie(libelleCourt({ libelle: "Tour de dessus de poitrine" } as any) === "Tour dessus poitrine", "noms trop longs raccourcis");
verifie(libelleCourt({ libelle: "Longueur dos (taille dos)" } as any) === "Longueur dos", "parenthese retiree");
process.exit(echecs ? 1 : 0);
