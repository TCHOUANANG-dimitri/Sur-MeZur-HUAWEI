/**
 * Reglages du fil et transparence (contrat § 7) : `/me/style`, `/me/taste`,
 * `/me/searches`. Compte client seulement.
 */

import { api } from "@/lib/api/client";
import { clearAll, setLocalOff } from "./local";
import { resetEvents } from "./events";

export interface Style {
  gender: "female" | "male" | null;
  occasions: string[];
  ease: string[];
  fabrics: string[];
  /** Reponse brute : null tant que la personne n'a pas repondu. */
  consent_behaviour: boolean | null;
  consent_measures: boolean | null;
  /** Ce qui s'applique vraiment (defaut compris) : c'est ce que l'on affiche. */
  behaviour_active: boolean;
  measures_active: boolean;
}

export interface Taste {
  consent_behaviour: boolean | null;
  confidence: number;
  families: { family: string; label: string; items: { label: string; strength: number }[] }[];
  events_count: number;
  oldest_event_at: string | null;
}

export const FeedPrefs = {
  /** Lit les reglages et aligne la memoire de l'appareil sur le choix reel. */
  async style(): Promise<Style> {
    const s = await api.get<Style>("/me/style");
    setLocalOff(!s.behaviour_active);
    return s;
  },

  async setStyle(patch: Partial<Pick<Style, "consent_behaviour" | "consent_measures">>): Promise<Style> {
    const s = await api.put<Style>("/me/style", patch);
    if (patch.consent_behaviour === false) {
      // Refus : le serveur efface ce qu'il avait ; on efface aussi la memoire de l'appareil.
      clearAll();
      setLocalOff(true);
      resetEvents(true);
    } else if (patch.consent_behaviour === true) {
      setLocalOff(false);
      resetEvents(false);
    }
    return s;
  },

  taste: () => api.get<Taste>("/me/taste"),

  async eraseTaste(): Promise<void> {
    await api.delete("/me/taste");
    clearAll();
    resetEvents(true);
  },

  async eraseSearches(): Promise<void> {
    await api.delete("/me/searches");
  },
};
