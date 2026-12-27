/**
 * Repli pagine du fil (logique pure, testee a part : repli.test.mts).
 *
 * Quand la route `/feed` ne repond pas, on retombe sur `/models?sort=curated`.
 * Depuis le 23/12 cette route pagine pour de bon (`limit` + `offset`, serveur) et
 * donne `thumb_url` (vignette 360 px) : une page = `taille + 1` modeles demandes a
 * partir de `debut` ; le (taille + 1)-ieme ne sert qu'a savoir s'il y a une suite.
 * Plus de liste redemandee depuis le debut : chaque page ne charge que ses cartes.
 */

export const TAILLE_PAGE_REPLI = 20;
const PREFIXE = "repli:";

/** Position de départ portée par un curseur de repli (0 pour le premier appel ou un curseur du vrai fil). */
export function debutDuCurseur(cursor: string | null | undefined): number {
  if (!cursor || !cursor.startsWith(PREFIXE)) return 0;
  const n = Number(cursor.slice(PREFIXE.length));
  return Number.isInteger(n) && n >= 0 ? n : 0;
}

/** Parametres de la page qui commence a `debut` : un modele de plus que la page, pour savoir s'il y a une suite. */
export function paramsPage(debut: number, taille = TAILLE_PAGE_REPLI): { limit: number; offset: number } {
  return { limit: taille + 1, offset: debut };
}

/** `liste` = reponse de la route pour `paramsPage(debut, taille)` (deja decalee de `debut`). */
export function tranche<T>(liste: T[], debut: number, taille = TAILLE_PAGE_REPLI): { items: T[]; next_cursor: string | null } {
  return {
    items: liste.slice(0, taille),
    next_cursor: liste.length > taille ? `${PREFIXE}${debut + taille}` : null,
  };
}
