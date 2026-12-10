import { Loader2, Square, Volume2 } from "lucide-react";
import type { ReactNode } from "react";

import type { SayVoice } from "../domain/dialogueVoices";
import { germanAudioId, normalizeSayText, useAudioPlayback } from "../contexts/audioPlayback";

export interface SpeakButtonProps {
  /** German sentence or word to pronounce via GET /api/say?lang=de&text=... */
  readonly text: string;
  /** Override accessible label (defaults to "Play: <text>"). */
  readonly label?: string;
  readonly className?: string;
  /** A dialogue speaker's voice; omitted for the narrator's. */
  readonly voice?: SayVoice;
  readonly size?: "xs" | "sm" | "md";
  readonly children?: ReactNode;
}

const ICON_SIZES: Readonly<Record<"xs" | "sm" | "md", number>> = {
  xs: 14,
  sm: 16,
  md: 17,
};

/**
 * Accessible speaker button that plays German text through the single global audio controller
 * and session object-URL cache. Replaces any currently playing audio (or toggles off if active).
 */
export function SpeakButton({
  text,
  label,
  className = "",
  voice,
  size = "sm",
  children,
}: SpeakButtonProps) {
  const audio = useAudioPlayback();
  const normalized = normalizeSayText(text);
  const id = germanAudioId(normalized, voice);
  const isPlaying = audio.activeId === id;
  const isLoading = audio.loadingId === id;
  const accessibleLabel = label ?? `Play: ${normalized}`;
  const iconSize = ICON_SIZES[size];

  return (
    <button
      type="button"
      className={`speak-btn speak-btn--${size}${isPlaying ? " speak-btn--playing" : ""}${isLoading ? " speak-btn--loading" : ""}${className ? ` ${className}` : ""}`}
      aria-label={accessibleLabel}
      aria-pressed={isPlaying}
      data-playing={isPlaying ? "true" : "false"}
      data-loading={isLoading ? "true" : "false"}
      title={isPlaying ? "Stop audio" : accessibleLabel}
      onClick={(event) => {
        event.stopPropagation();
        void audio.playGerman(normalized, voice);
      }}
    >
      <span className="speak-btn__icon" aria-hidden="true">
        {isLoading ? (
          <Loader2 size={iconSize} className="icon-spin" />
        ) : isPlaying ? (
          <Square size={Math.max(11, iconSize - 3)} fill="currentColor" />
        ) : (
          <Volume2 size={iconSize} />
        )}
      </span>
      {children !== undefined ? <span className="speak-btn__label">{children}</span> : null}
    </button>
  );
}
