// Contrôle du contenu du guide du drapé libre : node scripts/test_guide_drape.mjs
import assert from "node:assert/strict";
import { etapesDrape, lireDrapeLibre, pointsAttache } from "../src/lib/guideDrape.ts";

const journal = (variante, reglages) => [{ id: "autre" }, { id: "drape_libre", variante, reglages }];
const defaut = { largeur_tissu_cm: 60, ampleur: 2, marge_ourlet_cm: 4, sens_tissu: "biais" };

assert.equal(lireDrapeLibre(undefined), null);
assert.equal(lireDrapeLibre([]), null);
assert.equal(lireDrapeLibre([{ id: "drape" }]), null);

let n = 0;
for (const variante of ["buste", "hanche"]) {
  for (const sens of ["biais", "droit_fil"]) {
    for (const marge of [0, 4]) {
      const d = lireDrapeLibre(journal(variante, { ...defaut, sens_tissu: sens, marge_ourlet_cm: marge }));
      const etapes = etapesDrape(d);
      assert.equal(etapes.length, 8);
      assert.deepEqual(etapes.map((e) => e.cle), ["base", "sens", "attache", "plis", "epingles", "aplomb", "marques", "coudre"]);
      for (const e of etapes) {
        for (const langue of [0, 1]) {
          assert.ok(e.titre[langue].length > 0 && e.texte[langue].length > 0);
          assert.ok(e.texte[langue].length <= 240, `étape trop longue : ${e.cle} (${e.texte[langue].length})`);
        }
        // vouvoiement : aucun tutoiement
        assert.doesNotMatch(e.titre[0] + " " + e.texte[0], /(^|[\s'’(])(tu|ton|ta|tes|toi|te)(?=[\s,.:;!?]|$)/i);
        // aucun chiffre hors des réglages du moteur, du numéro de l'extrémité et des 45° du biais
        const chiffres = (e.texte[0].match(/\d+/g) ?? []).map(Number);
        for (const c of chiffres) assert.ok([1, 45, 60, marge].includes(c), `chiffre sans source : ${c} (${e.cle})`);
      }
      const tout = etapes.map((e) => e.texte[0]).join(" ");
      assert.equal(tout.includes("45°"), sens === "biais");
      assert.equal(tout.includes("cm d'ourlet"), marge > 0);
      assert.equal(/puis à C/.test(tout), variante === "buste");
      assert.match(tout, /à ajuster sur le mannequin/);
      assert.equal(pointsAttache(variante).length, variante === "buste" ? 3 : 2);
      n++;
    }
  }
}
console.log(`guide du drapé libre : ${n} combinaisons, 8 étapes chacune — OK`);
