import { Volume2 } from "lucide-react";
import { useState } from "react";

import { encodeWav16kMono } from "../../audio/wavEncoder";
import { getPreferredOutputDeviceId } from "../../audio/devicePrefs";
import { useAudioPlayback } from "../../contexts/audioPlayback";
import type { AudioDevices } from "../../hooks/useAudioDevices";
import { DeviceSelect } from "./DeviceSelect";

const TONE_ID = "settings:output-tone";
const TONE_RATE = 16_000;
const TONE_SECONDS = 0.7;
const TONE_HZ = 440;
const TONE_VOLUME = 0.25;

/** A short sine tone made in the browser, so testing the speakers costs nothing. */
function makeToneBlob(): Blob {
  const count = Math.round(TONE_RATE * TONE_SECONDS);
  const samples = new Float32Array(count);
  const fade = Math.round(TONE_RATE * 0.05);
  for (let i = 0; i < count; i += 1) {
    const edge = Math.min(1, i / fade, (count - i) / fade);
    samples[i] = TONE_VOLUME * edge * Math.sin((2 * Math.PI * TONE_HZ * i) / TONE_RATE);
  }
  return encodeWav16kMono(samples, TONE_RATE);
}

export function OutputSection({ devices }: { readonly devices: AudioDevices }) {
  const audio = useAudioPlayback();
  const [selected, setSelected] = useState(getPreferredOutputDeviceId);

  return (
    <section className="audio-section" aria-labelledby="audio-output-title">
      <div className="audio-section__head">
        <h3 id="audio-output-title">Output device</h3>
        <button
          type="button"
          className="btn btn--secondary btn--xs"
          onClick={() => {
            void audio.playClip({
              id: TONE_ID,
              cacheKey: TONE_ID,
              fetcher: () => Promise.resolve(makeToneBlob()),
              toggleIfActive: true,
            });
          }}
        >
          <Volume2 size={13} aria-hidden="true" /> Test
        </button>
      </div>
      {audio.supportsOutputSelection ? (
        <DeviceSelect
          label="Speakers or headphones"
          devices={devices}
          kind="outputs"
          value={selected}
          onChange={(deviceId) => {
            setSelected(deviceId);
            void audio.setOutputDevice(deviceId);
          }}
        />
      ) : (
        <p className="audio-section__note">Your browser uses the system output device.</p>
      )}
    </section>
  );
}
