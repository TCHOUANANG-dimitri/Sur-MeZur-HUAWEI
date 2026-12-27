"use client";

/**
 * Exemple du composant de silhouette, sur des CORPS SYNTHÉTIQUES (aucune
 * personne réelle). Les valeurs sont celles de la vérité synthétique : elles
 * montrent l'affichage, pas la précision de la mesure.
 */

import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { MesuresSilhouette } from "@/components/silhouette/MesuresSilhouette";
import { MesuresTravail } from "@/components/silhouette/MesuresTravail";
import { BarreDecision } from "@/app/tailleur/commandes/[id]/BarreDecision";
import type { PlanMesures } from "@/components/silhouette/types";
import homme from "@/lib/exemples-silhouette/homme.json";
import femme from "@/lib/exemples-silhouette/femme.json";
import femmeAMesurer from "@/lib/exemples-silhouette/femme-a-mesurer.json";
import { tr } from "@/lib/i18n";

const EXEMPLES = {
  homme: { plan: homme as unknown as PlanMesures, nom: ["Homme (21 mesures)", "Man (21 measurements)"] },
  femme: { plan: femme as unknown as PlanMesures, nom: ["Femme (27 mesures)", "Woman (27 measurements)"] },
  aMesurer: { plan: femmeAMesurer as unknown as PlanMesures, nom: ["Femme, deux mesures non lues", "Woman, two unread measurements"] },
} as const;

type Cle = keyof typeof EXEMPLES;

/**
 * Paramètres d'adresse (pour les captures et les essais) :
 *   ?ecran=travail|liste  ?corps=femme|homme|aMesurer  ?qui=client|tailleur  ?nu=1 (rien d'autre que l'écran)
 */
export function Exemple() {
  const q = useSearchParams();
  const corps = q.get("corps");
  const [cle, setCle] = useState<Cle>(corps === "homme" || corps === "aMesurer" ? corps : "femme");
  const [audience, setAudience] = useState<"client" | "tailleur">(q.get("qui") === "tailleur" ? "tailleur" : "client");
  const [ecran, setEcran] = useState<"travail" | "liste">(q.get("ecran") === "liste" ? "liste" : "travail");
  const e = EXEMPLES[cle];
  if (q.get("nu") === "1") {
    // Écran de travail seul, comme dans la commande du tailleur (sans en-tête de page).
    return (
      <div className="container mtPage" style={{ "--header-h": "0px" } as React.CSSProperties}>
        <MesuresTravail
          key={cle + audience}
          plan={e.plan}
          audience={audience}
          reference="B634AF"
          note={tr("Corps synthétique", "Synthetic body")}
          statut={audience === "tailleur" ? tr("Nouvelle", "New") : tr("À vérifier", "To check")}
          barre={audience === "tailleur" ? <BarreDecision budget={25000} occupe={false} surAccepter={() => undefined} surRefuser={() => undefined} /> : undefined}
        />
      </div>
    );
  }
  return (
    <div className="container section">
      <h1>{tr("Exemple : mesures sur la silhouette", "Example: measurements on the silhouette")}</h1>
      <div className="msilChoix" role="group" aria-label={tr("Corps d'exemple", "Example body")} style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "12px 0" }}>
        {(Object.keys(EXEMPLES) as Cle[]).map((k) => (
          <button key={k} type="button" className={`btn ${cle === k ? "btnPrimary" : "btnSecondary"}`} aria-pressed={cle === k} onClick={() => setCle(k)}>
            {tr(EXEMPLES[k].nom[0], EXEMPLES[k].nom[1])}
          </button>
        ))}
      </div>
      <div role="group" aria-label={tr("Qui regarde", "Who is looking")} style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "0 0 16px" }}>
        {(["client", "tailleur"] as const).map((a) => (
          <button key={a} type="button" className={`btn ${audience === a ? "btnPrimary" : "btnSecondary"}`} aria-pressed={audience === a} onClick={() => setAudience(a)}>
            {a === "client" ? tr("Vue client", "Client view") : tr("Vue tailleur", "Tailor view")}
          </button>
        ))}
      </div>
      <div role="group" aria-label={tr("Affichage", "Display")} style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "0 0 16px" }}>
        {(["travail", "liste"] as const).map((a) => (
          <button key={a} type="button" className={`btn ${ecran === a ? "btnPrimary" : "btnSecondary"}`} aria-pressed={ecran === a} onClick={() => setEcran(a)}>
            {a === "travail" ? tr("Écran de travail", "Work screen") : tr("Liste complète (ancien)", "Full list (old)")}
          </button>
        ))}
      </div>
      {ecran === "travail" ? (
        <MesuresTravail
          key={cle + audience}
          plan={e.plan}
          audience={audience}
          reference="B634AF"
          note={tr("Corps synthétique", "Synthetic body")}
          statut={audience === "tailleur" ? tr("Nouvelle", "New") : tr("À vérifier", "To check")}
        />
      ) : (
        <MesuresSilhouette
          plan={e.plan}
          audience={audience}
          note={tr("Corps synthétique, valeurs de démonstration.", "Synthetic body, demonstration values.")}
        />
      )}
    </div>
  );
}
