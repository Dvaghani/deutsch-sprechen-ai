import { pictureUrl } from "../../api/client";
import type { NounCardBlock as NounCardBlockData } from "../../domain/schemas";

export interface NounCardBlockProps {
  readonly block: NounCardBlockData;
  readonly active?: boolean;
}

export function NounCardBlock({ block, active = false }: NounCardBlockProps) {
  return (
    <article
      className={`block block-noun-card gender-${block.article}${active ? " block--active" : ""}`}
      data-block-type="noun_card"
      data-active={active ? "true" : "false"}
      aria-label={`Noun card: ${block.article} ${block.noun}`}
    >
      {block.picture !== null ? (
        <div className="block-noun-card__media">
          <img
            src={pictureUrl(block.picture)}
            alt={block.en}
            width="64"
            height="64"
            loading="lazy"
          />
        </div>
      ) : null}

      <div className="block-noun-card__body">
        <div className="block-noun-card__head">
          <span className={`gender-badge gender-${block.article}`}>{block.article}</span>
          <span lang="de" className="block-noun-card__noun">
            {block.noun}
          </span>
        </div>
        <p className="block-noun-card__en">{block.en}</p>
        <p className="block-noun-card__plural">
          {block.plural !== null ? (
            <>
              Plural: <span lang="de">die {block.plural}</span>
            </>
          ) : (
            "No plural form"
          )}
        </p>
      </div>

      <button
        type="button"
        className="btn btn--icon-subtle"
        disabled
        aria-label={`Listen to ${block.article} ${block.noun} (audio coming later)`}
        title="Word audio comes in a later phase"
      >
        <span aria-hidden="true">🔊</span>
      </button>
    </article>
  );
}
