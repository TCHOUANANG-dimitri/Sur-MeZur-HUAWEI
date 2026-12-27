// Test sans dependance : `node --experimental-strip-types src/lib/feed/scrollMemo.test.mts`
// Defilement rapide puis toucher immediat sur un modele : la position du toucher est celle gardee.
import { creerMemoireDefilement, type Horloge } from "./scrollMemo.ts";

let echecs = 0;
const verifie = (ok: boolean, nom: string) => {
  console.log((ok ? "  ok   " : "  ECHEC ") + nom);
  if (!ok) echecs++;
};

/** Horloge simulee : le temps n'avance que par `avancer`. */
function horloge() {
  let t = 0, seq = 0;
  const timers = new Map<number, { at: number; fn: () => void }>();
  const h: Horloge = {
    now: () => t,
    setTimer: (fn, ms) => { timers.set(++seq, { at: t + ms, fn }); return seq; },
    clearTimer: (id) => { timers.delete(id); },
  };
  const avancer = (ms: number) => {
    const fin = t + ms;
    for (;;) {
      const prochain = [...timers.entries()].filter(([, v]) => v.at <= fin).sort((a, b) => a[1].at - b[1].at)[0];
      if (!prochain) break;
      t = prochain[1].at; timers.delete(prochain[0]); prochain[1].fn();
    }
    t = fin;
  };
  return { h, avancer };
}

function banc() {
  const { h, avancer } = horloge();
  let y = 0;
  const ecrits: number[] = [];
  const m = creerMemoireDefilement(() => y, (v) => ecrits.push(v), h);
  const defile = (v: number) => { y = v; m.surDefilement(); };
  return { m, avancer, defile, ecrits, y: () => y };
}

// 1. Defilement lent, puis arret : la position est gardee apres 200 ms.
{
  const b = banc();
  b.defile(400); b.avancer(100); b.defile(800); b.avancer(250);
  verifie(b.ecrits.at(-1) === 800, "defilement : position gardee 200 ms apres l'arret");
}

// 2. Defilement rapide puis toucher immediat (avant les 200 ms) : position du toucher gardee tout de suite.
{
  const b = banc();
  b.defile(1200); b.avancer(50); b.defile(3000); b.avancer(30);
  b.m.surToucher();
  verifie(b.ecrits.at(-1) === 3000, "toucher rapide : position du toucher ecrite immediatement (3000, pas 1200)");
  b.m.surClic();
  b.avancer(2000);
  verifie(b.ecrits.every((v) => v === 3000), "aucune position plus ancienne n'est ecrite apres coup");
}

// 3. Defilement transitoire apres le toucher (focus, ouverture de la fiche) : n'ecrase pas.
{
  const b = banc();
  b.defile(2500); b.avancer(300);
  b.m.surToucher();
  b.defile(2560); b.avancer(100); b.defile(0); b.avancer(3000);
  verifie(!b.ecrits.includes(0) && !b.ecrits.includes(2560), "defilement transitoire apres le toucher : position du toucher conservee");
}

// 4. Toucher qui devient un glissement (pointercancel) : le defilement suivant est bien garde.
{
  const b = banc();
  b.defile(500); b.avancer(300);
  b.m.surToucher();
  b.m.surAnnulation();
  b.defile(900); b.avancer(250);
  verifie(b.ecrits.at(-1) === 900, "toucher puis glissement : la position finale est gardee");
}

// 5. Apres la suspension, le defilement reprend normalement.
{
  const b = banc();
  b.defile(700); b.m.surToucher(); b.avancer(2000);
  b.defile(1000); b.avancer(250);
  verifie(b.ecrits.at(-1) === 1000, "apres 1,5 s, les enregistrements reprennent");
}

process.exit(echecs ? 1 : 0);
