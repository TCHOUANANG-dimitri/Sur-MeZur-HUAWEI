"use client";

/**
 * Information de premiere visite sur le fil personnalise (decision 16) :
 * « D'accord » et « Refuser » ont le meme poids, un refus efface ce qui a ete
 * garde (serveur et appareil). Les mesures du corps ne servent jamais au fil
 * sans un oui explicite, donne ailleurs (Profil > Mon fil).
 *
 * Le composant lit aussi les reglages une fois par visite pour aligner la
 * memoire de l'appareil sur le choix reel.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { FeedPrefs } from "@/lib/feed/prefs";
import { tr } from "@/lib/i18n";

export function FeedConsent() {
  const { role } = useAuth();
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<"" | "yes" | "no">("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (role !== "client") return;
    let alive = true;
    FeedPrefs.style()
      .then((s) => alive && setAsk(s.consent_behaviour === null))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [role]);

  // La confirmation se retire seule : rien ne reste a l'ecran apres la reponse.
  useEffect(() => {
    if (!done) return;
    const t = window.setTimeout(() => setDone(""), 9000);
    return () => window.clearTimeout(t);
  }, [done]);

  async function answer(yes: boolean) {
    setBusy(true);
    setError("");
    try {
      await FeedPrefs.setStyle({ consent_behaviour: yes });
      setDone(yes ? "yes" : "no");
      setAsk(false);
    } catch {
      setError(tr("Impossible d'enregistrer votre choix pour le moment. Réessayez.", "Could not save your choice right now. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <p className="feedNotice feedNoticeDone" role="status">
        {done === "yes"
          ? tr("C'est noté. Vous pouvez changer d'avis à tout moment dans Profil.", "Noted. You can change your mind any time in Profile.")
          : tr("C'est noté : votre fil ne s'adapte pas et ce qui avait été gardé est effacé.", "Noted: your feed will not adapt and anything kept has been erased.")}{" "}
        <Link href="/profil/fil" className="feedLink">{tr("Réglages du fil", "Feed settings")}</Link>
      </p>
    );
  }
  if (!ask) return null;

  return (
    <section className="feedNotice" aria-labelledby="feedConsentTitle">
      <h2 id="feedConsentTitle" className="feedNoticeTitle">{tr("Votre fil s'adapte à ce que vous regardez", "Your feed adapts to what you look at")}</h2>
      <p>
        {tr(
          "Sur-MeZur retient les modèles que vous ouvrez, enregistrez et cherchez pour vous en proposer d'autres. Vos mesures du corps n'y servent jamais sans votre accord.",
          "Sur-MeZur remembers the styles you open, save and search for, to suggest others. Your body measurements are never used for this without your consent.",
        )}
      </p>
      {error && <p className="fieldError" role="alert">{error}</p>}
      <div className="feedNoticeActions">
        <button type="button" className="btn feedNoticeBtn" disabled={busy} onClick={() => answer(true)}>{tr("D'accord", "OK")}</button>
        <button type="button" className="btn feedNoticeBtn" disabled={busy} onClick={() => answer(false)}>{tr("Refuser", "Decline")}</button>
        <Link href="/profil/fil" className="feedLink">{tr("En savoir plus", "Learn more")}</Link>
      </div>
    </section>
  );
}
