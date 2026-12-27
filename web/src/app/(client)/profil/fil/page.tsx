"use client";

/**
 * Mon fil : reglages et transparence du fil personnalise (decision 16).
 *  - deux interrupteurs separes : habitudes de consultation, mesures du corps ;
 *  - « ce que Sur-MeZur a compris », en mots ;
 *  - effacement de ce qui a ete garde, et de l'historique de recherches.
 * Les interrupteurs montrent ce qui s'applique vraiment (`*_active`).
 */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { PageHeader, Spinner, ErrorBanner, Button } from "@/components/ui";
import { FeedPrefs, type Style, type Taste } from "@/lib/feed/prefs";
import { clearAll } from "@/lib/feed/local";
import { tr } from "@/lib/i18n";

function Switch({
  id, checked, onChange, label, hint, disabled,
}: { id: string; checked: boolean; onChange: (v: boolean) => void; label: string; hint: string; disabled?: boolean }) {
  return (
    <div className="switchRow">
      <span className="switchText">
        <label htmlFor={id} className="switchLabel">{label}</label>
        <span id={`${id}-hint`} className="fieldHint">{hint}</span>
      </span>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-describedby={`${id}-hint`}
        disabled={disabled}
        className={`switch ${checked ? "switchOn" : ""}`}
        onClick={() => onChange(!checked)}
      >
        <span className="switchKnob" aria-hidden />
        <span className="srOnly">{checked ? tr("Activé", "On") : tr("Désactivé", "Off")}</span>
      </button>
    </div>
  );
}

export default function MonFil() {
  const [style, setStyle] = useState<Style | null>(null);
  const [taste, setTaste] = useState<Taste | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [s, t] = await Promise.all([FeedPrefs.style(), FeedPrefs.taste()]);
      setStyle(s);
      setTaste(t);
    } catch (e) {
      setError(e instanceof Error ? e.message : tr("Chargement impossible.", "Could not load."));
    }
  }, []);
  useEffect(() => void load(), [load]);

  async function set(patch: Parameters<typeof FeedPrefs.setStyle>[0], message: string) {
    setBusy(true);
    setError("");
    try {
      setStyle(await FeedPrefs.setStyle(patch));
      setTaste(await FeedPrefs.taste());
      setNotice(message);
    } catch (e) {
      setError(e instanceof Error ? e.message : tr("Enregistrement impossible.", "Could not save."));
    } finally {
      setBusy(false);
    }
  }

  async function eraseTaste() {
    if (!window.confirm(tr("Effacer tout ce que Sur-MeZur a gardé sur ce que vous regardez ? Vos modèles enregistrés restent.", "Erase everything Sur-MeZur kept about what you look at? Your saved styles stay."))) return;
    setBusy(true);
    setError("");
    try {
      await FeedPrefs.eraseTaste();
      setTaste(await FeedPrefs.taste());
      setNotice(tr("C'est effacé. Vos modèles enregistrés n'ont pas changé.", "Erased. Your saved styles are unchanged."));
    } catch (e) {
      setError(e instanceof Error ? e.message : tr("Effacement impossible.", "Could not erase."));
    } finally {
      setBusy(false);
    }
  }

  async function eraseSearches() {
    setBusy(true);
    setError("");
    try {
      await FeedPrefs.eraseSearches();
      clearAll();
      setNotice(tr("Historique de recherches effacé.", "Search history erased."));
    } catch (e) {
      setError(e instanceof Error ? e.message : tr("Effacement impossible.", "Could not erase."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={tr("Mon fil", "My feed")} back />
      <div className="container section stack feedPrefs">
        <ErrorBanner message={error} />
        {notice && <div className="banner bannerInfo" role="status">{notice}</div>}
        {!style ? (
          error ? null : <Spinner />
        ) : (
          <>
            <section className="settingsSection">
              <h2 className="settingsTitle">{tr("Ce qui sert à votre fil", "What your feed uses")}</h2>
              <div className="settingsCard feedSwitches">
                <Switch
                  id="sw-behaviour"
                  checked={style.behaviour_active}
                  disabled={busy}
                  onChange={(v) =>
                    set(
                      { consent_behaviour: v },
                      v ? tr("Votre fil s'adapte à ce que vous regardez.", "Your feed adapts to what you look at.") : tr("Refusé : ce qui avait été gardé est effacé.", "Declined: anything kept has been erased."),
                    )
                  }
                  label={tr("Adapter mon fil à ce que je regarde", "Adapt my feed to what I look at")}
                  hint={tr("Modèles ouverts, enregistrés, recherchés. Si vous coupez, ce qui a été gardé est effacé.", "Styles opened, saved, searched. If you turn it off, what was kept is erased.")}
                />
                <Switch
                  id="sw-measures"
                  checked={style.measures_active}
                  disabled={busy}
                  onChange={(v) =>
                    set(
                      { consent_measures: v },
                      v ? tr("Vos mesures aideront à choisir les modèles.", "Your measurements will help choose styles.") : tr("Vos mesures ne servent plus au fil.", "Your measurements are no longer used for the feed."),
                    )
                  }
                  label={tr("Utiliser mes mesures du corps", "Use my body measurements")}
                  hint={tr("Désactivé tant que vous n'avez pas dit oui. Vos mesures ne quittent pas votre compte.", "Off until you say yes. Your measurements never leave your account.")}
                />
              </div>
            </section>

            <section className="settingsSection">
              <h2 className="settingsTitle">{tr("Ce que Sur-MeZur a compris", "What Sur-MeZur understood")}</h2>
              <div className="settingsCard feedTaste">
                {!style.behaviour_active ? (
                  <p className="muted">{tr("Votre fil ne s'adapte pas : rien n'est retenu sur ce que vous regardez.", "Your feed does not adapt: nothing is kept about what you look at.")}</p>
                ) : !taste || taste.families.length === 0 ? (
                  <p className="muted">{tr("Pas encore assez de gestes pour en dire quelque chose. Parcourez des modèles : cette liste se remplira.", "Not enough activity yet to say anything. Browse some styles and this list will fill in.")}</p>
                ) : (
                  <>
                    <ul className="tasteList">
                      {taste.families.map((f) => (
                        <li key={f.family}>
                          <strong>{f.label}</strong>
                          <span>{f.items.map((i) => i.label).join(", ")}</span>
                        </li>
                      ))}
                    </ul>
                    <p className="fieldHint">
                      {tr(`Fondé sur ${taste.events_count} geste(s).`, `Based on ${taste.events_count} action(s).`)}
                      {taste.oldest_event_at && tr(` Le plus ancien date du ${new Date(taste.oldest_event_at).toLocaleDateString("fr-FR")}.`, ` The oldest is from ${new Date(taste.oldest_event_at).toLocaleDateString("en-GB")}.`)}
                    </p>
                  </>
                )}
              </div>
            </section>

            <section className="settingsSection">
              <h2 className="settingsTitle">{tr("Effacer", "Erase")}</h2>
              <div className="feedEraseBtns">
                <Button variant="secondary" disabled={busy} onClick={eraseTaste}>{tr("Effacer ce que Sur-MeZur a gardé", "Erase what Sur-MeZur kept")}</Button>
                <Button variant="secondary" disabled={busy} onClick={eraseSearches}>{tr("Effacer mon historique de recherches", "Erase my search history")}</Button>
              </div>
              <p className="fieldHint">{tr("Vos modèles enregistrés ne sont jamais touchés. Supprimer votre compte supprime aussi tout cela.", "Your saved styles are never touched. Deleting your account also deletes all of this.")}</p>
            </section>

            <p><Link href="/profil" className="feedLink">{tr("Retour au profil", "Back to profile")}</Link></p>
          </>
        )}
      </div>
    </>
  );
}
