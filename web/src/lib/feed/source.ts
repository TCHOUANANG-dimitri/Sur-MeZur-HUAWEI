/**
 * Source de donnees du fil et de la recherche : LE point d'entree unique des
 * ecrans (`feedSource`). Les routes du contrat (`/feed`, `/search/*`,
 * `/models/{id}/similar`...) sont ecrites par M4 ; tant qu'elles ne sont pas
 * en ligne, chaque appel retombe sur les routes existantes (ordre simple),
 * comme le contrat le prevoit (§ 8).
 *
 * Les reponses simulees du premier jet (`mock.ts`) ont ete supprimees le
 * 17/12 : l'ecran parle a la vraie API de M4 (branche reco-serveur).
 */

import { api, ApiError } from "@/lib/api/client";
import { CatalogApi } from "@/lib/api/endpoints";
import type { GarmentModel } from "@/lib/api/types";
import { hints as localHints, lessList, addLess, removeLess } from "./local";
import { setFeedId } from "./events";
import { debutDuCurseur, paramsPage, tranche } from "./repli";
import type { Card, FeedPage, Hints, Ideas, SearchPage, SearchSource, SimilarPage, Suggestion } from "./types";

export interface FeedSource {
  feed(o: { cursor?: string | null; gender?: string | null; limit?: number }): Promise<FeedPage>;
  ideas(): Promise<Ideas>;
  suggest(q: string): Promise<Suggestion[]>;
  search(o: { q: string; chips: string[]; cursor?: string | null; src?: SearchSource; limit?: number }): Promise<SearchPage>;
  similar(id: string, o: { cursor?: string | null; limit?: number }): Promise<SimilarPage>;
  less(id: string, on: boolean): Promise<void>;
}

/** Fiche de catalogue -> carte du contrat (repli : dimensions inconnues). */
export function cardFromModel(m: GarmentModel): Card {
  const url = m.photo_url ?? m.photos?.[0] ?? null;
  return {
    id: m.id,
    name: m.name,
    name_en: m.name_en,
    description: m.description,
    description_en: m.description_en,
    category: m.category,
    image: url ? { url, width: null, height: null, color: m.thumbnail_color || null, thumb_url: m.thumb_url ?? null } : null,
    like_count: m.like_count,
    liked_by_me: m.liked_by_me,
    reasons: [],
    slot: null,
  };
}

function qs(o: Record<string, string | number | undefined | null>, h: Hints = {}): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  if (h.hint_models?.length) p.set("hint_models", h.hint_models.join(","));
  if (h.hint_terms?.length) p.set("hint_terms", h.hint_terms.join(","));
  if (h.hint_less?.length) p.set("hint_less", h.hint_less.join(","));
  return p.toString();
}

/** Route absente ou en panne : on bascule sur le repli. Un 401/403/429 est
 *  traite comme une panne aussi : rien de bloquant (contrat § 8). */
const enRepli = (e: unknown) => !(e instanceof ApiError) || e.status !== 400;

function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return new Promise((resolve, reject) => {
    const t = window.setTimeout(() => reject(new Error("timeout")), ms);
    p.then((v) => (window.clearTimeout(t), resolve(v)), (e) => (window.clearTimeout(t), reject(e)));
  });
}

const real: FeedSource = {
  async feed({ cursor, gender, limit = 20 }) {
    try {
      const page = await withTimeout(api.get<FeedPage>(`/feed?${qs({ limit, cursor, gender }, localHints())}`), 10000);
      setFeedId(page.feed_id);
      return page;
    } catch (e) {
      if (!enRepli(e)) throw e;
      // Repli : ordre « curated » du catalogue, PAGINE par le serveur (`limit` + `offset`) et en vignettes
      // (`thumb_url`) quand elles existent : voir repli.ts.
      const debut = debutDuCurseur(cursor);
      const list = await CatalogApi.models({ sort: "curated", ...paramsPage(debut, limit) });
      const less = new Set(lessList());
      const page = tranche(list, debut, limit);
      return { feed_id: "repli", mode: "repli", items: page.items.filter((m) => !less.has(m.id)).map(cardFromModel), next_cursor: page.next_cursor };
    }
  },

  async ideas() {
    try {
      return await api.get<Ideas>("/search/ideas");
    } catch {
      return { recent: [], ideas: [] };
    }
  },

  async suggest(q) {
    try {
      return (await api.get<{ suggestions: Suggestion[] }>(`/search/suggest?${qs({ q, limit: 8 })}`)).suggestions;
    } catch {
      return [];
    }
  },

  async search({ q, chips, cursor, src = "typed", limit = 20 }) {
    try {
      return await api.get<SearchPage>(`/search?${qs({ q, chips: chips.join(","), cursor, src, limit }, localHints())}`);
    } catch (e) {
      if (!enRepli(e)) throw e;
      const list = await CatalogApi.models({ q });
      return { q, total: list.length, items: list.map(cardFromModel), next_cursor: null, chips: [], did_you_mean: null };
    }
  },

  async similar(id, { cursor, limit = 20 }) {
    try {
      return await api.get<SimilarPage>(`/models/${id}/similar?${qs({ limit, cursor }, { hint_less: lessList() })}`);
    } catch (e) {
      if (!enRepli(e)) throw e;
      const m = await CatalogApi.model(id);
      const list = await CatalogApi.models({ category_id: m.category.id });
      return { items: list.filter((x) => x.id !== id).map(cardFromModel), next_cursor: null };
    }
  },

  async less(id, on) {
    // Toujours note sur l'appareil : le visiteur l'envoie dans `hint_less`.
    if (on) addLess(id);
    else removeLess(id);
    try {
      if (on) await api.post(`/models/${id}/less`);
      else await api.delete(`/models/${id}/less`);
    } catch {
      /* route absente ou hors ligne : la liste locale suffit */
    }
  },
};

export const feedSource: FeedSource = real;
