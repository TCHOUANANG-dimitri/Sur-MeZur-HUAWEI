"use client";

/**
 * Guide du drapé libre : accompagne un patron qui a reçu la transformation
 * « drape_libre ». Lisible au téléphone, imprimable en A4 (tout ce qui n'est
 * pas le guide porte « no-print »). Expérimental.
 */

import "./guide.css";
import { langue, tr } from "@/lib/i18n";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { TailorApi, garmentLabel } from "@/lib/api/tailor";
import type { TailorPattern } from "@/lib/api/tailor";
import { Button, ErrorBanner, PageHeader, Spinner } from "@/components/ui";
import { etapesDrape, lireDrapeLibre, pointsAttache } from "@/lib/guideDrape";
import Schema from "./Schema";

export default function GuideDrape() {
  const { id } = useParams<{ id: string }>();
  const [pattern, setPattern] = useState<TailorPattern | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!id) return;
    let alive = true;
    TailorApi.pattern(id)
      .then((p) => alive && setPattern(p))
      .catch((e) => alive && setError(e instanceof Error ? e.message : tr("Chargement impossible.", "Could not load.")));
    return () => {
      alive = false;
    };
  }, [id]);

  const t = (x: [string, string]) => x[langue() === "en" ? 1 : 0];
  const titre = tr("Guide du drapé libre", "Free draping guide");
  const drape = pattern ? lireDrapeLibre(pattern.transformations) : null;

  if (!pattern || !drape) {
    return (
      <div className="tPage">
        <PageHeader title={titre} back />
        {error ? (
          <ErrorBanner message={error} />
        ) : !pattern ? (
          <Spinner />
        ) : (
          <p>{tr("Ce patron n'a pas de drapé libre.", "This pattern has no free drape.")}</p>
        )}
      </div>
    );
  }

  return (
    <div className="tPage gdPage">
      <PageHeader title={titre} back />
      <div className="gdTete">
        <p className="print-only gdTitre">{titre}</p>
        <p>
          <strong>{pattern.base_label ?? garmentLabel(pattern.garment_type)}</strong>
          {" — "}
          {drape.variante === "hanche" ? tr("drapé de hanche", "hip drape") : tr("drapé de buste", "bust drape")}
          <span className="gdBadge">{tr("expérimental", "experimental")}</span>
        </p>
        <p className="gdNote" role="note">
          {tr(
            "Le patron ne donne ni les plis ni le tombé : le drapé final se fait au mannequin. Faites un essai sur une toile avant de couper votre tissu.",
            "The pattern gives neither the folds nor the fall: the final drape is done on the form. Try it in muslin before cutting your fabric."
          )}
        </p>
        <ul className="gdPoints">
          {pointsAttache(drape.variante).map((p) => <li key={p[0]}>{t(p)}</li>)}
        </ul>
      </div>
      <Button variant="secondary" block className="no-print" onClick={() => window.print()}>
        {tr("Imprimer le guide (A4)", "Print the guide (A4)")}
      </Button>
      <ol className="gdEtapes">
        {etapesDrape(drape).map((e, i) => (
          <li key={e.cle} className="gdEtape">
            <h2>
              <span className="gdNum">{i + 1}</span>
              {t(e.titre)}
            </h2>
            <Schema cle={e.cle} drape={drape} titre={t(e.titre)} />
            <p>{t(e.texte)}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}
