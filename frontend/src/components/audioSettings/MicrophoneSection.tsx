import { Loader2, Mic, Square } from "lucide-react";
import { useState } from "react";

import type { ApiClient } from "../../api/client";
import { getPreferredInputDeviceId, setPreferredInputDeviceId } from "../../audio/devicePrefs";
import type { AudioDevices } from "../../hooks/useAudioDevices";
import { useMicTest } from "../../hooks/useMicTest";
import { DeviceSelect } from "./DeviceSelect";

export interface MicrophoneSectionProps {
  readonly apiClient: ApiClient;
  readonly devices: AudioDevices;
}

export function MicrophoneSection({ apiClient, devices }: MicrophoneSectionProps) {
  const [selected, setSelected] = useState(getPreferredInputDeviceId);
  const test = useMicTest(apiClient);
  const busy = test.mode !== "idle";
  const recording = test.mode === "recording";

  return (
    <section className="audio-section" aria-labelledby="audio-mic-title">
      <div className="audio-section__head">
        <h3 id="audio-mic-title">Microphone</h3>
      </div>
      <DeviceSelect
        label="Input device"
        devices={devices}
        kind="inputs"
        value={selected}
        onChange={(deviceId) => {
          setSelected(deviceId);
          setPreferredInputDeviceId(deviceId);
        }}
      />
      <div
        className="audio-meter"
        role="meter"
        aria-label="Microphone level"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(test.level * 100)}
      >
        <div
          className="audio-meter__bar"
          style={{ width: `${String(Math.round(test.level * 100))}%` }}
        />
      </div>
      <div className="audio-section__actions">
        <button
          type="button"
          className="btn btn--secondary btn--xs"
          disabled={busy}
          onClick={() => {
            void test.start("playback");
          }}
        >
          <Mic size={13} aria-hidden="true" /> Record 3 s and play back
        </button>
        {recording && test.kind === "transcribe" ? (
          <button type="button" className="btn btn--secondary btn--xs" onClick={test.stop}>
            <Square size={12} fill="currentColor" aria-hidden="true" /> Stop
          </button>
        ) : (
          <button
            type="button"
            className="btn btn--secondary btn--xs"
            disabled={busy}
            onClick={() => {
              void test.start("transcribe");
            }}
          >
            Transcribe test
          </button>
        )}
        {test.mode === "starting" || test.mode === "working" ? (
          <span className="audio-section__status" role="status">
            <Loader2 size={13} className="icon-spin" aria-hidden="true" />
            {test.mode === "starting" ? "Starting…" : "Working…"}
          </span>
        ) : null}
        {recording ? (
          <span className="audio-section__status" role="status">
            {test.kind === "playback" ? "Recording…" : "Listening… speak, then pause"}
          </span>
        ) : null}
      </div>
      {test.error !== null ? (
        <p className="audio-section__error" role="alert">
          {test.error}
        </p>
      ) : null}
      {test.result !== null ? (
        <p className="audio-section__result" data-testid="stt-test-result">
          <q>{test.result.text.length > 0 ? test.result.text : "(nothing heard)"}</q>
          <span>
            {test.result.backend} · {test.result.latency_s.toFixed(1)} s
          </span>
        </p>
      ) : null}
    </section>
  );
}
