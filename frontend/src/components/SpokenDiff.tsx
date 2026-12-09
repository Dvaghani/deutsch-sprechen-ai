import { diffSpokenWords } from "../domain/text";

export interface SpokenDiffProps {
  readonly heard: string;
  readonly expected: string;
}

/**
 * Renders a spoken transcript ("I heard: …") with words that differ from the expected answer
 * gently highlighted so learners can see whether it was a slip or an STT mishearing.
 */
export function SpokenDiff({ heard, expected }: SpokenDiffProps) {
  const spans = diffSpokenWords(heard, expected);
  return (
    <span lang="de" className="spoken-diff">
      {spans.map((span, idx) =>
        span.differs ? (
          <mark key={idx} className="spoken-diff__mismatch">
            {span.text}
          </mark>
        ) : (
          <span key={idx}>{span.text}</span>
        ),
      )}
    </span>
  );
}
