"use client";

/** Mesures que la personne a accepte de partager avec un atelier (invitation par lien) : retrait en un geste. */

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/client";
import { IconMeasure } from "@/components/icons";
import { SettingsRow } from "@/components/profile";
import { tr } from "@/lib/i18n";

interface Share {
  id: string;
  shop_name: string | null;
  accepted_at: string;
}

export function SharedMeasures({ onError }: { onError: (m: string) => void }) {
  const [shares, setShares] = useState<Share[]>([]);
  const load = useCallback(() => {
    api.get<Share[]>("/invites/mine").then(setShares).catch(() => setShares([]));
  }, []);
  useEffect(load, [load]);

  if (shares.length === 0) return null;
  return (
    <>
      {shares.map((s) => (
        <SettingsRow
          key={s.id}
          Icon={IconMeasure}
          label={tr(`Retirer mon accord : ${s.shop_name ?? "atelier"}`, `Withdraw consent: ${s.shop_name ?? "workshop"}`)}
          hint={tr("Vos mesures partagées quittent son carnet.", "Your shared measurements leave their record.")}
          onClick={async () => {
            if (!window.confirm(tr("Retirer cet accord ? L'atelier ne verra plus ces mesures.", "Withdraw this consent? The workshop will no longer see these measurements."))) return;
            try {
              await api.delete(`/invites/mine/${s.id}`);
              load();
            } catch (e) {
              onError(e instanceof Error ? e.message : tr("Retrait impossible.", "Could not withdraw."));
            }
          }}
        />
      ))}
    </>
  );
}
