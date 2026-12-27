"use client";

/**
 * Invitation d'un tailleur a partager ses mesures (lien recu par message).
 *
 * Avant l'accord, la personne ne voit que le nom de l'atelier. Elle choisit
 * UNE de ses mesures (jamais ses photos) ou refuse ; tant qu'elle n'a pas
 * accepte, le tailleur ne voit rien. Un lien inconnu, expire, revoque ou deja
 * utilise affiche le meme message.
 */

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api/client";
import { MeasurementsApi } from "@/lib/api/endpoints";
import type { Measurement } from "@/lib/api/types";
import { Button, EmptyState, ErrorBanner, PageHeader, Spinner } from "@/components/ui";
import { IconCheck, IconLock, IconMeasure } from "@/components/icons";
import { tr } from "@/lib/i18n";

type View = { shop_name: string | null; expires_at: string } | "invalid" | null;

export default function Invitation() {
  const { token } = useParams<{ token: string }>();
  const [view, setView] = useState<View>(null);
  const [mine, setMine] = useState<Measurement[] | null>(null);
  const [choice, setChoice] = useState("");
  const [done, setDone] = useState<"accepted" | "declined" | null>(null);
  const [toConfirm, setToConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // La silhouette n'accompagne la mesure choisie que si le serveur la montre : le texte d'accord le dit alors.
  const avecSilhouette = Boolean(mine?.find((m) => m.id === choice)?.silhouette);

  useEffect(() => {
    api
      .get<{ shop_name: string | null; expires_at: string }>(`/invites/${token}`)
      .then(setView)
      .catch(() => setView("invalid"));
    MeasurementsApi.list()
      .then((rows) => {
        setMine(rows);
        if (rows[0]) setChoice(rows[0].id);
      })
      .catch(() => setMine([]));
  }, [token]);

  async function act(kind: "accept" | "decline") {
    setBusy(true);
    setError("");
    try {
      if (kind === "accept") {
        const r = await api.post<{ needs_confirmation?: boolean }>(`/invites/${token}/accept`, {
          measurement_id: choice,
          ...(avecSilhouette ? { silhouette_vue: true } : {}),
        });
        setToConfirm(Boolean(r?.needs_confirmation));
      } else await api.post(`/invites/${token}/decline`);
      setDone(kind === "accept" ? "accepted" : "declined");
    } catch {
      setError(tr("Cela n'a pas abouti. Le lien n'est peut-être plus valable.", "That did not work. The link may no longer be valid."));
    } finally {
      setBusy(false);
    }
  }

  const header = <PageHeader title={tr("Invitation", "Invitation")} back />;

  if (view === null) return <>{header}<div className="container section"><Spinner /></div></>;

  if (view === "invalid") {
    return (
      <>
        {header}
        <div className="container section">
          <EmptyState
            icon={<IconLock size={28} strokeWidth={1.6} />}
            title={tr("Ce lien n'est plus valable", "This link is no longer valid")}
            body={tr("Demandez-en un nouveau à votre tailleur.", "Ask your tailor for a new one.")}
            action={<Link href="/accueil"><Button variant="secondary">{tr("Retour à l'accueil", "Back to home")}</Button></Link>}
          />
        </div>
      </>
    );
  }

  const shop = view.shop_name || tr("Un atelier", "A workshop");

  if (done) {
    return (
      <>
        {header}
        <div className="container section">
          <EmptyState
            icon={<IconCheck size={28} strokeWidth={2} />}
            title={done === "accepted" ? tr("Mesures partagées", "Measurements shared") : tr("Invitation refusée", "Invitation declined")}
            body={
              done === "accepted"
                ? toConfirm
                  ? tr(`${shop} doit encore confirmer avant que la mesure que vous avez choisie n'entre dans sa fiche. Vous pouvez retirer votre accord à tout moment depuis votre profil.`, `${shop} still has to confirm before the measurement you chose goes into its record. You can withdraw your consent at any time from your profile.`)
                  : tr(`${shop} voit maintenant la mesure que vous avez choisie. Vous pouvez retirer cet accord à tout moment depuis votre profil.`, `${shop} can now see the measurement you chose. You can withdraw this at any time from your profile.`)
                : tr("Rien n'a été partagé.", "Nothing was shared.")
            }
            action={<Link href="/accueil"><Button variant="secondary">{tr("Retour à l'accueil", "Back to home")}</Button></Link>}
          />
        </div>
      </>
    );
  }

  return (
    <>
      {header}
      <div className="container section invitePage">
        <h2 style={{ marginTop: 0 }}>{tr(`${shop} vous invite à partager vos mesures`, `${shop} invites you to share your measurements`)}</h2>
        <ul className="inviteReassure">
          <li><IconLock size={18} aria-hidden /> {tr("Le tailleur ne voit rien tant que vous n'avez pas accepté.", "The tailor sees nothing until you accept.")}</li>
          <li><IconMeasure size={18} aria-hidden /> {avecSilhouette
            ? tr("Vos mesures et votre silhouette sans visage sont partagées, jamais vos photos.", "Your measurements and your faceless silhouette are shared, never your photos.")
            : tr("Seules vos mesures sont partagées, jamais vos photos.", "Only your measurements are shared, never your photos.")}</li>
          <li><IconCheck size={18} aria-hidden /> {tr("Vous pouvez retirer votre accord à tout moment.", "You can withdraw your consent at any time.")}</li>
        </ul>
        <ErrorBanner message={error} />

        {mine === null ? (
          <Spinner />
        ) : mine.length === 0 ? (
          <EmptyState
            icon={<IconMeasure size={28} strokeWidth={1.6} />}
            title={tr("Vous n'avez pas encore de mesures", "You have no measurements yet")}
            body={tr("Prenez-les en deux photos, puis revenez sur ce lien.", "Take them with two photos, then come back to this link.")}
            action={<Link href="/mesures/nouvelle"><Button>{tr("Prendre mes mesures", "Take my measurements")}</Button></Link>}
          />
        ) : (
          <fieldset className="inviteChoice">
            <legend>{tr("Quelle mesure partager ?", "Which measurement to share?")}</legend>
            {mine.map((m, i) => (
              <label key={m.id} className="inviteOption">
                <input type="radio" name="mesure" value={m.id} checked={choice === m.id} onChange={() => setChoice(m.id)} />
                <span>
                  {tr("Mesure", "Measurement")} {mine.length - i} · {m.height_cm} cm{m.weight_kg ? ` · ${m.weight_kg} kg` : ""}
                </span>
              </label>
            ))}
          </fieldset>
        )}

        {mine && mine.length > 0 && (
          <div className="actionBar" style={{ marginTop: 16 }}>
            <Button variant="ghost" onClick={() => act("decline")} disabled={busy}>{tr("Refuser", "Decline")}</Button>
            <Button block onClick={() => act("accept")} disabled={busy || !choice}>
              {tr(`Partager avec ${shop}`, `Share with ${shop}`)}
            </Button>
          </div>
        )}
      </div>
    </>
  );
}
