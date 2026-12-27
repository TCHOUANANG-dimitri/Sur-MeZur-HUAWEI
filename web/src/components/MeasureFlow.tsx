"use client";

/**
 * Parcours de prise de mesure, partage entre le visiteur sans compte
 * (/mesurer) et le client inscrit (/mesures/nouvelle).
 *
 * Cinq etapes : informations, tenue, consignes de posture, photos, analyse.
 *
 * LA TENUE est demandee avant les photos : la personne peut encore se changer.
 * La reponse (`outfit`) part avec la creation de la session ; « Ample » donne
 * un conseil, sans bloquer. Un serveur qui ne connait pas ce champ l'ignore.
 *
 * LES CONSIGNES ONT LEUR PROPRE ECRAN, avant l'envoi des photos, et non un
 * simple bandeau sur l'ecran d'envoi : la posture de profil est le maillon le
 * plus fragile de toute la chaine. Un bandeau se
 * survole ; un ecran dedie, avec les deux silhouettes, se lit.
 *
 * POSTURE DES BRAS. De profil, bras colles le long du corps : c'est la
 * posture pour laquelle la bande d'effacement du bras est calibree (voir
 * Silhouettes.tsx). De face en revanche, les bras restent ecartes : colles,
 * cette meme bande — plus large de face — rognerait le bord du torse et
 * sous-estimerait poitrine, taille et hanches.
 *
 * PHOTOS. Chaque photo se prend a la camera OU s'importe depuis la galerie,
 * sur telephone comme sur ordinateur. La prise de vue passe par la camera du
 * navigateur (CameraCapture), avec silhouette et retardateur ; si la page
 * n'est pas en contexte securise, elle retombe sur `<input capture>`, qui
 * ouvre l'appareil photo natif du telephone.
 */

import Link from "next/link";
import { tr } from "@/lib/i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import { MeasurementsApi } from "@/lib/api/endpoints";
import type { JobStatus, MeasureSessionBody, Outfit } from "@/lib/api/types";
import { ensureSession } from "@/lib/guest";
import { compressForMeasurement, photoErrorMessage } from "@/lib/imageCompress";
import { ApiError } from "@/lib/api/client";
import { friendlyError, withRetry } from "@/lib/retry";
import { lireProblemes, raisonsAAfficher, textesProbleme, type Probleme } from "@/lib/problemes";
import { useAuth } from "./AuthProvider";
import { Button, ErrorBanner, Field, Input, Select, Spinner, Steps } from "./ui";
import {
  IconCamera,
  IconCheck,
  IconFrame,
  IconGallery,
  IconInfo,
  IconLight,
  IconModels,
  IconPhone,
} from "./icons";
import { SilhouetteFace, SilhouetteProfil } from "./Silhouettes";
import { CameraCapture, cameraSupported, type CaptureTarget } from "./CameraCapture";

type Step = "infos" | "tenue" | "consignes" | "photos" | "analyse";

const STEP_INDEX: Record<Step, number> = { infos: 1, tenue: 2, consignes: 3, photos: 4, analyse: 5 };

/** Reponses a « Que portez-vous sur les photos ? », avec des exemples courants. */
const OUTFITS: { value: Outfit; label: [string, string]; example: [string, string] }[] = [
  {
    value: "fitted",
    label: ["Près du corps", "Close-fitting"],
    example: ["Legging ou collant, tee-shirt ajusté, débardeur", "Leggings or tights, fitted T-shirt, tank top"],
  },
  {
    value: "usual",
    label: ["Tenue habituelle", "Everyday clothes"],
    example: ["Pantalon, chemise ou robe de tous les jours", "Everyday trousers, shirt or dress"],
  },
  {
    value: "loose",
    label: ["Ample", "Loose"],
    example: ["Vêtement large, pagne noué, boubou ou veste", "Baggy clothes, tied wrapper, boubou or jacket"],
  },
];

/** L'analyse prend quelques secondes a une minute et demie selon la charge
 *  du serveur, davantage juste apres un redemarrage ou en cas d'afflux (elle
 *  attend son tour dans la file). Cinq minutes de marge, plutot que d'annoncer
 *  un echec sur une mesure qui aurait abouti. */
const POLL_INTERVAL_MS = 2500;
const POLL_MAX = 120;

type IconType = React.ComponentType<{ size?: number; strokeWidth?: number }>;

/**
 * Source des sessions de mesure. Par defaut les routes client ; l'espace
 * tailleur injecte ici les routes tailleur (`/tailleur/mesurer`), sans
 * dupliquer le parcours (consignes, photos, analyse).
 */
export interface FlowSession {
  id: string;
  status: JobStatus;
  measurement_id: string | null;
  error_message?: string | null;
  problemes?: Probleme[];
}

export interface MeasureSessionApi {
  createSession: (body: MeasureSessionBody) => Promise<FlowSession>;
  uploadPhotos: (sessionId: string, front: File, side: File) => Promise<FlowSession>;
  getSession: (sessionId: string) => Promise<FlowSession>;
}

export function MeasureFlow({
  guest = false,
  onDone,
  sessionApi,
  forClient = false,
}: {
  /** Visiteur sans compte : un compte invite est cree avant l'envoi. */
  guest?: boolean;
  onDone: (measurementId: string) => void;
  sessionApi?: MeasureSessionApi;
  /** Un tailleur mesure son client : les textes parlent du client, pas de « vous ». */
  forClient?: boolean;
}) {
  const { refresh } = useAuth();
  const [step, setStep] = useState<Step>("infos");
  const [height, setHeight] = useState("");
  const [weight, setWeight] = useState("");
  const [gender, setGender] = useState("");
  // Aucune reponse preselectionnee : « habituelle » par defaut fausserait les donnees.
  const [outfit, setOutfit] = useState<Outfit | "">("");
  const [front, setFront] = useState<File | null>(null);
  const [side, setSide] = useState<File | null>(null);
  const [error, setError] = useState("");
  // Etape en echec et erreur brute, affichees en petit sous le message : sans
  // elles, « connexion interrompue » ne disait ni quelle requete avait echoue
  // ni pourquoi, et le probleme restait impossible a diagnostiquer a distance.
  const [errorDetail, setErrorDetail] = useState("");
  // Raisons donnees par le serveur quand les photos sont refusees. Vide avec un
  // ancien serveur : le message d'erreur habituel s'affiche alors.
  const [problemes, setProblemes] = useState<Probleme[]>([]);
  // Delai d'attente depasse alors que le calcul continue : proposer de relancer
  // mettrait une seconde analyse identique dans la file.
  const [stillRunning, setStillRunning] = useState(false);
  // L'envoi des photos et leur analyse sont deux attentes distinctes, de
  // durees et de causes differentes (reseau d'un cote, serveur de l'autre) :
  // les confondre sous un meme message empechait de savoir ce qui bloquait.
  const [phase, setPhase] = useState<"envoi" | "analyse">("envoi");
  // Service de mesure en panne : les photos sont gardees cote serveur, la
  // session attend son retour (file des analyses) ; on ne fait pas refaire les
  // photos, on laisse partir la personne (notification a la fin du calcul).
  const [waiting, setWaiting] = useState(false);

  const infosValid =
    Number(height) >= 100 &&
    Number(height) <= 230 &&
    Number(weight) >= 25 &&
    Number(weight) <= 250 &&
    gender !== "";

  // Chaque etape est un ecran a part entiere : on revient en haut, sans quoi
  // un telephone afficherait la nouvelle etape a la hauteur de defilement de
  // la precedente.
  const go = useCallback((next: Step) => {
    setStep(next);
    if (typeof window !== "undefined") window.scrollTo({ top: 0 });
  }, []);

  const analyse = useCallback(async () => {
    if (!front || !side) return;
    const sessions: MeasureSessionApi = sessionApi ?? MeasurementsApi;
    setError("");
    setErrorDetail("");
    setProblemes([]);
    setStillRunning(false);
    setWaiting(false);
    setPhase("envoi");
    go("analyse");
    let stage = "création de la session";
    try {
      // Le compte invite n'est cree qu'ici, au moment d'envoyer les photos :
      // un visiteur qui abandonne sur les consignes ne laisse aucune trace.
      if (guest && (await withRetry(() => ensureSession()))) await refresh();

      stage = "ouverture de la mesure";

      const session = await withRetry(() =>
        sessions.createSession({
          height_cm: Number(height),
          weight_kg: Number(weight),
          gender,
          outfit: outfit || undefined,
        })
      );
      stage = "envoi des photos";
      // Reessayer l'envoi est sans risque : le serveur remplace les photos
      // precedentes de la session au lieu de les accumuler.
      let current = await withRetry(() => sessions.uploadPhotos(session.id, front, side));
      setPhase("analyse");
      stage = "suivi de l'analyse";

      // Un message sur une session « en cours » signale l'attente du service.
      for (let i = 0; i < POLL_MAX && current.status === "processing" && !current.error_message; i++) {
        await new Promise((r) => setTimeout(r, POLL_INTERVAL_MS));
        current = await withRetry(() => sessions.getSession(session.id));
      }

      if (current.status === "processing" && current.error_message) {
        setWaiting(true);
        return;
      }

      if (current.status === "processing") {
        // Le calcul continue côté serveur : ne pas dire que les photos sont en cause.
        // Le serveur ne notifie pas pour un client du carnet : le tailleur
        // retrouvera la mesure dans la fiche.
        setStillRunning(true);
        throw new Error(
          forClient
            ? tr(
                "L'analyse prend plus de temps que prévu. La mesure apparaîtra dans la fiche du client ; si elle n'y est pas dans quelques minutes, reprenez les photos.",
                "The analysis is taking longer than expected. The measurement will appear in the client's record; if it isn't there in a few minutes, take the photos again."
              )
            : tr(
                "L'analyse prend plus de temps que prévu. Vous recevrez une notification dès qu'elle sera prête.",
                "The analysis is taking longer than expected. You'll get a notification when it's ready."
              )
        );
      }
      if (current.status === "failed") {
        const raisons = lireProblemes(current.problemes);
        if (raisons.length) {
          setProblemes(raisons);
          go("photos");
          return;
        }
      }
      if (current.status !== "ready" || !current.measurement_id) {
        throw new Error(
          current.error_message ||
            tr("Photos illisibles. Reprenez-les, corps entier dans le cadre.", "Photos unreadable. Retake them, whole body in frame.")
        );
      }
      onDone(current.measurement_id);
    } catch (e) {
      const raisons = e instanceof ApiError ? lireProblemes(e.problemes) : [];
      if (raisons.length) {
        setProblemes(raisons);
        go("photos");
        return;
      }
      setError(friendlyError(e));
      // Le code HTTP d'abord : un 500 sans message n'affichait que « Error: ».
      const code = e instanceof ApiError ? ` HTTP ${e.status}` : "";
      setErrorDetail(`${stage} ·${code} ${e instanceof Error ? `${e.name}: ${e.message || "—"}` : String(e)}`);
      go("photos");
    }
  }, [front, side, height, weight, gender, outfit, guest, refresh, onDone, go, sessionApi, forClient]);

  const raisons = raisonsAAfficher(problemes);
  const sur = (photo: Probleme["photo"]) => raisons.filter((p) => p.photo === photo);
  const inversees = raisons.some((p) => p.code === "photos_inversees");
  // Une photo nouvelle efface les raisons qui la concernaient.
  const choisir = (photo: "face" | "profil", set: (f: File) => void) => (f: File) => {
    set(f);
    setProblemes((l) => l.filter((p) => p.photo !== photo && p.photo !== "service"));
  };
  // Refaire la meme photo refusee serait refuse de nouveau.
  const aReprendre = raisons.some((p) => p.bloquant && (p.photo === "face" || p.photo === "profil"));

  function echanger() {
    setFront(side);
    setSide(front);
    setProblemes([]);
  }

  return (
    <div className="measureFlow">
      <Steps total={5} current={STEP_INDEX[step]} />
      <ErrorBanner message={error} />
      {error && !stillRunning && front && side && (
        <p className="photosKept">
          {tr(
            "Vos photos sont gardées tant que cette page reste ouverte : vous pouvez relancer l'analyse.",
            "Your photos are kept while this page stays open: you can run the analysis again."
          )}
        </p>
      )}
      {/* Pour le support : utile a dicter au telephone, inutile a lire sinon. */}
      {error && errorDetail && (
        <details className="errorMore">
          <summary>{tr("Détail technique", "Technical details")}</summary>
          <p className="errorDetail">{errorDetail}</p>
        </details>
      )}

      {step === "infos" && (
        <div className="flowForm">
          <h2>{tr("Taille et poids", "Height and weight")}</h2>
          <p className="muted">{tr("Indispensables pour calculer les mesures.", "Needed to calculate the measurements.")}</p>

          <div className="fieldRow" style={{ marginTop: 20 }}>
            <Field label={forClient ? tr("Taille du client (cm)", "Client's height (cm)") : tr("Votre taille (cm)", "Your height (cm)")}>
              <Input
                type="number"
                inputMode="numeric"
                min={100}
                max={230}
                placeholder="175"
                value={height}
                onChange={(e) => setHeight(e.target.value)}
              />
            </Field>
            <Field label={forClient ? tr("Poids du client (kg)", "Client's weight (kg)") : tr("Votre poids (kg)", "Your weight (kg)")}>
              <Input
                type="number"
                inputMode="numeric"
                min={25}
                max={250}
                placeholder="70"
                value={weight}
                onChange={(e) => setWeight(e.target.value)}
              />
            </Field>
          </div>

          <Field
            label={forClient ? tr("Le client est", "The client is") : tr("Vous êtes", "You are")}
          >
            <Select value={gender} onChange={(e) => setGender(e.target.value)}>
              <option value="">{tr("Choisir…", "Choose…")}</option>
              <option value="female">{tr("Une femme", "A woman")}</option>
              <option value="male">{tr("Un homme", "A man")}</option>
            </Select>
          </Field>

          <div className="actionBar flowActions">
            <Button block disabled={!infosValid} onClick={() => go("tenue")}>
              {tr("Continuer", "Continue")}
            </Button>
          </div>
        </div>
      )}

      {step === "tenue" && (
        <div className="flowForm">
          <h2 id="outfit-title">
            {forClient
              ? tr("Que porte votre client ?", "What is your client wearing?")
              : tr("Que portez-vous sur les photos ?", "What are you wearing in the photos?")}
          </h2>
          <p className="muted">
            {tr("Une tenue près du corps est conseillée.", "Close-fitting clothes are advised.")}
          </p>

          <div className="outfitChoices" role="group" aria-labelledby="outfit-title">
            {OUTFITS.map((o) => (
              <button
                key={o.value}
                type="button"
                className="outfitChoice"
                aria-pressed={outfit === o.value}
                onClick={() => setOutfit(o.value)}
              >
                <span>
                  <strong>{tr(...o.label)}</strong>
                  <span>{tr(...o.example)}</span>
                </span>
                {outfit === o.value && <IconCheck size={20} strokeWidth={3} aria-hidden />}
              </button>
            ))}
          </div>

          {outfit === "loose" && (
            <p className="banner bannerInfo outfitWarning" role="status">
              {forClient
                ? tr(
                    "Avec une tenue près du corps, le résultat peut être plus juste. Si possible, proposez à votre client de se changer avant les photos. Vous pouvez aussi continuer ainsi.",
                    "With close-fitting clothes, the result may be more accurate. If possible, suggest your client changes before the photos. You can also carry on as you are."
                  )
                : tr(
                    "Avec une tenue près du corps, le résultat peut être plus juste. Si vous le pouvez, changez de tenue avant les photos. Vous pouvez aussi continuer ainsi.",
                    "With close-fitting clothes, the result may be more accurate. If you can, change before the photos. You can also carry on as you are."
                  )}
            </p>
          )}

          <div className="actionBar flowActions">
            <Button variant="secondary" onClick={() => go("infos")}>
              {tr("Retour", "Back")}
            </Button>
            <Button block disabled={!outfit} onClick={() => go("consignes")}>
              {tr("Continuer", "Continue")}
            </Button>
          </div>
        </div>
      )}

      {step === "consignes" && (
        <>
          <h2>{tr("Avant les photos", "Before the photos")}</h2>

          <ul className="guideRules">
            <Rule
              Icon={IconModels}
              title={tr("Tenue près du corps", "Close-fitting clothes")}
              body={tr(
                "Legging ou collant, tee-shirt ajusté ou débardeur. Pas de vêtement ample, de pagne noué ni de veste.",
                "Leggings or tights, fitted T-shirt or tank top. No loose clothes, tied wrapper or jacket."
              )}
            />
            <Rule
              Icon={IconPhone}
              title={tr("Téléphone posé", "Phone set down")}
              body={tr("À 2,5–3 m, à hauteur de poitrine, bien droit.", "2.5–3 m away, at chest height, upright.")}
            />
            <Rule
              Icon={IconFrame}
              title={tr("Corps entier", "Whole body")}
              body={tr("De la tête aux pieds, devant un mur dégagé.", "Head to toe, against a plain wall.")}
            />
            <Rule
              Icon={IconLight}
              title={tr("Bonne lumière", "Good light")}
              body={tr("Bien éclairé, sans contre-jour.", "Well lit, no backlight.")}
            />
          </ul>

          <div className="guidePoses">
            <Pose
              title={tr("Photo de face", "Front photo")}
              Figure={SilhouetteFace}
              points={[
                tr("Face à l'appareil", "Facing the camera"),
                tr("Bras écartés à 45°", "Arms out at 45°"),
                tr("Jambes un peu écartées", "Legs slightly apart"),
              ]}
            />
            <Pose
              title={tr("Photo de profil", "Side photo")}
              Figure={SilhouetteProfil}
              points={[
                tr("Épaule vers l'appareil", "Shoulder to the camera"),
                tr("Bras le long du corps", "Arms by your sides"),
                tr("Dos droit, jambes jointes", "Back straight, legs together"),
              ]}
            />
          </div>

          <div className="actionBar flowActions">
            <Button variant="secondary" onClick={() => go("tenue")}>
              {tr("Retour", "Back")}
            </Button>
            <Button block onClick={() => go("photos")}>
              {tr("J'ai compris", "Got it")}
            </Button>
          </div>
        </>
      )}

      {step === "photos" && (
        <>
          <h2>{tr("Vos deux photos", "Your two photos")}</h2>
          <button type="button" className="guideRecall" onClick={() => go("consignes")}>
            <IconInfo size={15} aria-hidden /> {tr("Revoir les consignes", "See the instructions")}
          </button>

          {raisons.filter((p) => p.photo === "infos" || p.photo === "service" || p.code === "photos_inversees").map((p) => (
            <RaisonBloc key={p.code} p={p} client={forClient}>
              {p.code === "photos_inversees" && (
                <Button block onClick={echanger}>{tr("Échanger les deux photos", "Swap the two photos")}</Button>
              )}
              {p.photo === "infos" && (
                <Button block variant="secondary" onClick={() => go("infos")}>
                  {tr("Vérifier la taille et le poids", "Check height and weight")}
                </Button>
              )}
            </RaisonBloc>
          ))}

          <div className="photoCards">
            <PhotoPicker
              target="front"
              label={tr("Photo de face", "Front photo")}
              hint={tr("Face, bras écartés, corps entier.", "Front, arms out, whole body.")}
              file={front}
              onPick={choisir("face", setFront)}
              problemes={inversees ? [] : sur("face")}
              client={forClient}
            />
            <PhotoPicker
              target="side"
              label={tr("Photo de profil", "Side photo")}
              hint={tr("Profil, bras le long du corps.", "Side on, arms by your sides.")}
              file={side}
              onPick={choisir("profil", setSide)}
              problemes={inversees ? [] : sur("profil")}
              client={forClient}
            />
          </div>

          <div className="actionBar flowActions">
            <Button variant="secondary" onClick={() => go("consignes")}>
              {tr("Retour", "Back")}
            </Button>
            <Button block disabled={!front || !side || aReprendre} onClick={analyse}>
              {tr("Analyser mes photos", "Analyse my photos")}
            </Button>
          </div>
        </>
      )}

      {step === "analyse" && waiting && (
        <div className="flowAnalyse flowWaiting" role="status">
          <h2>{tr("Votre mesure est en attente", "Your measurement is waiting")}</h2>
          <p>
            {forClient
              ? tr(
                  "Le service de mesure est momentanément indisponible. Les photos sont gardées : la mesure apparaîtra dans la fiche du client dès qu'elle sera calculée. Inutile de refaire les photos.",
                  "The measurement service is temporarily unavailable. The photos are kept: the measurement will appear in the client's record once calculated. No need to retake the photos."
                )
              : tr(
                  "Le service de mesure est momentanément indisponible. Vos photos sont gardées : votre mesure sera calculée dès son retour et nous vous préviendrons sur l'accueil. Inutile de refaire les photos.",
                  "The measurement service is temporarily unavailable. Your photos are kept: your measurement will be calculated as soon as it is back and we will let you know on the home screen. No need to retake the photos."
                )}
          </p>
          {!guest && !forClient && (
            <Link href="/accueil" className="flowWaitingLink">
              <Button block>{tr("Retour à l'accueil", "Back to home")}</Button>
            </Link>
          )}
        </div>
      )}
      {step === "analyse" && !waiting && (
        <div className="flowAnalyse">
          <Spinner label={phase === "envoi" ? tr("Envoi des photos…", "Uploading photos…") : tr("Analyse des photos…", "Analysing photos…")} />
          <p className="muted">{tr("Environ une minute. Gardez la page ouverte.", "About a minute. Keep this page open.")}</p>
        </div>
      )}
    </div>
  );
}

function Rule({ Icon, title, body }: { Icon: IconType; title: string; body: string }) {
  return (
    <li className="guideRule">
      <span className="guideRuleIcon" aria-hidden>
        <Icon size={18} strokeWidth={1.9} />
      </span>
      <span>
        <strong>{title}</strong>
        {body}
      </span>
    </li>
  );
}

function Pose({
  title,
  Figure,
  points,
}: {
  title: string;
  Figure: React.ComponentType<{ className?: string }>;
  points: string[];
}) {
  return (
    <section className="guidePose">
      <div className="guideFigureWrap">
        <Figure className="guideFigure" />
      </div>
      <div className="guidePoseText">
        <h3>{title}</h3>
        <ul className="guidePoseList">
          {points.map((p) => (
            <li key={p}>
              <IconCheck size={15} strokeWidth={2.6} aria-hidden />
              <span>{p}</span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

/** Une raison : ce qui ne va pas, quoi faire, et le geste pour y remedier. */
function RaisonBloc({ p, client, children }: { p: Probleme; client: boolean; children?: React.ReactNode }) {
  const t = textesProbleme(p, client);
  const Figure = p.photo === "profil" ? SilhouetteProfil : p.photo === "face" && p.code !== "photos_inversees" ? SilhouetteFace : null;
  return (
    <div className={`raison ${p.bloquant ? "raisonBloquante" : ""}`} role="alert">
      {Figure && (
        <span className="raisonFigure" aria-hidden>
          <Figure className="guideFigure" />
        </span>
      )}
      <div className="raisonTexte">
        <strong>{t.titre}</strong>
        {t.message && <span>{t.message}</span>}
        <span className="raisonConseil">{t.conseil}</span>
      </div>
      {children && <div className="raisonAction">{children}</div>}
    </div>
  );
}

function PhotoPicker({
  target,
  label,
  hint,
  file,
  onPick,
  problemes = [],
  client = false,
}: {
  problemes?: Probleme[];
  client?: boolean;
  target: CaptureTarget;
  label: string;
  hint: string;
  file: File | null;
  onPick: (f: File) => void;
}) {
  const nativeCameraRef = useRef<HTMLInputElement>(null);
  const galleryRef = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<string | null>(null);
  // Photo en cours de preparation : montree avant meme d'etre prete.
  const [pending, setPending] = useState<File | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [pickError, setPickError] = useState("");

  // L'apercu se deduit de la photo elle-meme : il revient apres un echec
  // d'analyse, ou ce bloc est recree alors que la photo est toujours choisie.
  // L'URL garde l'image en memoire tant qu'elle n'est pas revoquee.
  const shown = pending ?? file;
  useEffect(() => {
    if (!shown) {
      setPreview(null);
      return;
    }
    const url = URL.createObjectURL(shown);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [shown]);

  async function accept(f: File) {
    // Apercu immediat sur l'original ; la version reduite, envoyee au
    // serveur, n'est transmise qu'une fois prete. Tant qu'elle ne l'est pas,
    // la photo n'est pas consideree comme choisie et l'analyse reste bloquee.
    setPending(f);
    setPreparing(true);
    setPickError("");
    try {
      onPick(await compressForMeasurement(f));
    } catch (e) {
      setPickError(photoErrorMessage(e));
    } finally {
      setPending(null);
      setPreparing(false);
    }
  }

  function handleInput(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    // Remise a zero : sans elle, choisir deux fois le meme fichier (apres une
    // erreur d'analyse, par exemple) ne declencherait aucun evenement.
    e.target.value = "";
    if (f) accept(f);
  }

  function openCamera() {
    if (cameraSupported()) setCameraOpen(true);
    else nativeCameraRef.current?.click();
  }

  return (
    <section className={`photoCard ${problemes.length ? "photoCardRefusee" : file ? "photoCardDone" : ""}`}>
      <div className="photoCardMedia">
        {preview ? (
          // next/image n'apporte rien sur une URL blob locale, et imposerait des
          // dimensions connues a l'avance.
          // eslint-disable-next-line @next/next/no-img-element
          <img src={preview} alt={label} />
        ) : (
          <span className="photoCardPlaceholder" aria-hidden>
            <IconCamera size={26} strokeWidth={1.7} />
          </span>
        )}
      </div>

      <div className="photoCardBody">
        <h3 className="photoCardTitle">
          {label}
          {file && !problemes.length ? (
            <span className="photoDone" aria-label={tr("Photo choisie", "Photo chosen")}>
              <IconCheck size={15} strokeWidth={3} />
            </span>
          ) : null}
        </h3>
        <p className={`fieldHint ${pickError ? "fieldHintError" : ""}`}>
          {pickError ||
            (preparing
              ? tr("Préparation…", "Preparing…")
              : problemes.length
                ? tr("Photo à reprendre ou à vérifier.", "Retake or check this photo.")
                : file
                  ? tr("Photo prête.", "Photo ready.")
                  : hint)}
        </p>
      </div>

      {problemes.length > 0 && (
        <div className="photoCardRaisons">
          {problemes.map((p) => (
            <RaisonBloc key={p.code} p={p} client={client} />
          ))}
        </div>
      )}

      {/* Boutons hors du bloc de texte : places sur toute la largeur de la
          carte, sous la vignette. A cote d'elle, chacun ne gardait qu'une
          centaine de pixels au telephone. */}
      <div className="photoCardActions">
        <button type="button" className="btn btnSecondary" onClick={openCamera}>
          <IconCamera size={17} aria-hidden />
          {problemes.length ? tr("Reprendre cette photo", "Retake this photo") : file ? tr("Reprendre", "Retake") : tr("Prendre la photo", "Take photo")}
        </button>
        <button type="button" className="btn btnGhost" onClick={() => galleryRef.current?.click()}>
          <IconGallery size={17} aria-hidden />
          {file ? tr("Changer", "Change") : tr("Importer", "Upload")}
        </button>
      </div>

      {/* Repli hors contexte securise : appareil photo natif du telephone. */}
      <input ref={nativeCameraRef} type="file" accept="image/*" capture="environment" hidden onChange={handleInput} />
      <input ref={galleryRef} type="file" accept="image/*" hidden onChange={handleInput} />

      {cameraOpen && (
        <CameraCapture
          target={target}
          onCapture={(f) => {
            setCameraOpen(false);
            accept(f);
          }}
          onClose={() => setCameraOpen(false)}
        />
      )}
    </section>
  );
}
