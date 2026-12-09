import { useId } from "react";

import type { AudioDevices } from "../../hooks/useAudioDevices";

export interface DeviceSelectProps {
  readonly label: string;
  readonly devices: AudioDevices;
  readonly kind: "inputs" | "outputs";
  readonly value: string;
  readonly onChange: (deviceId: string) => void;
}

/** Device picker. Browsers hide device names until microphone permission is granted. */
export function DeviceSelect({ label, devices, kind, value, onChange }: DeviceSelectProps) {
  const id = useId();
  if (!devices.hasLabels) {
    return (
      <button
        type="button"
        className="btn btn--ghost btn--compact"
        onClick={() => {
          void devices.askForLabels();
        }}
      >
        Allow microphone to see device names
      </button>
    );
  }
  const list = devices[kind];
  const known = value === "" || list.some((device) => device.deviceId === value);
  return (
    <div className="audio-field">
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        value={known ? value : ""}
        onChange={(event) => {
          onChange(event.target.value);
        }}
      >
        <option value="">System default</option>
        {list.map((device) => (
          <option key={device.deviceId} value={device.deviceId}>
            {device.label}
          </option>
        ))}
      </select>
    </div>
  );
}
