import { useState } from "react";

import { useLexicon } from "../../contexts/lexicon";
import type { SeparableVerbBlock as SeparableVerbBlockData } from "../../domain/schemas";
import { HighlightedGerman } from "../HighlightedGerman";
import { SpeakButton } from "../SpeakButton";

export interface SeparableVerbBlockProps {
  readonly block: SeparableVerbBlockData;
  readonly active?: boolean;
}

export function SeparableVerbBlock({ block, active = false }: SeparableVerbBlockProps) {
  const lexicon = useLexicon();
  const [splitManually, setSplitManually] = useState(true);
  const isSplit = active || splitManually;
  const stem = block.infinitive.slice(block.prefix.length);

  return (
    <section
      className={`block block-separable-verb${active ? " block--active" : ""}${isSplit ? " block-separable-verb--split" : ""}`}
      data-block-type="separable_verb"
      data-active={active ? "true" : "false"}
      aria-label={`Separable verb: ${block.infinitive}`}
    >
      <div className="block-separable-verb__top">
        <div
          className="separable-verb__infinitive de-word"
          lang="de"
          role="button"
          tabIndex={0}
          onClick={(event) => {
            event.stopPropagation();
            lexicon.openWord(block.infinitive, event.currentTarget);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              event.stopPropagation();
              lexicon.openWord(block.infinitive, event.currentTarget);
            }
          }}
        >
          <span className="separable-verb__prefix">{block.prefix}</span>
          <span className="separable-verb__join" aria-hidden="true">
            {isSplit ? " · " : ""}
          </span>
          <span className="separable-verb__stem">{stem}</span>
        </div>

        <button
          type="button"
          className="btn btn--chip"
          onClick={() => {
            setSplitManually((prev) => !prev);
          }}
        >
          {isSplit ? "Join verb" : "Split verb"}
        </button>
      </div>

      <div className="separable-verb__sentence-row">
        <p className="separable-verb__sentence">
          <HighlightedGerman text={block.sentence} highlight={[block.prefix]} />
        </p>
        <SpeakButton text={block.sentence} size="xs" />
      </div>
      <p className="block__caption">
        The prefix <strong lang="de">{block.prefix}</strong> moves to the end of the clause.
      </p>
    </section>
  );
}
