import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import { AudioPlaybackProvider } from "../contexts/AudioPlaybackProvider";
import type { Slide } from "../domain/schemas";
import { useNarrationPlayer } from "../hooks/useNarrationPlayer";
import { AudioController } from "./audioController";

interface Deferred<T> {
  readonly promise: Promise<T>;
  readonly resolve: (value: T) => void;
  readonly reject: (reason?: unknown) => void;
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

class FakeAudio {
  static instances: FakeAudio[] = [];
  src: string;
  paused = true;
  playCalls = 0;
  pauseCalls = 0;
  private readonly listeners = new Map<string, Set<() => void>>();

  constructor(src: string) {
    this.src = src;
    FakeAudio.instances.push(this);
  }

  addEventListener(event: string, listener: () => void) {
    const set = this.listeners.get(event) ?? new Set<() => void>();
    set.add(listener);
    this.listeners.set(event, set);
  }

  removeEventListener(event: string, listener: () => void) {
    this.listeners.get(event)?.delete(listener);
  }

  removeAttribute(name: string) {
    if (name === "src") {
      this.src = "";
    }
  }

  play(): Promise<void> {
    this.playCalls += 1;
    this.paused = false;
    return Promise.resolve();
  }

  pause(): void {
    this.pauseCalls += 1;
    this.paused = true;
  }

  emit(event: "ended" | "error"): void {
    if (event === "ended") {
      this.paused = true;
    }
    for (const listener of [...(this.listeners.get(event) ?? [])]) {
      listener();
    }
  }
}

function wavBlob(): Blob {
  return new Blob([new Uint8Array([82, 73, 70, 70])], { type: "audio/wav" });
}

function wavResponse(): Response {
  return new Response(new Uint8Array([82, 73, 70, 70]), {
    status: 200,
    headers: { "Content-Type": "audio/wav" },
  });
}

const THREE_STEP_SLIDE: Slide = {
  title: "Test slide",
  explanation_en: "Explanation",
  examples: [],
  say_it: null,
  blocks: [],
  narration: {
    steps: [
      { say: "Step zero.", cue: null },
      { say: "Step one.", cue: null },
      { say: "Step two.", cue: null },
    ],
    checks: [{ question: "Check?", expected: ["Ja."], hint_en: null }],
  },
};

function NarrationHarness({
  apiClient,
  slide = THREE_STEP_SLIDE,
}: {
  readonly apiClient: ReturnType<typeof createApiClient>;
  readonly slide?: Slide;
}) {
  const player = useNarrationPlayer({
    lessonId: "A1-test",
    slideIndex: 0,
    narration: slide.narration,
    skipNarration: false,
    apiClient,
  });

  return (
    <div>
      <span data-testid="step">{player.stepIndex}</span>
      <span data-testid="playing">{player.isPlaying ? "yes" : "no"}</span>
      <button type="button" onClick={player.play}>
        Play
      </button>
      <button type="button" onClick={player.pause}>
        Pause
      </button>
      <button type="button" onClick={player.nextStep}>
        Next
      </button>
      <button type="button" onClick={player.previousStep}>
        Prev
      </button>
    </div>
  );
}

describe("AudioController and single-playback guarantees", () => {
  beforeEach(() => {
    FakeAudio.instances = [];
    vi.stubGlobal("Audio", FakeAudio);
    let urlId = 0;
    vi.spyOn(URL, "createObjectURL").mockImplementation(() => `blob:clip-${String(++urlId)}`);
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("stop before the fetch resolves -> nothing plays even if the fetch resolves late", async () => {
    const controller = new AudioController();
    const pendingFetch = deferred<Blob>();
    let observedAborted = false;

    const playPromise = controller.play({
      id: "clip-1",
      cacheKey: "clip-1",
      fetcher: (signal) => {
        signal.addEventListener("abort", () => {
          observedAborted = true;
        });
        // Deliberately return the deferred promise even after abort to prove generation token guards playback.
        return pendingFetch.promise;
      },
    });

    expect(controller.getSnapshot().loadingId).toBe("clip-1");
    expect(controller.getSnapshot().isAnyActive).toBe(true);

    // Stop BEFORE fetch resolves.
    controller.stop();
    expect(observedAborted).toBe(true);
    expect(controller.getSnapshot().isAnyActive).toBe(false);

    // Now the stale fetch resolves late.
    pendingFetch.resolve(wavBlob());
    const outcome = await playPromise;

    expect(outcome).toBe("aborted");
    expect(FakeAudio.instances).toHaveLength(0);
    expect(controller.getSnapshot().activeId).toBeNull();
    expect(controller.getSnapshot().isAnyActive).toBe(false);

    controller.dispose();
  });

  it("rapid next/prev -> only the last step plays", async () => {
    const pendingByUrl = new Map<string, Deferred<Response>>();
    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const d = deferred<Response>();
      pendingByUrl.set(url, d);
      return d.promise;
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <NarrationHarness apiClient={apiClient} />
      </AudioPlaybackProvider>,
    );

    // Start playing step 0, then rapidly click Next -> Next -> Prev (landing on step 1).
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(screen.getByRole("button", { name: "Prev" }));

    expect(screen.getByTestId("step")).toHaveTextContent("1");

    // Resolve all fetches out of order (including stale step 0 and step 2 after step 1).
    await act(async () => {
      pendingByUrl.get("/api/narration/A1-test/0/0.wav")?.resolve(wavResponse());
      pendingByUrl.get("/api/narration/A1-test/0/2.wav")?.resolve(wavResponse());
      pendingByUrl.get("/api/narration/A1-test/0/1.wav")?.resolve(wavResponse());
      await Promise.resolve();
    });

    // Only ONE Audio instance was ever created (for the last active request, step 1).
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(1);
    });
    expect(FakeAudio.instances[0]?.paused).toBe(false);
    expect(FakeAudio.instances.filter((a) => !a.paused)).toHaveLength(1);
  });

  it("unmount -> silence (both active audio and in-flight fetches)", async () => {
    const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(wavResponse()));
    const apiClient = createApiClient({ fetchImpl: fetchMock });

    const { unmount } = render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <NarrationHarness apiClient={apiClient} />
      </AudioPlaybackProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(1);
    });
    const audio = FakeAudio.instances[0];
    expect(audio?.paused).toBe(false);

    unmount();

    expect(audio?.paused).toBe(true);
    expect(audio?.src).toBe("");
  });

  it("a tutor reply plus starting narration -> only one plays", async () => {
    const tutorFetch = deferred<Response>();
    const narrationFetch = deferred<Response>();

    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/speech") {
        return tutorFetch.promise;
      }
      if (url.startsWith("/api/narration/")) {
        return narrationFetch.promise;
      }
      return Promise.resolve(wavResponse());
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    const controller = new AudioController();

    // Start tutor reply first.
    const tutorPlay = controller.play({
      id: "tutor-reply:A1-test:1",
      cacheKey: "speech:reply-1",
      fetcher: (signal) => apiClient.synthesizeSpeech("Use den.", signal),
    });

    // Immediately start narration before tutor fetch resolves.
    const narrationPlay = controller.play({
      id: "narration:A1-test:0:step:0",
      cacheKey: "narration:/api/narration/A1-test/0/0.wav",
      fetcher: (signal) => apiClient.fetchAudioUrl("/api/narration/A1-test/0/0.wav", signal),
    });

    // Resolve tutor fetch first, then narration fetch.
    tutorFetch.resolve(wavResponse());
    narrationFetch.resolve(wavResponse());

    const [tutorOutcome, narrationOutcome] = await Promise.all([tutorPlay, narrationPlay]);

    expect(tutorOutcome).toBe("aborted");
    expect(narrationOutcome).toBe("playing");
    expect(FakeAudio.instances).toHaveLength(1);
    expect(controller.getSnapshot().activeId).toBe("narration:A1-test:0:step:0");

    // Now start a new tutor reply while narration is actively playing -> narration stops immediately.
    const narrationAudio = FakeAudio.instances[0];
    expect(narrationAudio?.paused).toBe(false);

    const tutorReply2 = await controller.play({
      id: "tutor-reply:A1-test:2",
      cacheKey: "speech:reply-2",
      fetcher: () => Promise.resolve(wavBlob()),
    });

    expect(tutorReply2).toBe("playing");
    expect(narrationAudio?.paused).toBe(true);
    expect(FakeAudio.instances.filter((a) => !a.paused)).toHaveLength(1);
    expect(controller.getSnapshot().activeId).toBe("tutor-reply:A1-test:2");

    controller.dispose();
  });

  it("pressing Escape stops playing audio immediately", async () => {
    const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(wavResponse()));
    const apiClient = createApiClient({ fetchImpl: fetchMock });

    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <NarrationHarness apiClient={apiClient} />
      </AudioPlaybackProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(1);
    });
    expect(FakeAudio.instances[0]?.paused).toBe(false);

    fireEvent.keyDown(window, { key: "Escape" });

    expect(FakeAudio.instances[0]?.paused).toBe(true);
    expect(screen.getByTestId("playing")).toHaveTextContent("no");
  });
});
