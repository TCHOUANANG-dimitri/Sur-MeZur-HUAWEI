import type { CleSchema, DrapeLibre } from "@/lib/guideDrape";

/** Schémas dessinés par nous (SVG) : un mannequin vu de face et le geste de l'étape. */

const TRAIT = "var(--indigo-text)";
const ACCENT = "#c2571a";

type Pt = [number, number];
const POINTS: Record<DrapeLibre["variante"], [string, Pt][]> = {
  buste: [["A", [78, 45]], ["B", [100, 84]], ["C", [75, 126]]],
  hanche: [["A", [75, 126]], ["B", [100, 160]]],
};

function Mannequin() {
  return (
    <g fill="none" stroke={TRAIT} strokeWidth="2" strokeLinejoin="round">
      <path d="M90 22 L90 34 Q76 40 62 46 Q58 62 68 74 Q62 92 75 126 Q66 146 64 164 L68 196 L132 196 L136 164 Q134 146 125 126 Q138 92 132 74 Q142 62 138 46 Q124 40 110 34 L110 22 Z" />
      <path d="M100 196 L100 214 M82 214 L118 214" />
      <path d="M100 34 L100 196" strokeWidth="1" strokeDasharray="4 4" />
    </g>
  );
}

function Attaches({ variante, seulement }: { variante: DrapeLibre["variante"]; seulement?: number }) {
  return (
    <g>
      {POINTS[variante].slice(0, seulement).map(([nom, [x, y]]) => (
        <g key={nom}>
          <path d={`M${x - 5} ${y}h10M${x} ${y - 5}v10`} stroke={ACCENT} strokeWidth="2.5" />
          <text x={x + (nom === "B" ? 8 : -18)} y={y - 4} fontSize="15" fontWeight="700" fill={ACCENT}>{nom}</text>
        </g>
      ))}
    </g>
  );
}

/** Plis : trois courbes qui suivent le trajet entre les points d'attache. */
function Plis({ variante, tirets }: { variante: DrapeLibre["variante"]; tirets?: boolean }) {
  const d = variante === "hanche"
    ? ["M75 120 Q76 150 100 156", "M75 126 Q74 164 100 162", "M75 134 Q72 178 100 170"]
    : ["M72 45 Q80 70 100 80 Q90 104 72 122", "M78 45 Q92 72 102 86 Q98 114 76 127", "M85 44 Q104 70 104 92 Q108 126 80 132"];
  return (
    <g fill="none" stroke={ACCENT} strokeWidth="2" strokeDasharray={tirets ? "5 4" : undefined}>
      {d.map((p) => <path key={p} d={p} />)}
    </g>
  );
}

function Epingles({ variante }: { variante: DrapeLibre["variante"] }) {
  return (
    <g>
      {POINTS[variante].map(([nom, [x, y]]) => (
        <g key={nom} stroke={TRAIT} strokeWidth="2">
          <path d={`M${x - 9} ${y + 7}L${x + 9} ${y - 7}`} />
          <circle cx={x + 10} cy={y - 8} r="3.5" fill={ACCENT} stroke="none" />
        </g>
      ))}
    </g>
  );
}

export default function Schema({ cle, drape, titre }: { cle: CleSchema; drape: DrapeLibre; titre: string }) {
  const v = drape.variante;
  return (
    <svg viewBox="30 10 140 212" role="img" aria-label={titre} className="gdSchema">
      {cle === "sens" ? (
        <g fill="none" stroke={TRAIT} strokeWidth="2">
          {/* le tissu : lisière à gauche et à droite, fil vertical */}
          <rect x="40" y="30" width="120" height="170" />
          {[52, 64, 76, 88, 100, 112, 124, 136, 148].map((x) => <path key={x} d={`M${x} 30V200`} strokeWidth="0.6" opacity="0.45" />)}
          <g transform={drape.biais ? "rotate(45 100 115)" : undefined}>
            <rect x="80" y="55" width="40" height="120" fill="var(--surface)" stroke={ACCENT} strokeWidth="2.5" />
            <path d="M100 70V160M95 78L100 70L105 78M95 152L100 160L105 152" stroke={ACCENT} />
          </g>
          <text x="100" y="216" textAnchor="middle" fontSize="14" fill={TRAIT} stroke="none">{drape.biais ? "45°" : "↕"}</text>
        </g>
      ) : cle === "coudre" ? (
        <g fill="none" stroke={TRAIT} strokeWidth="2">
          {/* la base à plat (demi-corsage ou demi-jupe), la pièce posée sur les marques, la couture */}
          {v === "hanche" ? (
            <>
              <path d="M62 40 L100 40 L100 200 L56 200 L52 100 Z" />
              <path d="M58 70 Q62 112 98 116" stroke={ACCENT} strokeWidth="9" opacity="0.3" />
              <path d="M58 70 Q62 112 98 116" stroke={ACCENT} strokeDasharray="5 5" />
            </>
          ) : (
            <>
              <path d="M70 30 Q76 42 100 46 L100 200 L58 200 L66 130 L50 78 Q60 66 52 48 Z" />
              <path d="M58 46 Q96 66 92 96 Q88 124 66 134" stroke={ACCENT} strokeWidth="9" opacity="0.3" />
              <path d="M58 46 Q96 66 92 96 Q88 124 66 134" stroke={ACCENT} strokeDasharray="5 5" />
            </>
          )}
          <path d="M110 150 L150 100" />
          <circle cx="147" cy="104" r="2.5" />
          <path d="M110 150 Q120 176 140 168 Q158 160 152 188" stroke={ACCENT} />
        </g>
      ) : (
        <>
          <Mannequin />
          {cle === "base" && <Attaches variante={v} />}
          {cle === "attache" && (
            <>
              <path
                d={v === "hanche" ? "M66 116 L86 120 L120 188 L92 196 Z" : "M68 40 L90 38 L112 150 L84 156 Z"}
                fill={ACCENT} fillOpacity="0.18" stroke={ACCENT} strokeWidth="2"
              />
              <Attaches variante={v} seulement={1} />
            </>
          )}
          {cle === "plis" && (
            <>
              <Plis variante={v} />
              <Attaches variante={v} />
              <path d={v === "hanche" ? "M52 140 Q52 176 84 184 M76 186 L84 184 L80 176" : "M46 56 Q40 104 62 134 M52 130 L62 134 L62 123"} fill="none" stroke={TRAIT} strokeWidth="2" />
            </>
          )}
          {cle === "epingles" && (
            <>
              <Plis variante={v} />
              <Epingles variante={v} />
            </>
          )}
          {cle === "aplomb" && (
            <>
              <Plis variante={v} />
              <path d="M152 24 V178" stroke={ACCENT} strokeWidth="2" />
              <path d="M152 178 L145 190 L152 202 L159 190 Z" fill={ACCENT} />
              <path d="M136 24 H160" stroke={TRAIT} strokeWidth="2" />
            </>
          )}
          {cle === "marques" && (
            <>
              <Plis variante={v} tirets />
              <Attaches variante={v} />
              <g transform="translate(140 120) rotate(35)">
                <path d="M0 0 h14 v34 l-7 14 l-7 -14 Z" fill="none" stroke={TRAIT} strokeWidth="2" />
              </g>
            </>
          )}
        </>
      )}
    </svg>
  );
}
