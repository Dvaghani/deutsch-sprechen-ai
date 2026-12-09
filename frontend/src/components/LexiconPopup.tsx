import { X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";

import { speakableLemmaText, type LexiconLookupResult } from "../contexts/lexicon";
import type { LexiconEntry, LexiconGender, LexiconPos } from "../domain/schemas";
import { SpeakButton } from "./SpeakButton";

export interface LexiconPopupProps {
  readonly word: string;
  readonly anchorEl: HTMLElement;
  readonly lookup: LexiconLookupResult;
  readonly canAskTutor: boolean;
  readonly onAskTutor: (word: string) => void;
  readonly onClose: () => void;
}

const VIEWPORT_MARGIN_PX = 12;
const ANCHOR_GAP_PX = 8;

const POS_LABELS: Readonly<Record<LexiconPos, string>> = {
  noun: "noun",
  verb: "verb",
  adjective: "adjective",
  adverb: "adverb",
  pronoun: "pronoun",
  article: "article",
  preposition: "preposition",
  conjunction: "conjunction",
  numeral: "numeral",
  interjection: "interjection",
  particle: "particle",
  proper_noun: "proper noun",
  phrase: "phrase",
};

const GENDER_DISPLAY: Readonly<
  Record<LexiconGender, { readonly article: string; readonly className: string }>
> = {
  m: { article: "der", className: "gender-der" },
  f: { article: "die", className: "gender-die" },
  n: { article: "das", className: "gender-das" },
  pl_only: { article: "die (pl.)", className: "gender-plural" },
};

function renderVerbInfinitive(entry: LexiconEntry) {
  if (
    entry.separable_prefix !== null &&
    entry.lemma.toLowerCase().startsWith(entry.separable_prefix.toLowerCase())
  ) {
    const prefix = entry.lemma.slice(0, entry.separable_prefix.length);
    const stem = entry.lemma.slice(entry.separable_prefix.length);
    return (
      <>
        <span className="lexicon-entry__sep-prefix">{prefix}</span>
        <span aria-hidden="true">·</span>
        <span>{stem}</span>
      </>
    );
  }
  return entry.lemma;
}

interface PopupCoords {
  readonly top: number;
  readonly left: number;
}

function computePopupCoords(anchorRect: DOMRect, popupRect: DOMRect): PopupCoords {
  const viewportWidth = window.innerWidth;
  const viewportHeight = window.innerHeight;
  const width = popupRect.width > 0 ? popupRect.width : 320;
  const height = popupRect.height > 0 ? popupRect.height : 180;

  let top = anchorRect.bottom + ANCHOR_GAP_PX;
  if (top + height > viewportHeight - VIEWPORT_MARGIN_PX) {
    const aboveTop = anchorRect.top - height - ANCHOR_GAP_PX;
    if (aboveTop >= VIEWPORT_MARGIN_PX) {
      top = aboveTop;
    } else {
      top = Math.max(VIEWPORT_MARGIN_PX, viewportHeight - height - VIEWPORT_MARGIN_PX);
    }
  }

  let left = anchorRect.left;
  if (left + width > viewportWidth - VIEWPORT_MARGIN_PX) {
    left = viewportWidth - width - VIEWPORT_MARGIN_PX;
  }
  left = Math.max(VIEWPORT_MARGIN_PX, left);

  return { top, left };
}

/**
 * LEO-style learner dictionary popup anchored to a clicked German word.
 * Stays inside the viewport, closes on Escape or outside click, lists all matching lemmas,
 * and offers an "Ask the tutor" prefill action for unknown words.
 */
export function LexiconPopup({
  word,
  anchorEl,
  lookup,
  canAskTutor,
  onAskTutor,
  onClose,
}: LexiconPopupProps) {
  const popupRef = useRef<HTMLDivElement | null>(null);
  const [coords, setCoords] = useState<PopupCoords>(() => {
    const rect = anchorEl.getBoundingClientRect();
    return {
      top: Math.max(VIEWPORT_MARGIN_PX, rect.bottom + ANCHOR_GAP_PX),
      left: Math.max(VIEWPORT_MARGIN_PX, rect.left),
    };
  });

  useLayoutEffect(() => {
    const updatePosition = () => {
      const popupEl = popupRef.current;
      if (popupEl === null) {
        return;
      }
      const next = computePopupCoords(
        anchorEl.getBoundingClientRect(),
        popupEl.getBoundingClientRect(),
      );
      setCoords(next);
    };

    updatePosition();
    window.addEventListener("resize", updatePosition);
    return () => {
      window.removeEventListener("resize", updatePosition);
    };
  }, [anchorEl, word, lookup.matches.length]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        anchorEl.focus();
      }
    };

    const onPointerDown = (event: MouseEvent) => {
      const target = event.target;
      if (!(target instanceof Node)) {
        return;
      }
      if (popupRef.current?.contains(target)) {
        return;
      }
      if (target instanceof HTMLElement && target.closest(".de-word") !== null) {
        return;
      }
      onClose();
    };

    window.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onPointerDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onPointerDown);
    };
  }, [anchorEl, onClose]);

  return (
    <div
      ref={popupRef}
      role="dialog"
      aria-label={`Dictionary entry for ${word}`}
      data-testid="lexicon-popup"
      className="lexicon-popup"
      style={{ top: `${String(coords.top)}px`, left: `${String(coords.left)}px` }}
      onClick={(event) => {
        event.stopPropagation();
      }}
    >
      <div className="lexicon-popup__header">
        <span lang="de" className="lexicon-popup__surface">
          {word}
        </span>
        <button
          type="button"
          className="lexicon-popup__close"
          onClick={() => {
            onClose();
            anchorEl.focus();
          }}
          aria-label="Close dictionary popup"
        >
          <X size={15} aria-hidden="true" />
        </button>
      </div>

      <div className="lexicon-popup__body">
        {lookup.matches.length === 0 ? (
          <div className="lexicon-popup__empty">
            <p className="lexicon-popup__empty-msg">Not in the lesson dictionary yet</p>
            <button
              type="button"
              className="btn btn--secondary btn--compact"
              disabled={!canAskTutor}
              title={
                canAskTutor
                  ? `Prefill tutor input with a question about '${word}'`
                  : "Open a lesson to ask the tutor"
              }
              onClick={() => {
                onAskTutor(word);
              }}
            >
              Ask the tutor
            </button>
          </div>
        ) : (
          <ul className="lexicon-entry-list">
            {lookup.matches.map(({ entry, formNote }, index) => {
              const genderInfo = entry.gender !== null ? GENDER_DISPLAY[entry.gender] : null;
              const speakText = speakableLemmaText(entry);
              const perfectForm =
                entry.perfect_auxiliary !== null && entry.participle !== null
                  ? `${entry.perfect_auxiliary} ${entry.participle}`
                  : null;

              return (
                <li
                  key={`${entry.lemma_id}-${String(index)}`}
                  className="lexicon-entry"
                  data-testid="lexicon-entry"
                >
                  <div className="lexicon-entry__top">
                    <div className="lexicon-entry__head">
                      <span
                        lang="de"
                        className={`lexicon-entry__lemma${genderInfo !== null ? ` lexicon-entry__lemma--${genderInfo.className}` : ""}`}
                      >
                        {genderInfo !== null ? (
                          <span className={`gender-badge ${genderInfo.className}`}>
                            {genderInfo.article}
                          </span>
                        ) : null}{" "}
                        <strong>
                          {entry.pos === "verb" ? renderVerbInfinitive(entry) : entry.lemma}
                        </strong>
                      </span>
                      <span className="pill pill--subtle">{POS_LABELS[entry.pos]}</span>
                      {entry.irregular ? <span className="pill pill--warn">irregular</span> : null}
                    </div>
                    <SpeakButton text={speakText} size="xs" />
                  </div>

                  {entry.plural !== null ? (
                    <p className="lexicon-entry__grammar">
                      Pl. <span lang="de">die {entry.plural}</span>
                    </p>
                  ) : null}

                  {entry.pos === "verb" ? (
                    <div className="lexicon-entry__grammar">
                      {entry.separable_prefix !== null ? (
                        <span>
                          Separable prefix: <strong lang="de">{entry.separable_prefix}-</strong>
                          {perfectForm !== null ? " · " : null}
                        </span>
                      ) : null}
                      {perfectForm !== null ? (
                        <span>
                          Perfect: <strong lang="de">{perfectForm}</strong>
                        </span>
                      ) : null}
                    </div>
                  ) : null}

                  {formNote !== null ? (
                    <p className="lexicon-entry__form-note">{formNote}</p>
                  ) : null}

                  <p className="lexicon-entry__glosses">{entry.en.join("; ")}</p>

                  {entry.note_en !== null ? (
                    <p className="lexicon-entry__note">{entry.note_en}</p>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
