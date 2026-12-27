"use client";

/**
 * Saisie au mètre des 21 (homme) / 27 (femme) mesures : une zone à la fois,
 * UN champ à la fois, clavier numérique, « Suivant » (ou Entrée) pour avancer.
 * Aucune mesure obligatoire : il en faut au moins une, et la taille.
 */

import { useEffect, useRef, useState } from "react";
import { Button, ErrorBanner, Input } from "@/components/ui";
import { IconBack, IconChevronRight } from "@/components/icons";
import { tr } from "@/lib/i18n";
import { A_ARRETS, ARRETS, mesuresDuSexe, sexeDe, type ValeursV4 } from "@/lib/mesures2127";
import { titreZone } from "@/components/silhouette/travail";
import type { GroupeId, PlanMesures } from "@/components/silhouette/types";
import "@/components/silhouette/travail.css";

export function SaisieMetre({
  genre,
  onSubmit,
  busy,
  submitLabel,
}: {
  genre: string | null | undefined;
  onSubmit: (valeurs: ValeursV4, heightCm: number) => void | Promise<void>;
  busy?: boolean;
  submitLabel?: string;
}) {
  const sexe = sexeDe(genre);
  const liste = mesuresDuSexe(sexe);
  const zoneDe = (g: GroupeId): GroupeId => (sexe === "male" && g === "poitrine" ? "taille" : g);
  const zones = Array.from(new Set(liste.map((m) => zoneDe(m.groupe))));

  const [height, setHeight] = useState("");
  const [index, setIndex] = useState(0);
  const [values, setValues] = useState<Record<string, string>>({});
  const [arrets, setArrets] = useState<Record<string, string>>({});
  const [erreur, setErreur] = useState("");
  const champ = useRef<HTMLInputElement>(null);
  const toucheClavier = useRef(false);

  const m = liste[Math.min(index, liste.length - 1)];
  const nombre = (s: string) => Number(s.replace(",", "."));
  const invalide = (s: string) => s.trim() !== "" && !(nombre(s) >= 1 && nombre(s) <= 300);
  const remplies = liste.filter((d) => (values[d.cle] ?? "").trim() !== "" && !invalide(values[d.cle]));
  const enErreur = liste.filter((d) => invalide(values[d.cle] ?? ""));
  const heightNum = nombre(height);
  const heightErr = height.trim() && !(heightNum >= 100 && heightNum <= 230) ? tr("Entre 100 et 230 cm.", "Between 100 and 230 cm.") : null;
  const valide = remplies.length > 0 && enErreur.length === 0 && height.trim() !== "" && !heightErr;

  // Après ‹ ou ›, le clavier reste ouvert sur le nouveau champ.
  useEffect(() => {
    if (toucheClavier.current) champ.current?.focus({ preventScroll: true });
  }, [index]);

  const aller = (delta: 1 | -1) => {
    toucheClavier.current = true;
    setIndex((i) => (i + delta + liste.length) % liste.length);
  };

  async function envoyer() {
    if (!valide) return;
    setErreur("");
    const out: ValeursV4 = {};
    for (const d of remplies) {
      const v = Math.round(nombre(values[d.cle]) * 10) / 10;
      out[d.cle] = A_ARRETS.includes(d.cle) ? { [arrets[d.cle] ?? "genou"]: v } : v;
    }
    try {
      await onSubmit(out, heightNum);
    } catch (e) {
      setErreur(e instanceof Error ? e.message : tr("Enregistrement impossible.", "Could not save."));
    }
  }

  const planZones = { sexe } as PlanMesures;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        aller(1);
      }}
      noValidate
    >
      <label className="field">
        <span className="fieldLabel">{tr("Taille du client (cm)", "Client's height (cm)")}</span>
        <Input type="number" inputMode="numeric" min={100} max={230} placeholder="175" value={height}
          onChange={(e) => setHeight(e.target.value)} aria-invalid={heightErr ? true : undefined} />
        {heightErr && <span className="fieldError">{heightErr}</span>}
      </label>

      <div className="mtZones" role="group" aria-label={tr("Zone de mesures", "Measurement zone")}
        style={{ "--mt-nz": zones.length, margin: "10px 0" } as React.CSSProperties}>
        {zones.map((g) => (
          <button key={g} type="button" className="mtZoneBtn" aria-pressed={zoneDe(m.groupe) === g}
            onClick={() => { toucheClavier.current = false; setIndex(liste.findIndex((d) => zoneDe(d.groupe) === g)); }}>
            {titreZone(planZones, g, tr("fr", "en") === "fr")}
          </button>
        ))}
      </div>

      <label className="field" style={{ marginBottom: 4 }}>
        <span className="fieldLabel" style={{ fontSize: 17 }}>
          {index + 1}/{liste.length} · {tr(m.fr, m.en)} (cm)
        </span>
        <span className="muted" style={{ display: "block", fontSize: 14, margin: "2px 0 6px", minHeight: "3.9em" }}>
          {tr(m.aideFr, m.aideEn)}
        </span>
        <Input key={m.cle} ref={champ} type="text" inputMode="decimal" enterKeyHint="next" autoComplete="off" placeholder="—"
          value={values[m.cle] ?? ""} onChange={(e) => setValues((v) => ({ ...v, [m.cle]: e.target.value }))}
          aria-invalid={invalide(values[m.cle] ?? "") ? true : undefined}
          style={{ fontSize: 26, fontWeight: 800, textAlign: "center" }} />
        {invalide(values[m.cle] ?? "") && <span className="fieldError">{tr("Valeur à vérifier.", "Check this value.")}</span>}
      </label>
      {A_ARRETS.includes(m.cle) && (
        <label className="field">
          <span className="fieldLabel">{tr("Jusqu'à", "Down to")}</span>
          <select className="input" value={arrets[m.cle] ?? "genou"} onChange={(e) => setArrets((a) => ({ ...a, [m.cle]: e.target.value }))}>
            {Object.entries(ARRETS).map(([k, n]) => <option key={k} value={k}>{tr(...n)}</option>)}
          </select>
        </label>
      )}

      <div className="mtBarreBtns" style={{ width: "100%", marginBottom: 10 }}>
        <button type="button" className="mtBtn mtBtnSec" onClick={() => aller(-1)}>
          <IconBack size={20} strokeWidth={2.6} aria-hidden /> {tr("Précédent", "Previous")}
        </button>
        <button type="submit" className="mtBtn mtBtnPrim">
          {tr("Suivant", "Next")} <IconChevronRight size={20} strokeWidth={2.6} aria-hidden />
        </button>
      </div>

      <p className="muted" role="status">
        {remplies.length === 0
          ? tr("Au moins une mesure.", "At least one measurement.")
          : tr(`${remplies.length} sur ${liste.length} remplies`, `${remplies.length} of ${liste.length} filled`)}
        {enErreur.length > 0 && ` · ${tr("à corriger", "to fix")} : ${tr(enErreur[0].fr, enErreur[0].en)}`}
      </p>
      <ErrorBanner message={erreur} />
      <Button type="button" variant="secondary" block disabled={!valide || busy} onClick={() => void envoyer()}>
        {busy ? tr("Enregistrement…", "Saving…") : submitLabel ?? tr("Enregistrer", "Save")}
      </Button>
    </form>
  );
}
