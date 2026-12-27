"use client";

/**
 * Écran de travail « mesures sur la silhouette » (maquette M3 v2, validée le 21/12/2026).
 *
 * Un outil de travail, pas un tableau de bord : un seul niveau d'information à la fois.
 *   - la silhouette reste en haut (elle ne bouge pas), seule la liste défile ;
 *   - une zone à la fois (nom seul + un point si une mesure est à reprendre) ;
 *   - une liste de 8 lignes au plus, une ligne de texte chacune ;
 *   - deux grands boutons ‹ › (et les flèches du clavier) parcourent les mesures dans
 *     l'ordre de la fiche : la zone et la vue changent toutes seules ;
 *   - au plus une alerte, sur une ligne, masquée quand la mesure à reprendre est ouverte ;
 *   - la légende s'ouvre derrière « ? », « Fiche atelier » est un bouton de l'en-tête.
 *
 * Présentation seulement : les valeurs, les positions des traits et les numéros viennent
 * du plan de la chaîne 21/27 (components/silhouette/types.ts). Jamais de photo.
 * `children` : le reste de la page (sous l'écran de travail) ; `barre` : barre d'action
 * du bas (tailleur : prix convenu, Accepter, Refuser).
 */

import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { formatCm } from "@/lib/measurements";
import { tr } from "@/lib/i18n";
import { IconBack, IconChevronRight, IconPrint } from "@/components/icons";
import type { GroupeId, PlanMesure, PlanMesures, PlanVue, VueNom } from "./types";
import { placerPastilles, coupeSousMenton } from "./geometrie";
import { Dessin, Zone, valeurAffichee } from "./MesuresSilhouette";
import { FicheAtelier } from "./FicheAtelier";
import {
  VUES, aConfirmer, estNf, libelleCourt, mesuresDeZone, meilleureVue, ordreFiche, titreZone, trajet,
  voisine, vuePourMesure, zoneDe, zonesDansVue, zonesDuPlan,
} from "./travail";
import "./silhouette.css";
import "./travail.css";

const NOM_VUE: Record<VueNom, [string, string]> = { face: ["Face", "Front"], profil: ["Profil", "Side"], dos: ["Dos", "Back"] };
/** Rayon d'un numéro à l'écran (px) ; place laissée de chaque côté du corps (numéro + valeur). */
const RAYON_PX = 13;
const LATERAL_PX = 66;
const MARGE_PX = 8;

const f1 = (x: number) => x.toFixed(1);
const valeurCourte = (m: PlanMesure) => (estNf(m) ? tr("au mètre", "by tape") : formatCm(m.valeur as number));

/* ------------------------------------------------------------------ figure */

interface FigureProps {
  plan: PlanMesures;
  vue: VueNom;
  /** Traits à dessiner (les clés des mesures). */
  cles: string[];
  /** Mode « une seule mesure » : son trait épais, sa valeur sur la silhouette. */
  seul: string | null;
  surChoix: (cle: string) => void;
  note?: string;
}

/** Cadre FIXE pour les trois vues : même échelle en face, profil et dos. */
function Figure({ plan, vue, cles, seul, surChoix, note }: FigureProps) {
  const uid = useId().replace(/:/g, "");
  const ref = useRef<HTMLDivElement>(null);
  const [t, setT] = useState({ w: 330, h: 290 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const lire = () => {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) setT((p) => (Math.abs(p.w - r.width) < 1 && Math.abs(p.h - r.height) < 1 ? p : { w: r.width, h: r.height }));
    };
    lire();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(lire);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const mesures = useMemo(() => new Map(plan.mesures.map((m) => [m.cle, m])), [plan]);
  const gabarit = useMemo(() => {
    const vs = Object.values(plan.vues) as PlanVue[];
    return {
      y0: Math.min(...vs.map((v) => v.boite[1])),
      y1: Math.max(...vs.map((v) => v.boite[3])),
      bw: Math.max(...vs.map((v) => v.boite[2] - v.boite[0])),
    };
  }, [plan]);

  const pv = plan.vues[vue];
  const zones = useMemo(() => (pv ? pv.zones.filter((z) => cles.includes(z.cle) && mesures.has(z.cle)) : []), [pv, cles, mesures]);
  const e = Math.min((t.w - 2 * LATERAL_PX) / gabarit.bw, (t.h - 2 * MARGE_PX) / (gabarit.y1 - gabarit.y0));
  const u = 1 / e;
  const rp = RAYON_PX / e;
  const placement = useMemo(() => (pv ? placerPastilles(pv, zones, rp) : null), [pv, zones, rp]);

  if (!pv || !placement) return <div ref={ref} className="mtFigure" />;

  const cx = (pv.boite[0] + pv.boite[2]) / 2;
  const vb = { x: cx - t.w / e / 2, y: (gabarit.y0 + gabarit.y1) / 2 - t.h / e / 2, w: t.w / e, h: t.h / e };
  const coupe = coupeSousMenton(pv.tete);
  const mSeul = seul ? mesures.get(seul) ?? null : null;
  const label = mSeul
    ? tr(
        `Silhouette vue de ${NOM_VUE[vue][0].toLowerCase()}, mesure ${mSeul.numero} ${libelleCourt(mSeul)} : ${valeurAffichee(mSeul)}.`,
        `Silhouette, ${NOM_VUE[vue][1].toLowerCase()} view, measurement ${mSeul.numero} ${libelleCourt(mSeul)}: ${valeurAffichee(mSeul)}.`,
      )
    : tr(
        `Silhouette vue de ${NOM_VUE[vue][0].toLowerCase()}, ${zones.length} mesures de la zone. La liste suit.`,
        `Silhouette, ${NOM_VUE[vue][1].toLowerCase()} view, ${zones.length} measurements for the zone. The list follows.`,
      );

  return (
    <div ref={ref} className="mtFigure">
      {note && <span className="mtSynth">{note}</span>}
      {zones.length === 0 && <p className="mtVide">{tr("Aucune mesure de cette zone sur cette vue", "No measurement for this zone on this view")}</p>}
      <svg className={`mtSvg${seul ? " mtSeul" : ""}`} viewBox={`${f1(vb.x)} ${f1(vb.y)} ${f1(vb.w)} ${f1(vb.h)}`} role="img" aria-label={label}>
        <defs>
          {coupe !== null && (
            <clipPath id={`mt-coupe-${uid}`}><rect x={-20000} y={f1(coupe)} width={40000} height={40000} /></clipPath>
          )}
        </defs>
        {pv.tete && <ellipse className="msilTete" cx={f1(pv.tete[0])} cy={f1(pv.tete[1])} rx={f1(pv.tete[2] * 0.78)} ry={f1(pv.tete[2] * 1.05)} />}
        <path className="msilSilhouette" d={pv.contour} clipPath={coupe !== null ? `url(#mt-coupe-${uid})` : undefined} />
        <g aria-hidden="true">
          {zones.map((z) => {
            const m = mesures.get(z.cle)!;
            return (
              <g key={z.cle} className={`msilZone msilG-${m.groupe}${estNf(m) ? " msilNf" : ""}${seul === z.cle ? " msilActif" : ""}`}>
                <Zone z={z} u={u} />
              </g>
            );
          })}
          {placement.pastilles.map((p) => {
            const m = mesures.get(p.cle)!;
            const cote = p.cote === "gauche" ? 1 : -1;
            const actif = seul === p.cle;
            let pill = null;
            if (seul) {
              const txt = valeurCourte(m);
              const pw = (txt.length * 7.6 + 16) * u;
              const ph = 22 * u;
              const fs = 12.5 * u;
              let py = p.y + rp + 3 * u;
              if (py + ph > vb.y + vb.h - 2 * u) py = p.y - rp - 3 * u - ph;
              const px = Math.min(Math.max(p.x - pw / 2, vb.x + 2 * u), vb.x + vb.w - pw - 2 * u);
              pill = (
                <>
                  <rect className={`mtValFond${estNf(m) ? " mtValNf" : ""}`} x={f1(px)} y={f1(py)} width={f1(pw)} height={f1(ph)} rx={f1(ph / 2)} />
                  <text className="mtValTxt" x={f1(px + pw / 2)} y={f1(py + ph / 2 + fs * 0.35)} textAnchor="middle" fontSize={f1(fs)}>{txt}</text>
                </>
              );
            }
            return (
              <g
                key={p.cle}
                className={`msilPastille msilG-${m.groupe}${estNf(m) ? " msilNf" : ""}${actif ? " msilActif" : ""}${seul ? " mtMuet" : ""}`}
                onClick={seul ? undefined : () => surChoix(p.cle)}
              >
                <line className="msilLien" x1={f1(p.x + cote * rp)} y1={f1(p.y)} x2={f1(p.ancre[0])} y2={f1(p.ancre[1])} />
                <circle className="msilAncre" cx={f1(p.ancre[0])} cy={f1(p.ancre[1])} r={f1(3 * u)} />
                <circle className="msilToucher" cx={f1(p.x)} cy={f1(p.y)} r={f1(rp * 1.6)} />
                <circle className="msilRond" cx={f1(p.x)} cy={f1(p.y)} r={f1(rp)} />
                <text className="msilNum" x={f1(p.x)} y={f1(p.y + 4.5 * u)} textAnchor="middle" fontSize={f1(13 * u)}>{p.numero}</text>
                {pill}
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}

/* ----------------------------------------------------------------- écran */

export interface MesuresTravailProps {
  plan: PlanMesures;
  audience: "tailleur" | "client";
  /** Numéro de commande court, pour la fiche atelier. */
  reference?: string;
  /** Nom de la personne mesurée, pour la fiche atelier (facultatif). */
  nom?: string | null;
  /** Ce qui précède « 27 mesures » dans la ligne d'en-tête (ex. le statut). */
  statut?: React.ReactNode;
  /** Texte discret sur la silhouette (démonstration : « Corps synthétique »). Jamais pour une vraie personne. */
  note?: string;
  /** Barre d'action du bas (tailleur : prix convenu, Accepter / Refuser). */
  barre?: React.ReactNode;
  /** Le reste de la page, sous l'écran de travail. */
  children?: React.ReactNode;
  /** Ouvrir directement la fiche atelier (bouton « Imprimer » d'un autre écran). */
  ficheInitiale?: boolean;
  /** Texte du bouton retour de la fiche atelier. */
  libelleRetour?: string;
}

type Ecran = "travail" | "tout" | "fiche";

function Trajet({ m }: { m: PlanMesure }) {
  const t = trajet(m);
  return t && <small className="mtTrajet">{tr(...t)}</small>;
}

export function MesuresTravail({ plan, audience, reference, nom, statut, note, barre, children, ficheInitiale, libelleRetour }: MesuresTravailProps) {
  const uid = useId();
  const tailleur = audience === "tailleur";
  const zonesPlan = useMemo(() => zonesDuPlan(plan), [plan]);
  const vuesDispo = useMemo(() => VUES.filter((v) => plan.vues[v]), [plan]);
  // Saisie au mètre ou mesure partagée sans silhouette : les zones et la liste seulement.
  const sansSil = vuesDispo.length === 0;
  const parCle = useMemo(() => new Map(plan.mesures.map((m) => [m.cle, m])), [plan]);
  const nfs = useMemo(() => ordreFiche(plan).filter(estNf), [plan]);

  const [ecran, setEcran] = useState<Ecran>(ficheInitiale ? "fiche" : "travail");
  const [zone, setZone] = useState<GroupeId>("haut");
  const [vue, setVue] = useState<VueNom>(() => meilleureVue(plan, "haut"));
  const [mesure, setMesure] = useState<string | null>(null);
  const [aide, setAide] = useState(false);
  const [toutVue, setToutVue] = useState<VueNom>(vuesDispo[0] ?? "face");
  const [toutCle, setToutCle] = useState<string | null>(null);
  const [annonce, setAnnonce] = useState("");
  const listeRef = useRef<HTMLDivElement>(null);
  const titreRef = useRef<HTMLHeadingElement>(null);
  const retourFocus = useRef<string | null>(null);

  const mSel = mesure ? parCle.get(mesure) ?? null : null;
  const deZone = useMemo(() => mesuresDeZone(plan, zone), [plan, zone]);
  const clesVue = useMemo(
    () => (mesure ? [mesure] : zonesDansVue(plan, vue, zone).map((z) => z.cle)),
    [plan, vue, zone, mesure],
  );
  // Une seule information à la fois : l'alerte se masque quand la mesure à reprendre est ouverte.
  const alerte = nfs.length > 0 && !(mSel && estNf(mSel));

  const choisir = useCallback((cle: string) => {
    const m = parCle.get(cle);
    if (!m) return;
    setMesure(cle);
    setZone(zoneDe(plan, m));
    setVue((v) => vuePourMesure(plan, cle, v));
    setAide(false);
    setAnnonce(`${m.numero}. ${libelleCourt(m)} : ${valeurAffichee(m)}`);
  }, [parCle, plan]);

  const aller = useCallback((delta: 1 | -1) => {
    choisir(voisine(plan, mesure, zone, delta).cle);
  }, [choisir, plan, mesure, zone]);

  // Flèches du clavier : mesure précédente / suivante (jamais dans un champ de saisie).
  useEffect(() => {
    if (ecran !== "travail") return;
    const surTouche = (e: KeyboardEvent) => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      const cible = e.target as HTMLElement | null;
      if (cible && cible.closest("input, textarea, select, [contenteditable='true'], [role='dialog']")) return;
      if (e.key === "ArrowRight") { e.preventDefault(); aller(1); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); aller(-1); }
      else if (e.key === "Escape") {
        if (aide) setAide(false);
        else if (mesure) setMesure(null);
      }
    };
    document.addEventListener("keydown", surTouche);
    return () => document.removeEventListener("keydown", surTouche);
  }, [ecran, aller, aide, mesure]);

  // La ligne choisie reste visible dans la liste (sans faire défiler la page).
  useEffect(() => {
    const L = listeRef.current;
    if (!L) return;
    const ligne = L.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (!ligne) { L.scrollTop = 0; return; }
    const r = (ligne.closest("li") ?? ligne).getBoundingClientRect();
    const lr = L.getBoundingClientRect();
    if (r.top < lr.top) L.scrollTop -= lr.top - r.top + 4;
    else if (r.bottom > lr.bottom) L.scrollTop += r.bottom - lr.bottom + 4;
  }, [mesure, zone, ecran]);

  // Fermer l'aide en touchant ailleurs.
  useEffect(() => {
    if (!aide) return;
    const dehors = (e: PointerEvent) => {
      const c = e.target as HTMLElement | null;
      if (c && !c.closest(".mtAide") && !c.closest("[data-aide]")) setAide(false);
    };
    document.addEventListener("pointerdown", dehors);
    return () => document.removeEventListener("pointerdown", dehors);
  }, [aide]);

  // Changement d'écran : on revient en haut, le focus va au titre ; au retour, au bouton d'origine.
  const premier = useRef(true);
  useEffect(() => {
    if (premier.current) { premier.current = false; return; }
    window.scrollTo(0, 0);
    if (ecran === "travail") {
      if (retourFocus.current) document.getElementById(retourFocus.current)?.focus({ preventScroll: true });
    } else {
      titreRef.current?.focus({ preventScroll: true });
    }
  }, [ecran]);

  const ouvrir = (e: Ecran, idBouton: string) => { retourFocus.current = idBouton; setAide(false); setEcran(e); };

  const choisirZone = (g: GroupeId) => {
    setZone(g); setMesure(null); setAide(false);
    setVue(meilleureVue(plan, g));
    setAnnonce(tr(`Zone ${titreZone(plan, g, true)}.`, `Zone ${titreZone(plan, g, false)}.`));
  };
  const choisirVue = (v: VueNom) => {
    if (mesure && !plan.vues[v]?.zones.some((z) => z.cle === mesure)) setMesure(null);
    setVue(v);
  };
  const toucherLigne = (cle: string) => {
    if (mesure === cle) { setMesure(null); setAnnonce(tr("Mesure désélectionnée.", "Measurement deselected.")); }
    else choisir(cle);
  };

  const fr = tr("fr", "en") === "fr";

  /* -------- fiche atelier -------- */
  if (ecran === "fiche") {
    return (
      <div className="mtEcranPlein">
        <FicheAtelier plan={plan} reference={reference} nom={nom} note={note} surRetour={() => setEcran("travail")} libelleRetour={libelleRetour} />
      </div>
    );
  }

  /* -------- voir tous les traits -------- */
  if (ecran === "tout") {
    const pv = plan.vues[toutVue];
    const sel = toutCle ? parCle.get(toutCle) ?? null : null;
    return (
      <div className="mtEcranPlein mtTout">
        <div className="mtToutTete">
          <button type="button" className="mtBtn mtBtnSec" onClick={() => setEcran("travail")}>
            <IconBack size={20} strokeWidth={2.6} aria-hidden /> {tr("Retour", "Back")}
          </button>
          <h2 ref={titreRef} tabIndex={-1}>{tr("Tous les traits", "All the lines")}</h2>
        </div>
        <section className="mtCarte">
          <div className="mtVues" role="group" aria-label={tr("Vue de la silhouette", "Silhouette view")}>
            {vuesDispo.map((v) => (
              <button key={v} type="button" className="mtVueBtn" aria-pressed={toutVue === v} onClick={() => setToutVue(v)}>{tr(...NOM_VUE[v])}</button>
            ))}
          </div>
          <div className="msilPanneau">
            {pv && (
              <Dessin
                vue={pv}
                nomVue={toutVue}
                mesures={parCle}
                actif={toutCle}
                surSurvol={() => undefined}
                surChoix={(cle) => setToutCle((c) => (c === cle ? null : cle))}
                label={tr(`Silhouette vue de ${NOM_VUE[toutVue][0].toLowerCase()}, mesures numérotées. La liste suit.`, `Silhouette, ${NOM_VUE[toutVue][1].toLowerCase()} view, numbered measurements. The list follows.`)}
              />
            )}
          </div>
          <p className="mtInfoTout" role="status">
            {sel ? `${tr("N°", "No.")} ${sel.numero} · ${libelleCourt(sel)} : ${valeurAffichee(sel)}` : tr("Touchez un numéro pour lire sa mesure.", "Touch a number to read its measurement.")}
          </p>
          <details className="mtListeTout">
            <summary>{tr(`Lire les ${plan.mesures.length} mesures en liste`, `Read the ${plan.mesures.length} measurements as a list`)}</summary>
            <ul>
              {ordreFiche(plan).map((m) => (
                <li key={m.cle} className={`msilG-${m.groupe}`}>
                  <span className="mtNum" aria-hidden="true">{m.numero}</span>
                  <span className="mtNom">
                    <span className="msilSr">{tr("Mesure ", "Measurement ")}{m.numero}. </span>{libelleCourt(m)}
                    <Trajet m={m} />
                    {aConfirmer(m) && <small className="mtConfirmer">{tr("à confirmer au mètre", "confirm with a tape")}</small>}
                  </span>
                  <span className={`mtVal${estNf(m) ? " mtValLigneNf" : ""}`}>{estNf(m) ? tr("Au mètre", "By tape") : formatCm(m.valeur as number)}</span>
                </li>
              ))}
            </ul>
          </details>
        </section>
      </div>
    );
  }

  /* -------- écran de travail -------- */
  const nbNfZone = (g: GroupeId) => plan.mesures.filter((m) => zoneDe(plan, m) === g && estNf(m)).length;
  const premiereNf = nfs[0];

  return (
    <>
      <div className={`mtRacine${barre ? " mtAvecBarre" : ""}${sansSil ? " mtSansSil" : ""}`}>
        <div className={`mtApp${tailleur ? "" : " mtClient"}${alerte ? " mtAvecAlerte" : ""}`} style={{ "--mt-nz": zonesPlan.length } as React.CSSProperties}>
          <div className="mtTete">
            <p className="mtMeta">{statut}{statut ? " · " : ""}{plan.mesures.length} {tr("mesures", "measurements")}</p>
            <button type="button" id={`${uid}-fiche`} className="mtBtnFiche" onClick={() => ouvrir("fiche", `${uid}-fiche`)} aria-label={tr("Fiche atelier : ouvrir et imprimer", "Workshop sheet: open and print")}>
              <IconPrint size={20} aria-hidden /> <span>{tr("Fiche atelier", "Workshop sheet")}</span>
            </button>
          </div>

          {!sansSil && (
          <section className="mtSil" aria-label={tr("Silhouette", "Silhouette")}>
            <Figure plan={plan} vue={vue} cles={clesVue} seul={mesure} surChoix={choisir} note={note} />
            <div className="mtCtrl">
              <button type="button" className="mtNav" onClick={() => aller(-1)} aria-label={tr("Mesure précédente", "Previous measurement")}>
                <IconBack size={26} strokeWidth={3} aria-hidden />
              </button>
              <div className="mtVues" role="group" aria-label={tr("Vue de la silhouette", "Silhouette view")}>
                {vuesDispo.map((v) => (
                  <button key={v} type="button" className="mtVueBtn" aria-pressed={vue === v} onClick={() => choisirVue(v)}>{tr(...NOM_VUE[v])}</button>
                ))}
              </div>
              <button type="button" id={`${uid}-aidebtn`} data-aide className="mtAideBtn" aria-expanded={aide} aria-controls={`${uid}-aide`} aria-label={tr("Aide : lire la silhouette", "Help: reading the silhouette")} onClick={() => setAide((a) => !a)}>?</button>
              <button type="button" className="mtNav" onClick={() => aller(1)} aria-label={tr("Mesure suivante", "Next measurement")}>
                <IconChevronRight size={26} strokeWidth={3} aria-hidden />
              </button>
            </div>
            {aide && (
              <div id={`${uid}-aide`} className="mtAide" role="dialog" aria-label={tr("Aide", "Help")}>
                <p>{tr("Trait plein : devant. Pointillé court : derrière. Pointillé espacé : à prendre au mètre.", "Solid line: front. Short dashes: back. Wide dashes: to measure with a tape.")}</p>
                <p>{tr("Seule la silhouette est montrée, jamais la photo.", "Only the silhouette is shown, never the photo.")}</p>
                {tailleur && (
                  <button type="button" className="mtBtn mtBtnSec" onClick={() => ouvrir("tout", `${uid}-aidebtn`)}>
                    {tr("Voir tous les traits", "See all the lines")}
                  </button>
                )}
              </div>
            )}
          </section>
          )}

          <div className="mtZones" role="group" aria-label={tr("Zone de mesures", "Measurement zone")}>
            {zonesPlan.map((g) => {
              const nb = plan.mesures.filter((m) => zoneDe(plan, m) === g).length;
              const nn = nbNfZone(g);
              return (
                <button
                  key={g}
                  type="button"
                  className="mtZoneBtn"
                  aria-pressed={zone === g}
                  aria-label={`${titreZone(plan, g, fr)}, ${nb} ${tr("mesures", "measurements")}${nn ? `, ${nn} ${tr("à reprendre au mètre", "to take again with a tape")}` : ""}`}
                  onClick={() => choisirZone(g)}
                >
                  <span>{titreZone(plan, g, fr)}</span>
                  {nn > 0 && <span className="mtPt" aria-hidden="true" />}
                </button>
              );
            })}
          </div>

          {alerte && premiereNf && (
            <button type="button" className="mtAlerte" onClick={() => choisir(premiereNf.cle)}>
              <span className="mtIco" aria-hidden="true">!</span>
              <span className="mtTxt">
                <span className="msilSr">{nfs.length} {tr("mesure(s) à reprendre au mètre", "measurement(s) to take again with a tape")} : </span>
                <span aria-hidden="true">{nfs.length > 1 ? `${nfs.length} ${tr("à reprendre", "to redo")}` : tr("À reprendre", "To redo")} : </span>{libelleCourt(premiereNf)}
              </span>
              <IconChevronRight size={20} strokeWidth={2.6} aria-hidden />
            </button>
          )}

          <div className="mtListe" ref={listeRef}>
            <ul className="mtLignes">
              {deZone.map((m) => {
                const nf = estNf(m);
                const actif = mesure === m.cle;
                return (
                  <li key={m.cle}>
                    <button type="button" className={`mtLigne msilG-${m.groupe}${nf ? " mtNf" : ""}`} aria-pressed={actif} onClick={() => toucherLigne(m.cle)}>
                      <span className="mtNum" aria-hidden="true">{m.numero}</span>
                      <span className="mtNom">
                        <span className="msilSr">{tr("Mesure ", "Measurement ")}{m.numero}. </span>{libelleCourt(m)}
                        <Trajet m={m} />
                        {aConfirmer(m) && <small className="mtConfirmer">{tr("à confirmer au mètre", "confirm with a tape")}</small>}
                      </span>
                      <span className="mtVal">
                        {nf ? (<><i className="mtExc" aria-hidden="true">!</i><span className="msilSr">{tr("À reprendre, ", "To take again, ")}</span>{tr("Au mètre", "By tape")}</>) : formatCm(m.valeur as number)}
                      </span>
                    </button>
                    {nf && actif && (
                      <p className="mtRaison">
                        {tailleur ? tr("À reprendre au mètre ruban", "To take again with a tape") : tr("Votre tailleur la reprendra au mètre ruban", "Your tailor will take it again with a tape")}
                        {m.non_fiable ? ` : ${m.non_fiable}` : ""}.
                      </p>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
        <div className="msilSr" role="status" aria-live="polite">{annonce}</div>
      </div>
      {children}
      {barre}
    </>
  );
}
