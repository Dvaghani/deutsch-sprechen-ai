import { parseSpeechMarkup, SpeechMarkupError } from "../domain/speechMarkup";
import { GermanWords } from "./GermanWords";
import { SpeakButton } from "./SpeakButton";

export interface SpeechCaptionProps {
  readonly markup: string;
  readonly className?: string;
  /** When true (e.g. tutor replies), place a small 🔊 replay button after each German segment. */
  readonly showGermanSpeakButtons?: boolean;
}

/**
 * Renders narration and tutor speech markup (`{de:...}`) as accessible captions:
 * markup braces are stripped, English segments remain plain text, and German segments are styled
 * distinctly with clickable dictionary words and optional inline 🔊 replay buttons.
 */
export function SpeechCaption({
  markup,
  className,
  showGermanSpeakButtons = false,
}: SpeechCaptionProps) {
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
            <>
              <span lang="de" className="speech-caption__de">
                <GermanWords text={segment.text} />
              </span>
              {showGermanSpeakButtons ? (
                <SpeakButton text={segment.text} size="xs" className="speech-caption__speak" />
              ) : null}
            </>
          ) : (
            <span className="speech-caption__en">{segment.text}</span>
          )}
        </span>
      ))}
    </span>
  );
}
