import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ApiClient } from "../api/client";
import {
  setMicPermissionGrantedForTests,
  setSpeechCaptureStarterForTests,
  type SpeechCaptureCallbacks,
} from "../audio/speechCapture";
import { useSpeechCapture } from "./useSpeechCapture";

function setup() {
  const starts: SpeechCaptureCallbacks[] = [];
  setMicPermissionGrantedForTests(true);
  setSpeechCaptureStarterForTests((callbacks) => {
    starts.push(callbacks);
    return Promise.resolve({
      stopAndSubmit: () => Promise.resolve(null),
      cancel: () => Promise.resolve(),
    });
  });
  const transcribeSpeech = vi.fn().mockResolvedValue({ text: " der Hund ", language: "de" });
  const apiClient = { transcribeSpeech } as unknown as ApiClient;
  return { starts, transcribeSpeech, apiClient };
}

describe("useSpeechCapture", () => {
  beforeEach(() => {
    setSpeechCaptureStarterForTests(null);
  });

  afterEach(() => {
    setSpeechCaptureStarterForTests(null);
    setMicPermissionGrantedForTests(false);
  });

  it("uploads to /api/stt and delivers the cleaned transcript by default", async () => {
    const { starts, transcribeSpeech, apiClient } = setup();
    const onTranscript = vi.fn();
    const { result } = renderHook(() => useSpeechCapture({ apiClient, onTranscript }));

    await act(async () => {
      await result.current.start();
    });
    act(() => {
      starts[0]?.onAutoEnd(new Float32Array(1600));
    });

    await waitFor(() => {
      expect(onTranscript).toHaveBeenCalledWith("der Hund");
    });
    expect(transcribeSpeech).toHaveBeenCalledOnce();
  });

  it("hands the WAV to onAudio instead of calling /api/stt when provided", async () => {
    const { starts, transcribeSpeech, apiClient } = setup();
    const onTranscript = vi.fn();
    const onAudio = vi.fn();
    const { result } = renderHook(() => useSpeechCapture({ apiClient, onTranscript, onAudio }));

    await act(async () => {
      await result.current.start();
    });
    act(() => {
      starts[0]?.onAutoEnd(new Float32Array(1600));
    });

    await waitFor(() => {
      expect(onAudio).toHaveBeenCalledOnce();
    });
    const wav = onAudio.mock.calls[0]?.[0] as Blob;
    expect(wav).toBeInstanceOf(Blob);
    expect(wav.size).toBeGreaterThan(44);
    expect(transcribeSpeech).not.toHaveBeenCalled();
    expect(onTranscript).not.toHaveBeenCalled();
    expect(result.current.status).toBe("idle");
  });
});
