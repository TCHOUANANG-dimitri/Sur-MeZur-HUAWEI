"use client";

/**
 * Erreur d'affichage d'une page : message en francais ou en anglais, avec une
 * sortie. Sans reseau (un morceau de l'application n'a pas pu etre charge), on
 * le dit au lieu de parler d'une panne.
 */

import Image from "next/image";
import { useEffect, useState } from "react";
import { tr } from "@/lib/i18n";

export default function Erreur({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  const [horsLigne, setHorsLigne] = useState(false);

  useEffect(() => {
    setHorsLigne(typeof navigator !== "undefined" && navigator.onLine === false);
    console.error(error);
  }, [error]);

  return (
    <main className="statusScreen" role="alert">
      <Image src="/logo-mark.png" alt="" width={61} height={64} unoptimized className="logoCartouche" />
      <h1>
        {horsLigne
          ? tr("Vous êtes hors ligne", "You're offline")
          : tr("La page n'a pas pu s'afficher", "This page couldn't be displayed")}
      </h1>
      <p>
        {horsLigne
          ? tr("Vérifiez votre connexion, puis réessayez.", "Check your connection, then try again.")
          : tr("Réessayez. Si cela continue, contactez-nous.", "Try again. If it keeps happening, contact us.")}
      </p>
      <div className="statusActions">
        <button
          type="button"
          className="btn btnPrimary btnBlock"
          onClick={() => {
            // Rechargement complet : `reset` seul ne recharge pas un fichier manquant.
            reset();
            window.location.reload();
          }}
        >
          {tr("Réessayer", "Try again")}
        </button>
        {/* Lien simple et non <Link> : la navigation interne peut etre ce qui a casse. */}
        <a href="/" className="btn btnGhost btnBlock">
          {tr("Retour à l'accueil", "Back to home")}
        </a>
      </div>
    </main>
  );
}
