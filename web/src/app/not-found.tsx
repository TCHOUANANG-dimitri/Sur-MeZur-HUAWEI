"use client";

/**
 * Page introuvable (404), dans la langue du telephone. Remplace l'ecran
 * anglais par defaut de Next.js, qui n'offrait aucun chemin de retour.
 */

import Image from "next/image";
import Link from "next/link";
import { tr } from "@/lib/i18n";

export default function Introuvable() {
  return (
    <main className="statusScreen">
      <Image src="/logo-mark.png" alt="" width={61} height={64} className="logoCartouche" />
      <h1>{tr("Page introuvable", "Page not found")}</h1>
      <p>{tr("Cette adresse ne mène à rien. Elle a peut-être changé.", "This address leads nowhere. It may have moved.")}</p>
      <div className="statusActions">
        <Link href="/" className="btn btnPrimary btnBlock">
          {tr("Retour à l'accueil", "Back to home")}
        </Link>
        <Link href="/contact" className="btn btnGhost btnBlock">
          {tr("Nous contacter", "Contact us")}
        </Link>
      </div>
    </main>
  );
}
