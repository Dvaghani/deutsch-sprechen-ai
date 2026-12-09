import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, type ApiClient } from "../api/client";
import { getSpeechCaptureStarter, SpeechCaptureError } from "../audio/speechCapture";
import { encodeWav16kMono } from "../audio/wavEncoder";
import { useAudioPlayback } from "../contexts/audioPlayback";
import type { SttResponse } from "../domain/schemas";

export const MIC_TEST_RECORD_MS = 3_000;
export const MIC_TEST_CLIP_ID = "settings:mic-test";

export type MicTestMode = "idle" | "starting" | "recording" | "working";
export type MicTestKind = "playback" | "transcribe";

export interface MicTest {
  readonly mode: MicTestMode;
  readonly kind: MicTestKind | null;
  readonly level: number;
  readonly error: string | null;
  readonly result: SttResponse | null;
  readonly start: (kind: MicTestKind) => Promise<void>;
  /** Finish a recording early (the "Transcribe test" waits for a pause otherwise). */
  readonly stop: () => void;
}

/**
 * Records one clip from the chosen microphone for the settings dialog. The clip is either played
 * back locally (never uploaded) or sent once to POST /api/stt to show the transcript.
 */
export function useMicTest(apiClient: ApiClient): MicTest {
  const { playClip, stopAll } = useAudioPlayback();
  const [mode, setMode] = useState<MicTestMode>("idle");
  const [kind, setKind] = useState<MicTestKind | null>(null);
  const [level, setLevel] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SttResponse | null>(null);
  const finishRef = useRef<(() => void) | null>(null);
  const cancelRef = useRef<(() => void) | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      cancelRef.current?.();
    };
  }, []);

  const start = useCallback(
    async (nextKind: MicTestKind) => {
      stopAll();
      setError(null);
      setResult(null);
      setKind(nextKind);
      setMode("starting");
      let resolveSamples: (samples: Float32Array | null) => void = () => undefined;
      const samplesPromise = new Promise<Float32Array | null>((resolve) => {
        resolveSamples = resolve;
      });
      let timer: number | null = null;
      try {
        const session = await getSpeechCaptureStarter()({
          onLevel: (value) => {
            if (mountedRef.current) {
              setLevel(value);
            }
          },
          onAutoEnd: (audio) => {
            resolveSamples(audio);
          },
          onError: (captureError) => {
            setError(captureError.message);
            resolveSamples(null);
          },
        });
        finishRef.current = () => {
          void session.stopAndSubmit().then(resolveSamples);
        };
        cancelRef.current = () => {
          void session.cancel();
          resolveSamples(null);
        };
        setMode("recording");
        if (nextKind === "playback") {
          timer = window.setTimeout(() => {
            finishRef.current?.();
          }, MIC_TEST_RECORD_MS);
        }
        const samples = await samplesPromise;
        if (!mountedRef.current) {
          return;
        }
        setLevel(0);
        setMode("working");
        if (samples === null || samples.length === 0) {
          setError(
            (current) => current ?? "Nothing was recorded. Check the microphone and try again.",
          );
          return;
        }
        const wav = encodeWav16kMono(samples);
        if (nextKind === "playback") {
          await playClip({
            id: MIC_TEST_CLIP_ID,
            cacheKey: `${MIC_TEST_CLIP_ID}:${String(Date.now())}`,
            fetcher: () => Promise.resolve(wav),
          });
        } else {
          setResult(await apiClient.transcribeSpeech(wav));
        }
      } catch (caught) {
        if (mountedRef.current) {
          setError(describeError(caught));
        }
      } finally {
        if (timer !== null) {
          window.clearTimeout(timer);
        }
        finishRef.current = null;
        cancelRef.current = null;
        if (mountedRef.current) {
          setLevel(0);
          setMode("idle");
        }
      }
    },
    [apiClient, playClip, stopAll],
  );

  const stop = useCallback(() => {
    finishRef.current?.();
  }, []);

  return { mode, kind, level, error, result, start, stop };
}

function describeError(caught: unknown): string {
  if (caught instanceof SpeechCaptureError) {
    return caught.message;
  }
  if (caught instanceof ApiError) {
    return caught.message;
  }
  return "The test could not run. Try again.";
}
