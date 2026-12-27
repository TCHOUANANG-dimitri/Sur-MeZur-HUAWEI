"use client";

import { useEffect, useState } from "react";
import { PublicApi } from "@/lib/api/endpoints";

/** Vrai quand le serveur affiche les 21/27 mesures. Faux tant qu'on ne sait pas, ou hors ligne. */
export function useMesures2127(): boolean {
  const [actif, setActif] = useState(false);
  useEffect(() => {
    PublicApi.config().then((c) => setActif(Boolean(c.mesures_21_27))).catch(() => {});
  }, []);
  return actif;
}
