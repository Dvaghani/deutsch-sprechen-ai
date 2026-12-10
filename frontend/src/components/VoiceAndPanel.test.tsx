import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import {
  setMicPermissionGrantedForTests,
  setSpeechCaptureStarterForTests,
  SpeechCaptureError,
  type SpeechCaptureCallbacks,
} from "../audio/speechCapture";
import { AudioPlaybackProvider } from "../contexts/AudioPlaybackProvider";
import { LexiconProvider } from "../contexts/LexiconProvider";
import { LessonWorkspaceView } from "./LessonWorkspaceView";
import { SayItCard } from "./SayItCard";
import { TutorChatPanel } from "./TutorChatPanel";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function wavResponse(): Response {
  return new Response(new Uint8Array([82, 73, 70, 70]), {
    status: 200,
    headers: { "Content-Type": "audio/wav" },
  });
}

class FakeAudio {
  static instances: FakeAudio[] = [];
  src: string;
  paused = true;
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
    this.paused = false;
    return Promise.resolve();
  }

  pause(): void {
    this.paused = true;
  }
}

const BUNDLE_WITH_NARRATION = {
  lesson: {
    lesson_id: "A1-akk-01",
    skill_ids: ["grammar.accusative.articles"],
    level: "A1",
    goal: "Use den/einen/keinen for masculine direct objects",
    slides: [
      {
        title: "Who does what to whom",
        explanation_en: "Direct objects take the accusative.",
        examples: [{ de: "Ich sehe den Hund.", en: "I see the dog.", highlight: ["den"] }],
        say_it: "Ich sehe den Hund.",
        blocks: [],
        narration: {
          steps: [
            { say: "First step explanation.", cue: { target: "explanation", index: null } },
            {
              say: "Listen closely. {de:Ich sehe den Hund.}",
              cue: { target: "example", index: 0 },
            },
            {
              say: "Now you say it. {de:Ich sehe den Hund.}",
              cue: { target: "say_it", index: null },
            },
          ],
          checks: [
            { question: "How do you say: I see the dog?", expected: ["Ich sehe den Hund."] },
          ],
        },
      },
    ],
    key_points: ["der -> den"],
    vocab: [{ de: "der Hund", en: "dog", audio: false, picture: "dog" }],
  },
  exercises: [],
};

// This test walks a whole transcript/panel flow; under a loaded `make check` it can pass 5 s.
const LONG_FLOW_TIMEOUT_MS = 20_000;

describe("Transcript, collapsible/resizable side panel, Say it aloud, and Voice chat", () => {
  beforeEach(() => {
    FakeAudio.instances = [];
    window.localStorage.clear();
    setMicPermissionGrantedForTests(false);
    setSpeechCaptureStarterForTests(null);
    vi.stubGlobal("Audio", FakeAudio);
    let urlId = 0;
    vi.spyOn(URL, "createObjectURL").mockImplementation(() => `blob:audio-${String(++urlId)}`);
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
  });

  afterEach(() => {
    setSpeechCaptureStarterForTests(null);
    setMicPermissionGrantedForTests(false);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it(
    "clicks a transcript line to jump & play from there, collapses/reopens & resizes side panel with persistence",
    async () => {
      const requestedUrls: string[] = [];
      const fetchMock = vi.fn<typeof fetch>((input) => {
        const url =
          typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        requestedUrls.push(url);
        if (url === "/api/lessons/A1-akk-01") {
          return Promise.resolve(jsonResponse(BUNDLE_WITH_NARRATION));
        }
        if (url === "/api/lessons/A1-akk-01/progress") {
          return Promise.resolve(
            jsonResponse({
              lesson_id: "A1-akk-01",
              slide_count: 1,
              max_slide_seen: 0,
              slides_seen: 1,
              exercise_count: 0,
              exercises_attempted: 0,
              exercises_correct_first_try: 0,
              exercises_correct: 0,
              percent: 100,
              status: "done",
              completed_at: null,
              mistakes: [],
            }),
          );
        }
        if (url === "/api/lessons?level=A1") {
          return Promise.resolve(jsonResponse([]));
        }
        if (url === "/api/progress/A1-akk-01/slide") {
          return Promise.resolve(
            jsonResponse({
              slides_seen: 1,
              exercises_done: 0,
              exercises_correct: 0,
              percent: 100,
              status: "done",
            }),
          );
        }
        if (url === "/api/lexicon") {
          return Promise.resolve(jsonResponse({ entries: {}, forms: {} }));
        }
        if (url === "/api/speech/usage") {
          return Promise.resolve(
            jsonResponse({
              today: { total_chars: 0, by_backend: {} },
              month: { total_chars: 0, by_backend: {} },
            }),
          );
        }
        return Promise.resolve(wavResponse());
      });

      const apiClient = createApiClient({ fetchImpl: fetchMock });
      render(
        <AudioPlaybackProvider apiClient={apiClient}>
          <LexiconProvider apiClient={apiClient}>
            <LessonWorkspaceView
              lessonId="A1-akk-01"
              apiClient={apiClient}
              onBack={() => undefined}
              onSelectLesson={() => undefined}
            />
          </LexiconProvider>
        </AudioPlaybackProvider>,
      );

      // Transcript tab is visible by default with all steps and "Your turn" quick check item.
      const step1Line = await screen.findByTestId("transcript-step-1");
      expect(screen.getByTestId("transcript-check-0")).toHaveTextContent(/Your turn/i);

      // Clicking step 1 jumps there, highlights its example cue, and starts playing step 1 audio.
      fireEvent.click(step1Line);
      expect(step1Line).toHaveAttribute("data-active", "true");
      await waitFor(() => {
        expect(requestedUrls).toContain("/api/narration/A1-akk-01/0/1.wav");
      });
      expect(document.querySelector('[data-example-index="0"]')).toHaveAttribute(
        "data-cue-active",
        "true",
      );
      // Global Stop control is visible while audio plays.
      expect(
        await screen.findByTestId("global-stop-audio", {}, { timeout: 5000 }),
      ).toBeInTheDocument();

      // Keyboard resize of side panel persists width to localStorage.
      const separator = screen.getByRole("separator", { name: "Resize side panel" });
      fireEvent.keyDown(separator, { key: "ArrowLeft" });
      expect(window.localStorage.getItem("tutor.sidePanel.width")).toBe("404");

      // Collapsing panel hides it and saves open=false; reopening restores it.
      fireEvent.click(screen.getByRole("button", { name: "Collapse side panel" }));
      expect(screen.getByTestId("side-panel-collapsed")).toBeInTheDocument();
      expect(window.localStorage.getItem("tutor.sidePanel.open")).toBe("false");

      fireEvent.click(screen.getByRole("button", { name: "Open transcript and tutor panel" }));
      expect(screen.getByTestId("side-panel-open")).toBeInTheDocument();
      expect(window.localStorage.getItem("tutor.sidePanel.open")).toBe("true");
    },
    LONG_FLOW_TIMEOUT_MS,
  );

  it("SayItCard shows soft 'I heard: ...' diff on mismatch and continues automatically on match", async () => {
    let activeCallbacks: SpeechCaptureCallbacks | null = null;
    setSpeechCaptureStarterForTests((callbacks) => {
      activeCallbacks = callbacks;
      return Promise.resolve({
        stopAndSubmit: () => Promise.resolve(new Float32Array(1600)),
        cancel: () => Promise.resolve(),
      });
    });

    let sttCall = 0;
    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/stt") {
        sttCall += 1;
        return Promise.resolve(
          jsonResponse({
            text: sttCall === 1 ? "Ich sehe der Hund." : "ich sehe den hund",
            language: "de",
            duration_s: 1.0,
            latency_s: 0.2,
            backend: "whisper",
          }),
        );
      }
      return Promise.resolve(wavResponse());
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    const onContinue = vi.fn();

    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <SayItCard sentence="Ich sehe den Hund." apiClient={apiClient} onContinue={onContinue} />
      </AudioPlaybackProvider>,
    );

    // Click mic button and trigger VAD end-of-turn with a mismatch.
    fireEvent.click(screen.getByRole("button", { name: "Say it aloud" }));
    await waitFor(() => {
      expect(activeCallbacks).not.toBeNull();
    });
    act(() => {
      activeCallbacks?.onAutoEnd(new Float32Array(3200));
    });

    // Soft feedback with "I heard:" and gently highlighted differing word "der", never harsh "wrong".
    expect(await screen.findByText(/I heard:/i)).toBeInTheDocument();
    const highlighted = document.querySelector(".spoken-diff__mismatch");
    expect(highlighted?.textContent).toBe("der");
    expect(screen.queryByText(/\bwrong\b/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hear it" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue" })).toBeInTheDocument();

    // Try again with a matching utterance -> warm confirmation + continues automatically.
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => {
      expect(activeCallbacks).not.toBeNull();
    });
    act(() => {
      activeCallbacks?.onAutoEnd(new Float32Array(3200));
    });

    expect(await screen.findByText(/Sounded great/i)).toBeInTheDocument();
    await waitFor(
      () => {
        expect(onContinue).toHaveBeenCalledTimes(1);
      },
      { timeout: 2500 },
    );
  });

  it("handles mic permission denied gracefully while keeping typing available", async () => {
    setSpeechCaptureStarterForTests(() =>
      Promise.reject(
        new SpeechCaptureError(
          "permission_denied",
          "Microphone access was denied. Allow mic permission in your browser to speak, or keep typing below.",
        ),
      ),
    );

    const apiClient = createApiClient();
    const onContinue = vi.fn();
    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <SayItCard sentence="Ich sehe den Hund." apiClient={apiClient} onContinue={onContinue} />
      </AudioPlaybackProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Say it aloud" }));
    expect(await screen.findByText(/Microphone access was denied/i)).toBeInTheDocument();

    // Typing fallback works right away.
    fireEvent.click(screen.getByRole("button", { name: "Type instead" }));
    fireEvent.change(screen.getByLabelText("Type the German sentence instead"), {
      target: { value: "Ich sehe den Hund." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText(/Sounded great/i)).toBeInTheDocument();
  });

  it("TutorChatPanel transcribes voice into input with auto-send and cancel option", async () => {
    let activeCallbacks: SpeechCaptureCallbacks | null = null;
    setSpeechCaptureStarterForTests((callbacks) => {
      activeCallbacks = callbacks;
      return Promise.resolve({
        stopAndSubmit: () => Promise.resolve(new Float32Array(1600)),
        cancel: () => Promise.resolve(),
      });
    });

    const askedQuestions: string[] = [];
    const fetchMock = vi.fn<typeof fetch>((input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/speech/usage") {
        return Promise.resolve(
          jsonResponse({
            today: { total_chars: 0, by_backend: {} },
            month: { total_chars: 0, by_backend: {} },
          }),
        );
      }
      if (url === "/api/stt") {
        return Promise.resolve(
          jsonResponse({
            text: "Warum den Hund?",
            language: "de",
            duration_s: 1.0,
            latency_s: 0.2,
            backend: "whisper",
          }),
        );
      }
      if (url === "/api/tutor/ask") {
        const bodyText = typeof init?.body === "string" ? init.body : "{}";
        const parsed = JSON.parse(bodyText) as { question: string };
        askedQuestions.push(parsed.question);
        return Promise.resolve(jsonResponse({ reply: "Because Hund is masculine." }));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <TutorChatPanel
          lessonId="A1-akk-01"
          focus={{ label: "Slide 1", slideIndex: 0, exerciseId: null }}
          apiClient={apiClient}
          onLearnerActivity={() => undefined}
        />
      </AudioPlaybackProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
    await waitFor(() => {
      expect(activeCallbacks).not.toBeNull();
    });
    act(() => {
      activeCallbacks?.onAutoEnd(new Float32Array(3200));
    });

    // Transcript populates the input and shows the auto-send bar with Cancel.
    expect(await screen.findByTestId("voice-autosend-bar")).toBeInTheDocument();
    expect(screen.getByLabelText("Ask the tutor a question")).toHaveValue("Warum den Hund?");

    // Cancel prevents auto-send so the learner can edit first.
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByTestId("voice-autosend-bar")).not.toBeInTheDocument();
    expect(askedQuestions).toHaveLength(0);

    // Learner can edit and submit manually.
    fireEvent.change(screen.getByLabelText("Ask the tutor a question"), {
      target: { value: "Warum den Hund und nicht der?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByTestId("chat-message-tutor")).toHaveTextContent(
      "Because Hund is masculine.",
    );
    expect(askedQuestions).toEqual(["Warum den Hund und nicht der?"]);
  });
});
