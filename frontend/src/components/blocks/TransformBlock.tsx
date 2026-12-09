import { useState } from "react";

import { computeSentenceDiff } from "../../domain/grammar";
import type { TransformBlock as TransformBlockData } from "../../domain/schemas";

export interface TransformBlockProps {
  readonly block: TransformBlockData;
  readonly active?: boolean;
}

export function TransformBlock({ block, active = false }: TransformBlockProps) {
  const [showBeforeOnly, setShowBeforeOnly] = useState(false);
  const { beforeParts, afterParts } = computeSentenceDiff(block.before, block.after);

  return (
    <section
      className={`block block-transform${active ? " block--active" : ""}${showBeforeOnly ? " block-transform--before-focus" : ""}`}
      data-block-type="transform"
      data-active={active ? "true" : "false"}
      aria-label={block.label_en ?? "Sentence transformation"}
    >
      <div className="block-transform__header">
        {block.label_en !== null ? <h4 className="block__heading">{block.label_en}</h4> : <span />}
        <button
          type="button"
          className="btn btn--chip"
          onClick={() => {
            setShowBeforeOnly((prev) => !prev);
          }}
        >
          {showBeforeOnly ? "Show change" : "Compare before"}
        </button>
      </div>

      <div className="block-transform__rows">
        <div className="transform-row transform-row--before">
          <span className="transform-row__tag">Before</span>
          <p lang="de" className="transform-row__sentence">
            {beforeParts.map((part, index) => (
              <span key={index}>
                {index > 0 ? " " : null}
                <span className={part.kind === "removed" ? "diff-removed" : "diff-same"}>
                  {part.text}
                </span>
              </span>
            ))}
          </p>
        </div>

        <div className="block-transform__arrow" aria-hidden="true">
          ↓
        </div>

        <div className="transform-row transform-row--after">
          <span className="transform-row__tag">After</span>
          <p lang="de" className="transform-row__sentence">
            {afterParts.map((part, index) => (
              <span key={index}>
                {index > 0 ? " " : null}
                <span className={part.kind === "added" ? "diff-added" : "diff-same"}>
                  {part.text}
                </span>
              </span>
            ))}
          </p>
        </div>
      </div>
    </section>
  );
}
