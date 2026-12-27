/**
 * Guide du drapé libre (transformation « drape_libre » du moteur) : texte seul,
 * sans dépendance, pour pouvoir être testé avec node. Le moteur ne trace aucun
 * drapé : les seuls chiffres repris ici sont ceux de ses réglages (largeur,
 * marge d'ourlet, biais à 45°). Tout le reste se règle sur le mannequin.
 */

export type Texte = [string, string]; // [français, anglais]

export interface DrapeLibre {
  variante: "buste" | "hanche";
  biais: boolean;
  largeurCm: number | null;
  margeOurletCm: number | null;
}

export type CleSchema = "base" | "sens" | "attache" | "plis" | "epingles" | "aplomb" | "marques" | "coudre";

export interface EtapeDrape {
  cle: CleSchema;
  titre: Texte;
  texte: Texte;
}

/** Lit la transformation dans le journal du moteur (result.transformations). */
export function lireDrapeLibre(journal: unknown): DrapeLibre | null {
  if (!Array.isArray(journal)) return null;
  const t = journal.find((x) => x && typeof x === "object" && x.id === "drape_libre");
  if (!t) return null;
  const r = t.reglages ?? {};
  const nombre = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  return {
    variante: t.variante === "hanche" ? "hanche" : "buste",
    biais: r.sens_tissu !== "droit_fil",
    largeurCm: nombre(r.largeur_tissu_cm),
    margeOurletCm: nombre(r.marge_ourlet_cm),
  };
}

export function pointsAttache(variante: DrapeLibre["variante"]): Texte[] {
  return variante === "hanche"
    ? [
        ["A : couture de côté, à la taille", "A: side seam, at the waist"],
        ["B : milieu devant, à la hauteur des hanches", "B: centre front, at hip level"],
      ]
    : [
        ["A : épaule, au milieu de la couture d'épaule", "A: shoulder, middle of the shoulder seam"],
        ["B : milieu devant, à la hauteur de la poitrine", "B: centre front, at bust level"],
        ["C : couture de côté, à la taille", "C: side seam, at the waist"],
      ];
}

export function etapesDrape(d: DrapeLibre): EtapeDrape[] {
  const largeur = d.largeurCm === null ? null : String(d.largeurCm).replace(".", ",");
  const marge = d.margeOurletCm ? String(d.margeOurletCm).replace(".", ",") : null;
  const suite = d.variante === "hanche" ? "B" : "B puis C";
  const suiteEn = d.variante === "hanche" ? "B" : "B then C";
  return [
    {
      cle: "base",
      titre: ["Préparez la base sur le mannequin", "Set up the base on the form"],
      texte: [
        "Cousez la base ajustée et enfilez-la sur le mannequin, ou sur la cliente. Vérifiez qu'elle tombe bien : le drapé s'appuie sur elle. Repérez les croix d'attache.",
        "Sew the fitted base and put it on the dress form, or on the client. Check that it hangs well: the drape rests on it. Find the attachment crosses.",
      ],
    },
    {
      cle: "sens",
      titre: d.biais ? ["Coupez la pièce dans le biais", "Cut the piece on the bias"] : ["Coupez la pièce dans le droit-fil", "Cut the piece on the straight grain"],
      texte: d.biais
        ? [
            `Posez la « Pièce de tissu à draper »${largeur ? ` (${largeur} cm de large)` : ""} à 45° sur le tissu. Le biais s'étire : manipulez-le peu et ne tirez pas dessus.`,
            `Lay the draping piece${largeur ? ` (${d.largeurCm} cm wide)` : ""} at 45° on the fabric. Bias stretches: handle it little and do not pull it.`,
          ]
        : [
            `Coupez la « Pièce de tissu à draper »${largeur ? ` (${largeur} cm de large)` : ""} avec sa longueur dans le droit-fil. Les plis seront plus nets qu'en biais.`,
            `Cut the draping piece${largeur ? ` (${d.largeurCm} cm wide)` : ""} with its length on the straight grain. Folds will be crisper than on the bias.`,
          ],
    },
    {
      cle: "attache",
      titre: ["Fixez le premier point d'attache", "Pin the first attachment point"],
      texte: [
        `Épinglez l'extrémité 1 de la pièce au point A de la base.${marge ? ` Laissez ${marge} cm d'ourlet au-delà du point.` : ""}`,
        `Pin end 1 of the piece to point A on the base.${marge ? ` Leave ${d.margeOurletCm} cm of hem beyond the point.` : ""}`,
      ],
    },
    {
      cle: "plis",
      titre: ["Formez les plis", "Shape the folds"],
      texte: [
        `Menez le tissu vers ${suite}, en le laissant tomber en plis souples. Nombre et profondeur des plis : à ajuster sur le mannequin.`,
        `Take the fabric towards ${suiteEn}, letting it fall into soft folds. Number and depth of folds: adjust on the form.`,
      ],
    },
    {
      cle: "epingles",
      titre: ["Épinglez", "Pin"],
      texte: [
        `Épinglez les plis à ${d.variante === "hanche" ? "B" : "B, puis à C"}, sans tirer. Les croix ne sont qu'un départ : déplacez les épingles jusqu'au rendu voulu.`,
        `Pin the folds at ${d.variante === "hanche" ? "B" : "B, then at C"}, without pulling. The crosses are only a start: move the pins until you get the look you want.`,
      ],
    },
    {
      cle: "aplomb",
      titre: ["Contrôlez l'aplomb", "Check the hang"],
      texte: [
        "Reculez de quelques pas. Avec un fil à plomb (un poids au bout d'un fil), vérifiez que le milieu devant de la base reste vertical. Si le drapé la tire ou la déforme, desserrez les épingles.",
        "Step back. With a plumb line (a weight on a thread), check that the centre front of the base stays vertical. If the drape pulls or distorts it, loosen the pins.",
      ],
    },
    {
      cle: "marques",
      titre: ["Marquez", "Mark"],
      texte: [
        "À la craie ou au fil de bâti, marquez chaque pli et chaque point d'attache, à la fois sur la base et sur la pièce. Prenez une photo du drapé avant de le retirer.",
        "With chalk or basting thread, mark every fold and attachment point, on both the base and the piece. Take a photo of the drape before removing it.",
      ],
    },
    {
      cle: "coudre",
      titre: ["Reportez et cousez", "Transfer and sew"],
      texte: [
        "Retirez le drapé, posez la base à plat et faites correspondre les marques. Bâtissez, essayez sur le mannequin, ajustez, puis cousez. Finissez les bords en ourlet roulotté.",
        "Remove the drape, lay the base flat and match the marks. Baste, try on the form, adjust, then sew. Finish the edges with a rolled hem.",
      ],
    },
  ];
}
