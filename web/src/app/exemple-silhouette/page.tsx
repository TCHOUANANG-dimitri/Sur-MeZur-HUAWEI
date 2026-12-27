import type { Metadata } from "next";
import { Suspense } from "react";
import { Exemple } from "./Exemple";

// Page d'essai du composant (corps synthétiques) : pas faite pour être indexée.
export const metadata: Metadata = {
  title: "Exemple de silhouette mesurée",
  robots: { index: false, follow: false },
};

export default function Page() {
  return (
    <Suspense fallback={null}>
      <Exemple />
    </Suspense>
  );
}
