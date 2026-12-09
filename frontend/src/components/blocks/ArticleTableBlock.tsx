import {
  ARTICLE_ROW_LABELS,
  ARTICLE_TABLE_DATA,
  CASE_LABELS,
  GENDER_LABELS,
} from "../../domain/grammar";
import type { ArticleTableBlock as ArticleTableBlockData, Gender } from "../../domain/schemas";
import { GermanWords } from "../GermanWords";

export interface ArticleTableBlockProps {
  readonly block: ArticleTableBlockData;
  readonly active?: boolean;
}

const GENDER_CLASS: Readonly<Record<Gender, string>> = {
  masculine: "gender-der",
  feminine: "gender-die",
  neuter: "gender-das",
  plural: "gender-plural",
};

export function ArticleTableBlock({ block, active = false }: ArticleTableBlockProps) {
  const currentCaseTable = ARTICLE_TABLE_DATA[block.case];
  const compareCaseTable =
    block.highlight_changes_from !== null ? ARTICLE_TABLE_DATA[block.highlight_changes_from] : null;

  return (
    <section
      className={`block block-article-table${active ? " block--active" : ""}`}
      data-block-type="article_table"
      data-active={active ? "true" : "false"}
      aria-label={`${CASE_LABELS[block.case]} article table`}
    >
      <div className="block-article-table__header">
        <h4 className="block__heading">{CASE_LABELS[block.case]}</h4>
        {block.highlight_changes_from !== null ? (
          <span className="block-article-table__legend">
            Changes from {CASE_LABELS[block.highlight_changes_from]} highlighted
          </span>
        ) : null}
      </div>

      <div className="table-scroll">
        <table className="grammar-table">
          <thead>
            <tr>
              <th scope="col">Form</th>
              {block.columns.map((gender) => (
                <th key={gender} scope="col" className={GENDER_CLASS[gender]}>
                  {GENDER_LABELS[gender]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.rows.map((row) => (
              <tr key={row}>
                <th scope="row">{ARTICLE_ROW_LABELS[row]}</th>
                {block.columns.map((gender) => {
                  const value = currentCaseTable[row][gender];
                  const previousValue = compareCaseTable?.[row][gender];
                  const changed = previousValue !== undefined && previousValue !== value;
                  return (
                    <td
                      key={gender}
                      lang="de"
                      className={`${GENDER_CLASS[gender]}${changed ? " grammar-table__cell--changed" : ""}`}
                      data-changed={changed ? "true" : "false"}
                    >
                      <span className="grammar-table__value">
                        <GermanWords text={value} />
                      </span>
                      {changed ? (
                        <span className="grammar-table__prev" aria-label={`was ${previousValue}`}>
                          <GermanWords text={previousValue} /> →
                        </span>
                      ) : null}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
