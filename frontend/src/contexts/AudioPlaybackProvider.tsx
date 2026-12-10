import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import type { ApiClient } from "../api/client";
import {
  AudioController,
  supportsOutputDeviceSelection,
  type AudioPlayOutcome,
  type AudioPlayRequest,
} from "../audio/audioController";
import type { SayVoice } from "../domain/dialogueVoices";
import { getPreferredOutputDeviceId, setPreferredOutputDeviceId } from "../audio/devicePrefs";
import {
  AudioPlaybackContext,
  germanAudioId,
  normalizeSayText,
  type AudioPlaybackContextValue,
  type SequenceLine,
} from "./audioPlayback";

export interface AudioPlaybackProviderProps {
  readonly apiClient: ApiClient;
  readonly children: ReactNode;
}

/**
 * Provides the single global AudioController to the entire application:
 * - Only one audio element or audio fetch can exist at a time.
 * - Pressing Escape anywhere in the app immediately stops all audio.
 * - Unmounting revokes cached object URLs and silences playback.
 */
export function AudioPlaybackProvider({ apiClient, children }: AudioPlaybackProviderProps) {
  const [controller] = useState<AudioController>(() => new AudioController());

  const snapshot = useSyncExternalStore(controller.subscribe, controller.getSnapshot);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && controller.getSnapshot().isAnyActive) {
        controller.stop();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [controller]);

  useEffect(() => {
    if (supportsOutputDeviceSelection()) {
      void controller.setOutputDevice(getPreferredOutputDeviceId());
    }
  }, [controller]);

  useEffect(() => {
    return () => {
      controller.dispose();
    };
  }, [controller]);

  const stopAll = useCallback(() => {
    controller.stop();
  }, [controller]);

  const setOutputDevice = useCallback(
    async (deviceId: string): Promise<void> => {
      setPreferredOutputDeviceId(deviceId);
      await controller.setOutputDevice(deviceId);
    },
    [controller],
  );

  const clearAudioCache = useCallback(() => {
    controller.clearCache();
  }, [controller]);

  const forgetClip = useCallback(
    (cacheKey: string) => {
      controller.forget(cacheKey);
    },
    [controller],
  );

  const playClip = useCallback(
    (request: AudioPlayRequest): Promise<AudioPlayOutcome> => {
      return controller.play(request);
    },
    [controller],
  );

  const playGerman = useCallback(
    async (text: string, voice?: SayVoice): Promise<void> => {
      const normalized = normalizeSayText(text);
      if (normalized.length === 0) {
        return;
      }
      const id = germanAudioId(normalized, voice);
      await controller.play({
        id,
        cacheKey: id,
        fetcher: (signal) => apiClient.fetchSayAudio("de", normalized, signal, voice),
        fallbackDirectUrl: apiClient.sayAudioUrl("de", normalized, voice),
        toggleIfActive: true,
      });
    },
    [apiClient, controller],
  );

  const playGermanSequence = useCallback(
    async (
      lines: readonly SequenceLine[],
      ownerId: (index: number) => string,
      onComplete?: () => void,
    ): Promise<void> => {
      // Each clip starts the next when it ends; stop() never calls onEnded, so it ends the chain.
      const playFrom = async (index: number): Promise<void> => {
        const line = lines[index];
        if (line === undefined) {
          // Only reached from the last clip's natural end, never after stop().
          if (index > 0) {
            onComplete?.();
          }
          return;
        }
        const normalized = normalizeSayText(line.text);
        if (normalized.length === 0) {
          return;
        }
        await controller.play({
          id: ownerId(index),
          cacheKey: germanAudioId(normalized, line.voice),
          fetcher: (signal) => apiClient.fetchSayAudio("de", normalized, signal, line.voice),
          fallbackDirectUrl: apiClient.sayAudioUrl("de", normalized, line.voice),
          onEnded: () => {
            void playFrom(index + 1);
          },
        });
      };
      await playFrom(0);
    },
    [apiClient, controller],
  );

  const playSpeechMarkup = useCallback(
    async (ownerId: string, markup: string): Promise<boolean> => {
      const trimmed = markup.trim();
      if (trimmed.length === 0) {
        return false;
      }
      const outcome = await controller.play({
        id: ownerId,
        cacheKey: `speech:${trimmed}`,
        fetcher: (signal) => apiClient.synthesizeSpeech(trimmed, signal),
        toggleIfActive: true,
      });
      return outcome !== "error";
    },
    [apiClient, controller],
  );

  const value = useMemo<AudioPlaybackContextValue>(
    () => ({
      hasProvider: true,
      activeId: snapshot.activeId,
      loadingId: snapshot.loadingId,
      isAnyActive: snapshot.isAnyActive,
      usageVersion: snapshot.usageVersion,
      playClip,
      playGerman,
      playGermanSequence,
      playSpeechMarkup,
      stopAll,
      supportsOutputSelection: supportsOutputDeviceSelection(),
      setOutputDevice,
      forgetClip,
      clearAudioCache,
    }),
    [
      snapshot.activeId,
      snapshot.loadingId,
      snapshot.isAnyActive,
      snapshot.usageVersion,
      playClip,
      playGerman,
      playGermanSequence,
      playSpeechMarkup,
      stopAll,
      setOutputDevice,
      forgetClip,
      clearAudioCache,
    ],
  );

  return <AudioPlaybackContext.Provider value={value}>{children}</AudioPlaybackContext.Provider>;
}
