import { useState } from "react";

import type { SeparableVerbBlock as SeparableVerbBlockData } from "../../domain/schemas";
import { HighlightedGerman } from "../HighlightedGerman";

export interface SeparableVerbBlockProps {
  readonly block: SeparableVerbBlockData;
  readonly active?: boolean;
}

export function SeparableVerbBlock({ block, active = false }: SeparableVerbBlockProps) {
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
        <div className="separable-verb__infinitive" lang="de">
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

      <p className="separable-verb__sentence">
        <HighlightedGerman text={block.sentence} highlight={[block.prefix]} />
      </p>
      <p className="block__caption">
        The prefix <strong lang="de">{block.prefix}</strong> moves to the end of the clause.
      </p>
    </section>
  );
}
