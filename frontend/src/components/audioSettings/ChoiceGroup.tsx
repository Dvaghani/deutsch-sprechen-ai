import { Loader2 } from "lucide-react";

import type { AudioOption } from "../../domain/schemas";

export interface ChoiceGroupProps {
  readonly name: string;
  readonly legend: string;
  readonly options: readonly AudioOption[];
  readonly value: string;
  readonly disabled?: boolean;
  /** The option whose model is loading right now. */
  readonly loadingValue?: string | null;
  readonly onChange: (value: string) => void;
}

/** A small radio group; unavailable options stay visible, disabled, with the reason beneath. */
export function ChoiceGroup({
  name,
  legend,
  options,
  value,
  disabled = false,
  loadingValue = null,
  onChange,
}: ChoiceGroupProps) {
  return (
    <fieldset className="audio-choice" disabled={disabled}>
      <legend className="audio-choice__legend">{legend}</legend>
      {options.map((option) => {
        const id = `${name}-${option.value}`;
        return (
          <div key={option.value} className="audio-choice__item">
            <input
              id={id}
              type="radio"
              name={name}
              value={option.value}
              checked={value === option.value}
              disabled={!option.available}
              onChange={() => {
                onChange(option.value);
              }}
            />
            <label htmlFor={id}>
              <span>{option.label}</span>
              {option.billed ? <span className="audio-tag">Google · billed</span> : null}
              {loadingValue === option.value ? (
                <span className="audio-choice__loading" role="status">
                  <Loader2 size={13} className="icon-spin" aria-hidden="true" /> Loading model…
                </span>
              ) : null}
            </label>
            {!option.available && option.reason !== null ? (
              <p className="audio-choice__hint">{option.reason}</p>
            ) : null}
          </div>
        );
      })}
    </fieldset>
  );
}
