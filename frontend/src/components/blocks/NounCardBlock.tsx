import { pictureUrl } from "../../api/client";
import type { NounCardBlock as NounCardBlockData } from "../../domain/schemas";
import { GermanWords } from "../GermanWords";
import { SpeakButton } from "../SpeakButton";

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
          <span lang="de" className={`gender-badge gender-${block.article}`}>
            <GermanWords text={block.article} />
          </span>
          <span lang="de" className="block-noun-card__noun">
            <GermanWords text={block.noun} />
          </span>
        </div>
        <p className="block-noun-card__en">{block.en}</p>
        <p className="block-noun-card__plural">
          {block.plural !== null ? (
            <>
              Plural:{" "}
              <span lang="de">
                <GermanWords text={`die ${block.plural}`} />
              </span>
            </>
          ) : (
            "No plural form"
          )}
        </p>
      </div>

      <SpeakButton text={`${block.article} ${block.noun}`} size="sm" />
    </article>
  );
}
