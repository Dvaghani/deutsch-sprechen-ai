import { useState } from "react";

import {
  effectiveTutorModel,
  readStoredTutorModel,
  writeStoredTutorModel,
} from "../../domain/tutorModel";
import type { AudioSettings } from "../../domain/schemas";

/** The tutor's language model; stays in this browser and is sent when a lesson starts. */
export function TutorModelSection({ settings }: { readonly settings: AudioSettings }) {
  const { options, default: serverDefault } = settings.llm;
  const [stored, setStored] = useState(readStoredTutorModel);
  if (options.length === 0) {
    return null;
  }
  const selected = effectiveTutorModel(stored, options, serverDefault);
  return (
    <section className="audio-section" aria-labelledby="audio-llm-title">
      <div className="audio-section__head">
        <h3 id="audio-llm-title">Tutor model</h3>
      </div>
      <fieldset className="audio-choice">
        <legend className="audio-choice__legend">Language model for the tutor</legend>
        {options.map((option) => {
          const id = `llm-${option.value}`;
          return (
            <div key={option.value} className="audio-choice__item">
              <input
                id={id}
                type="radio"
                name="llm-model"
                value={option.value}
                checked={selected === option.value}
                onChange={() => {
                  writeStoredTutorModel(option.value);
                  setStored(option.value);
                }}
              />
              <label htmlFor={id}>
                <span>{option.label}</span>
                {option.value === serverDefault ? <span className="audio-tag">Default</span> : null}
              </label>
            </div>
          );
        })}
      </fieldset>
      <p className="audio-section__note">Applies to the next live lesson you start.</p>
    </section>
  );
}
