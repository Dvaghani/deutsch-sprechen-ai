import type {
  ConjugationKey,
  ConjugationTableBlock as ConjugationTableBlockData,
  Tense,
} from "../../domain/schemas";
import { GermanWords } from "../GermanWords";

export interface ConjugationTableBlockProps {
  readonly block: ConjugationTableBlockData;
  readonly active?: boolean;
}

const PRONOUN_ORDER: readonly { readonly key: ConjugationKey; readonly label: string }[] = [
  { key: "ich", label: "ich" },
  { key: "du", label: "du" },
  { key: "er_sie_es", label: "er / sie / es" },
  { key: "wir", label: "wir" },
  { key: "ihr", label: "ihr" },
  { key: "sie_Sie", label: "sie / Sie" },
];

const TENSE_LABELS: Readonly<Record<Tense, string>> = {
  present: "Present",
  perfect: "Perfect",
  praeteritum: "Präteritum",
};

export function ConjugationTableBlock({ block, active = false }: ConjugationTableBlockProps) {
  const highlightedKeys = new Set<ConjugationKey>(block.highlight);

  return (
    <section
      className={`block block-conjugation${active ? " block--active" : ""}`}
      data-block-type="conjugation_table"
      data-active={active ? "true" : "false"}
      aria-label={`Conjugation of ${block.verb}`}
    >
      <div className="block-conjugation__header">
        <div>
          <h4 className="block__heading" lang="de">
            <GermanWords text={block.verb} />
          </h4>
          <p className="block-conjugation__en">{block.en}</p>
        </div>
        <span className="pill">{TENSE_LABELS[block.tense]}</span>
      </div>

      <table className="grammar-table grammar-table--conjugation">
        <thead>
          <tr>
            <th scope="col">Pronoun</th>
            <th scope="col">Form</th>
          </tr>
        </thead>
        <tbody>
          {PRONOUN_ORDER.map(({ key, label }) => {
            const isHighlighted = highlightedKeys.has(key);
            return (
              <tr
                key={key}
                className={isHighlighted ? "grammar-table__row--highlighted" : undefined}
                data-highlighted={isHighlighted ? "true" : "false"}
              >
                <th scope="row" lang="de">
                  <GermanWords text={label} />
                </th>
                <td lang="de">
                  <GermanWords text={block.forms[key]} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      {block.irregular_note_en !== null ? (
        <p className="block__caption">{block.irregular_note_en}</p>
      ) : null}
    </section>
  );
}
