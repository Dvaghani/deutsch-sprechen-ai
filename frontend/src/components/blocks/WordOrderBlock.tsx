import type { CSSProperties } from "react";

import type { WordOrderBlock as WordOrderBlockData, WordRole } from "../../domain/schemas";
import { GermanWords } from "../GermanWords";

export interface WordOrderBlockProps {
  readonly block: WordOrderBlockData;
  readonly active?: boolean;
}

const ROLE_LABELS: Readonly<Record<WordRole, string>> = {
  subject: "Subject",
  verb: "Verb",
  verb_part: "Verb part",
  object: "Object",
  time: "Time",
  place: "Place",
  manner: "Manner",
  question_word: "Question",
  conjunction: "Conjunction",
  negation: "Negation",
  other: "Other",
};

export function WordOrderBlock({ block, active = false }: WordOrderBlockProps) {
  return (
    <figure
      className={`block block-word-order${active ? " block--active" : ""}`}
      data-block-type="word_order"
      data-active={active ? "true" : "false"}
    >
      <ol className="word-order__slots" aria-label="Sentence word order slots">
        {block.tokens.map((token, index) => {
          const slotNumber = index + 1;
          const isHighlighted = block.highlight_position === slotNumber;
          const style = { "--slot-index": index } as CSSProperties;
          return (
            <li
              key={`${token.text}-${String(slotNumber)}`}
              className={`word-slot role-${token.role}${isHighlighted ? " word-slot--highlighted" : ""}`}
              style={style}
              data-highlighted={isHighlighted ? "true" : "false"}
            >
              <span className="word-slot__position" aria-label={`Position ${String(slotNumber)}`}>
                {slotNumber}
              </span>
              <span lang="de" className="word-slot__text">
                <GermanWords text={token.text} />
              </span>
              <span className="word-slot__role">{ROLE_LABELS[token.role]}</span>
            </li>
          );
        })}
      </ol>
      {block.caption_en !== null ? (
        <figcaption className="block__caption">{block.caption_en}</figcaption>
      ) : null}
    </figure>
  );
}
