/**
 * Memoire de la position de defilement d'une liste (logique pure, testee a part :
 * scrollMemo.test.mts).
 *
 *  - pendant le defilement : enregistrement differe (200 ms apres le dernier
 *    mouvement), pour ne pas ecrire a chaque pixel ;
 *  - au toucher (`pointerdown`) et au clic : enregistrement IMMEDIAT de la
 *    position courante, sans attendre. Un defilement rapide suivi d'un toucher
 *    sur un modele garde donc la position exacte du toucher ;
 *  - un defilement transitoire juste apres le toucher (focus, element amene a
 *    l'ecran, ouverture de la fiche) n'ecrase pas cette position : les
 *    enregistrements sont suspendus 1,5 s ;
 *  - si le toucher devient un geste de defilement (`pointercancel` : le
 *    navigateur prend la main sur un doigt qui glisse), la suspension est levee.
 */

export interface Horloge {
  now(): number;
  setTimer(fn: () => void, ms: number): number;
  clearTimer(id: number): void;
}

export const DELAI_MS = 200;
export const SUSPENSION_MS = 1500;

export function creerMemoireDefilement(lireY: () => number, ecrire: (y: number) => void, h: Horloge) {
  let timer = 0;
  let suspenduJusqua = 0;

  const annuler = () => {
    if (timer) h.clearTimer(timer);
    timer = 0;
  };
  const differe = (ms: number) => {
    annuler();
    timer = h.setTimer(() => {
      timer = 0;
      ecrire(lireY());
    }, ms);
  };
  const figer = () => {
    annuler();
    ecrire(lireY());
    suspenduJusqua = h.now() + SUSPENSION_MS;
  };

  return {
    surDefilement() {
      if (h.now() < suspenduJusqua) return; // defilement transitoire apres un toucher : ignore
      differe(DELAI_MS);
    },
    surToucher: figer,
    surClic: figer,
    surAnnulation() {
      suspenduJusqua = 0;
    },
    arreter: annuler,
  };
}
