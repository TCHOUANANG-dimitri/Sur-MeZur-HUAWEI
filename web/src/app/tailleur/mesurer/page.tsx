"use client";

/**
 * Mesurer un client (B3.3) : par photo (parcours `MeasureFlow` branche sur
 * les routes tailleur, sans logique dupliquee) ou au metre ruban
 * (12 mesures, ou 21/27 zone par zone). Le resultat est range dans le carnet.
 */

import { tr } from "@/lib/i18n";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { MeasureFlow } from "@/components/MeasureFlow";
import { Button, ErrorBanner, PageHeader, Spinner, Steps } from "@/components/ui";
import { TailorApi } from "@/lib/api/tailor";
import type { MeasureSessionBody } from "@/lib/api/types";
import type { ValeursV4 } from "@/lib/mesures2127";
import { ClientPicker, ManualMeasureForm } from "../_components";

function MesurerInner() {
  const router = useRouter();
  const params = useSearchParams();
  const [clientId, setClientId] = useState(params.get("client") ?? "");
  const [mode, setMode] = useState<"photo" | "manuel" | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [genre, setGenre] = useState<string | null>(null);

  const sessionApi = useMemo(
    () =>
      clientId
        ? {
            createSession: (body: MeasureSessionBody) =>
              TailorApi.createMeasureSession(clientId, body),
            uploadPhotos: (sessionId: string, front: File, side: File) =>
              TailorApi.uploadMeasurePhotos(sessionId, front, side),
            getSession: (sessionId: string) => TailorApi.getMeasureSession(sessionId),
          }
        : undefined,
    [clientId]
  );

  // La liste des 21 ou des 27 mesures dépend du sexe de la fiche.
  useEffect(() => {
    if (!clientId || mode !== "manuel") return;
    TailorApi.client(clientId).then((c) => setGenre(c.gender)).catch(() => {});
  }, [clientId, mode]);

  async function saveManualV4(valeurs: ValeursV4, heightCm: number) {
    if (!clientId) return;
    setBusy(true);
    try {
      await TailorApi.addManualMeasurements(clientId, { data: {}, data_v4: valeurs, pris_au_metre: Object.keys(valeurs), height_cm: heightCm });
      router.replace(`/tailleur/clients/${clientId}`);
    } finally {
      setBusy(false);
    }
  }

  async function saveManual(data: Record<string, number>, heightCm: number) {
    if (!clientId) return;
    setError("");
    setBusy(true);
    try {
      await TailorApi.addManualMeasurements(clientId, { data, height_cm: heightCm });
      router.replace(`/tailleur/clients/${clientId}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : tr("Enregistrement impossible.", "Could not save."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="tPage">
      <PageHeader title={tr("Mesurer un client", "Measure a client")} back />
      <ErrorBanner message={error} />
      {/* Le parcours photo a sa propre barre d'etapes : pas de double barre. */}
      {mode !== "photo" && <Steps total={3} current={!clientId ? 1 : mode === null ? 2 : 3} />}

      {!clientId || mode === null ? (
        <>
          <ClientPicker value={clientId} onChange={(id) => { setClientId(id); setMode(null); }} />
          {clientId && mode === null && (
            <div className="tBigButtons">
              <Button block onClick={() => setMode("photo")}>{tr("Par photo", "By photo")}</Button>
              <Button block variant="secondary" onClick={() => setMode("manuel")}>{tr("Au mètre ruban", "With a tape measure")}</Button>
            </div>
          )}
        </>
      ) : mode === "manuel" ? (
        <>
          <Button variant="ghost" onClick={() => setMode(null)}>{tr("← Changer de méthode", "← Change method")}</Button>
          <ManualMeasureForm key={genre ?? ""} onSubmit={saveManual} onSubmitV4={saveManualV4} genre={genre} busy={busy} submitLabel={tr("Enregistrer", "Save")} />
        </>
      ) : sessionApi ? (
        <>
          <div className="no-print">
            <Button variant="ghost" onClick={() => setMode(null)}>{tr("← Changer de méthode", "← Change method")}</Button>
          </div>
          <MeasureFlow forClient sessionApi={sessionApi} onDone={() => router.replace(`/tailleur/clients/${clientId}`)} />
        </>
      ) : (
        <Spinner />
      )}
    </div>
  );
}

export default function MesurerClient() {
  return (
    <Suspense fallback={<Spinner />}>
      <MesurerInner />
    </Suspense>
  );
}
