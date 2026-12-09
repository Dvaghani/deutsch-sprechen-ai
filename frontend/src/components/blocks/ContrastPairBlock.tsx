import { Check, X } from "lucide-react";

import type { ContrastPairBlock as ContrastPairBlockData } from "../../domain/schemas";
import { GermanWords } from "../GermanWords";
import { SpeakButton } from "../SpeakButton";

export interface ContrastPairBlockProps {
  readonly block: ContrastPairBlockData;
  readonly active?: boolean;
}

export function ContrastPairBlock({ block, active = false }: ContrastPairBlockProps) {
  return (
    <section
      className={`block block-contrast-pair${active ? " block--active" : ""}`}
      data-block-type="contrast_pair"
      data-active={active ? "true" : "false"}
      aria-label="Common mistake and correction"
    >
      <div className="contrast-pair__grid">
        <div className="contrast-card contrast-card--wrong">
          <div className="contrast-card__top">
            <div className="contrast-card__badge" aria-label="Not recommended">
              <X size={13} aria-hidden="true" />
              <span>Avoid</span>
            </div>
            <SpeakButton text={block.wrong.de} size="xs" />
          </div>
          <p lang="de" className="contrast-card__de">
            <GermanWords text={block.wrong.de} />
          </p>
          {block.wrong.en !== null ? <p className="contrast-card__en">{block.wrong.en}</p> : null}
        </div>

        <div className="contrast-card contrast-card--right">
          <div className="contrast-card__top">
            <div className="contrast-card__badge" aria-label="Correct form">
              <Check size={13} aria-hidden="true" />
              <span>Say this</span>
            </div>
            <SpeakButton text={block.right.de} size="xs" />
          </div>
          <p lang="de" className="contrast-card__de">
            <GermanWords text={block.right.de} />
          </p>
          <p className="contrast-card__en">{block.right.en}</p>
        </div>
      </div>

      <p className="block__caption">{block.note_en}</p>
    </section>
  );
}
