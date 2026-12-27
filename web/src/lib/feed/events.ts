/**
 * Envoi des gestes du fil au serveur (`POST /api/feed/events`, contrat § 6.3).
 *
 * - Compte client seulement : sans jeton, rien n'est garde ni envoye.
 * - Par lots de 50 au plus, toutes les 30 secondes et quand la page se
 *   ferme ou passe en arriere-plan. `sendBeacon` ne peut pas porter l'en-tete
 *   d'autorisation : on utilise `fetch` avec `keepalive` (meme effet, avec le
 *   jeton). Un lot perdu est simplement perdu.
 * - Rien n'est bloquant : toute erreur est ignoree, jamais de message.
 * - Si le serveur repond `reason: "consent"` (refus), on arrete d'envoyer
 *   jusqu'au prochain changement de reglage (`resetEvents`).
 */

import { getToken } from "@/lib/api/client";

export type EventType = "view" | "open" | "share" | "sew";

interface Pending {
  client_event_id: string;
  type: EventType;
  model_id: string;
  duration_ms?: number;
  position?: number;
}

const BATCH = 50;
const EVERY_MS = 30_000;

let queue: Pending[] = [];
let feedId: string | null = null;
let stopped = false;
let timer: number | null = null;
let hooked = false;

const uuid = () =>
  typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}`;

export function setFeedId(id: string | null) {
  if (id && id !== "repli") feedId = id;
}

function hook() {
  if (hooked || typeof window === "undefined") return;
  hooked = true;
  const leave = () => void flush(true);
  window.addEventListener("pagehide", leave);
  document.addEventListener("visibilitychange", () => document.visibilityState === "hidden" && leave());
}

export function track(type: EventType, modelId: string, extra: { duration_ms?: number; position?: number } = {}) {
  if (typeof window === "undefined" || stopped || !getToken()) return;
  hook();
  queue.push({ client_event_id: uuid(), type, model_id: modelId, ...extra });
  if (queue.length >= BATCH) void flush(false);
  else if (timer === null) timer = window.setTimeout(() => void flush(false), EVERY_MS);
}

export async function flush(closing: boolean): Promise<void> {
  if (timer !== null) {
    window.clearTimeout(timer);
    timer = null;
  }
  const token = getToken();
  if (!queue.length || !token || stopped) return;
  const events = queue.slice(0, BATCH);
  queue = queue.slice(BATCH);
  try {
    const res = await fetch("/api/feed/events", {
      method: "POST",
      keepalive: closing,
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, "X-SMZ-Platform": "web" },
      body: JSON.stringify({ feed_id: feedId, events }),
    });
    if (res.ok) {
      const data = (await res.json().catch(() => null)) as { reason?: string | null } | null;
      if (data?.reason === "consent") stopped = true;
    }
  } catch {
    /* hors ligne : le lot est perdu, sans bruit */
  }
  if (queue.length) timer = window.setTimeout(() => void flush(false), EVERY_MS);
}

/** Apres un changement de reglage : on repart de zero (et on jette ce qui attend). */
export function resetEvents(drop: boolean) {
  stopped = false;
  if (drop) queue = [];
}
