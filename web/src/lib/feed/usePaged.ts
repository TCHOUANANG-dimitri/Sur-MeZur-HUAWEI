"use client";

/**
 * Liste de cartes paginee par curseur, a defilement continu.
 *
 *  - fil stable : on n'ajoute que des cartes jamais vues (dedoublonnage par
 *    identifiant) ;
 *  - position retrouvee : les pages deja recues et le defilement sont gardes
 *    en memoire sous une cle (la requete) ; revenir d'une fiche rend la meme
 *    liste, a la meme place, sans rappeler le serveur (sauf apres 20 min) ;
 *  - rien de bloquant : un changement de requete garde l'ancienne liste a
 *    l'ecran (attenuee) jusqu'a l'arrivee de la nouvelle, donc pas de saut ;
 *  - erreurs : message et bouton « Reessayer », la liste deja chargee reste.
 */

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Card } from "./types";
import { creerMemoireDefilement } from "./scrollMemo";

export interface PageResult<M> {
  items: Card[];
  next_cursor: string | null;
  meta: M;
  /** Liste de repli (le serveur du fil ne repond pas) : gardee 1 minute seulement, pour que le fil reprenne vite. */
  volatile?: boolean;
}

interface Snap<M> {
  items: Card[];
  cursor: string | null;
  meta: M | null;
  scrollY: number;
  at: number;
}

const STORE = new Map<string, Snap<unknown>>();
const MAX_AGE = 20 * 60 * 1000;
const MAX_AGE_REPLI = 60 * 1000;
const MAX_SNAPS = 12;

function remember<M>(key: string, snap: Snap<M>) {
  STORE.delete(key);
  STORE.set(key, snap);
  while (STORE.size > MAX_SNAPS) STORE.delete(STORE.keys().next().value as string);
}

/** Vide la memoire des listes (apres un geste qui change leur contenu). */
export function forgetLists(): void {
  STORE.clear();
}

export function usePaged<M>(key: string, load: (cursor: string | null) => Promise<PageResult<M>>, opts: { enabled?: boolean } = {}) {
  const enabled = opts.enabled ?? true;
  const fresh = (): Snap<M> | null => {
    const s = STORE.get(key) as Snap<M> | undefined;
    return s && Date.now() - s.at < MAX_AGE ? s : null;
  };
  const [state, setState] = useState<{ items: Card[]; cursor: string | null; meta: M | null }>(() => {
    const s = typeof window === "undefined" ? null : fresh();
    return s ? { items: s.items, cursor: s.cursor, meta: s.meta } : { items: [], cursor: null, meta: null };
  });
  const [status, setStatus] = useState<"idle" | "loading" | "more" | "error">(() => (fresh() || !enabled ? "idle" : "loading"));
  const [error, setError] = useState("");
  const [stale, setStale] = useState(false);
  const run = useRef(0);
  // Liste de repli : on ne la garde qu'une minute (voir PageResult.volatile).
  const volatile = useRef(false);
  const ageDe = () => (volatile.current ? Date.now() - (MAX_AGE - MAX_AGE_REPLI) : Date.now());
  const loadRef = useRef(load);
  loadRef.current = load;
  const stateRef = useRef(state);
  stateRef.current = state;
  const keyRef = useRef(key);
  const restore = useRef<number | null>(fresh()?.scrollY ?? null);

  const fetchFirst = useCallback(() => {
    const id = ++run.current;
    setStatus("loading");
    setError("");
    loadRef
      .current(null)
      .then((r) => {
        if (id !== run.current) return;
        volatile.current = !!r.volatile;
        setState({ items: dedupe(r.items), cursor: r.next_cursor, meta: r.meta });
        setStale(false);
        setStatus("idle");
        remember(keyRef.current, { items: dedupe(r.items), cursor: r.next_cursor, meta: r.meta, scrollY: 0, at: ageDe() });
      })
      .catch((e) => {
        if (id !== run.current) return;
        setError(e instanceof Error ? e.message : "");
        setStale(false);
        setStatus("error");
      });
  }, []);

  // Changement de requete (mot, pastille, categorie) : memoire, sinon chargement.
  const first = useRef(true);
  useEffect(() => {
    keyRef.current = key;
    if (!enabled) return;
    const s = fresh();
    if (first.current) {
      first.current = false;
      if (s) return; // deja restaure a l'initialisation
    } else if (s) {
      run.current++;
      setState({ items: s.items, cursor: s.cursor, meta: s.meta });
      setStatus("idle");
      setStale(false);
      restore.current = s.scrollY;
      return;
    } else {
      setStale(stateRef.current.items.length > 0); // l'ancienne liste reste, attenuee
    }
    fetchFirst();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled]);

  // Retour sur une liste connue : meme position, apres la mise en page
  // (les cartes ont leur place reservee, la hauteur est donc exacte).
  // La grille mesure sa largeur dans son propre effet de mise en page : on
  // restaure au tour suivant, une fois le nombre de colonnes applique.
  useLayoutEffect(() => {
    if (restore.current === null || !state.items.length) return;
    const frame = requestAnimationFrame(() => {
      if (restore.current === null) return;
      window.scrollTo(0, restore.current);
      restore.current = null;
    });
    return () => cancelAnimationFrame(frame);
  }, [state.items.length]);

  // Position gardee pendant le defilement (differe) et AU TOUCHER (immediat) : voir
  // scrollMemo.ts. Un defilement rapide suivi d'un toucher sur un modele garde la
  // position du toucher ; un defilement transitoire juste apres (focus, element
  // amene a l'ecran) ne l'ecrase pas.
  useEffect(() => {
    const memo = creerMemoireDefilement(
      () => window.scrollY,
      (y) => {
        const s = STORE.get(keyRef.current) as Snap<M> | undefined;
        if (s) s.scrollY = y;
      },
      { now: () => Date.now(), setTimer: (fn, ms) => window.setTimeout(fn, ms), clearTimer: (id) => window.clearTimeout(id) },
    );
    const surDefilement = () => memo.surDefilement();
    const surToucher = () => memo.surToucher();
    const surClic = () => memo.surClic();
    const surAnnulation = () => memo.surAnnulation();
    window.addEventListener("scroll", surDefilement, { passive: true });
    window.addEventListener("pointerdown", surToucher, true);
    window.addEventListener("pointercancel", surAnnulation, true);
    window.addEventListener("click", surClic, true);
    return () => {
      window.removeEventListener("scroll", surDefilement);
      window.removeEventListener("pointerdown", surToucher, true);
      window.removeEventListener("pointercancel", surAnnulation, true);
      window.removeEventListener("click", surClic, true);
      memo.arreter();
    };
  }, []);

  // Garde la liste courante en memoire (pages ajoutees comprises).
  useEffect(() => {
    if (!state.items.length && !state.meta) return;
    if (status === "loading") return;
    const prev = STORE.get(keyRef.current) as Snap<M> | undefined;
    remember(keyRef.current, { items: state.items, cursor: state.cursor, meta: state.meta, scrollY: prev?.scrollY ?? 0, at: prev?.at ?? ageDe() });
  }, [state, status]);

  const loadMore = useCallback(() => {
    const cur = stateRef.current.cursor;
    if (!cur || status === "more" || status === "loading") return;
    const id = ++run.current;
    setStatus("more");
    loadRef
      .current(cur)
      .then((r) => {
        if (id !== run.current) return;
        if (r.volatile) volatile.current = true;
        setState((s) => {
          const seen = new Set(s.items.map((c) => c.id));
          return { items: [...s.items, ...dedupe(r.items).filter((c) => !seen.has(c.id))], cursor: r.next_cursor, meta: s.meta ?? r.meta };
        });
        setStatus("idle");
      })
      .catch((e) => {
        if (id !== run.current) return;
        setError(e instanceof Error ? e.message : "");
        setStatus("error");
      });
  }, [status]);

  const patch = useCallback((fn: (items: Card[]) => Card[]) => setState((s) => ({ ...s, items: fn(s.items) })), []);

  return {
    items: state.items,
    meta: state.meta,
    hasMore: state.cursor !== null,
    status,
    error,
    stale,
    loadMore,
    retry: state.items.length ? loadMore : fetchFirst,
    refresh: () => {
      STORE.delete(keyRef.current);
      fetchFirst();
    },
    patch,
  };
}

function dedupe(items: Card[]): Card[] {
  const seen = new Set<string>();
  return items.filter((c) => (seen.has(c.id) ? false : (seen.add(c.id), true)));
}
