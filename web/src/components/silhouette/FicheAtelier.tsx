"use client";

/**
 * Fiche atelier : toutes les mesures (21 homme, 27 femme), gros caractères,
 * une seule page A4 à l'impression (navigateur, « Enregistrer en PDF » compris).
 *
 * Même source que l'écran de travail : le plan de la silhouette. Une mesure
 * n'a donc jamais deux valeurs. Papier blanc quel que soit le thème de l'écran
 * (la fiche s'imprime) : les couleurs de ce bloc sont celles du papier, pas
 * celles du thème.
 */

import { formatCm } from "@/lib/measurements";
import { locale, tr } from "@/lib/i18n";
import { IconPrint } from "@/components/icons";
import type { GroupeId, PlanMesure, PlanMesures } from "./types";
import { aConfirmer, estNf, libelleCourt, trajet } from "./travail";
import "./silhouette.css";
import "./travail.css";

const COLONNES: GroupeId[][] = [["haut", "poitrine"], ["taille", "jambes"]];

function valeur(m: PlanMesure): string {
  return estNf(m) ? tr("à prendre au mètre", "to measure with a tape") : formatCm(m.valeur as number);
}

export interface FicheAtelierProps {
  plan: PlanMesures;
  /** Numéro de commande court (ex. B634AF) ; absent pour une fiche de mesures seule. */
  reference?: string;
  /** Nom de la personne mesurée (facultatif). */
  nom?: string | null;
  /** Texte ajouté en haut à droite (ex. « corps synthétique » pour une démonstration). */
  note?: string;
  /** Si fourni : bouton « Retour » en haut de la fiche (à l'écran seulement). */
  surRetour?: () => void;
  libelleRetour?: string;
}

export function FicheAtelier({ plan, reference, nom, note, surRetour, libelleRetour }: FicheAtelierProps) {
  const femme = plan.sexe === "female";
  const date = new Date().toLocaleDateString(locale(), { day: "2-digit", month: "2-digit", year: "numeric" });
  const titre = reference ? `${tr("Commande n°", "Order no.")} ${reference}` : tr("Mesures", "Measurements");
  const sous = [
    nom || null,
    femme ? tr("Femme", "Woman") : tr("Homme", "Man"),
    plan.taille_cm ? `${tr("Taille", "Height")} ${Math.round(plan.taille_cm)} cm` : null,
    `${plan.mesures.length} ${tr("mesures", "measurements")}`,
  ].filter(Boolean).join(" · ");

  const bloc = (g: GroupeId) => {
    const items = plan.mesures.filter((m) => m.groupe === g).sort((a, b) => a.numero - b.numero);
    if (!items.length) return null;
    return (
      <section key={g} className={`mtFicheGroupe msilG-${g}`}>
        <h2><span className="mtFichePuce" aria-hidden="true" />{plan.groupes[g] ?? g}</h2>
        <table aria-label={plan.groupes[g] ?? g}>
          <tbody>
            {items.map((m) => {
              const nf = estNf(m);
              const t = trajet(m);
              return (
                <tr key={m.cle} className={nf ? "mtFicheNf" : undefined}>
                  <td className="mtFicheNum">{m.numero}</td>
                  <th scope="row" className="mtFicheNom">
                    {libelleCourt(m)}
                    {t && <small className="mtTrajet">{tr(...t)}</small>}
                    {aConfirmer(m) && <small className="mtConfirmer">{tr("à confirmer au mètre", "confirm with a tape")}</small>}
                  </th>
                  <td className="mtFicheVal">{valeur(m)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {items.filter(estNf).map((m) => (
          <p key={m.cle} className="mtFicheSuite">
            {m.numero}. {tr("La photo ne permet pas de lire cette mesure avec sûreté", "The photo does not allow a reliable reading of this measurement")}
            {m.non_fiable ? ` : ${m.non_fiable}` : ""}. {tr("Reprenez-la au mètre ruban.", "Take it again with a tape.")}
          </p>
        ))}
      </section>
    );
  };

  return (
    <div className="mtFicheGabarit">
      <div className="mtFicheBarre no-print">
        {surRetour ? (
          <button type="button" className="mtBtn mtBtnSec" onClick={surRetour}>
            <span aria-hidden="true">‹</span> {libelleRetour ?? tr("Retour à la commande", "Back to the order")}
          </button>
        ) : <span />}
        <button type="button" className="mtBtn mtBtnPrim" onClick={() => window.print()}>
          <IconPrint size={20} aria-hidden /> {tr("Imprimer", "Print")}
        </button>
      </div>
      <article className="mtFiche" aria-label={`${tr("Fiche atelier", "Workshop sheet")}, ${titre}, ${plan.mesures.length} ${tr("mesures", "measurements")}`}>
        <header className="mtFicheTete">
          <div>
            <p className="mtFicheSur">Sur-MeZur · {tr("Fiche atelier", "Workshop sheet")}</p>
            <h2 className="mtFicheTitre">{titre}</h2>
            <p className="mtFicheSous">{sous}</p>
          </div>
          <div className="mtFicheDate">
            <p>{date}</p>
            {note && <p>{note}</p>}
          </div>
        </header>
        <div className="mtFicheColonnes">
          {COLONNES.map((col, i) => <div key={i}>{col.map(bloc)}</div>)}
        </div>
        <footer className="mtFichePied">
          {tr(
            "Toute mesure sans chiffre est à reprendre au mètre ruban avant la coupe. Mesures prises selon la fiche de collecte Sur-MeZur.",
            "Any measurement without a figure must be taken again with a tape before cutting. Measurements follow the Sur-MeZur collection sheet.",
          )}
        </footer>
      </article>
    </div>
  );
}
