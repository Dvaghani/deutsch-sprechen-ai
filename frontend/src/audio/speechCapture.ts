/**
 * Browser speech capture powered by Silero VAD (@ricky0123/vad-web) + onnxruntime-web.
 *
 * All model and WASM assets are served locally from `/vad/` (never from a CDN at runtime).
 * Captures 16 kHz mono Float32 audio, detects end-of-turn after ~1.2 s of silence, enforces
 * a hard 15 s maximum utterance, and also supports manual stop / push-to-talk.
 */

import { getPreferredInputDeviceId } from "./devicePrefs";
import { computeRmsLevel, concatAudioChunks, STT_SAMPLE_RATE } from "./wavEncoder";

export const VAD_ASSET_BASE_PATH = "/vad/";
export const VAD_REDEMPTION_MS = 1_200; // ~1.2 s end-of-turn silence for learners pausing mid-sentence
export const MAX_UTTERANCE_MS = 15_000;
const MAX_UTTERANCE_SAMPLES = Math.round((MAX_UTTERANCE_MS / 1000) * STT_SAMPLE_RATE);
const MIN_MANUAL_SAMPLES = Math.round(0.15 * STT_SAMPLE_RATE); // 150 ms minimum for manual stop

export type SpeechCaptureErrorKind = "permission_denied" | "not_found" | "unsupported" | "failed";

export class SpeechCaptureError extends Error {
  readonly kind: SpeechCaptureErrorKind;

  constructor(kind: SpeechCaptureErrorKind, message: string, cause?: unknown) {
    super(message, { cause });
    this.name = "SpeechCaptureError";
    this.kind = kind;
  }
}

export interface SpeechCaptureSession {
  /** Manually finish listening and return the captured 16 kHz mono samples (push-to-talk / click-to-stop). */
  stopAndSubmit: () => Promise<Float32Array | null>;
  /** Cancel capture immediately and release the microphone without submitting. */
  cancel: () => Promise<void>;
}

export interface SpeechCaptureCallbacks {
  readonly onLevel: (level: number) => void;
  readonly onAutoEnd: (audio: Float32Array) => void;
  readonly onError: (error: SpeechCaptureError) => void;
}

export type SpeechCaptureStarter = (
  callbacks: SpeechCaptureCallbacks,
) => Promise<SpeechCaptureSession>;

let micPermissionGranted = false;

export function hasMicPermissionGranted(): boolean {
  return micPermissionGranted;
}

export function setMicPermissionGrantedForTests(granted: boolean): void {
  micPermissionGranted = granted;
}

/**
 * Passive check (never prompts the user) to see if microphone permission was already granted
 * earlier in this browser.
 */
export async function checkExistingMicPermission(): Promise<boolean> {
  if (micPermissionGranted) {
    return true;
  }
  if (
    typeof navigator === "undefined" ||
    !("permissions" in navigator) ||
    typeof navigator.permissions.query !== "function"
  ) {
    return false;
  }
  try {
    const status = await navigator.permissions.query({
      name: "microphone",
    });
    if (status.state === "granted") {
      micPermissionGranted = true;
      return true;
    }
  } catch {
    // Some browsers (e.g. Safari/Firefox) reject querying "microphone" via Permissions API.
  }
  return false;
}

function classifyCaptureError(error: unknown): SpeechCaptureError {
  if (error instanceof SpeechCaptureError) {
    return error;
  }
  if (error instanceof DOMException || error instanceof Error) {
    const name = error.name;
    if (
      name === "NotAllowedError" ||
      name === "PermissionDeniedError" ||
      name === "SecurityError"
    ) {
      return new SpeechCaptureError(
        "permission_denied",
        "Microphone access was denied. Allow mic permission in your browser to speak, or keep typing below.",
        error,
      );
    }
    if (name === "NotFoundError" || name === "DevicesNotFoundError") {
      return new SpeechCaptureError(
        "not_found",
        "No microphone was found on this device. You can keep typing below.",
        error,
      );
    }
  }
  return new SpeechCaptureError(
    "failed",
    "Could not start the microphone. You can try again or type instead.",
    error,
  );
}

/** Microphone constraints; `deviceId` ("" = system default) is a preference, not a requirement. */
export function buildAudioConstraints(deviceId: string): MediaTrackConstraints {
  return {
    channelCount: 1,
    echoCancellation: true,
    autoGainControl: true,
    noiseSuppression: true,
    ...(deviceId !== "" ? { deviceId: { ideal: deviceId } } : {}),
  };
}

/**
 * Default browser capture starter using Silero VAD (`@ricky0123/vad-web`) served from `/vad/`.
 */
export const startSileroVadCapture: SpeechCaptureStarter = async (
  callbacks: SpeechCaptureCallbacks,
): Promise<SpeechCaptureSession> => {
  if (
    typeof navigator === "undefined" ||
    !("mediaDevices" in navigator) ||
    typeof navigator.mediaDevices.getUserMedia !== "function"
  ) {
    throw new SpeechCaptureError(
      "unsupported",
      "This browser does not support microphone capture. You can keep typing below.",
    );
  }

  // Request mic permission explicitly ONLY when starting capture.
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: buildAudioConstraints(getPreferredInputDeviceId()),
    });
  } catch (error) {
    throw classifyCaptureError(error);
  }

  micPermissionGranted = true;

  const collectedFrames: Float32Array[] = [];
  let totalCollectedSamples = 0;
  let finished = false;
  let maxTimer: number | null = null;
  let vadInstance: { start: () => Promise<void>; destroy: () => Promise<void> } | null = null;

  const releaseTracks = () => {
    for (const track of stream.getTracks()) {
      track.stop();
    }
  };

  const cleanup = async () => {
    if (maxTimer !== null) {
      window.clearTimeout(maxTimer);
      maxTimer = null;
    }
    const vad = vadInstance;
    vadInstance = null;
    if (vad !== null) {
      try {
        await vad.destroy();
      } catch {
        // Ignore teardown errors if AudioContext was already closed.
      }
    }
    releaseTracks();
  };

  const finishAuto = (audio: Float32Array) => {
    if (finished) {
      return;
    }
    finished = true;
    void cleanup();
    const trimmed =
      audio.length > MAX_UTTERANCE_SAMPLES ? audio.subarray(0, MAX_UTTERANCE_SAMPLES) : audio;
    callbacks.onAutoEnd(trimmed);
  };

  try {
    const { MicVAD } = await import("@ricky0123/vad-web");
    const vad = await MicVAD.new({
      model: "v5",
      baseAssetPath: VAD_ASSET_BASE_PATH,
      onnxWASMBasePath: VAD_ASSET_BASE_PATH,
      redemptionMs: VAD_REDEMPTION_MS,
      preSpeechPadMs: 300,
      minSpeechMs: 220,
      submitUserSpeechOnPause: false,
      startOnLoad: false,
      getStream: () => Promise.resolve(stream),
      pauseStream: () => {
        releaseTracks();
        return Promise.resolve();
      },
      resumeStream: () => Promise.resolve(stream),
      ortConfig: (ort) => {
        ort.env.logLevel = "error";
        ort.env.wasm.numThreads = 1;
      },
      onFrameProcessed: (_probs, frame) => {
        if (finished) {
          return;
        }
        callbacks.onLevel(computeRmsLevel(frame));
        if (totalCollectedSamples < MAX_UTTERANCE_SAMPLES) {
          collectedFrames.push(new Float32Array(frame));
          totalCollectedSamples += frame.length;
        }
      },
      onSpeechEnd: (audio) => {
        finishAuto(audio);
      },
    });
    vadInstance = vad;
    await vad.start();
  } catch (error) {
    finished = true;
    await cleanup();
    throw classifyCaptureError(error);
  }

  maxTimer = window.setTimeout(() => {
    if (finished) {
      return;
    }
    const combined = concatAudioChunks(collectedFrames, MAX_UTTERANCE_SAMPLES);
    if (combined.length >= MIN_MANUAL_SAMPLES) {
      finishAuto(combined);
    } else {
      finished = true;
      void cleanup();
      callbacks.onError(
        new SpeechCaptureError(
          "failed",
          "Didn't catch any speech in 15 seconds. Tap the mic to try again or type below.",
        ),
      );
    }
  }, MAX_UTTERANCE_MS);

  return {
    stopAndSubmit: async (): Promise<Float32Array | null> => {
      if (finished) {
        return null;
      }
      finished = true;
      await cleanup();
      const combined = concatAudioChunks(collectedFrames, MAX_UTTERANCE_SAMPLES);
      if (combined.length < MIN_MANUAL_SAMPLES) {
        return null;
      }
      return combined;
    },
    cancel: async (): Promise<void> => {
      if (finished) {
        return;
      }
      finished = true;
      await cleanup();
    },
  };
};

// Injectable override for unit tests (keeps production default strictly startSileroVadCapture).
let activeCaptureStarter: SpeechCaptureStarter = startSileroVadCapture;

export function getSpeechCaptureStarter(): SpeechCaptureStarter {
  return activeCaptureStarter;
}

export function setSpeechCaptureStarterForTests(starter: SpeechCaptureStarter | null): void {
  activeCaptureStarter = starter ?? startSileroVadCapture;
}
