import { Loader2, Mic, Square } from "lucide-react";
import { useRef } from "react";

import type { SpeechCaptureState } from "../hooks/useSpeechCapture";

export interface MicButtonProps {
  readonly capture: SpeechCaptureState;
  readonly disabled?: boolean;
  readonly size?: "sm" | "md" | "lg";
  readonly idleLabel?: string;
  readonly listeningLabel?: string;
  readonly showStatusText?: boolean;
  readonly className?: string;
}

const HOLD_TO_TALK_THRESHOLD_MS = 350;

/**
 * Microphone button supporting both:
 * - Click to start (Silero VAD auto-ends after ~1.2 s silence) and click again to stop early
 * - Hold-to-talk (hold > 350 ms and release to finish immediately)
 * Displays a soft animated level meter while listening and "Thinking…" during transcription.
 */
export function MicButton({
  capture,
  disabled = false,
  size = "md",
  idleLabel = "Speak",
  listeningLabel = "Stop listening",
  showStatusText = false,
  className = "",
}: MicButtonProps) {
  const pointerDownAtRef = useRef<number | null>(null);
  const startedOnDownRef = useRef(false);

  const isListening = capture.status === "listening";
  const isStarting = capture.status === "starting";
  const isThinking = capture.status === "thinking";
  const isBusy = isStarting || isThinking;
  const effectiveDisabled = disabled || isBusy;

  const ariaLabel = isListening
    ? listeningLabel
    : isThinking
      ? "Transcribing speech…"
      : isStarting
        ? "Starting microphone…"
        : idleLabel;

  const handlePointerDown = () => {
    if (effectiveDisabled) {
      return;
    }
    if (capture.status === "idle") {
      pointerDownAtRef.current = Date.now();
      startedOnDownRef.current = true;
      void capture.start();
    } else {
      pointerDownAtRef.current = null;
      startedOnDownRef.current = false;
    }
  };

  const handlePointerUp = () => {
    if (pointerDownAtRef.current === null) {
      return;
    }
    const heldMs = Date.now() - pointerDownAtRef.current;
    pointerDownAtRef.current = null;
    // If held intentionally (> 350 ms), act as push-to-talk and submit on release.
    if (heldMs >= HOLD_TO_TALK_THRESHOLD_MS && capture.status === "listening") {
      void capture.stopAndSubmit();
    }
  };

  const handleClick = () => {
    if (effectiveDisabled) {
      return;
    }
    // If pointerDown just started this listening session on a quick click, don't immediately stop.
    if (startedOnDownRef.current) {
      startedOnDownRef.current = false;
      return;
    }
    if (capture.status === "idle") {
      void capture.start();
    } else {
      void capture.stopAndSubmit();
    }
  };

  const iconSize = size === "lg" ? 22 : size === "sm" ? 16 : 18;
  // Four level bars subtly modulated around the live RMS level.
  const barMultipliers = [0.55, 1.0, 0.8, 0.45];

  return (
    <button
      type="button"
      className={`mic-btn mic-btn--${size}${isListening ? " mic-btn--listening" : ""}${isThinking || isStarting ? " mic-btn--busy" : ""}${className ? ` ${className}` : ""}`}
      disabled={effectiveDisabled}
      aria-label={ariaLabel}
      aria-pressed={isListening}
      data-speech-status={capture.status}
      title={
        isListening
          ? "Listening — pause when done, or click to finish now"
          : "Click to speak (or hold to talk)"
      }
      onPointerDown={handlePointerDown}
      onPointerUp={handlePointerUp}
      onClick={handleClick}
    >
      {isThinking || isStarting ? (
        <Loader2 className="mic-btn__spinner" size={iconSize} aria-hidden="true" />
      ) : isListening ? (
        <>
          <span className="mic-meter" aria-hidden="true">
            {barMultipliers.map((mult, idx) => {
              const heightPct = Math.round(24 + Math.min(1, capture.level * mult) * 76);
              return (
                <span
                  key={idx}
                  className="mic-meter__bar"
                  style={{ height: `${String(heightPct)}%` }}
                />
              );
            })}
          </span>
          <Square size={size === "lg" ? 14 : 12} fill="currentColor" aria-hidden="true" />
        </>
      ) : (
        <Mic size={iconSize} aria-hidden="true" />
      )}

      {showStatusText ? (
        <span className="mic-btn__text">
          {isThinking
            ? "Thinking…"
            : isStarting
              ? "Starting…"
              : isListening
                ? "Listening…"
                : idleLabel}
        </span>
      ) : null}
    </button>
  );
}
