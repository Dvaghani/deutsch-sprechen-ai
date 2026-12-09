import { useCallback, useEffect, useState } from "react";

export interface AudioDevice {
  readonly deviceId: string;
  readonly label: string;
}

export interface AudioDevices {
  readonly inputs: readonly AudioDevice[];
  readonly outputs: readonly AudioDevice[];
  /** False until the browser has been given microphone permission (labels are empty before). */
  readonly hasLabels: boolean;
  readonly askForLabels: () => Promise<void>;
}

function toDevices(all: readonly MediaDeviceInfo[], kind: MediaDeviceKind): AudioDevice[] {
  return all
    .filter((device) => device.kind === kind && device.deviceId !== "")
    .map((device, index) => ({
      deviceId: device.deviceId,
      label: device.label !== "" ? device.label : `Device ${String(index + 1)}`,
    }));
}

async function listDevices(): Promise<MediaDeviceInfo[]> {
  if (typeof navigator === "undefined" || !("mediaDevices" in navigator)) {
    return [];
  }
  try {
    return await navigator.mediaDevices.enumerateDevices();
  } catch {
    return [];
  }
}

/** Lists audio inputs and outputs and keeps the list current when a headset is plugged in. */
export function useAudioDevices(): AudioDevices {
  const [all, setAll] = useState<readonly MediaDeviceInfo[]>([]);

  useEffect(() => {
    let cancelled = false;
    const update = () => {
      void listDevices().then((devices) => {
        if (!cancelled) {
          setAll(devices);
        }
      });
    };
    update();
    if (typeof navigator === "undefined" || !("mediaDevices" in navigator)) {
      return undefined;
    }
    navigator.mediaDevices.addEventListener("devicechange", update);
    return () => {
      cancelled = true;
      navigator.mediaDevices.removeEventListener("devicechange", update);
    };
  }, []);

  const askForLabels = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      for (const track of stream.getTracks()) {
        track.stop();
      }
    } catch {
      // Denied: the list stays unlabelled and the button stays available.
    }
    setAll(await listDevices());
  }, []);

  return {
    inputs: toDevices(all, "audioinput"),
    outputs: toDevices(all, "audiooutput"),
    hasLabels: all.some(
      (device) =>
        (device.kind === "audioinput" || device.kind === "audiooutput") && device.label !== "",
    ),
    askForLabels,
  };
}
