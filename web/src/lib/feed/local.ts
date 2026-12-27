/**
 * Memoire locale de l'appareil : recherches recentes, modeles ouverts, « moins
 * comme celui-ci ». Elle ne part vers le serveur que dans les parametres
 * `hint_*` (20 elements au plus, sans identifiant de personne). Effacable en
 * un geste ; vide si le stockage est indisponible.
 */

import type { Hints } from "./types";

const K_TERMS = "smz_feed_terms";
const K_MODELS = "smz_feed_models";
const K_LESS = "smz_feed_less";
const MAX = 20;

function read(key: string): string[] {
  try {
    const v = JSON.parse(window.localStorage.getItem(key) ?? "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function write(key: string, list: string[]): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(list.slice(0, MAX)));
  } catch {
    /* stockage plein ou interdit : on continue sans memoire */
  }
}

const K_OFF = "smz_feed_off";

/** Refus de l'adaptation du fil : rien n'est plus note sur l'appareil. */
export function setLocalOff(off: boolean): void {
  try {
    if (off) window.localStorage.setItem(K_OFF, "1");
    else window.localStorage.removeItem(K_OFF);
  } catch {
    /* ignore */
  }
}
const isOff = () => {
  try {
    return window.localStorage.getItem(K_OFF) === "1";
  } catch {
    return false;
  }
};

function pushFront(key: string, value: string): void {
  if (isOff() && key !== K_LESS) return;
  write(key, [value, ...read(key).filter((x) => x !== value)]);
}

export const recentTerms = () => read(K_TERMS);
export const rememberTerm = (t: string) => t.trim() && pushFront(K_TERMS, t.trim());
export const forgetTerm = (t: string) => write(K_TERMS, read(K_TERMS).filter((x) => x !== t));
export const clearTerms = () => write(K_TERMS, []);

export const rememberOpened = (id: string) => pushFront(K_MODELS, id);
export const lessList = () => read(K_LESS);
export const addLess = (id: string) => pushFront(K_LESS, id);
export const removeLess = (id: string) => write(K_LESS, read(K_LESS).filter((x) => x !== id));

export function clearAll(): void {
  write(K_TERMS, []);
  write(K_MODELS, []);
  write(K_LESS, []);
}

/** Parametres `hint_*` a joindre aux appels de fil et de recherche. */
export function hints(): Hints {
  if (typeof window === "undefined" || isOff()) return { hint_less: read(K_LESS) };
  return { hint_models: read(K_MODELS), hint_terms: read(K_TERMS).slice(0, 5), hint_less: read(K_LESS) };
}
