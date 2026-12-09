import type { SyntheticEvent } from "react";

export interface AnswerInputBarProps {
  readonly id: string;
  readonly value: string;
  readonly onChange: (value: string) => void;
  readonly onSubmit: () => void;
  readonly placeholder?: string;
  readonly submitLabel?: string;
  readonly inputLabel?: string;
  readonly disabled?: boolean;
  readonly submitting?: boolean;
}

/**
 * Side-by-side microphone button (disabled until Phase 7) and text input.
 * Ensures everything the learner can speak can also be typed.
 */
export function AnswerInputBar({
  id,
  value,
  onChange,
  onSubmit,
  placeholder = "Type your answer in German…",
  submitLabel = "Check",
  inputLabel = "Your German answer",
  disabled = false,
  submitting = false,
}: AnswerInputBarProps) {
  const handleSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (disabled || submitting || value.trim().length === 0) {
      return;
    }
    onSubmit();
  };

  return (
    <form className="answer-input-bar" onSubmit={handleSubmit}>
      <button
        type="button"
        className="btn btn--mic"
        disabled
        aria-label="Speak answer (coming in a later phase)"
        title="Speaking comes in a later phase — type your answer beside this button"
      >
        <svg
          className="btn__icon"
          viewBox="0 0 24 24"
          width="18"
          height="18"
          aria-hidden="true"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <rect x="9" y="2" width="6" height="12" rx="3" />
          <path d="M5 10a7 7 0 0 0 14 0" />
          <line x1="12" y1="17" x2="12" y2="21" />
          <line x1="8" y1="21" x2="16" y2="21" />
        </svg>
        <span className="sr-only">Microphone (speaking comes later)</span>
      </button>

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
          onChange(event.target.value);
        }}
        placeholder={placeholder}
        disabled={disabled || submitting}
      />

      <button
        type="submit"
        className="btn btn--primary"
        disabled={disabled || submitting || value.trim().length === 0}
      >
        {submitting ? "Checking…" : submitLabel}
      </button>
    </form>
  );
}
