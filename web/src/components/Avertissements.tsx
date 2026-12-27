"use client";

/**
 * Bandeau discret au-dessus des resultats : la mesure est sortie, mais elle
 * est moins sure. « Refaire les photos » ou « Garder ces mesures » (retenu sur
 * l'appareil pour cette mesure).
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { tr } from "@/lib/i18n";
import { raisonsAAfficher, SANS_RESERVE, textesProbleme, type Probleme } from "@/lib/problemes";
import { Button } from "./ui";

export function Avertissements({
  liste,
  measurementId,
  refaireHref,
  client = false,
}: {
  liste: Probleme[] | undefined;
  measurementId: string;
  refaireHref: string;
  /** Un tailleur regarde la mesure de son client. */
  client?: boolean;
}) {
  const cle = `smz_avert_garde_${measurementId}`;
  const [garde, setGarde] = useState(false);

  useEffect(() => {
    try {
      setGarde(localStorage.getItem(cle) === "1");
    } catch {
      /* stockage refuse : le bandeau reste */
    }
  }, [cle]);

  if (!liste?.length || garde) return null;
  const raisons = raisonsAAfficher(liste);

  return (
    <section className="avertBandeau no-print" role="status">
      <ul>
        {raisons.map((p) => {
          const t = textesProbleme(p, client);
          return (
            <li key={`${p.code}-${p.photo}`}>
              <strong>
                {SANS_RESERVE.includes(p.code)
                  ? t.message || `${t.titre}.`
                  : `${t.titre}${tr(" : ces mesures sont moins sûres.", ": these measurements are less reliable.")}`}
              </strong>
              <span>{t.conseil}</span>
            </li>
          );
        })}
      </ul>
      <div className="avertActions">
        <Link href={refaireHref} style={{ display: "contents" }}>
          <Button variant="secondary">{tr("Refaire les photos", "Retake the photos")}</Button>
        </Link>
        <Button
          variant="ghost"
          onClick={() => {
            try {
              localStorage.setItem(cle, "1");
            } catch {
              /* ignore */
            }
            setGarde(true);
          }}
        >
          {tr("Garder ces mesures", "Keep these measurements")}
        </Button>
      </div>
    </section>
  );
}
