import { parseSpeechMarkup, SpeechMarkupError } from "../domain/speechMarkup";

export interface SpeechCaptionProps {
  readonly markup: string;
  readonly className?: string;
}

/**
 * Renders narration speech markup (`{de:...}`) as accessible captions:
 * markup braces are stripped and German segments are styled distinctly with `lang="de"`.
 */
export function SpeechCaption({ markup, className }: SpeechCaptionProps) {
  let segments;
  try {
    segments = parseSpeechMarkup(markup);
  } catch (error) {
    if (error instanceof SpeechMarkupError) {
      return <span className={className}>{markup}</span>;
    }
    throw error;
  }

  return (
    <span className={className}>
      {segments.map((segment, index) => (
        <span key={index}>
          {index > 0 ? " " : null}
          {segment.language === "de" ? (
            <span lang="de" className="speech-caption__de">
              {segment.text}
            </span>
          ) : (
            <span className="speech-caption__en">{segment.text}</span>
          )}
        </span>
      ))}
    </span>
  );
}
