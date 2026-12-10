import { useCallback, useEffect, useRef } from "react";

import type { ApiClient } from "../api/client";
import { useAudioPlayback } from "../contexts/audioPlayback";

interface QueuedSentence {
  readonly id: string;
  readonly markup: string;
}

export interface SentenceSpeechQueue {
  /** Enqueue one validated sentence markup to be spoken sequentially via the global AudioController. */
  readonly enqueue: (turnId: string, sentenceIndex: number, markup: string) => void;
  /** Barge-in: immediately clear any queued sentences and stop active playback. */
  readonly clear: () => void;
  /** True while a sentence is playing or waiting in the queue. */
  readonly isBusy: () => boolean;
}

export interface SentenceSpeechQueueOptions {
  /** Called when the last queued sentence finished (or failed); never after `clear()`. */
  readonly onDrained?: () => void;
}

/**
 * Plays streamed tutor replies sentence by sentence through `/api/speech` and the single global
 * AudioController. Calling `clear()` (e.g. when starting the mic or sending a new learner turn)
 * increments a generation token, drops queued sentences, and stops the active clip immediately.
 */
export function useSentenceSpeechQueue(
  apiClient: ApiClient,
  options: SentenceSpeechQueueOptions = {},
): SentenceSpeechQueue {
  const { playClip, stopAll } = useAudioPlayback();
  const { onDrained } = options;
  const onDrainedRef = useRef(onDrained);

  useEffect(() => {
    onDrainedRef.current = onDrained;
  }, [onDrained]);

  const queueRef = useRef<QueuedSentence[]>([]);
  const playingRef = useRef(false);
  const generationRef = useRef(0);
  const playNextRef = useRef<((gen: number) => void) | null>(null);

  const playNext = useCallback(
    (gen: number) => {
      if (gen !== generationRef.current) {
        return;
      }
      const next = queueRef.current.shift();
      if (next === undefined) {
        playingRef.current = false;
        onDrainedRef.current?.();
        return;
      }
      playingRef.current = true;
      const trimmed = next.markup.trim();
      void playClip({
        id: next.id,
        cacheKey: `speech:${trimmed}`,
        fetcher: (signal) => apiClient.synthesizeSpeech(trimmed, signal),
        onEnded: () => {
          playNextRef.current?.(gen);
        },
        onError: () => {
          // Continue to next sentence so a transient error does not stall the queue.
          playNextRef.current?.(gen);
        },
      }).then((outcome) => {
        if (outcome === "aborted" || outcome === "stopped") {
          if (gen === generationRef.current) {
            playingRef.current = false;
          }
        }
      });
    },
    [apiClient, playClip],
  );

  useEffect(() => {
    playNextRef.current = playNext;
  }, [playNext]);

  const clear = useCallback(() => {
    generationRef.current += 1;
    queueRef.current = [];
    playingRef.current = false;
    stopAll();
  }, [stopAll]);

  const enqueue = useCallback(
    (turnId: string, sentenceIndex: number, markup: string) => {
      const trimmed = markup.trim();
      if (trimmed.length === 0) {
        return;
      }
      queueRef.current.push({
        id: `live:${turnId}:${String(sentenceIndex)}`,
        markup: trimmed,
      });
      if (!playingRef.current) {
        playNext(generationRef.current);
      }
    },
    [playNext],
  );

  useEffect(() => {
    return () => {
      generationRef.current += 1;
      queueRef.current = [];
      playingRef.current = false;
      stopAll();
    };
  }, [stopAll]);

  const isBusy = useCallback(() => playingRef.current || queueRef.current.length > 0, []);

  return { enqueue, clear, isBusy };
}
