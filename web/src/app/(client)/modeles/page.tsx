"use client";

/**
 * Modeles : un fil personnel (defilement continu, grille a hauteurs variables)
 * et une recherche guidee, sur le meme principe que les grandes galeries
 * d'inspiration. Trois vues, toutes dans l'URL (partageables, le retour
 * arriere les restitue, la position est retrouvee) :
 *
 *  - le fil : `/modeles` ;
 *  - la recherche : `?q=kaba&chips=occasion:mariage,tissu:lace` ; chaque
 *    pastille affine sans recharger la page ;
 *  - une categorie ou les enregistres : `?categorie=...`, `?favoris=1`
 *    (routes existantes du catalogue).
 *
 * Les donnees viennent de `lib/feed/source` (contrat de M4, repli sur l'ordre
 * simple si le calcul ne repond pas).
 */

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { CatalogApi } from "@/lib/api/endpoints";
import { libelleCategorie } from "@/lib/categories";
import type { Category } from "@/lib/api/types";
import { feedSource, cardFromModel } from "@/lib/feed/source";
import { rememberTerm } from "@/lib/feed/local";
import { usePaged, type PageResult } from "@/lib/feed/usePaged";
import type { Chip, SearchSource } from "@/lib/feed/types";
import { FeedGrid } from "@/components/feed/FeedGrid";
import { SearchBox } from "@/components/feed/SearchBox";
import { FeedConsent } from "@/components/feed/FeedConsent";
import { getSelection, onSelectionChange } from "@/lib/selection";
import { Button, EmptyState, PageHeader } from "@/components/ui";
import { IconClose, IconModels, IconSearch } from "@/components/icons";
import { tr } from "@/lib/i18n";

const GENRES: Record<string, [string, string]> = { female: ["Femme", "Women"], male: ["Homme", "Men"], unisex: ["Mixte", "Unisex"] };

function categoryLabel(c: Category, all: Category[]): string {
  const homonyme = all.some((o) => o.id !== c.id && o.name === c.name);
  const nom = libelleCategorie(c.name);
  return homonyme && GENRES[c.gender] ? `${nom} · ${tr(...GENRES[c.gender])}` : nom;
}

interface SearchMeta {
  total: number;
  chips: Chip[];
  didYouMean: string | null;
}

function GalerieInner() {
  const router = useRouter();
  const params = useSearchParams();

  const q = (params.get("q") ?? "").trim();
  const chips = useMemo(() => (params.get("chips") ?? "").split(",").filter(Boolean), [params]);
  const src = (params.get("src") as SearchSource | null) ?? "typed";
  const categoryId = params.get("categorie");
  const likedOnly = params.get("favoris") === "1";
  const popular = params.get("tri") === "populaire";
  const mode: "recherche" | "liste" | "fil" = q || chips.length ? "recherche" : categoryId || likedOnly || popular ? "liste" : "fil";

  const [text, setText] = useState(q);
  const [categories, setCategories] = useState<Category[]>([]);
  const [selection, setSelection] = useState<string[]>([]);

  useEffect(() => setText(q), [q]);
  useEffect(() => {
    CatalogApi.categories().then(setCategories).catch(() => setCategories([]));
  }, []);
  useEffect(() => {
    const sync = () => setSelection(getSelection());
    sync();
    return onSelectionChange(sync);
  }, []);

  const go = useCallback(
    (next: URLSearchParams, replace = false) => {
      const url = `/modeles${next.size ? `?${next}` : ""}`;
      if (replace) router.replace(url, { scroll: false });
      else router.push(url, { scroll: false });
    },
    [router]
  );

  function submitSearch(value: string, from: SearchSource) {
    const v = value.trim();
    if (!v) return;
    rememberTerm(v);
    const next = new URLSearchParams();
    next.set("q", v);
    next.set("src", from);
    go(next);
  }

  function toggleChip(key: string) {
    const next = new URLSearchParams(params.toString());
    const now = chips.includes(key) ? chips.filter((k) => k !== key) : [...chips, key];
    if (now.length) next.set("chips", now.join(","));
    else next.delete("chips");
    if (!now.length && !q) next.delete("src");
    go(next, true);
  }

  // --- Les trois sources de cartes, une seule liste affichee -----------------
  const feedKey = "fil";
  const searchKey = `rech|${q}|${chips.join(",")}`;
  const listKey = `liste|${categoryId ?? ""}|${likedOnly ? 1 : 0}|${popular ? "p" : "r"}`;
  const key = mode === "fil" ? feedKey : mode === "recherche" ? searchKey : listKey;

  const load = useCallback(
    async (cursor: string | null): Promise<PageResult<SearchMeta | null>> => {
      if (mode === "fil") {
        const r = await feedSource.feed({ cursor });
        return { items: r.items, next_cursor: r.next_cursor, meta: null, volatile: r.mode === "repli" };
      }
      if (mode === "recherche") {
        const r = await feedSource.search({ q, chips, cursor, src });
        return { items: r.items, next_cursor: r.next_cursor, meta: { total: r.total, chips: r.chips, didYouMean: r.did_you_mean } };
      }
      const list = await CatalogApi.models({
        ...(categoryId ? { category_id: categoryId } : {}),
        ...(likedOnly ? { liked_only: true } : {}),
        sort: popular ? "popular" : "recent",
      });
      return { items: list.map(cardFromModel), next_cursor: null, meta: null };
    },
    [mode, q, chips, src, categoryId, likedOnly, popular]
  );

  const feed = usePaged<SearchMeta | null>(key, load);
  const meta = feed.meta;
  const loadingFirst = feed.status === "loading" && feed.items.length === 0;
  const empty = feed.status === "idle" && feed.items.length === 0;

  const title = likedOnly ? tr("Modèles enregistrés", "Saved styles") : popular ? tr("Les plus aimés", "Most liked") : tr("Modèles", "Styles");

  return (
    <>
      <PageHeader title={title} />
      <div className="container section feedPage">
        <FeedConsent />
        <SearchBox value={text} onValueChange={setText} onSubmit={submitSearch} />

        {/* Entrees du fil : « Pour vous », enregistres, categories (defilement horizontal). */}
        <div className="feedPills" role="group" aria-label={tr("Parcourir", "Browse")}>
          <button type="button" className={`chip ${mode === "fil" ? "chipActive" : ""}`} aria-pressed={mode === "fil"} onClick={() => go(new URLSearchParams())}>
            {tr("Pour vous", "For you")}
          </button>
          <button type="button" className={`chip ${likedOnly ? "chipActive" : ""}`} aria-pressed={likedOnly} onClick={() => go(new URLSearchParams(likedOnly ? "" : "favoris=1"))}>
            {tr("Enregistrés", "Saved")}
          </button>
          <button type="button" className={`chip ${popular ? "chipActive" : ""}`} aria-pressed={popular} onClick={() => go(new URLSearchParams(popular ? "" : "tri=populaire"))}>
            {tr("Les plus aimés", "Most liked")}
          </button>
          {categories.map((c) => (
            <button
              key={c.id}
              type="button"
              className={`chip ${categoryId === c.id ? "chipActive" : ""}`}
              aria-pressed={categoryId === c.id}
              onClick={() => go(new URLSearchParams(categoryId === c.id ? "" : `categorie=${c.id}`))}
            >
              {categoryLabel(c, categories)}
            </button>
          ))}
        </div>

        {mode === "recherche" && (
          <div className="feedResults">
            <p className="feedCount" role="status" aria-live="polite">
              {meta ? tr(`${meta.total} modèle${meta.total > 1 ? "s" : ""}${q ? ` pour « ${q} »` : ""}`, `${meta.total} style${meta.total === 1 ? "" : "s"}${q ? ` for “${q}”` : ""}`) : " "}
            </p>
            {/* Pastilles pour preciser : actives en tete, chacune affine sans recharger. */}
            {meta && meta.chips.length > 0 && (
              <div className="feedPills" role="group" aria-label={tr("Préciser la recherche", "Refine the search")}>
                {meta.chips.map((c) => (
                  <button key={c.key} type="button" className={`chip ${c.active ? "chipActive" : ""}`} aria-pressed={c.active} onClick={() => toggleChip(c.key)}>
                    {c.label}
                    {c.active ? <IconClose size={14} aria-hidden style={{ marginLeft: 6, verticalAlign: "-2px" }} /> : <span className="chipCount"> {c.count}</span>}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {selection.length > 0 && mode !== "recherche" && (
          <div className="selectionBar">
            <IconModels size={18} aria-hidden />
            <span>
              {tr(
                `${selection.length} modèle${selection.length > 1 ? "s" : ""} dans votre sélection`,
                `${selection.length} style${selection.length > 1 ? "s" : ""} selected`
              )}
            </span>
          </div>
        )}

        {empty ? (
          mode === "recherche" ? (
            <EmptyState
              icon={<IconSearch size={30} strokeWidth={1.6} />}
              title={tr("Aucun modèle pour cette recherche", "No style for this search")}
              body={
                meta?.didYouMean
                  ? undefined
                  : tr("Essayez un mot plus court ou une autre idée : kaba, mariage, dentelle.", "Try a shorter word or another idea: kaba, wedding, lace.")
              }
              action={
                meta?.didYouMean ? (
                  <Button variant="secondary" onClick={() => submitSearch(meta.didYouMean!, "typed")}>
                    {tr(`Chercher « ${meta.didYouMean} »`, `Search “${meta.didYouMean}”`)}
                  </Button>
                ) : (
                  <Button variant="ghost" onClick={() => go(new URLSearchParams())}>{tr("Retour au fil", "Back to your feed")}</Button>
                )
              }
            />
          ) : (
            <EmptyState
              icon={<IconSearch size={30} strokeWidth={1.6} />}
              title={likedOnly ? tr("Aucun modèle enregistré", "No saved styles") : tr("Aucun modèle", "No styles")}
              body={likedOnly ? tr("Touchez le cœur d'un modèle pour l'enregistrer : il reste ici.", "Tap the heart on a style to save it: it stays here.") : undefined}
              action={
                likedOnly ? (
                  <Button variant="secondary" onClick={() => go(new URLSearchParams())}>{tr("Découvrir des modèles", "Discover styles")}</Button>
                ) : (
                  <Link href="/modeles/proposer"><Button variant="ghost">{tr("Proposer un modèle", "Suggest a style")}</Button></Link>
                )
              }
            />
          )
        ) : (
          <FeedGrid
            items={feed.items}
            hasMore={feed.hasMore}
            loading={loadingFirst || feed.status === "more" || (feed.status === "loading" && feed.stale)}
            error={feed.status === "error" ? feed.error || tr("Les modèles n'ont pas pu être chargés.", "Styles could not be loaded.") : ""}
            onMore={feed.loadMore}
            onRetry={feed.retry}
            stale={feed.stale}
            onItems={feed.patch}
            endLabel={mode === "fil" ? tr("Vous avez tout vu pour le moment. Revenez plus tard : le fil se renouvelle.", "You have seen everything for now. Come back later: the feed renews itself.") : undefined}
          />
        )}
      </div>
    </>
  );
}

export default function Galerie() {
  // `useSearchParams` impose une frontiere Suspense en App Router.
  return (
    <Suspense fallback={null}>
      <GalerieInner />
    </Suspense>
  );
}
