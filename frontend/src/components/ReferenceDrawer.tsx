import { X } from "lucide-react";
import { useEffect } from "react";

import { detectLeadingArticle } from "../domain/grammar";
import type { VocabItem } from "../domain/schemas";
import { GermanWords } from "./GermanWords";
import { SpeakButton } from "./SpeakButton";

export interface ReferenceDrawerProps {
  readonly open: boolean;
  readonly keyPoints: readonly string[];
  readonly vocab: readonly VocabItem[];
  readonly onClose: () => void;
}

/**
 * Slide-over overlay showing lesson key points and vocabulary without adding vertical
 * height below the slide card.
 */
export function ReferenceDrawer({ open, keyPoints, vocab, onClose }: ReferenceDrawerProps) {
  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="drawer-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <aside
        className="drawer-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="reference-drawer-title"
      >
        <div className="drawer-panel__header">
          <h2 id="reference-drawer-title">Key points &amp; vocabulary</h2>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            aria-label="Close key points and vocabulary"
            title="Close (Esc)"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <div className="drawer-panel__body">
          {keyPoints.length > 0 ? (
            <section aria-labelledby="drawer-key-points-heading">
              <h3 id="drawer-key-points-heading">Key points</h3>
              <ul className="key-points-list">
                {keyPoints.map((point, index) => (
                  <li key={index}>{point}</li>
                ))}
              </ul>
            </section>
          ) : null}

          {vocab.length > 0 ? (
            <section aria-labelledby="drawer-vocab-heading">
              <h3 id="drawer-vocab-heading">Vocabulary ({vocab.length})</h3>
              <ul className="vocab-ref-list">
                {vocab.map((item, index) => {
                  const article = detectLeadingArticle(item.de);
                  const genderClass = article !== null ? ` gender-${article}` : "";
                  return (
                    <li
                      key={`${item.de}-${String(index)}`}
                      className={`vocab-ref-item${genderClass}`}
                    >
                      <span lang="de" className="vocab-ref-item__de">
                        <GermanWords text={item.de} />
                      </span>
                      <span className="vocab-ref-item__right">
                        <span className="vocab-ref-item__en">{item.en}</span>
                        <SpeakButton text={item.de} size="xs" />
                      </span>
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null}
        </div>
      </aside>
    </div>
  );
}
