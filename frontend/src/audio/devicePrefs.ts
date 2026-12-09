/**
 * The browser-only audio device choices. Device ids differ per browser and machine, so they are
 * kept in localStorage and never sent to the backend. An empty id means "system default".
 */

const INPUT_KEY = "german-tutor.audio.input-device";
const OUTPUT_KEY = "german-tutor.audio.output-device";

function read(key: string): string {
  try {
    return window.localStorage.getItem(key) ?? "";
  } catch {
    return ""; // storage blocked or unavailable: behave as "system default"
  }
}

function write(key: string, value: string): void {
  try {
    if (value === "") {
      window.localStorage.removeItem(key);
    } else {
      window.localStorage.setItem(key, value);
    }
  } catch {
    // Not persisted; the choice still applies for this page load.
  }
}

export function getPreferredInputDeviceId(): string {
  return read(INPUT_KEY);
}

export function setPreferredInputDeviceId(deviceId: string): void {
  write(INPUT_KEY, deviceId);
}

export function getPreferredOutputDeviceId(): string {
  return read(OUTPUT_KEY);
}

export function setPreferredOutputDeviceId(deviceId: string): void {
  write(OUTPUT_KEY, deviceId);
}
