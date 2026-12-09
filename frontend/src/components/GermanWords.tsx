import { Fragment } from "react";

import { useLexicon } from "../contexts/lexicon";
import { splitClickableTokens } from "../domain/text";

export interface GermanWordsProps {
  readonly text: string;
  /** Optional extra CSS class applied to each clickable word span. */
  readonly wordClassName?: string;
}

/**
 * Renders German text with every word token clickable and keyboard-accessible to open the
 * LEO-style learner dictionary popup. Clicks and Enter/Space stop propagation so parent actions
 * (like selecting a multiple-choice answer) are never triggered accidentally.
 */
export function GermanWords({ text, wordClassName }: GermanWordsProps) {
  const lexicon = useLexicon();
  const chunks = splitClickableTokens(text);

  return (
    <>
      {chunks.map((chunk, index) => {
        if (!chunk.isWord || chunk.key === null) {
          return <Fragment key={index}>{chunk.text}</Fragment>;
        }
        return (
          <span
            key={index}
            role="button"
            tabIndex={0}
            className={`de-word${wordClassName !== undefined ? ` ${wordClassName}` : ""}`}
            data-de-word={chunk.key}
            onClick={(event) => {
              event.stopPropagation();
              lexicon.openWord(chunk.text, event.currentTarget);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                event.stopPropagation();
                lexicon.openWord(chunk.text, event.currentTarget);
              }
            }}
          >
            {chunk.text}
          </span>
        );
      })}
    </>
  );
}
