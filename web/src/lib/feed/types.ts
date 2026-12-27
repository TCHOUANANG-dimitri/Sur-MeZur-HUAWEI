/**
 * Types du fil de modeles et de la recherche : forme exacte du contrat
 * (Coordination/FIL_ET_RECHERCHE.md, section « Contrat », version 1).
 * Aucun ecran ne lit autre chose que ces types.
 */

export interface CardImage {
  url: string;
  width: number | null;
  height: number | null;
  /** Couleur moyenne `#rrggbb` : fond d'attente avant l'arrivee de l'image. */
  color: string | null;
  thumb_url: string | null;
}

export interface CardReason {
  code: string;
  text: string;
  text_en?: string | null;
}

export interface Card {
  id: string;
  name: string;
  name_en?: string | null;
  description?: string | null;
  description_en?: string | null;
  category: { id: string; name: string; gender: string };
  image: CardImage | null;
  like_count: number;
  /** « Enregistre » (le « j'aime » existant). */
  liked_by_me: boolean;
  reasons: CardReason[];
  slot: "perso" | "decouverte" | "nouveau" | null;
}

export interface FeedPage {
  feed_id: string;
  mode: "perso" | "visiteur" | "repli";
  items: Card[];
  next_cursor: string | null;
}

export interface Idea {
  text: string;
  kind: string;
  count: number;
}

export interface Ideas {
  recent: { id: string; text: string }[];
  ideas: Idea[];
}

export interface Suggestion {
  text: string;
  kind: string;
  count: number;
  recent: boolean;
}

export interface Chip {
  key: string;
  family: string;
  label: string;
  count: number;
  active: boolean;
}

export interface SearchPage {
  q: string;
  total: number;
  items: Card[];
  next_cursor: string | null;
  chips: Chip[];
  did_you_mean: string | null;
}

export interface SimilarPage {
  items: Card[];
  next_cursor: string | null;
}

/** Parametres communs : la liste locale d'un visiteur (rien n'est garde
 *  sur le serveur, voir lib/feed/local.ts). */
export interface Hints {
  hint_models?: string[];
  hint_terms?: string[];
  hint_less?: string[];
}

export type SearchSource = "typed" | "suggest" | "recent" | "idea" | "chip";
