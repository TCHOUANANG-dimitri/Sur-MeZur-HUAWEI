"use client";

/**
 * Mesures numérotées sur la silhouette (face, profil, dos).
 *
 * - Le dessin est une silhouette détourée : ni photo, ni visage (la tête est
 *   remplacée par un ovale neutre, le contour est coupé sous le menton), ni
 *   texture. Le tailleur voit exactement la même chose que le client.
 * - Une LISTE des mesures accompagne toujours le dessin : c'est elle qui est
 *   lue par un lecteur d'écran et utilisable au clavier ; le dessin est une
 *   aide visuelle (aria-hidden sur le détail).
 * - Une mesure que la chaîne ne sait pas lire n'a jamais de chiffre : elle
 *   s'affiche « à prendre au mètre ».
 * - Couleurs = jetons de l'application (thème clair et sombre). Aucune valeur
 *   en dur dans le composant.
 */

import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { formatCm } from "@/lib/measurements";
import { tr } from "@/lib/i18n";
import type { GroupeId, PlanMesure, PlanMesures, PlanVue, PlanZone, VueNom } from "./types";
import { coupeSousMenton, placerPastilles } from "./geometrie";
import "./silhouette.css";

const VUES: VueNom[] = ["face", "profil", "dos"];
const NOM_VUE: Record<VueNom, [string, string]> = { face: ["Face", "Front"], profil: ["Profil", "Side"], dos: ["Dos", "Back"] };
const GROUPES: GroupeId[] = ["haut", "poitrine", "taille", "jambes"];
/** Rayon d'une pastille à l'écran, en pixels CSS (cible tactile 24 px de diamètre au minimum). */
const RAYON_PX = 13;

const f1 = (x: number) => x.toFixed(1);

export function valeurAffichee(m: PlanMesure): string {
  if (m.non_fiable || m.valeur === null) return tr("à prendre au mètre", "to measure with a tape");
  return formatCm(m.valeur);
}

function libelleCourt(m: PlanMesure): string {
  return m.libelle.replace(/ \(.*\)/, "");
}

/** Tracé d'une zone ; `u` = taille d'un pixel écran dans le repère de la photo. */
export function Zone({ z, u }: { z: PlanZone; u: number }) {
  const o = z.geo;
  const k = z.kind;
  if (k === "tour" && o.x0 !== undefined && o.x1 !== undefined) {
    let cx: number, cy: number, rx: number, ang = 0;
    if (o.oblique && o.y1 !== undefined) {
      cx = (o.x0 + o.x1) / 2; cy = ((o.y ?? 0) + o.y1) / 2;
      rx = Math.hypot(o.x1 - o.x0, o.y1 - (o.y ?? 0)) / 2;
      ang = (Math.atan2(o.y1 - (o.y ?? 0), o.x1 - o.x0) * 180) / Math.PI;
    } else { cx = (o.x0 + o.x1) / 2; cy = o.y ?? 0; rx = (o.x1 - o.x0) / 2; }
    const ry = o.ry ?? 8;
    return (
      <g transform={`translate(${f1(cx)} ${f1(cy)}) rotate(${f1(ang)})`}>
        <path className="msilTrait" d={`M${f1(-rx)} 0 A${f1(rx)} ${f1(ry)} 0 0 0 ${f1(rx)} 0`} />
        <path className="msilTrait msilArriere" d={`M${f1(-rx)} 0 A${f1(rx)} ${f1(ry)} 0 0 1 ${f1(rx)} 0`} />
      </g>
    );
  }
  if ((k === "ligne" || k === "profondeur") && o.x0 !== undefined && o.x1 !== undefined) {
    const y = o.y ?? 0, t = 7 * u;
    return (
      <g>
        <line className="msilTrait" x1={f1(o.x0)} y1={f1(y)} x2={f1(o.x1)} y2={f1(y)} />
        {[o.x0, o.x1].map((x) => <line key={x} className="msilTrait" x1={f1(x)} y1={f1(y - t)} x2={f1(x)} y2={f1(y + t)} />)}
      </g>
    );
  }
  if (k === "arc" && o.x0 !== undefined && o.x1 !== undefined) {
    const y = o.y ?? 0, mx = (o.x0 + o.x1) / 2;
    return <path className="msilTrait" d={`M${f1(o.x0)} ${f1(y)} Q${f1(mx)} ${f1(y - (o.fleche ?? 10))} ${f1(o.x1)} ${f1(y)}`} />;
  }
  if (k === "polyligne" && o.points && o.points.length > 1) {
    const p = o.points;
    return (
      <g>
        <polyline className="msilTrait" points={p.map((q) => `${f1(q[0])},${f1(q[1])}`).join(" ")} />
        {[p[0], p[p.length - 1]].map((q, i) => <circle key={i} className="msilPoint" cx={f1(q[0])} cy={f1(q[1])} r={f1(3.5 * u)} />)}
      </g>
    );
  }
  if (k === "cote_v" && o.x !== undefined && o.y0 !== undefined && o.y1 !== undefined) {
    const a = 8 * u;
    return (
      <g>
        <line className="msilTrait msilFin" x1={f1(o.ref0 ?? o.x)} y1={f1(o.y0)} x2={f1(o.x)} y2={f1(o.y0)} />
        <line className="msilTrait msilFin" x1={f1(o.ref1 ?? o.x)} y1={f1(o.y1)} x2={f1(o.x)} y2={f1(o.y1)} />
        <line className="msilTrait" x1={f1(o.x)} y1={f1(o.y0)} x2={f1(o.x)} y2={f1(o.y1)} />
        <path className="msilFleche" d={`M${f1(o.x)} ${f1(o.y0)} l${f1(-a / 2.5)} ${f1(a)} h${f1(a / 1.25)} z M${f1(o.x)} ${f1(o.y1)} l${f1(-a / 2.5)} ${f1(-a)} h${f1(a / 1.25)} z`} />
      </g>
    );
  }
  return null;
}

interface DessinProps {
  vue: PlanVue;
  nomVue: VueNom;
  mesures: Map<string, PlanMesure>;
  actif: string | null;
  surSurvol: (cle: string | null) => void;
  surChoix: (cle: string) => void;
  label: string;
}

export function Dessin({ vue, nomVue, mesures, actif, surSurvol, surChoix, label }: DessinProps) {
  const uid = useId().replace(/:/g, "");
  const ref = useRef<SVGSVGElement>(null);
  // taille réellement dessinée (px CSS) : sert à garder des pastilles de 26 px à toutes les largeurs
  const [px, setPx] = useState<{ w: number; h: number }>({ w: 340, h: 600 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const lire = () => {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) setPx((p) => (Math.abs(p.w - r.width) < 1 && Math.abs(p.h - r.height) < 1 ? p : { w: r.width, h: r.height }));
    };
    lire();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(lire);
    ro.observe(el);
    return () => ro.disconnect();
  }, [nomVue]);

  const zones = useMemo(() => vue.zones.filter((z) => mesures.has(z.cle)), [vue, mesures]);
  // deux passes : le cadre dépend du rayon, le rayon de l'échelle, l'échelle du cadre
  const { pastilles, cadre, u, rp } = useMemo(() => {
    let echelle = px.w / Math.max(vue.boite[2] - vue.boite[0] + 200, 1);
    let res = placerPastilles(vue, zones, RAYON_PX / echelle);
    for (let i = 0; i < 3; i++) {
      echelle = Math.min(px.w / res.cadre.w, px.h / res.cadre.h);
      res = placerPastilles(vue, zones, RAYON_PX / echelle);
    }
    return { ...res, u: 1 / echelle, rp: RAYON_PX / echelle };
  }, [vue, zones, px]);

  const coupe = coupeSousMenton(vue.tete);
  const haut = actif !== null;
  return (
    <svg
      ref={ref}
      className={`msilSvg${haut ? " msilAUnActif" : ""}`}
      viewBox={`${f1(cadre.x)} ${f1(cadre.y)} ${f1(cadre.w)} ${f1(cadre.h)}`}
      role="img"
      aria-label={label}
    >
      <defs>
        {coupe !== null && (
          <clipPath id={`msil-coupe-${uid}`}>
            <rect x={-20000} y={f1(coupe)} width={40000} height={40000} />
          </clipPath>
        )}
      </defs>
      {vue.tete && (
        <ellipse className="msilTete" cx={f1(vue.tete[0])} cy={f1(vue.tete[1])} rx={f1(vue.tete[2] * 0.78)} ry={f1(vue.tete[2] * 1.05)} />
      )}
      <path className="msilSilhouette" d={vue.contour} clipPath={coupe !== null ? `url(#msil-coupe-${uid})` : undefined} />
      <g aria-hidden="true">
        {zones.map((z) => {
          const m = mesures.get(z.cle)!;
          const nf = !!m.non_fiable || m.valeur === null;
          return (
            <g key={z.cle} className={`msilZone msilG-${m.groupe}${nf ? " msilNf" : ""}${actif === z.cle ? " msilActif" : ""}`}>
              <Zone z={z} u={u} />
            </g>
          );
        })}
        {pastilles.map((p) => {
          const m = mesures.get(p.cle)!;
          const nf = !!m.non_fiable || m.valeur === null;
          const cote = p.cote === "gauche" ? 1 : -1;
          return (
            <g
              key={p.cle}
              className={`msilPastille msilG-${m.groupe}${nf ? " msilNf" : ""}${actif === p.cle ? " msilActif" : ""}`}
              onPointerEnter={() => surSurvol(p.cle)}
              onPointerLeave={() => surSurvol(null)}
              onClick={() => surChoix(p.cle)}
            >
              <line className="msilLien" x1={f1(p.x + cote * rp)} y1={f1(p.y)} x2={f1(p.ancre[0])} y2={f1(p.ancre[1])} />
              <circle className="msilAncre" cx={f1(p.ancre[0])} cy={f1(p.ancre[1])} r={f1(3 * u)} />
              {/* zone de toucher élargie, invisible */}
              <circle className="msilToucher" cx={f1(p.x)} cy={f1(p.y)} r={f1(rp * 1.45)} />
              <circle className="msilRond" cx={f1(p.x)} cy={f1(p.y)} r={f1(rp)} />
              <text className="msilNum" x={f1(p.x)} y={f1(p.y + 4.5 * u)} textAnchor="middle" fontSize={f1(13 * u)}>{p.numero}</text>
            </g>
          );
        })}
      </g>
    </svg>
  );
}

export interface MesuresSilhouetteProps {
  plan: PlanMesures;
  /** Qui regarde : change seulement les phrases d'introduction. La silhouette est la même. */
  audience?: "client" | "tailleur";
  /** Texte ajouté sous l'introduction (ex. « exemple, valeurs de démonstration »). */
  note?: string;
}

export function MesuresSilhouette({ plan, audience = "client", note }: MesuresSilhouetteProps) {
  const uid = useId();
  const vuesDispo = VUES.filter((v) => plan.vues[v]);
  const [vue, setVue] = useState<VueNom>(vuesDispo[0] ?? "face");
  const [choisi, setChoisi] = useState<string | null>(null);
  const [survol, setSurvol] = useState<string | null>(null);
  const actif = survol ?? choisi;

  const mesures = useMemo(() => new Map(plan.mesures.map((m) => [m.cle, m])), [plan]);
  const groupes = useMemo(
    () => GROUPES.map((g) => ({ id: g, titre: plan.groupes[g] ?? g, items: plan.mesures.filter((m) => m.groupe === g) })).filter((g) => g.items.length),
    [plan],
  );

  const choisir = useCallback((cle: string) => {
    setChoisi((c) => (c === cle ? null : cle));
    const m = mesures.get(cle);
    // une mesure qui ne se dessine pas sur la vue ouverte : on ouvre la première vue qui la montre
    if (m && !plan.vues[vue]?.zones.some((z) => z.cle === cle)) {
      const v = m.vues.find((n) => plan.vues[n]);
      if (v) setVue(v);
    }
  }, [mesures, plan, vue]);

  const surTabKey = (e: React.KeyboardEvent, i: number) => {
    let j = i;
    if (e.key === "ArrowRight") j = (i + 1) % vuesDispo.length;
    else if (e.key === "ArrowLeft") j = (i - 1 + vuesDispo.length) % vuesDispo.length;
    else if (e.key === "Home") j = 0;
    else if (e.key === "End") j = vuesDispo.length - 1;
    else return;
    e.preventDefault();
    setVue(vuesDispo[j]);
    document.getElementById(`${uid}-tab-${vuesDispo[j]}`)?.focus();
  };

  // annonce vocale de la mesure choisie
  const [annonce, setAnnonce] = useState("");
  useEffect(() => {
    const m = choisi ? mesures.get(choisi) : null;
    setAnnonce(m ? `${m.numero}. ${libelleCourt(m)} : ${valeurAffichee(m)}` : "");
  }, [choisi, mesures]);

  const pv = plan.vues[vue];
  const intro = audience === "tailleur"
    ? tr("Silhouette de votre client. Seule la silhouette est montrée, jamais sa photo.", "Your client's silhouette. Only the silhouette is shown, never their photo.")
    : tr("Votre silhouette. Elle ne garde ni votre visage ni votre photo.", "Your silhouette. It keeps neither your face nor your photo.");
  const nbVue = pv ? pv.zones.filter((z) => mesures.has(z.cle)).length : 0;

  return (
    <section className="msil" aria-labelledby={`${uid}-titre`}>
      <h2 id={`${uid}-titre`} className="msilTitre">{tr("Mesures sur la silhouette", "Measurements on the silhouette")}</h2>
      <p className="msilIntro">{intro}</p>
      {note && <p className="msilNote">{note}</p>}

      <div className="msilCorps">
        <div className="msilFigure">
          <div role="tablist" aria-label={tr("Vue", "View")} className="msilOnglets">
            {vuesDispo.map((v, i) => (
              <button
                key={v}
                id={`${uid}-tab-${v}`}
                role="tab"
                type="button"
                aria-selected={vue === v}
                aria-controls={`${uid}-panneau`}
                tabIndex={vue === v ? 0 : -1}
                className="msilOnglet"
                onClick={() => setVue(v)}
                onKeyDown={(e) => surTabKey(e, i)}
              >
                {tr(...NOM_VUE[v])}
              </button>
            ))}
          </div>
          <div id={`${uid}-panneau`} role="tabpanel" aria-labelledby={`${uid}-tab-${vue}`} className="msilPanneau">
            {pv ? (
              <Dessin
                vue={pv}
                nomVue={vue}
                mesures={mesures}
                actif={actif}
                surSurvol={setSurvol}
                surChoix={choisir}
                label={tr(
                  `Silhouette vue de ${NOM_VUE[vue][0].toLowerCase()}, ${nbVue} mesures numérotées. La liste des mesures suit.`,
                  `Silhouette, ${NOM_VUE[vue][1].toLowerCase()} view, ${nbVue} numbered measurements. The list follows.`,
                )}
              />
            ) : null}
          </div>
          <p className="msilLegende">
            {tr("Trait plein : devant. Pointillé court : derrière. Pointillé espacé : à prendre au mètre.", "Solid line: front. Short dashes: back. Wide dashes: to measure with a tape.")}
          </p>
        </div>

        <div className="msilListe">
          <p className="msilAide">{tr("Touchez une mesure pour voir où elle se prend.", "Select a measurement to see where it is taken.")}</p>
          {groupes.map((g) => (
            <div key={g.id} className={`msilGroupe msilG-${g.id}`}>
              <h3 className="msilGroupeTitre"><span className="msilPuce" aria-hidden="true" />{g.titre}</h3>
              <ul className="msilLignes">
                {g.items.map((m) => {
                  const nf = !!m.non_fiable || m.valeur === null;
                  const surCetteVue = !!pv?.zones.some((z) => z.cle === m.cle);
                  return (
                    <li key={m.cle}>
                      <button
                        type="button"
                        className={`msilLigne${actif === m.cle ? " msilLigneActive" : ""}${nf ? " msilLigneNf" : ""}`}
                        aria-pressed={choisi === m.cle}
                        onClick={() => choisir(m.cle)}
                        onPointerEnter={(e) => { if (e.pointerType === "mouse") setSurvol(m.cle); }}
                        onPointerLeave={() => setSurvol(null)}
                      >
                        <span className="msilNumero" aria-hidden="true">{m.numero}</span>
                        <span className="msilLibelle">
                          <span className="msilNom"><span className="msilSr">{tr("Mesure ", "Measurement ")}{m.numero}. </span>{libelleCourt(m)}</span>
                          <span className="msilVue">
                            {surCetteVue ? tr("sur cette vue", "on this view") : tr(`vue ${m.vues.map((v) => NOM_VUE[v][0].toLowerCase()).join(", ") || "—"}`, `${m.vues.map((v) => NOM_VUE[v][1].toLowerCase()).join(", ") || "—"} view`)}
                          </span>
                        </span>
                        <span className="msilValeur">{valeurAffichee(m)}</span>
                      </button>
                      {m.non_fiable && <p className="msilRaison">{tr("La photo ne permet pas de lire cette mesure avec sûreté.", "The photo does not allow a reliable reading of this measurement.")}</p>}
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </div>
      </div>
      <div className="msilSr" role="status" aria-live="polite">{annonce}</div>
    </section>
  );
}
