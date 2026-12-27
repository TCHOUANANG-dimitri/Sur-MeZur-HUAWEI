"use client";

/**
 * Les 21/27 mesures d'une personne du carnet (dernière mesure) : la silhouette
 * quand elle a été transmise, sinon la liste par zone. Même écran de travail et
 * même fiche atelier que les commandes. `?fiche=1` ouvre la fiche à imprimer.
 */

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { TailorApi } from "@/lib/api/tailor";
import type { ClientMeasurement, TailorClient } from "@/lib/api/tailor";
import { MesuresTravail } from "@/components/silhouette/MesuresTravail";
import { ErrorBanner, PageHeader, Spinner } from "@/components/ui";
import { localiserPlan, origineMesure, planDepuisValeurs, sexeDe } from "@/lib/mesures2127";
import { tr } from "@/lib/i18n";
import { formatDateFR } from "../../../_components";

export default function MesuresClient() {
  const { id } = useParams<{ id: string }>();
  const [etat, setEtat] = useState<{ client: TailorClient; mesure: ClientMeasurement | null; fiche: boolean } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!id) return;
    const fiche = new URLSearchParams(window.location.search).get("fiche") === "1";
    Promise.all([TailorApi.client(id), TailorApi.clientMeasurements(id)])
      .then(([client, mesures]) => setEtat({ client, mesure: mesures[0] ?? null, fiche }))
      .catch((e) => setError(e instanceof Error ? e.message : tr("Chargement impossible.", "Could not load.")));
  }, [id]);

  const mesure = etat?.mesure;
  const valeurs = mesure?.data_v4;
  const plan = !etat || !mesure || !valeurs
    ? null
    : mesure.silhouette && Object.keys(mesure.silhouette.vues).length
      ? localiserPlan(mesure.silhouette)
      : planDepuisValeurs(valeurs, sexeDe(etat.client.gender, valeurs), mesure.height_cm, mesure.a_confirmer);

  return (
    <div className="tPage mtPage">
      <PageHeader title={etat?.client.name ?? tr("Mesures", "Measurements")} back />
      <ErrorBanner message={error} />
      {!etat ? (
        !error && <Spinner />
      ) : plan ? (
        <MesuresTravail
          plan={plan}
          audience="tailleur"
          nom={etat.client.name}
          statut={mesure!.source === "manual" ? origineMesure(mesure!) : formatDateFR(mesure!.created_at)}
          ficheInitiale={etat.fiche}
          libelleRetour={tr("Retour aux mesures", "Back to the measurements")}
        />
      ) : (
        <p>
          <Link href={`/tailleur/clients/${id}`} className="authLink">{tr("Retour à la fiche", "Back to the record")}</Link>
        </p>
      )}
    </div>
  );
}
