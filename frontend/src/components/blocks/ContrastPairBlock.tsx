import type { ContrastPairBlock as ContrastPairBlockData } from "../../domain/schemas";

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
          <div className="contrast-card__badge" aria-label="Not recommended">
            <span aria-hidden="true">✗</span> Avoid
          </div>
          <p lang="de" className="contrast-card__de">
            {block.wrong.de}
          </p>
          {block.wrong.en !== null ? <p className="contrast-card__en">{block.wrong.en}</p> : null}
        </div>

        <div className="contrast-card contrast-card--right">
          <div className="contrast-card__badge" aria-label="Correct form">
            <span aria-hidden="true">✓</span> Say this
          </div>
          <p lang="de" className="contrast-card__de">
            {block.right.de}
          </p>
          <p className="contrast-card__en">{block.right.en}</p>
        </div>
      </div>

      <p className="block__caption">{block.note_en}</p>
    </section>
  );
}
