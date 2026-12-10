import type { AudioChoicesUpdate, AudioSettings } from "../../domain/schemas";
import { PUBLIC_SETTINGS_LOCKED_NOTE } from "../../domain/publicSite";
import { ChoiceGroup } from "./ChoiceGroup";

export interface RecognitionSectionProps {
  readonly settings: AudioSettings;
  readonly busy: boolean;
  /** The public site: the server-saved recognition engine cannot be changed. */
  readonly locked?: boolean;
  /** The engine being loaded right now, if any. */
  readonly switching: string | null;
  readonly onChange: (update: AudioChoicesUpdate) => void;
}

export function RecognitionSection({
  settings,
  busy,
  locked = false,
  switching,
  onChange,
}: RecognitionSectionProps) {
  return (
    <section className="audio-section" aria-labelledby="audio-stt-title">
      <div className="audio-section__head">
        <h3 id="audio-stt-title">Speech recognition</h3>
      </div>
      <ChoiceGroup
        name="stt"
        legend="Recognition engine"
        options={settings.options.stt}
        value={settings.current.stt}
        disabled={busy || locked}
        loadingValue={switching ?? settings.stt_switching}
        onChange={(value) => {
          onChange({ stt: value as AudioChoicesUpdate["stt"] });
        }}
      />
      {locked ? (
        <p className="audio-choice__hint" role="status">
          {PUBLIC_SETTINGS_LOCKED_NOTE}
        </p>
      ) : null}
      <p className="audio-section__note">The Transcribe test above uses this engine.</p>
    </section>
  );
}
