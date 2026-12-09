import { pictureUrl } from "../../api/client";
import { detectLeadingArticle } from "../../domain/grammar";
import type { VocabGridBlock as VocabGridBlockData } from "../../domain/schemas";
import { GermanWords } from "../GermanWords";
import { SpeakButton } from "../SpeakButton";

export interface VocabGridBlockProps {
  readonly block: VocabGridBlockData;
  readonly active?: boolean;
}

export function VocabGridBlock({ block, active = false }: VocabGridBlockProps) {
  return (
    <section
      className={`block block-vocab-grid${active ? " block--active" : ""}`}
      data-block-type="vocab_grid"
      data-active={active ? "true" : "false"}
      aria-label={block.title_en ?? "Vocabulary grid"}
    >
      {block.title_en !== null ? <h4 className="block__heading">{block.title_en}</h4> : null}
      <ul className="block-vocab-grid__list">
        {block.items.map((item, index) => {
          const article = detectLeadingArticle(item.de);
          const genderClass = article !== null ? ` gender-${article}` : "";
          return (
            <li key={`${item.de}-${String(index)}`} className={`vocab-card${genderClass}`}>
              <SpeakButton text={item.de} size="xs" className="vocab-card__speak" />
              {item.picture !== null ? (
                <img
                  className="vocab-card__img"
                  src={pictureUrl(item.picture)}
                  alt={item.en}
                  width="48"
                  height="48"
                  loading="lazy"
                />
              ) : null}
              <span lang="de" className="vocab-card__de">
                <GermanWords text={item.de} />
              </span>
              <span className="vocab-card__en">{item.en}</span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
