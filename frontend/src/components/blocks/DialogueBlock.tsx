import { pictureUrl } from "../../api/client";
import type { DialogueBlock as DialogueBlockData } from "../../domain/schemas";
import { HighlightedGerman } from "../HighlightedGerman";

export interface DialogueBlockProps {
  readonly block: DialogueBlockData;
  readonly active?: boolean;
}

export function DialogueBlock({ block, active = false }: DialogueBlockProps) {
  const firstSpeaker = block.lines[0]?.speaker;

  return (
    <section
      className={`block block-dialogue${active ? " block--active" : ""}`}
      data-block-type="dialogue"
      data-active={active ? "true" : "false"}
      aria-label={block.title_en ?? "Dialogue"}
    >
      {block.title_en !== null ? <h4 className="block__heading">{block.title_en}</h4> : null}
      <ol className="dialogue__list">
        {block.lines.map((line, index) => {
          const isSecondary = line.speaker !== firstSpeaker;
          return (
            <li
              key={`${line.speaker}-${String(index)}`}
              className={`dialogue-line${isSecondary ? " dialogue-line--secondary" : ""}`}
            >
              <div className="dialogue-line__avatar">
                {line.avatar !== null ? (
                  <img
                    src={pictureUrl(line.avatar)}
                    alt={line.speaker}
                    width="36"
                    height="36"
                    loading="lazy"
                  />
                ) : (
                  <span className="dialogue-line__initial" aria-hidden="true">
                    {line.speaker.slice(0, 1).toUpperCase()}
                  </span>
                )}
              </div>

              <div className="dialogue-line__bubble">
                <div className="dialogue-line__meta">
                  <span className="dialogue-line__speaker">{line.speaker}</span>
                  <button
                    type="button"
                    className="btn btn--icon-subtle"
                    disabled
                    aria-label={`Play line by ${line.speaker} (audio coming later)`}
                    title="Dialogue audio comes in a later phase"
                  >
                    <span aria-hidden="true">🔊</span>
                  </button>
                </div>
                <p className="dialogue-line__de">
                  <HighlightedGerman text={line.de} highlight={line.highlight} />
                </p>
                <p className="dialogue-line__en">{line.en}</p>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
