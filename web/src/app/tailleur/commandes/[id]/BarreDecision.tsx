"use client";

/**
 * Barre du bas d'une commande reçue : prix convenu (facultatif), puis
 * Accepter / Refuser. Toujours visible au téléphone (collée en bas de l'écran).
 * « Refuser » ouvre le motif au-dessus de la barre, sans cacher la silhouette.
 */

import { useId, useState } from "react";
import { tr } from "@/lib/i18n";
import { amountError } from "@/lib/validation";
import "@/components/silhouette/travail.css";

export interface BarreDecisionProps {
  budget: number | null;
  occupe: boolean;
  /** Erreur du serveur (la barre est en bas : le message doit y être). */
  erreur?: string;
  surAccepter: (prix: number | undefined) => void;
  surRefuser: (motif: string) => void;
}

export function BarreDecision({ budget, occupe, erreur: erreurServeur, surAccepter, surRefuser }: BarreDecisionProps) {
  const uid = useId();
  const [prix, setPrix] = useState("");
  const [refus, setRefus] = useState(false);
  const [motif, setMotif] = useState("");
  const erreur = amountError(prix);

  return (
    <div className="mtBarre no-print">
      {refus && (
        <form
          className="mtRefus"
          aria-label={tr("Refuser la commande", "Decline the order")}
          onSubmit={(e) => {
            e.preventDefault();
            if (motif.trim().length >= 3) surRefuser(motif.trim());
          }}
        >
          <label htmlFor={`${uid}-motif`}>{tr("Motif du refus", "Reason")}</label>
          <textarea
            id={`${uid}-motif`}
            rows={2}
            autoFocus
            value={motif}
            onChange={(e) => setMotif(e.target.value)}
            placeholder={tr("Ex. délai trop court", "E.g. not enough time")}
          />
          <div className="mtRefusBtns">
            <button type="button" className="mtBtn mtBtnSec" onClick={() => setRefus(false)}>{tr("Annuler", "Cancel")}</button>
            <button type="submit" className="mtBtn mtBtnDanger" disabled={motif.trim().length < 3 || occupe}>{tr("Confirmer le refus", "Confirm")}</button>
          </div>
        </form>
      )}
      <div className="mtBarreIn">
        <div>
          <label className="mtPrix" htmlFor={`${uid}-prix`}>
            <span>{tr("Prix convenu", "Agreed price")}<span className="msilSr"> ({tr("facultatif", "optional")})</span></span>
            <span className="mtPrixChamp">
              <input
                id={`${uid}-prix`}
                inputMode="numeric"
                autoComplete="off"
                value={prix}
                onChange={(e) => setPrix(e.target.value.replace(/[\s.]/g, ""))}
                placeholder={budget != null ? String(budget) : "15000"}
                aria-invalid={erreur ? true : undefined}
                aria-describedby={erreur ? `${uid}-err` : undefined}
              />
              <span>FCFA</span>
            </span>
          </label>
          {erreur && <p id={`${uid}-err`} className="mtPrixErr" role="alert">{erreur}</p>}
        </div>
        {erreurServeur && <p className="mtPrixErr" role="alert">{erreurServeur}</p>}
        <div className="mtBarreBtns">
          <button type="button" className="mtBtn mtBtnPrim" disabled={occupe || Boolean(erreur)} onClick={() => surAccepter(prix ? Number(prix) : undefined)}>
            {tr("Accepter", "Accept")}
          </button>
          <button type="button" className="mtBtn mtBtnSec" aria-expanded={refus} onClick={() => setRefus((r) => !r)}>
            {tr("Refuser", "Decline")}
          </button>
        </div>
      </div>
    </div>
  );
}
