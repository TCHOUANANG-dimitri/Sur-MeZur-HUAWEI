"use client";

/**
 * Dernier filet : une erreur dans la mise en page racine elle-meme. Ni les
 * feuilles de style ni le choix de langue ne sont garantis ici, d'ou les
 * styles en ligne et les deux langues cote a cote.
 */

export default function ErreurGlobale() {
  return (
    <html lang="fr">
      <body style={{ margin: 0, fontFamily: "system-ui, sans-serif", textAlign: "center", padding: "20vh 24px", color: "#1f2a44", background: "#fff" }}>
        <h1 style={{ fontSize: 22 }}>Sur-MeZur n&apos;a pas pu s&apos;afficher</h1>
        <p lang="en" style={{ color: "#5b6472" }}>Sur-MeZur couldn&apos;t be displayed.</p>
        <button
          type="button"
          onClick={() => window.location.reload()}
          style={{ minHeight: 48, padding: "0 24px", border: 0, borderRadius: 12, background: "#5b21b6", color: "#fff", fontSize: 16, fontWeight: 600 }}
        >
          Réessayer / Try again
        </button>
      </body>
    </html>
  );
}
