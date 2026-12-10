import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, type ApiClient } from "../api/client";
import {
  getSpeechCaptureStarter,
  SpeechCaptureError,
  type SpeechCaptureSession,
} from "../audio/speechCapture";
import { encodeWav16kMono } from "../audio/wavEncoder";
import { useAudioPlayback } from "../contexts/audioPlayback";

export type SpeechCaptureStatus = "idle" | "starting" | "listening" | "thinking";

export interface UseSpeechCaptureOptions {
  readonly apiClient: ApiClient;
  /** Receives the cleaned transcript from POST /api/stt; unused when `onAudio` is set. */
  readonly onTranscript?: (text: string) => void;
  /**
   * When set, the encoded 16 kHz mono WAV goes to this callback instead of POST /api/stt
   * (the caller uploads it itself and shows its own thinking state); status returns to "idle".
   */
  readonly onAudio?: (wav: Blob) => void;
  readonly onListeningStart?: () => void;
}

export interface SpeechCaptureState {
  readonly status: SpeechCaptureStatus;
  readonly level: number;
  readonly error: string | null;
  readonly start: () => Promise<void>;
  readonly stopAndSubmit: () => Promise<void>;
  readonly cancel: () => void;
  readonly clearError: () => void;
}

/**
 * Manages microphone recording (Silero VAD + push-to-talk), stops all playing audio on mic start,
 * encodes 16 kHz mono WAV, and either hands it to `onAudio` or uploads it to POST /api/stt and
 * delivers the raw transcript.
 */
export function useSpeechCapture({
  apiClient,
  onTranscript,
  onAudio,
  onListeningStart,
}: UseSpeechCaptureOptions): SpeechCaptureState {
  const { stopAll } = useAudioPlayback();

  const [status, setStatus] = useState<SpeechCaptureStatus>("idle");
  const [level, setLevel] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const sessionRef = useRef<SpeechCaptureSession | null>(null);
  const uploadAbortRef = useRef<AbortController | null>(null);
  const runIdRef = useRef(0);
  const mountedRef = useRef(true);
  const onTranscriptRef = useRef(onTranscript);
  const onAudioRef = useRef(onAudio);
  const onListeningStartRef = useRef(onListeningStart);

  useEffect(() => {
    onTranscriptRef.current = onTranscript;
  }, [onTranscript]);

  useEffect(() => {
    onAudioRef.current = onAudio;
  }, [onAudio]);

  useEffect(() => {
    onListeningStartRef.current = onListeningStart;
  }, [onListeningStart]);

  const teardownSession = useCallback(() => {
    const session = sessionRef.current;
    sessionRef.current = null;
    if (session !== null) {
      void session.cancel();
    }
    uploadAbortRef.current?.abort();
    uploadAbortRef.current = null;
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      runIdRef.current += 1;
      teardownSession();
    };
  }, [teardownSession]);

  const submitSamples = useCallback(
    async (samples: Float32Array, runId: number) => {
      const isCurrent = () => mountedRef.current && runIdRef.current === runId;
      if (!isCurrent()) {
        return;
      }
      setStatus("thinking");
      setLevel(0);
      setError(null);

      const controller = new AbortController();
      uploadAbortRef.current = controller;

      try {
        const wavBlob = encodeWav16kMono(samples);
        const handOff = onAudioRef.current;
        if (handOff !== undefined) {
          uploadAbortRef.current = null;
          setStatus("idle");
          handOff(wavBlob);
          return;
        }
        const result = await apiClient.transcribeSpeech(wavBlob, controller.signal);
        if (!isCurrent()) {
          return;
        }
        uploadAbortRef.current = null;
        setStatus("idle");

        const cleaned = result.text.trim();
        if (cleaned.length === 0) {
          setError("Didn't catch any words. Try speaking a little louder, or type below.");
          return;
        }
        onTranscriptRef.current?.(cleaned);
      } catch (err) {
        if (!isCurrent()) {
          return;
        }
        uploadAbortRef.current = null;
        setStatus("idle");
        if (err instanceof ApiError && err.status === 503) {
          setError("Speech recognition is unavailable right now — you can type instead.");
        } else if (err instanceof ApiError) {
          setError(err.message);
        } else {
          setError("Could not transcribe speech right now — you can type instead.");
        }
      }
    },
    [apiClient],
  );

  const start = useCallback(async () => {
    // Stop any playing narration, tutor reply, or 🔊 clip the moment mic starts.
    stopAll();
    teardownSession();

    const runId = ++runIdRef.current;
    setError(null);
    setLevel(0);
    setStatus("starting");
    onListeningStartRef.current?.();

    const starter = getSpeechCaptureStarter();
    try {
      const session = await starter({
        onLevel: (nextLevel) => {
          if (mountedRef.current && runIdRef.current === runId) {
            setLevel(nextLevel);
          }
        },
        onAutoEnd: (audio) => {
          if (!mountedRef.current || runIdRef.current !== runId) {
            return;
          }
          sessionRef.current = null;
          void submitSamples(audio, runId);
        },
        onError: (captureErr) => {
          if (!mountedRef.current || runIdRef.current !== runId) {
            return;
          }
          sessionRef.current = null;
          setStatus("idle");
          setLevel(0);
          setError(captureErr.message);
        },
      });
      if (!mountedRef.current || runIdRef.current !== runId) {
        void session.cancel();
        return;
      }
      sessionRef.current = session;
      setStatus("listening");
    } catch (err) {
      if (!mountedRef.current || runIdRef.current !== runId) {
        return;
      }
      setStatus("idle");
      setLevel(0);
      setError(
        err instanceof SpeechCaptureError
          ? err.message
          : "Could not start the microphone. You can keep typing below.",
      );
    }
  }, [stopAll, submitSamples, teardownSession]);

  const stopAndSubmit = useCallback(async () => {
    const session = sessionRef.current;
    if (session === null) {
      return;
    }
    const runId = runIdRef.current;
    sessionRef.current = null;
    const samples = await session.stopAndSubmit();
    if (!mountedRef.current || runIdRef.current !== runId) {
      return;
    }
    if (samples === null || samples.length === 0) {
      setStatus("idle");
      setLevel(0);
      return;
    }
    await submitSamples(samples, runId);
  }, [submitSamples]);

  const cancel = useCallback(() => {
    runIdRef.current += 1;
    teardownSession();
    setStatus("idle");
    setLevel(0);
  }, [teardownSession]);

  const clearError = useCallback(() => {
    setError(null);
  }, []);

  return {
    status,
    level,
    error,
    start,
    stopAndSubmit,
    cancel,
    clearError,
  };
}
