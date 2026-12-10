import { createContext, useContext } from "react";

import type { AudioPlayOutcome, AudioPlayRequest } from "../audio/audioController";
import { sayVoiceKey, type SayVoice } from "../domain/dialogueVoices";

export interface AudioPlaybackContextValue {
  /** True when mounted inside AudioPlaybackProvider (enables shared global controller). */
  readonly hasProvider: boolean;
  /** Logical identifier of the currently playing audio clip, or null if idle. */
  readonly activeId: string | null;
  /** Logical identifier currently fetching audio from the server, or null. */
  readonly loadingId: string | null;
  /** True whenever any audio clip is actively playing or fetching. */
  readonly isAnyActive: boolean;
  /** Monotonic counter bumped whenever a server audio fetch succeeds (cache miss). */
  readonly usageVersion: number;
  /** Play any audio clip exclusively through the single global controller. */
  readonly playClip: (request: AudioPlayRequest) => Promise<AudioPlayOutcome>;
  /** Play a German sentence/word via GET /api/say?lang=de&text=... (replaces current sound, toggles off if same). */
  readonly playGerman: (text: string, voice?: SayVoice) => Promise<void>;
  /**
   * Play German lines one after the other, each in its own voice, through the same controller
   * (so Stop, Escape and any other clip stop it). ``ownerId(index)`` is the id the controller
   * reports while line ``index`` is loading or playing. ``onComplete`` is called once when the
   * last line's clip ends naturally (never when stopped or superseded).
   */
  readonly playGermanSequence: (
    lines: readonly SequenceLine[],
    ownerId: (index: number) => string,
    onComplete?: () => void,
  ) => Promise<void>;
  /**
   * Play mixed-language speech markup via POST /api/speech (e.g. tutor reply).
   * Returns true if playback started or was intentionally stopped/superseded, false on error.
   */
  readonly playSpeechMarkup: (ownerId: string, markup: string) => Promise<boolean>;
  /** Stop whatever audio is currently playing or fetching. */
  readonly stopAll: () => void;
  /** True when the browser can pick the output device (HTMLMediaElement.setSinkId). */
  readonly supportsOutputSelection: boolean;
  /** Send this and all later clips to the output device ("" = system default); saved locally. */
  readonly setOutputDevice: (deviceId: string) => Promise<void>;
  /** Drop one fetched clip by its cache key and revoke its object URL. */
  readonly forgetClip: (cacheKey: string) => void;
  /** Drop every fetched clip, e.g. after the voice changed. Stops playback. */
  readonly clearAudioCache: () => void;
}

export interface SequenceLine {
  readonly text: string;
  readonly voice?: SayVoice;
}

export function normalizeSayText(text: string): string {
  return text.trim().replace(/\s+/g, " ");
}

export function germanAudioId(text: string, voice?: SayVoice): string {
  return `say:de:${sayVoiceKey(voice)}${normalizeSayText(text)}`;
}

const NOOP_CONTEXT: AudioPlaybackContextValue = {
  hasProvider: false,
  activeId: null,
  loadingId: null,
  isAnyActive: false,
  usageVersion: 0,
  playClip: () => Promise.resolve("aborted"),
  playGerman: () => Promise.resolve(),
  playGermanSequence: () => Promise.resolve(),
  playSpeechMarkup: () => Promise.resolve(false),
  stopAll: () => undefined,
  supportsOutputSelection: false,
  setOutputDevice: () => Promise.resolve(),
  forgetClip: () => undefined,
  clearAudioCache: () => undefined,
};

export const AudioPlaybackContext = createContext<AudioPlaybackContextValue>(NOOP_CONTEXT);

export function useAudioPlayback(): AudioPlaybackContextValue {
  return useContext(AudioPlaybackContext);
}
