"use client";

/**
 * Nouveau patron (B3.7) : photo du modele, type de vetement, modele de base et
 * reglages, client du carnet (ses mesures) ou mesures saisies, puis envoi et
 * attente (statut interroge toutes les 2 s).
 *
 * Deux moteurs selon le reglage admin « Generation de patrons » :
 * - apercu : photo du modele obligatoire, patron rectangulaire indicatif ;
 * - active (GarmentCode) : le tailleur choisit un modele de base et ses
 *   reglages (longueur, manches...) ; la photo devient facultative. Les
 *   categories sans modele de base restent en apercu.
 *
 * ANALYSE DE LA PHOTO (Qwen3-VL, si le serveur l'annonce : `catalogue.vision`).
 * Le modele « voit le style » : il propose la categorie, le modele de base et
 * les reglages, et suggere des details. Rien n'est applique sans le tailleur :
 * la proposition s'affiche, il l'applique d'un clic puis corrige ; les details
 * sont des cases decochees (le modele en invente de temps en temps). Les
 * centimetres viennent toujours des mesures. L'analyse prend 1 a 3 minutes :
 * le formulaire reste utilisable pendant ce temps.
 */

import { tr } from "@/lib/i18n";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { TailorApi, GARMENT_TYPES, garmentLabel } from "@/lib/api/tailor";
import type { PatternCatalogue, StyleAnalysis } from "@/lib/api/tailor";
import { compressForMeasurement, photoErrorMessage } from "@/lib/imageCompress";
import { Button, ErrorBanner, PageHeader, Spinner } from "@/components/ui";
import { ClientPicker, ManualMeasureForm } from "../../_components";

const POLL_MS = 2000;
const POLL_MAX = 90;
/** Analyse de la photo : interrogee toutes les 4 s, abandonnee apres 6 min. */
const ANALYSE_POLL_MS = 4000;
const ANALYSE_MAX_MS = 6 * 60 * 1000;

const LIBELLES_CHOIX: Record<string, [string, string]> = {
  sans: ["Sans manche", "Sleeveless"], courtes: ["Courtes", "Short"], coude: ["Au coude", "Elbow"],
  trois_quarts: ["Trois-quarts", "Three-quarter"], longues: ["Longues", "Long"],
  ronde: ["Ronde", "Round"], v: ["En V", "V-neck"], carree: ["Carrée", "Square"], bateau: ["Bateau", "Boat"],
  peu: ["Peu", "Slight"], moyenne: ["Moyenne", "Medium"], forte: ["Forte", "Full"],
  legeres: ["Légères", "Light"], moyennes: ["Moyennes", "Medium"], fortes: ["Fortes", "Full"],
  aucun: ["Aucun", "None"], dos: ["Dos", "Back"], devant_et_dos: ["Devant et dos", "Front and back"],
  droit: ["Droit", "Straight"], large: ["Large", "Wide"], fusele: ["Fuselé", "Tapered"],
  droite: ["Droite", "Straight"], evasee: ["Évasée", "Flared"], cintre: ["Cintré", "Fitted"],
};

// Reglages de style (le catalogue de l'API les nomme en francais).
const LIBELLES_STYLE: Record<string, [string, string]> = {
  longueur_cm: ["Longueur (cm)", "Length (cm)"],
  manches: ["Manches", "Sleeves"],
  encolure: ["Encolure", "Neckline"],
  ampleur: ["Ampleur", "Fullness"],
  fente_cm: ["Fente dos (cm)", "Back slit (cm)"],
  etages: ["Nombre d'étages", "Number of tiers"],
  fronces: ["Fronces sous l'empiècement", "Gathers under the yoke"],
  empiecement: ["Empiècement", "Yoke"],
  empiecement_cm: ["Hauteur d'empiècement en cm (0 = hauteur de poitrine)", "Yoke height in cm (0 = bust line)"],
  basque_cm: ["Longueur de la basque (cm)", "Peplum length (cm)"],
  forme: ["Forme des jambes", "Leg shape"],
  forme_manches: ["Forme des manches", "Sleeve shape"],
  cintrage: ["Côtés", "Sides"],
};

const LIBELLES_VU: Record<string, [string, string]> = {
  length: ["Longueur", "Length"],
  silhouette: ["Silhouette", "Silhouette"],
  waist: ["Taille", "Waist"],
  neckline: ["Encolure", "Neckline"],
  sleeves: ["Manches", "Sleeves"],
  sleeve_style: ["Forme des manches", "Sleeve style"],
  closure: ["Fermeture", "Closure"],
  pockets: ["Poches", "Pockets"],
};

export default function NouveauPatron() {
  return (
    <Suspense fallback={<Spinner />}>
      <FormulairePatron />
    </Suspense>
  );
}

function FormulairePatron() {
  const router = useRouter();
  // « Recommencer » : identifiant du patron en échec dont on reprend les choix.
  const reprendre = useSearchParams().get("reprendre");
  const fileRef = useRef<HTMLInputElement>(null);
  const [photo, setPhoto] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [garment, setGarment] = useState(GARMENT_TYPES[0].code);
  const [catalogue, setCatalogue] = useState<PatternCatalogue | null>(null);
  const [baseId, setBaseId] = useState("");
  const [style, setStyle] = useState<Record<string, string | number>>({});
  const [clientId, setClientId] = useState("");
  const [manual, setManual] = useState<Record<string, number> | null>(null);
  const [showManual, setShowManual] = useState(false);
  // Le client choisi n'a pas de tour de taille : le serveur refuserait le patron.
  const [clientSansTaille, setClientSansTaille] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [waiting, setWaiting] = useState(false);
  // Analyse de la photo.
  const [analyse, setAnalyse] = useState<StyleAnalysis | null>(null);
  const [analysing, setAnalysing] = useState(false);
  const [analyseError, setAnalyseError] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const [details, setDetails] = useState<string[]>([]);
  const [applied, setApplied] = useState(false);
  // Proposition en attente : appliquee des que les bases de la categorie sont
  // connues (changer de categorie remet sinon les reglages par defaut).
  const pending = useRef<{ base: string | null; style: Record<string, string | number> } | null>(null);
  const analyseToken = useRef(0);
  const [reprise, setReprise] = useState<{ manquant: string[] } | null>(null);
  // Fiche de style de la demande reprise, renvoyée tant que la photo reste la même.
  const ficheReprise = useRef<Record<string, unknown> | null>(null);

  useEffect(() => {
    TailorApi.patternCatalogue().then(setCatalogue).catch(() => setCatalogue(null));
  }, []);

  // Reprise d'une demande en échec : on remplit le formulaire, sans rien envoyer.
  // Ce qui n'est plus disponible est signalé, et le tailleur complète.
  useEffect(() => {
    if (!reprendre || !catalogue) return;
    let actuel = true;
    (async () => {
      const manquant: string[] = [];
      try {
        const p = await TailorApi.pattern(reprendre);
        if (!actuel) return;
        if (GARMENT_TYPES.some((g) => g.code === p.garment_type)) {
          const connues = catalogue.mode === "on"
            ? catalogue.categories.find((c) => c.id === p.garment_type)?.bases ?? []
            : [];
          const choisie = connues.find((b) => b.id === p.demande?.base);
          if (p.demande?.base && !choisie) manquant.push(tr("le modèle de base", "the base pattern"));
          pending.current = { base: p.demande?.base ?? null, style: p.demande?.style ?? {} };
          setGarment(p.garment_type);
          // Même type que celui affiché : les bases ne changent pas, on applique ici.
          if (p.garment_type === GARMENT_TYPES[0].code) {
            pending.current = null;
            if (choisie) {
              setBaseId(choisie.id);
              setStyle({ ...choisie.style_defaut, ...filtrer(p.demande?.style ?? {}, choisie.style_defaut) });
            }
          }
        }
        ficheReprise.current = p.demande?.fiche_style ?? null;
        if (p.tailor_client_id) {
          const trouve = await TailorApi.client(p.tailor_client_id).then(() => true).catch(() => false);
          if (!actuel) return;
          if (trouve) setClientId(p.tailor_client_id);
          else manquant.push(tr("le client", "the client"));
        } else if (p.adhoc && Object.keys(p.adhoc).length > 0) {
          setManual(p.adhoc);
        } else {
          manquant.push(tr("les mesures", "the measurements"));
        }
        if (p.image_url) {
          try {
            const fichier = await TailorApi.patternPhoto(p.image_url);
            if (!actuel) return;
            setPhoto(fichier);
            setPreview(URL.createObjectURL(fichier));
          } catch {
            manquant.push(tr("la photo du modèle", "the style photo"));
          }
        }
      } catch {
        manquant.push(tr("la demande précédente", "the previous request"));
      }
      if (actuel) setReprise({ manquant });
    })();
    return () => {
      actuel = false;
    };
  }, [reprendre, catalogue]);

  useEffect(() => {
    setClientSansTaille(false);
    if (!clientId) return;
    let actuel = true;
    // Comme le moteur : seule la dernière prise de mesures compte.
    TailorApi.clientMeasurements(clientId)
      .then((liste) => {
        if (!actuel) return;
        const m = liste[0];
        setClientSansTaille(!(m?.data.waist || m?.data.tour_taille || m?.data_v4?.tour_taille));
      })
      .catch(() => {});
    return () => {
      actuel = false;
    };
  }, [clientId]);

  useEffect(() => {
    return () => {
      if (preview) URL.revokeObjectURL(preview);
    };
  }, [preview]);

  const bases = useMemo(() => {
    if (!catalogue || catalogue.mode !== "on") return [];
    return catalogue.categories.find((c) => c.id === garment)?.bases ?? [];
  }, [catalogue, garment]);
  const base = bases.find((b) => b.id === baseId) ?? null;
  const vraiPatron = Boolean(base);

  // Changement de categorie : premier modele de base et ses reglages par
  // defaut, ou ceux de la proposition de l'IA si elle vient d'etre appliquee.
  useEffect(() => {
    const p = pending.current;
    pending.current = null;
    const choisie = (p?.base && bases.find((b) => b.id === p.base)) || bases[0];
    setBaseId(choisie?.id ?? "");
    setStyle(choisie ? { ...choisie.style_defaut, ...(p ? filtrer(p.style, choisie.style_defaut) : {}) } : {});
  }, [bases]);

  function choisirBase(id: string) {
    setBaseId(id);
    setStyle({ ...(bases.find((b) => b.id === id)?.style_defaut ?? {}) });
  }

  async function pick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError("");
    try {
      const compressed = await compressForMeasurement(file);
      setPhoto(compressed);
      ficheReprise.current = null;
      if (preview) URL.revokeObjectURL(preview);
      setPreview(URL.createObjectURL(compressed));
      // Nouvelle photo : l'analyse precedente ne la concerne plus.
      analyseToken.current++;
      setAnalyse(null);
      setAnalysing(false);
      setAnalyseError("");
      setApplied(false);
      setDetails([]);
    } catch (err) {
      setError(photoErrorMessage(err));
    }
  }

  async function lancerAnalyse() {
    if (!photo) return;
    const token = ++analyseToken.current;
    setAnalyse(null);
    setAnalyseError("");
    setApplied(false);
    setDetails([]);
    setAnalysing(true);
    setElapsed(0);
    const debut = Date.now();
    const chrono = setInterval(() => setElapsed(Math.round((Date.now() - debut) / 1000)), 1000);
    try {
      let current = await TailorApi.analysePatternPhoto(photo);
      while (current.status === "processing") {
        if (Date.now() - debut > ANALYSE_MAX_MS) throw new Error(tr("Analyse trop longue : remplissez la fiche vous-même.", "Analysis took too long: fill in the form yourself."));
        await new Promise((r) => setTimeout(r, ANALYSE_POLL_MS));
        if (token !== analyseToken.current) return;
        current = await TailorApi.styleAnalysis(current.id);
      }
      if (token !== analyseToken.current) return;
      if (current.status === "failed") throw new Error(tr("Analyse échouée : remplissez la fiche vous-même.", "Analysis failed: fill in the form yourself."));
      setAnalyse(current);
    } catch (e) {
      if (token === analyseToken.current) {
        setAnalyseError(e instanceof Error ? e.message : tr("Analyse échouée.", "Analysis failed."));
      }
    } finally {
      clearInterval(chrono);
      if (token === analyseToken.current) setAnalysing(false);
    }
  }

  function appliquer() {
    const prop = analyse?.proposition;
    if (!prop?.categorie) return;
    pending.current = { base: prop.base, style: prop.style };
    if (prop.categorie === garment) {
      // Meme categorie : les bases ne changent pas, on applique tout de suite.
      const p = pending.current;
      pending.current = null;
      const choisie = (p.base && bases.find((b) => b.id === p.base)) || bases[0];
      if (choisie) {
        setBaseId(choisie.id);
        setStyle({ ...choisie.style_defaut, ...filtrer(p.style, choisie.style_defaut) });
      }
    } else {
      setGarment(prop.categorie);
    }
    setApplied(true);
  }

  async function submit() {
    if (!photo && !vraiPatron) return;
    setError("");
    setBusy(true);
    setWaiting(true);
    try {
      const created = await TailorApi.createPattern({
        image: photo,
        garment_type: garment,
        ...(clientId ? { tailor_client_id: clientId } : {}),
        ...(manual ? { measurements: manual } : {}),
        ...(base ? { base: base.id, style } : {}),
        ...(analyse?.fiche
          ? {
              fiche: {
                source: "qwen3-vl-4b",
                proposition_appliquee: applied,
                fiche: analyse.fiche,
                details_confirmes: details,
              },
            }
          : ficheReprise.current
            ? { fiche: ficheReprise.current }
            : {}),
      });
      for (let i = 0; i < POLL_MAX; i++) {
        await new Promise((r) => setTimeout(r, POLL_MS));
        const current = await TailorApi.pattern(created.id);
        if (current.status === "ready") {
          router.replace(`/tailleur/patrons/${created.id}`);
          return;
        }
        if (current.status === "failed") {
          throw new Error(current.error_message || tr("Génération échouée. Vérifiez les mesures.", "Generation failed. Check the measurements."));
        }
      }
      throw new Error(tr("Plus long que prévu : retrouvez le patron dans la liste.", "Taking longer than expected: find the pattern in the list."));
    } catch (e) {
      setError(e instanceof Error ? e.message : tr("Envoi impossible.", "Could not send."));
      setWaiting(false);
    } finally {
      setBusy(false);
    }
  }

  if (waiting) {
    return (
      <div className="tPage">
        <PageHeader title={tr("Génération…", "Generating…")} />
        <Spinner label={tr("Quelques secondes…", "A few seconds…")} />
        <ErrorBanner message={error} />
      </div>
    );
  }

  const prop = analyse?.proposition;
  const visionDispo = Boolean(catalogue?.vision);

  return (
    <div className="tPage">
      <PageHeader title={tr("Nouveau patron", "New pattern")} back />
      <ErrorBanner message={error} />

      {reprise && (
        <div className="banner bannerInfo" role="status">
          <span>
            {reprise.manquant.length === 0
              ? tr("Vos choix sont repris. Vérifiez, puis générez le patron.", "Your choices are filled in. Check them, then generate the pattern.")
              : `${tr("À compléter", "To complete")} : ${reprise.manquant.join(", ")}.`}
          </span>
        </div>
      )}

      <div className="field">
        <span className="fieldLabel">
          {tr("1. Photo du modèle", "1. Style photo")}{vraiPatron ? tr(" (facultative)", " (optional)") : ""}
        </span>
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          onChange={pick}
          aria-label={tr("Photo du modèle", "Style photo")}
          style={{ display: "none" }}
        />
        <div className="tActionRow">
          <Button variant="secondary" onClick={() => fileRef.current?.click()}>
            {photo ? tr("Changer de photo", "Change photo") : tr("Appareil photo / galerie", "Camera / gallery")}
          </Button>
          {visionDispo && photo && !analysing && !analyse && (
            <Button onClick={() => void lancerAnalyse()}>{tr("Analyser la photo", "Analyse photo")}</Button>
          )}
        </div>
        {preview && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={preview} alt={tr("Modèle", "Style")} className="tAnalysePhoto" />
        )}

        {analysing && (
          <div className="banner bannerInfo tAnalyseEnCours" role="status">
            <span className="spinner tSpinnerSmall" aria-hidden />
            <span>{tr(`Analyse… ${elapsed} s (1 à 3 min).`, `Analysing… ${elapsed} s (1–3 min).`)}</span>
          </div>
        )}
        {analyseError && <div className="banner bannerInfo">{analyseError}</div>}

        {prop && (
          <section className="card tAnalyse" aria-label={tr("Proposition de l'IA", "AI suggestion")}>
            <h3 className="tAnalyseTitre">{tr("Ce que l'IA a vu", "What the AI saw")}</h3>
            <p className="tRowSub" style={{ marginTop: 0 }}>
              {prop.categorie ? <strong>{garmentLabel(prop.categorie)}</strong> : tr("Type non reconnu.", "Type not recognised.")}
            </p>
            {Object.keys(prop.vu).length > 0 && (
              <dl className="tAnalyseVu">
                {Object.entries(prop.vu).map(([cle, val]) => (
                  <div key={cle}>
                    <dt>{LIBELLES_VU[cle] ? tr(...LIBELLES_VU[cle]) : cle}</dt>
                    <dd>{val}</dd>
                  </div>
                ))}
              </dl>
            )}
            {prop.suggestions.length > 0 && (
              <fieldset className="tAnalyseDetails">
                <legend>{tr("Détails à confirmer", "Details to confirm")}</legend>
                {prop.suggestions.map((s) => (
                  <label key={s.code}>
                    <input
                      type="checkbox"
                      checked={details.includes(s.code)}
                      onChange={(e) =>
                        setDetails((d) => (e.target.checked ? [...d, s.code] : d.filter((x) => x !== s.code)))
                      }
                    />{" "}
                    {s.label}
                  </label>
                ))}
              </fieldset>
            )}
            {prop.pieces_assorties.length > 0 && (
              <p className="muted">{tr("Pièces assorties", "Matching pieces")} : {prop.pieces_assorties.join(", ")}.</p>
            )}
            {prop.categorie && !applied && (
              <Button variant="secondary" onClick={appliquer}>
                {tr("Appliquer", "Apply")}
              </Button>
            )}
            {applied && (
              <p className="tNotice" role="status">
                {tr("Appliqué : vérifiez les réglages et la longueur.", "Applied: check the settings and the length.")}
              </p>
            )}
          </section>
        )}
      </div>

      <label className="field">
        <span className="fieldLabel">{tr("2. Type de vêtement", "2. Garment type")}</span>
        <select className="input" value={garment} onChange={(e) => setGarment(e.target.value)}>
          {GARMENT_TYPES.map((g) => (
            <option key={g.code} value={g.code}>{g.name}</option>
          ))}
        </select>
      </label>

      {bases.length > 0 && (
        <div className="field">
          <label className="field">
            <span className="fieldLabel">{tr("3. Modèle de base", "3. Base pattern")}</span>
            <select className="input" value={baseId} onChange={(e) => choisirBase(e.target.value)}>
              {bases.map((b) => (
                <option key={b.id} value={b.id}>{b.label}{b.statut === "experimental" ? tr(" (expérimental)", " (experimental)") : ""}</option>
              ))}
            </select>
          </label>
          {base && <p className="muted" style={{ margin: "4px 0 10px" }}>{base.description}</p>}
          {base?.statut === "experimental" && (
            <p role="note" style={{ background: "var(--warn-bg)", borderLeft: "4px solid var(--pending)", borderRadius: 8, padding: "10px 12px", margin: "4px 0 10px" }}>
              <strong>{tr("Modèle expérimental", "Experimental pattern")}</strong>
              {tr(" : le résultat est à vérifier sur une toile d'essai.", ": check the result on a muslin first.")}
            </p>
          )}
          {base && catalogue && Object.keys(base.style_defaut).map((cle) => {
            const regle = catalogue.styles[cle];
            if (!regle) return null;
            const label = LIBELLES_STYLE[cle] ? tr(...LIBELLES_STYLE[cle]) : regle.label + (regle.unite ? ` (${regle.unite})` : "");
            return (
              <label className="field" key={cle}>
                <span className="fieldLabel">{label}</span>
                {regle.type === "choix" ? (
                  <select className="input" value={String(style[cle] ?? "")}
                          onChange={(e) => setStyle((s) => ({ ...s, [cle]: typeof regle.choix?.[0] === "number" ? Number(e.target.value) : e.target.value }))}>
                    {(regle.choix ?? []).map((c) => (
                      <option key={String(c)} value={String(c)}>{LIBELLES_CHOIX[String(c)] ? tr(...LIBELLES_CHOIX[String(c)]) : String(c)}</option>
                    ))}
                  </select>
                ) : (
                  <input className="input" type="number" inputMode="decimal" min={0} max={200} step={0.5}
                         value={String(style[cle] ?? "")}
                         onChange={(e) => setStyle((s) => ({ ...s, [cle]: Number(e.target.value) }))} />
                )}
              </label>
            );
          })}
        </div>
      )}

      <div className="field">
        <span className="fieldLabel">{bases.length > 0 ? "4" : "3"}. {tr("Mesures", "Measurements")}</span>
        <ClientPicker value={clientId} onChange={(id) => { setClientId(id); setShowManual(false); }} />
        <p style={{ margin: "10px 0" }}>
          <Button variant="ghost" onClick={() => { setShowManual((s) => !s); setClientId(""); }}>
            {showManual ? tr("Masquer", "Hide") : tr("Saisir sans client", "Enter without a client")}
          </Button>
        </p>
        {showManual && (
          <ManualMeasureForm
            onSubmit={async (data, heightCm) => setManual({ ...data, height: heightCm })}
            submitLabel={tr("Utiliser ces mesures", "Use these measurements")}
          />
        )}
        {manual && !showManual && <p className="muted">{tr("Mesures prises en compte.", "Measurements saved.")}</p>}
        {vraiPatron && (clientId ? clientSansTaille : Boolean(manual && !manual.waist && !manual.tour_taille)) && (
          <div className="banner bannerInfo" role="alert">
            <span>
              {tr("Il manque le tour de taille : le patron ne pourra pas être créé.", "The waist measurement is missing: the pattern cannot be made.")}{" "}
              {clientId && <Link href={`/tailleur/clients/${clientId}`}>{tr("Ouvrir la fiche du client", "Open the client file")}</Link>}
            </span>
          </div>
        )}
      </div>

      <Button block onClick={submit} disabled={(!photo && !vraiPatron) || (!clientId && !manual) || busy}>
        {busy ? tr("Envoi…", "Sending…") : tr("Générer le patron", "Generate pattern")}
      </Button>
    </div>
  );
}

/** Ne garde de la proposition que les reglages que la base accepte. */
function filtrer(style: Record<string, string | number>, acceptes: Record<string, unknown>) {
  return Object.fromEntries(Object.entries(style).filter(([k]) => k in acceptes));
}
