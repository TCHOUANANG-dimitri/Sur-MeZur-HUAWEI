"use client";

/**
 * Barre de recherche guidee (modele ARIA « combobox » avec liste).
 *
 *  - avant de taper : recherches recentes de l'appareil (effacables une a une
 *    ou toutes) et idees du moment ;
 *  - pendant la frappe : suggestions apres 150 ms d'arret, l'appel precedent
 *    est ignore s'il arrive en retard ; tolerantes aux accents et aux fautes
 *    (c'est le serveur qui corrige) ;
 *  - clavier : fleches, Entree (suggestion active, sinon le texte tape),
 *    Echap (ferme) ; lecteur d'ecran : `aria-activedescendant` et annonce du
 *    nombre de suggestions.
 */

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { feedSource } from "@/lib/feed/source";
import { clearTerms, forgetTerm, recentTerms } from "@/lib/feed/local";
import type { Idea, SearchSource, Suggestion } from "@/lib/feed/types";
import { IconClose, IconSearch } from "@/components/icons";
import { tr } from "@/lib/i18n";

interface Option {
  id: string;
  text: string;
  kind: string;
  count?: number;
  src: SearchSource;
  recent?: boolean;
}

export function SearchBox({
  value,
  onValueChange,
  onSubmit,
}: {
  value: string;
  onValueChange: (v: string) => void;
  onSubmit: (text: string, src: SearchSource) => void;
}) {
  const uid = useId();
  const listId = `${uid}-list`;
  const [open, setOpen] = useState(false);
  const [suggestions, setSuggestions] = useState<Suggestion[] | null>(null);
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [recent, setRecent] = useState<string[]>([]);
  const [active, setActive] = useState(-1);
  const boxRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const reqId = useRef(0);

  const typed = value.trim();

  // Recents de l'appareil et idees du moment, une fois a l'ouverture.
  const loadIdeas = useCallback(() => {
    setRecent(recentTerms().slice(0, 8));
    feedSource
      .ideas()
      .then((r) => setIdeas(r.ideas))
      .catch(() => setIdeas([]));
  }, []);

  useEffect(() => {
    if (!open) return;
    loadIdeas();
  }, [open, loadIdeas]);

  // Suggestions : 150 ms apres la derniere lettre.
  useEffect(() => {
    if (!typed) {
      reqId.current++;
      setSuggestions(null);
      return;
    }
    const id = ++reqId.current;
    const t = window.setTimeout(() => {
      feedSource
        .suggest(typed)
        .then((s) => id === reqId.current && setSuggestions(s))
        .catch(() => id === reqId.current && setSuggestions([]));
    }, 150);
    return () => window.clearTimeout(t);
  }, [typed]);

  // Clic ou toucher en dehors : on ferme.
  useEffect(() => {
    if (!open) return;
    const away = (e: Event) => boxRef.current && !boxRef.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);

  const options: Option[] = typed
    ? (suggestions ?? []).map((s, i) => ({ id: `${uid}-o${i}`, text: s.text, kind: s.kind, count: s.count, src: s.recent ? "recent" : "suggest", recent: s.recent }))
    : [
        ...recent.map((t, i) => ({ id: `${uid}-r${i}`, text: t, kind: "recent", src: "recent" as const, recent: true })),
        ...ideas.map((d, i) => ({ id: `${uid}-i${i}`, text: d.text, kind: d.kind, count: d.count, src: "idea" as const })),
      ];

  useEffect(() => setActive(-1), [typed, open]);

  function choose(o: Option) {
    setOpen(false);
    onValueChange(o.text);
    onSubmit(o.text, o.src);
    inputRef.current?.blur();
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((a) => (options.length ? (a + 1) % options.length : -1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => (options.length ? (a <= 0 ? options.length - 1 : a - 1) : -1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (open && active >= 0 && options[active]) choose(options[active]);
      else if (typed) {
        setOpen(false);
        onSubmit(typed, "typed");
        inputRef.current?.blur();
      }
    } else if (e.key === "Delete" && open && !typed && active >= 0 && options[active]?.recent) {
      e.preventDefault();
      forgetTerm(options[active].text);
      setRecent(recentTerms().slice(0, 8));
    } else if (e.key === "Escape") {
      if (open) {
        e.preventDefault();
        setOpen(false);
      }
    }
  }

  const showPanel = open && (typed ? suggestions !== null : recent.length > 0 || ideas.length > 0);
  const recentCount = typed ? 0 : recent.length;
  const announce = !open
    ? ""
    : typed
      ? suggestions === null
        ? ""
        : suggestions.length
          ? tr(`${suggestions.length} suggestions. Utilisez les flèches haut et bas.`, `${suggestions.length} suggestions. Use the up and down arrows.`)
          : tr("Aucune suggestion.", "No suggestions.")
      : "";

  return (
    <div className="searchBox" ref={boxRef}>
      <div className="searchField">
        <IconSearch size={18} aria-hidden />
        <input
          ref={inputRef}
          type="search"
          role="combobox"
          aria-expanded={showPanel}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={showPanel && active >= 0 ? options[active]?.id : undefined}
          aria-label={tr("Rechercher un modèle", "Search styles")}
          placeholder={tr("Rechercher : kaba, mariage…", "Search: kaba, wedding…")}
          enterKeyHint="search"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          value={value}
          onChange={(e) => {
            onValueChange(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDown}
        />
        {value && (
          <button
            type="button"
            className="searchClear"
            aria-label={tr("Effacer la recherche", "Clear search")}
            onClick={() => {
              onValueChange("");
              inputRef.current?.focus();
            }}
          >
            <IconClose size={16} aria-hidden />
          </button>
        )}
      </div>
      <div className="srOnly" role="status" aria-live="polite">{announce}</div>

      {showPanel && (
        <div className="searchPanel">
          {!typed && recent.length > 0 && (
            <div className="searchHead">
              <span id={`${uid}-rh`}>{tr("Recherches récentes", "Recent searches")}</span>
              <button
                type="button"
                className="feedLink"
                onClick={() => {
                  clearTerms();
                  setRecent([]);
                }}
              >
                {tr("Tout effacer", "Clear all")}
              </button>
            </div>
          )}
          <div id={listId} role="listbox" aria-label={typed ? tr("Suggestions", "Suggestions") : tr("Recherches récentes et idées", "Recent searches and ideas")}>
            {options.map((o, i) => (
              <div key={o.id} className="searchRow" role="presentation">
                {!typed && i === recentCount && <div className="searchHead searchHeadIdeas" role="presentation">{tr("Idées du moment", "Trending ideas")}</div>}
                <div
                  id={o.id}
                  role="option"
                  aria-selected={i === active}
                  className={`searchOpt ${i === active ? "searchOptOn" : ""}`}
                  // pointerdown : le choix se fait avant que le champ perde le focus.
                  onPointerDown={(e) => e.preventDefault()}
                  onClick={() => choose(o)}
                >
                  <IconSearch size={16} aria-hidden />
                  <span className="searchOptText">{o.text}</span>
                  {o.recent && <span className="searchTag">{tr("récent", "recent")}</span>}
                  {typeof o.count === "number" && (
                    <span className="searchCount" aria-label={tr(`${o.count} modèles`, `${o.count} styles`)}>{o.count}</span>
                  )}
                </div>
                {!typed && o.recent && (
                  <button
                    type="button"
                    className="searchForget"
                    aria-hidden="true"
                    tabIndex={-1}
                    title={tr("Effacer (touche Suppr)", "Remove (Delete key)")}
                    onPointerDown={(e) => e.preventDefault()}
                    onClick={() => {
                      forgetTerm(o.text);
                      setRecent(recentTerms().slice(0, 8));
                    }}
                  >
                    <IconClose size={16} aria-hidden />
                  </button>
                )}
              </div>
            ))}
          </div>
          {typed && suggestions && suggestions.length === 0 && (
            <p className="searchNone muted">{tr("Aucune suggestion : appuyez sur Entrée pour chercher ce mot.", "No suggestion: press Enter to search this word.")}</p>
          )}
        </div>
      )}
    </div>
  );
}
