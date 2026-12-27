import type { Metadata, Viewport } from "next";
import { SITE_URL } from "@/lib/site";
// Polices auto-hébergées (public/fonts) : aucune requête vers Google.
import "@/styles/fonts.css";
import "@/styles/globals.css";
import "@/styles/shell.css";
import "@/styles/ui.css";
import "@/styles/auth.css";
import "@/styles/landing.css";
import "@/styles/catalog.css";
import "@/styles/feed.css";
import "@/styles/mesures.css";
import "@/styles/profile.css";
import "@/styles/mesurer.css";
// Espace tailleur (B3).
import "@/styles/tailleur.css";
// Page d'accueil publique (B1) : chargee en dernier avec les ajustements.
import "@/styles/accueil.css";
// Charge en dernier : affine ce que les feuilles precedentes posent.
import "@/styles/mobile.css";
import { LangProvider } from "@/lib/i18n";
import { AuthProvider } from "@/components/AuthProvider";
import { AcquisitionTracker } from "@/components/AcquisitionTracker";
import { MaintenanceScreen } from "@/components/MaintenanceScreen";
import { SwRegister } from "@/components/SwRegister";
import { THEME_BOOT } from "@/lib/theme";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  manifest: "/manifest.webmanifest",
  title: "Sur-MeZur — Vos mesures, sans mètre ruban",
  description:
    "Choisissez un modèle, prenez deux photos, obtenez vos mesures de couture et repartez avec votre fiche prête à imprimer.",
  icons: { icon: "/icon.png", apple: "/icon.png" },
  appleWebApp: { capable: true, statusBarStyle: "default", title: "Sur-MeZur" },
};

// `viewport-fit=cover` + les variables `env(safe-area-inset-*)` du CSS : sans
// les deux, la barre d'onglets passe sous l'indicateur d'accueil des iPhone
// recents.
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  // Barre d'etat du telephone : violette en clair, sombre en theme sombre.
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#5b21b6" },
    { media: "(prefers-color-scheme: dark)", color: "#17141f" },
  ],
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // suppressHydrationWarning : data-theme est posé par THEME_BOOT avant React.
    <html lang="fr" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT }} />
        {/* Les deux fichiers « latin » servent à presque tout le texte : chargés d'avance. */}
        <link rel="preload" href="/fonts/Inter-latin.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
        <link rel="preload" href="/fonts/PlayfairDisplay-latin.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
      </head>
      <body>
        <LangProvider>
          <AuthProvider>
            <MaintenanceScreen />
            <AcquisitionTracker />
            <SwRegister />
            {children}
          </AuthProvider>
        </LangProvider>
      </body>
    </html>
  );
}
