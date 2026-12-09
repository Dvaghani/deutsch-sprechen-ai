import { splitHighlightedText } from "../domain/text";
import { GermanWords } from "./GermanWords";

export interface HighlightedGermanProps {
  readonly text: string;
  readonly highlight?: readonly string[];
  readonly className?: string;
}

export function HighlightedGerman({ text, highlight = [], className }: HighlightedGermanProps) {
  const spans = splitHighlightedText(text, highlight);
  return (
    <span lang="de" className={className}>
      {spans.map((span, index) =>
        span.highlighted ? (
          <mark key={index} className="de-highlight">
            <GermanWords text={span.text} />
          </mark>
        ) : (
          <span key={index}>
            <GermanWords text={span.text} />
          </span>
        ),
      )}
    </span>
  );
}
