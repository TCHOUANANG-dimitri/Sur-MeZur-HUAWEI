"use client";

/**
 * Invitation de mesure par lien (espace tailleur, fiche d'une personne du
 * carnet). Le lien n'est affiche qu'une fois, a sa creation : le serveur n'en
 * garde que l'empreinte. Il expire, se revoque, et la personne donne son accord
 * avant que ses mesures n'arrivent ici. Aucune photo n'est jamais montree.
 */

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/client";
import { whatsappHref } from "@/lib/contact";
import { Button, ErrorBanner } from "@/components/ui";
import { tr } from "@/lib/i18n";

interface Invite {
  id: string;
  status: "pending" | "to_confirm" | "accepted" | "rejected" | "declined" | "expired" | "revoked" | "withdrawn";
  expires_at: string;
  created_at: string | null;
  accepted_at: string | null;
}

const STATUS: Record<Invite["status"], [string, string]> = {
  pending: ["En attente", "Waiting"],
  to_confirm: ["Mesures reçues, à confirmer", "Measurements received, to confirm"],
  accepted: ["Mesures partagées", "Measurements shared"],
  rejected: ["Non ajoutées à la fiche", "Not added to the record"],
  declined: ["Refusée", "Declined"],
  expired: ["Expirée", "Expired"],
  revoked: ["Révoquée", "Revoked"],
  withdrawn: ["Accord retiré", "Consent withdrawn"],
};

const dateFr = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

export function InviteBlock({ clientId, clientName, phone }: { clientId: string; clientName: string; phone?: string }) {
  const [invites, setInvites] = useState<Invite[]>([]);
  const [link, setLink] = useState<{ url: string; expires: string } | null>(null);
  const [days, setDays] = useState(7);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(() => {
    api
      .get<(Invite & { tailor_client_id: string })[]>("/tailor/invites")
      .then((rows) => setInvites(rows.filter((r) => r.tailor_client_id === clientId)))
      .catch(() => setInvites([]));
  }, [clientId]);
  useEffect(refresh, [refresh]);

  async function create() {
    setBusy(true);
    setError("");
    try {
      const r = await api.post<{ path: string; expires_at: string }>("/tailor/invites", { tailor_client_id: clientId, days });
      setLink({ url: `${window.location.origin}${r.path}`, expires: r.expires_at });
      setCopied(false);
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : tr("Création impossible.", "Could not create."));
    } finally {
      setBusy(false);
    }
  }

  async function revoke(id: string) {
    try {
      await api.delete(`/tailor/invites/${id}`);
      setLink(null);
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : tr("Révocation impossible.", "Could not revoke."));
    }
  }

  async function decide(id: string, what: "confirm" | "reject") {
    try {
      await api.post(`/tailor/invites/${id}/${what}`);
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : tr("Action impossible.", "Could not do that."));
    }
  }

  async function copy() {
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link.url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  const message = tr(
    `Bonjour, voici le lien pour prendre vos mesures avec Sur-MeZur. Vous choisissez ce que vous partagez : ${link?.url ?? ""}`,
    `Hello, here is the link to take your measurements with Sur-MeZur. You choose what you share: ${link?.url ?? ""}`
  );

  return (
    <section className="card inviteBlock no-print" aria-labelledby={`invite-${clientId}`} style={{ marginBottom: 14 }}>
      <h2 id={`invite-${clientId}`} style={{ fontSize: 16, margin: "0 0 4px" }}>{tr("Inviter à se mesurer", "Invite to measure")}</h2>
      <p className="muted" style={{ margin: "0 0 10px", fontSize: 14 }}>
        {tr(
          `${clientName} prend ses mesures sur son téléphone et choisit de vous les partager. Vous ne voyez rien avant son accord, jamais ses photos.`,
          `${clientName} takes their measurements on their phone and chooses to share them with you. You see nothing before their consent, and never their photos.`
        )}
      </p>
      <ErrorBanner message={error} />

      {link ? (
        <div className="inviteLink" role="status">
          <p style={{ margin: "0 0 6px", fontSize: 13 }}>
            {tr(`Lien valable jusqu'au ${dateFr(link.expires)}. Il n'est affiché qu'une fois : copiez-le maintenant.`, `Link valid until ${dateFr(link.expires)}. It is shown only once: copy it now.`)}
          </p>
          <input className="input" readOnly value={link.url} aria-label={tr("Lien d'invitation", "Invitation link")} onFocus={(e) => e.currentTarget.select()} />
          <div className="tActionRow" style={{ marginTop: 8 }}>
            <Button variant="secondary" onClick={copy}>{copied ? tr("Lien copié", "Link copied") : tr("Copier le lien", "Copy link")}</Button>
            <a className="btn btnSecondary" href={whatsappHref(phone ?? "", message)} target="_blank" rel="noopener noreferrer">
              {tr("Envoyer par WhatsApp", "Send on WhatsApp")}
            </a>
          </div>
        </div>
      ) : (
        <div className="tActionRow">
          <label className="inviteDays">
            <span className="srOnly">{tr("Durée de validité", "Validity")}</span>
            <select className="input" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              <option value={1}>{tr("Valable 1 jour", "Valid 1 day")}</option>
              <option value={7}>{tr("Valable 7 jours", "Valid 7 days")}</option>
              <option value={30}>{tr("Valable 30 jours", "Valid 30 days")}</option>
            </select>
          </label>
          <Button onClick={create} disabled={busy}>{busy ? "…" : tr("Créer un lien", "Create a link")}</Button>
        </div>
      )}

      {invites.length > 0 && (
        <ul className="inviteList">
          {invites.map((i) => (
            <li key={i.id}>
              <span>
                <strong>{tr(...STATUS[i.status])}</strong>
                <span className="muted"> · {i.status === "accepted" && i.accepted_at ? dateFr(i.accepted_at) : tr(`jusqu'au ${dateFr(i.expires_at)}`, `until ${dateFr(i.expires_at)}`)}</span>
              </span>
              {i.status === "to_confirm" && (
                <span className="inviteDecide">
                  <Button variant="secondary" onClick={() => decide(i.id, "confirm")}>{tr("Ajouter à la fiche", "Add to the record")}</Button>
                  <Button variant="ghost" onClick={() => decide(i.id, "reject")}>{tr("Ignorer", "Ignore")}</Button>
                </span>
              )}
              {i.status === "pending" && (
                <Button variant="ghost" onClick={() => revoke(i.id)} aria-label={tr(`Révoquer le lien (${dateFr(i.expires_at)})`, `Revoke link (${dateFr(i.expires_at)})`)}>
                  {tr("Révoquer", "Revoke")}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
