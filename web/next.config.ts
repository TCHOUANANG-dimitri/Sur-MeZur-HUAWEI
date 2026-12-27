import path from "node:path";
import type { NextConfig } from "next";

// Origine du backend FastAPI. Cote navigateur on ne l'utilise jamais
// directement : tout passe par les rewrites ci-dessous, pour que le code
// client garde des chemins relatifs (`/api/...`) exactement comme le
// frontend Vite le faisait via son proxy.
//
// Deux consequences, l'une prevue et l'autre heureuse :
//  - aucune requete cross-origin, donc aucune configuration CORS a maintenir
//    cote backend ;
//  - la reecriture s'execute cote SERVEUR (Vercel), pas dans le navigateur :
//    un site servi en HTTPS peut donc appeler une API en HTTP sans declencher
//    de blocage pour contenu mixte.
const API_ORIGIN = process.env.API_ORIGIN ?? "http://localhost:8000";

// Une seule page de telechargement : celle du site (landing), qui choisit la
// langue du visiteur. L'application y renvoie, au lieu d'en garder une copie.
const LANDING_ORIGIN = (process.env.LANDING_ORIGIN ?? "https://sur-mezur.com").replace(/\/$/, "");

const nextConfig: NextConfig = {
  reactStrictMode: true,

  // Ce dossier est un depot independant, mais il reste physiquement imbrique
  // dans l'arborescence du monorepo, qui possede son propre package-lock.json.
  // Sans cette ligne, Next remonte jusqu'a ce lockfile parent et deduit une
  // racine d'espace de travail erronee, ce qui fausse le calcul des fichiers
  // a embarquer au deploiement.
  outputFileTracingRoot: path.join(__dirname),

  // Hebergement mutualise (o2switch) : nombre de processus et memoire
  // limites par compte. Par defaut Next lance un worker par coeur du serveur
  // (des dizaines), que le systeme tue : la construction s'effondre
  // (« kill EPERM »). `NEXT_BUILD_CPUS=1` (pose par le script de mise a jour
  // o2switch) construit dans un seul processus ; sans la variable (poste de
  // dev, Vercel), rien ne change.
  ...(process.env.NEXT_BUILD_CPUS
    ? {
        experimental: {
          cpus: Number(process.env.NEXT_BUILD_CPUS) || 1,
          webpackBuildWorker: false,
          workerThreads: false,
        },
      }
    : {}),

  async redirects() {
    return [{ source: "/telecharger", destination: `${LANDING_ORIGIN}/telecharger`, permanent: false }];
  },

  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_ORIGIN}/api/:path*` },
      { source: "/uploads/:path*", destination: `${API_ORIGIN}/uploads/:path*` },
    ];
  },

  // En-tetes de securite. Tout le trafic d'API passe
  // par la meme origine (rewrites ci-dessus), d'ou `connect-src 'self'`.
  // `'unsafe-inline'` en script-src est exige par Next sans nonce ; `blob:`
  // sert aux fichiers proteges affiches via URL.createObjectURL (photos,
  // patrons) ; la camera est autorisee pour le site lui-meme. HSTS est pose ici
  // (o2switch ne l'ajoute pas).
  async headers() {
    return [
      // Polices auto-hébergées : mises en cache longtemps (30 jours).
      {
        source: "/fonts/:file*",
        headers: [{ key: "Cache-Control", value: "public, max-age=2592000" }],
      },
      {
        source: "/:path*",
        headers: [
          // L'application n'a rien à faire dans les résultats de recherche :
          // c'est la landing (sur-mezur.com) qui est référencée. Évite aussi
          // qu'une fiche partagée (mesures d'une personne) soit indexée.
          { key: "X-Robots-Tag", value: "noindex" },
          // HTTPS obligatoire pendant un an (sans includeSubDomains : tous les
          // sous-domaines d'o2switch ne sont pas forcement en HTTPS).
          { key: "Strict-Transport-Security", value: "max-age=31536000" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(self), microphone=(), geolocation=(self)" },
          {
            key: "Content-Security-Policy",
            value: [
              "default-src 'self'",
              "script-src 'self' 'unsafe-inline'",
              "style-src 'self' 'unsafe-inline'",
              "font-src 'self'",
              "img-src 'self' data: blob:",
              "media-src 'self' blob:",
              "connect-src 'self'",
              "worker-src 'self'",
              "manifest-src 'self'",
              "frame-ancestors 'none'",
              "form-action 'self'",
              "base-uri 'self'",
            ].join("; "),
          },
        ],
      },
      // (apres la regle generale : pour une meme cle, la derniere regle l'emporte)
      // Fiche de mesures partagee : le jeton est dans l'adresse. Rien ne doit la
      // garder (navigateur, proxy), ni la transmettre a un autre site.
      {
        source: "/fiches/:token",
        headers: [
          { key: "Cache-Control", value: "private, no-store, max-age=0" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "X-Robots-Tag", value: "noindex, nofollow, noarchive, nosnippet" },
        ],
      },
    ];
  },
};

export default nextConfig;
