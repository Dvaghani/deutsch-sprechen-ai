import type { AudioChoicesUpdate, AudioSettings } from "../../domain/schemas";
import { ChoiceGroup } from "./ChoiceGroup";

export interface RecognitionSectionProps {
  readonly settings: AudioSettings;
  readonly busy: boolean;
  /** The engine being loaded right now, if any. */
  readonly switching: string | null;
  readonly onChange: (update: AudioChoicesUpdate) => void;
}

export function RecognitionSection({
  settings,
  busy,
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
        disabled={busy}
        loadingValue={switching ?? settings.stt_switching}
        onChange={(value) => {
          onChange({ stt: value as AudioChoicesUpdate["stt"] });
        }}
      />
      <p className="audio-section__note">The Transcribe test above uses this engine.</p>
    </section>
  );
}
