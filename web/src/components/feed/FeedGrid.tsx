"use client";

/**
 * Grille de cartes a hauteurs variables (colonnes), a defilement continu.
 *
 * Aucun saut de mise en page :
 *  - chaque image a sa place reservee d'avance (`aspect-ratio` = dimensions
 *    reelles du contrat, 3/4 si inconnues) et une couleur d'attente ;
 *  - une carte est rangee une fois pour toutes dans la colonne la plus courte
 *    (calcul pur sur les rapports, donc ajouter des pages n'en deplace aucune) ;
 *  - le nombre de colonnes ne change qu'au redimensionnement.
 * Le chargement des pages suivantes part avant le bas de la liste (sentinelle).
 */

import Link from "next/link";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { feedSource } from "@/lib/feed/source";
import { libelleCategorie } from "@/lib/categories";
import { addLess, removeLess } from "@/lib/feed/local";
import { CatalogApi } from "@/lib/api/endpoints";
import type { Card } from "@/lib/feed/types";
import { cacheModels, rememberSuite } from "@/lib/modelSuite";
import { rememberOpened } from "@/lib/feed/local";
import { IconHeart, IconClose, IconRetry } from "@/components/icons";
import { nomModele } from "@/lib/modelText";
import { tr, langue } from "@/lib/i18n";
import { cardToModel } from "@/lib/feed/convert";
import { track } from "@/lib/feed/events";

const CAPTION = 44; // px : nom + categorie (une ligne chacun)
const REASON = 16; // px : ligne « Parce que... »
const GAP = 12;

function columnsFor(width: number): number {
  if (width >= 1180) return 5;
  if (width >= 900) return 4;
  if (width >= 600) return 3;
  return 2;
}

export const ratioOf = (c: Card) => (c.image?.width && c.image?.height ? c.image.height / c.image.width : 4 / 3);

export function FeedGrid({
  items,
  hasMore,
  loading,
  error,
  onMore,
  onRetry,
  stale,
  onItems,
  endLabel,
  suiteIds,
}: {
  items: Card[];
  hasMore: boolean;
  loading: boolean;
  error: string;
  onMore: () => void;
  onRetry: () => void;
  /** Liste en cours de remplacement (nouvelle requete) : attenuee, non cliquable. */
  stale?: boolean;
  onItems: (fn: (items: Card[]) => Card[]) => void;
  endLabel?: string;
  suiteIds?: string[];
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(390);
  // Mesure avant le premier rendu : le nombre de colonnes ne change pas apres
  // coup, donc aucun saut de mise en page ni de defilement au chargement.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setWidth(el.clientWidth || 390);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const cols = columnsFor(width);
  const columns = useMemo(() => {
    const colW = (width - GAP * (cols - 1)) / cols;
    const out: Card[][] = Array.from({ length: cols }, () => []);
    const h = new Array(cols).fill(0);
    for (const c of items) {
      let k = 0;
      for (let i = 1; i < cols; i++) if (h[i] < h[k] - 0.5) k = i;
      out[k].push(c);
      h[k] += ratioOf(c) * colW + CAPTION + (c.reasons.length ? REASON : 0) + GAP;
    }
    return out;
  }, [items, cols, width]);

  // Sentinelle : la page suivante part 900 px avant la fin.
  const sentinel = useRef<HTMLDivElement>(null);
  const moreRef = useRef(onMore);
  moreRef.current = onMore;
  useEffect(() => {
    const el = sentinel.current;
    if (!el || !hasMore) return;
    const io = new IntersectionObserver((e) => e.some((x) => x.isIntersecting) && moreRef.current(), { rootMargin: "900px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [hasMore, items.length]);

  const ids = suiteIds ?? items.map((c) => c.id);
  const positions = useMemo(() => new Map(items.map((c, i) => [c.id, i])), [items]);
  const remove = useCallback((id: string) => onItems((l) => l.filter((c) => c.id !== id)), [onItems]);

  return (
    <div className={`feedWrap ${stale ? "feedStale" : ""}`} aria-busy={stale || loading} inert={stale ? true : undefined}>
      <div ref={ref} className="feedCols" style={{ gap: GAP }}>
        {columns.map((col, i) => (
          <ul key={i} className="feedCol" style={{ gap: GAP }}>
            {col.map((c) => (
              <li key={c.id}>
                <FeedCard card={c} position={positions.get(c.id) ?? 0} suite={ids} onRemoved={remove} onSavedChange={(id, v) => onItems((l) => l.map((x) => (x.id === id ? { ...x, liked_by_me: v } : x)))} />
              </li>
            ))}
          </ul>
        ))}
      </div>

      {/* Squelettes a la place des cartes attendues : meme rapports que de vraies cartes. */}
      {loading && !items.length && <FeedSkeleton cols={cols} />}
      {loading && items.length > 0 && <div className="feedMore" role="status">{tr("Chargement…", "Loading…")}</div>}
      {error && (
        <div className="feedMore" role="alert">
          <span>{error || tr("Les modèles n'ont pas pu être chargés.", "Styles could not be loaded.")}</span>
          <button type="button" className="feedRetry" onClick={onRetry}>
            <IconRetry size={16} aria-hidden /> {tr("Réessayer", "Try again")}
          </button>
        </div>
      )}
      <div ref={sentinel} className="feedSentinel" aria-hidden />
      {!hasMore && !loading && !error && items.length > 0 && <p className="feedEnd muted">{endLabel ?? tr("Vous avez tout vu pour le moment.", "You have seen everything for now.")}</p>}
    </div>
  );
}

function FeedSkeleton({ cols }: { cols: number }) {
  const ratios = [1.4, 1.2, 1.55, 1.3, 1.5, 1.25, 1.45, 1.35, 1.6, 1.2];
  return (
    <div className="feedCols" style={{ gap: GAP }} aria-hidden>
      {Array.from({ length: cols }, (_, c) => (
        <ul key={c} className="feedCol" style={{ gap: GAP }}>
          {ratios.slice(c, c + 3).map((r, i) => (
            <li key={i}>
              <div className="feedImg feedSkel" style={{ aspectRatio: `1 / ${r}` }} />
              <div className="feedCap"><span className="feedSkelLine" /><span className="feedSkelLine feedSkelShort" /></div>
            </li>
          ))}
        </ul>
      ))}
    </div>
  );
}

/** Temps ou la moitie au moins de la carte est a l'ecran ; envoye au-dela de 1,5 s. */
function useViewTime(ref: React.RefObject<HTMLElement | null>, id: string, position: number) {
  const pos = useRef(position);
  pos.current = position;
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    let since = 0;
    const stop = () => {
      if (!since) return;
      const ms = Math.min(Math.round(performance.now() - since), 60_000);
      since = 0;
      if (ms >= 1500) track("view", id, { duration_ms: ms, position: pos.current });
    };
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (e.isIntersecting && e.intersectionRatio >= 0.5) since ||= performance.now();
          else stop();
        }
      },
      { threshold: [0, 0.5] },
    );
    io.observe(el);
    const vis = () => document.visibilityState === "hidden" && stop();
    document.addEventListener("visibilitychange", vis);
    return () => {
      io.disconnect();
      document.removeEventListener("visibilitychange", vis);
      stop();
    };
  }, [ref, id]);
}

function FeedCard({
  card,
  position,
  suite,
  onRemoved,
  onSavedChange,
}: {
  card: Card;
  position: number;
  suite: string[];
  onRemoved: (id: string) => void;
  onSavedChange: (id: string, saved: boolean) => void;
}) {
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [menu, setMenu] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [busy, setBusy] = useState(false);
  const img = card.image;
  const name = nomModele(card);
  const reason = card.reasons[0] ? (langue() === "en" && card.reasons[0].text_en ? card.reasons[0].text_en : card.reasons[0].text) : null;
  const ratio = ratioOf(card);
  const articleRef = useRef<HTMLElement>(null);
  useViewTime(articleRef, card.id, position);

  async function toggleSave(e: React.MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (busy) return;
    const next = !card.liked_by_me;
    onSavedChange(card.id, next);
    setBusy(true);
    try {
      if (next) await CatalogApi.like(card.id);
      else await CatalogApi.unlike(card.id);
    } catch {
      onSavedChange(card.id, !next);
    } finally {
      setBusy(false);
    }
  }

  function less() {
    setMenu(false);
    setHidden(true);
    void feedSource.less(card.id, true);
  }
  function undo() {
    setHidden(false);
    removeLess(card.id);
    void feedSource.less(card.id, false);
  }

  if (hidden) {
    return (
      <div className="feedHidden" style={{ aspectRatio: `1 / ${ratio}` }} role="status">
        <p>{tr("Nous vous montrerons moins de modèles comme celui-ci.", "We will show you fewer styles like this one.")}</p>
        <div>
          <button type="button" className="feedLink" onClick={undo}>{tr("Annuler", "Undo")}</button>
          <button type="button" className="feedLink" onClick={() => (addLess(card.id), onRemoved(card.id))}>{tr("Fermer", "Dismiss")}</button>
        </div>
      </div>
    );
  }

  return (
    <article ref={articleRef} className={`feedCard ${reason ? "feedHasReason" : ""}`} onKeyDown={(e) => e.key === "Escape" && setMenu(false)}>
      <Link
        href={`/modeles/${card.id}`}
        className="feedLinkBox"
        onClick={() => {
          rememberSuite(suite);
          rememberOpened(card.id);
          track("open", card.id);
          cacheModels([cardToModel(card)]);
        }}
        aria-label={name}
      >
        <div className="feedImg" style={{ aspectRatio: `1 / ${ratio}`, backgroundColor: img?.color ?? "var(--craie)" }}>
          {img && !failed && (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={img.thumb_url ?? img.url}
              alt=""
              width={img.width ?? 736}
              height={img.height ?? Math.round(736 * ratio)}
              loading="lazy"
              decoding="async"
              className={loaded ? "feedImgOn" : ""}
              onLoad={() => setLoaded(true)}
              onError={() => setFailed(true)}
            />
          )}
        </div>
        <div className="feedCap">
          <span className="feedName">{name}</span>
          <span className="feedCat">{libelleCategorie(card.category?.name)}</span>
          {reason && <span className="feedReason">{reason}</span>}
        </div>
      </Link>
      <button
        type="button"
        className={`feedSave ${card.liked_by_me ? "feedSaveOn" : ""}`}
        onClick={toggleSave}
        aria-pressed={card.liked_by_me}
        aria-label={card.liked_by_me ? tr(`Retirer ${name} des enregistrés`, `Remove ${name} from saved`) : tr(`Enregistrer ${name}`, `Save ${name}`)}
      >
        <IconHeart size={18} strokeWidth={2.2} aria-hidden />
      </button>
      <button
        type="button"
        className="feedMenuBtn"
        onClick={() => setMenu((v) => !v)}
        aria-haspopup="true"
        aria-expanded={menu}
        aria-label={tr(`Plus d'options pour ${name}`, `More options for ${name}`)}
      >
        <span aria-hidden>···</span>
      </button>
      {menu && (
        <div className="feedMenu" role="menu">
          <button type="button" role="menuitem" onClick={less} autoFocus>
            <IconClose size={16} aria-hidden /> {tr("Moins de modèles comme celui-ci", "Fewer styles like this")}
          </button>
        </div>
      )}
    </article>
  );
}
