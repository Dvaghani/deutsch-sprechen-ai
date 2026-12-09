import type { SyntheticEvent } from "react";

import type { ApiClient } from "../api/client";
import { useSpeechCapture } from "../hooks/useSpeechCapture";
import { MicButton } from "./MicButton";

export interface AnswerInputBarProps {
  readonly id: string;
  readonly value: string;
  readonly onChange: (value: string) => void;
  readonly onSubmit: (overrideValue?: string, fromVoice?: boolean) => void;
  readonly apiClient: ApiClient;
  readonly placeholder?: string;
  readonly submitLabel?: string;
  readonly inputLabel?: string;
  readonly disabled?: boolean;
  readonly submitting?: boolean;
  readonly autoSubmitVoice?: boolean;
}

/**
 * Side-by-side working microphone button (Silero VAD + push-to-talk) and text input.
 * Everything the learner can speak, they can also type.
 */
export function AnswerInputBar({
  id,
  value,
  onChange,
  onSubmit,
  apiClient,
  placeholder = "Speak or type in German…",
  submitLabel = "Check",
  inputLabel = "Your German answer",
  disabled = false,
  submitting = false,
  autoSubmitVoice = true,
}: AnswerInputBarProps) {
  const capture = useSpeechCapture({
    apiClient,
    onTranscript: (transcript) => {
      onChange(transcript);
      if (autoSubmitVoice) {
        onSubmit(transcript, true);
      }
    },
  });

  const handleSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (disabled || submitting || value.trim().length === 0) {
      return;
    }
    capture.cancel();
    onSubmit(value, false);
  };

  const isBusyVoice = capture.status === "listening" || capture.status === "thinking";

  return (
    <div className="answer-input-wrap">
      <form className="answer-input-bar" onSubmit={handleSubmit}>
        <MicButton
          capture={capture}
          disabled={disabled || submitting}
          size="md"
          idleLabel="Speak answer"
          listeningLabel="Stop listening"
        />

        <label htmlFor={id} className="sr-only">
          {inputLabel}
        </label>
        <input
          id={id}
          type="text"
          className="answer-input-bar__input"
          lang="de"
          autoComplete="off"
          spellCheck={false}
          value={value}
          onChange={(event) => {
            if (capture.error !== null) {
              capture.clearError();
            }
            onChange(event.target.value);
          }}
          placeholder={
            capture.status === "listening"
              ? "Listening…"
              : capture.status === "thinking"
                ? "Thinking…"
                : placeholder
          }
          disabled={disabled || submitting}
        />

        <button
          type="submit"
          className="btn btn--primary"
          disabled={disabled || submitting || isBusyVoice || value.trim().length === 0}
        >
          {submitting ? "Checking…" : submitLabel}
        </button>
      </form>

      {capture.status === "listening" || capture.status === "thinking" ? (
        <p className="mic-status-line" role="status" aria-live="polite">
          {capture.status === "listening"
            ? "Listening — pause when finished, or tap the mic to stop."
            : "Thinking…"}
        </p>
      ) : null}

      {capture.error !== null ? (
        <p className="mic-error" role="status">
          {capture.error}
        </p>
      ) : null}
    </div>
  );
}
