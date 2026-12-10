import { Loader2, Square, Volume2 } from "lucide-react";
import { useId, useState } from "react";

import type { AudioChoicesUpdate, AudioSettings } from "../../domain/schemas";
import { PUBLIC_SETTINGS_LOCKED_NOTE } from "../../domain/publicSite";
import { useAudioPlayback } from "../../contexts/audioPlayback";

export const VOICE_TEST_ID = "settings:voice-test";
export const DEFAULT_VOICE_TEST_TEXT = "Hund is masculine. {de:Der Hund ist groß.}";

export interface VoiceSectionProps {
  readonly settings: AudioSettings;
  readonly busy: boolean;
  /** The public site: the server-saved voice choices cannot be changed. */
  readonly locked?: boolean;
  readonly onChange: (update: AudioChoicesUpdate) => void;
}

export function VoiceSection({ settings, busy, locked = false, onChange }: VoiceSectionProps) {
  const audio = useAudioPlayback();
  const textId = useId();
  const personaId = useId();
  const femaleId = useId();
  const maleId = useId();
  const dialogueLabelId = useId();
  const [text, setText] = useState(DEFAULT_VOICE_TEST_TEXT);
  const [failed, setFailed] = useState(false);
  const { current, options } = settings;
  const { tts } = options;
  const playing = audio.activeId === VOICE_TEST_ID;
  const loading = audio.loadingId === VOICE_TEST_ID;

  return (
    <section className="audio-section" aria-labelledby="audio-voice-title">
      <div className="audio-section__head">
        <h3 id="audio-voice-title">Voice</h3>
        <button
          type="button"
          className="btn btn--secondary btn--xs"
          disabled={busy || !tts.available || text.trim().length === 0}
          onClick={() => {
            setFailed(false);
            void audio.playSpeechMarkup(VOICE_TEST_ID, text).then((ok) => {
              setFailed(!ok);
            });
          }}
        >
          {loading ? (
            <Loader2 size={13} className="icon-spin" aria-hidden="true" />
          ) : playing ? (
            <Square size={12} fill="currentColor" aria-hidden="true" />
          ) : (
            <Volume2 size={13} aria-hidden="true" />
          )}
          {playing ? "Stop" : "Test"}
        </button>
      </div>
      <div className="audio-field">
        <label htmlFor={personaId}>Voice (English and German)</label>
        <select
          id={personaId}
          value={current.google_persona}
          disabled={busy || locked || !tts.available}
          onChange={(event) => {
            onChange({ google_persona: event.target.value });
          }}
        >
          {options.google_personas.map((persona) => (
            <option key={persona.value} value={persona.value}>
              {persona.label}
            </option>
          ))}
        </select>
        <p className="audio-section__note">
          {tts.label} <span className="audio-tag">Google · billed</span>
        </p>
        {locked ? (
          <p className="audio-choice__hint" role="status">
            {PUBLIC_SETTINGS_LOCKED_NOTE}
          </p>
        ) : null}
        {!tts.available && tts.reason !== null ? (
          <p className="audio-choice__hint" role="status">
            Spoken lessons are off: {tts.reason}. Lessons are shown as text.
          </p>
        ) : null}
      </div>
      <div className="audio-field">
        <span className="audio-field__label" id={dialogueLabelId}>
          Dialogue voices
        </span>
        <div className="audio-field__pair" role="group" aria-labelledby={dialogueLabelId}>
          <select
            id={femaleId}
            aria-label="Female speaker voice"
            value={current.female_persona}
            disabled={busy || locked}
            onChange={(event) => {
              onChange({ female_persona: event.target.value });
            }}
          >
            {options.female_personas.map((persona) => (
              <option key={persona.value} value={persona.value}>
                {persona.label} (female)
              </option>
            ))}
          </select>
          <select
            id={maleId}
            aria-label="Male speaker voice"
            value={current.male_persona}
            disabled={busy || locked}
            onChange={(event) => {
              onChange({ male_persona: event.target.value });
            }}
          >
            {options.male_personas.map((persona) => (
              <option key={persona.value} value={persona.value}>
                {persona.label} (male)
              </option>
            ))}
          </select>
        </div>
        <p className="audio-section__note">
          Women and men in a dialogue speak with these, never the voice above.
        </p>
      </div>
      <div className="audio-field">
        <label htmlFor={textId}>Test sentence</label>
        <input
          id={textId}
          type="text"
          value={text}
          maxLength={300}
          onChange={(event) => {
            setText(event.target.value);
          }}
        />
        <p className="audio-section__note">
          Put German in {"{de:…}"}. Only pressing Test speaks; Google voices are billed per use.
        </p>
      </div>
      {failed ? (
        <p className="audio-section__error" role="alert">
          Could not play this voice. Check the sentence and that the voice is available.
        </p>
      ) : null}
    </section>
  );
}
