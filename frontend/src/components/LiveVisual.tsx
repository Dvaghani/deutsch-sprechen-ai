import type { CSSProperties } from "react";

import type { ShowVisualAction } from "../domain/schemas";
import { HighlightedGerman } from "./HighlightedGerman";
import { SpeakButton } from "./SpeakButton";

export interface LiveVisualProps {
  readonly visual: ShowVisualAction;
}

function staggerStyle(index: number): CSSProperties {
  return { "--stagger-index": String(index) } as CSSProperties;
}

/**
 * A table or example list the tutor drew for this moment of the conversation. Rows and examples
 * reveal one after another; every German sentence can be played aloud.
 */
export function LiveVisual({ visual }: LiveVisualProps) {
  const kicker = visual.kind === "table" ? "Grammar pattern" : "In context";
  return (
    <figure className="live-visual" data-testid="live-visual" data-kind={visual.kind}>
      <figcaption className="live-visual__head">
        <span className="live-visual__kicker">{kicker}</span>
        <span className="live-visual__title">{visual.title}</span>
      </figcaption>
      {visual.kind === "table" ? (
        <VisualTable visual={visual} />
      ) : (
        <VisualExamples visual={visual} />
      )}
    </figure>
  );
}

function VisualTable({ visual }: LiveVisualProps) {
  const hasLabels = visual.rows.some((row) => row.label !== null && row.label !== "");
  return (
    <div className="live-visual__table-wrap">
      <table className="live-visual__table">
        <thead>
          <tr>
            {hasLabels ? <th scope="col" aria-label="Row" /> : null}
            {visual.columns.map((column) => (
              <th key={column} scope="col">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {visual.rows.map((row, rowIdx) => (
            <tr key={rowIdx} className="live-visual__reveal" style={staggerStyle(rowIdx)}>
              {hasLabels ? <th scope="row">{row.label ?? ""}</th> : null}
              {row.cells.map((cell, cellIdx) => (
                <td key={cellIdx} lang="de">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function VisualExamples({ visual }: LiveVisualProps) {
  return (
    <ol className="live-visual__examples">
      {visual.examples.map((example, idx) => (
        <li
          key={idx}
          className="live-visual__example live-visual__reveal"
          style={staggerStyle(idx)}
        >
          <div className="live-visual__example-copy">
            <p className="live-visual__example-de">
              <HighlightedGerman
                text={example.de}
                highlight={example.highlight !== null ? [example.highlight] : []}
              />
            </p>
            <p className="live-visual__example-en">{example.en}</p>
          </div>
          <SpeakButton
            text={example.de}
            size="sm"
            className="live-visual__play"
            label={`Play: ${example.de}`}
          />
        </li>
      ))}
    </ol>
  );
}
