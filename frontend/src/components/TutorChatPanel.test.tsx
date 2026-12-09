import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import { AudioPlaybackProvider } from "../contexts/AudioPlaybackProvider";
import { TutorChatPanel } from "./TutorChatPanel";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

class FakeAudio {
  static instances: FakeAudio[] = [];
  readonly src: string;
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

  play(): Promise<void> {
    return Promise.resolve();
  }

  pause(): void {
    // no-op
  }
}

describe("TutorChatPanel", () => {
  beforeEach(() => {
    FakeAudio.instances = [];
    window.localStorage.clear();
    vi.stubGlobal("Audio", FakeAudio);
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:tutor-audio");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("defaults Speak replies to off, shows TTS usage footer, and speaks on demand or when enabled", async () => {
    const onLearnerActivity = vi.fn();
    let speechCalls = 0;

    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/speech/usage") {
        return Promise.resolve(
          jsonResponse({
            today: { total_chars: 1234, by_backend: { google: 1234 } },
            month: { total_chars: 5000, by_backend: { google: 5000 } },
          }),
        );
      }
      if (url === "/api/tutor/ask") {
        return Promise.resolve(
          jsonResponse({ reply: "Only masculine changes. {de:Ich sehe den Hund.}" }),
        );
      }
      if (url === "/api/speech") {
        speechCalls += 1;
        return Promise.resolve(
          new Response(new Uint8Array([82, 73, 70, 70]), {
            status: 200,
            headers: { "Content-Type": "audio/wav" },
          }),
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <TutorChatPanel
          lessonId="A1-akk-01"
          focus={{ label: "Slide 2 – Only masculine changes", slideIndex: 1, exerciseId: null }}
          apiClient={apiClient}
          onLearnerActivity={onLearnerActivity}
        />
      </AudioPlaybackProvider>,
    );

    expect(screen.getByTestId("tutor-context-line")).toHaveTextContent(
      "Slide 2 – Only masculine changes",
    );
    expect(screen.getByRole("button", { name: /ask by voice/i })).toBeEnabled();
    expect(await screen.findByTestId("tts-usage-footer")).toHaveTextContent(
      "TTS today: 1,234 chars",
    );

    // Speak replies toggle is OFF by default.
    const speakToggle = screen.getByRole("button", { name: /Speak replies: Off/i });
    expect(speakToggle).toHaveAttribute("aria-pressed", "false");

    const input = screen.getByLabelText("Ask the tutor a question");
    fireEvent.change(input, { target: { value: "Why den?" } });
    expect(onLearnerActivity).toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    const tutorBubble = await screen.findByTestId("chat-message-tutor");
    expect(tutorBubble).toHaveTextContent("Only masculine changes. Ich sehe den Hund.");
    expect(tutorBubble.querySelector(".speech-caption__de")?.textContent).toBe(
      "Ich sehe den Hund.",
    );
    // Inline 🔊 button next to the German segment inside the tutor reply.
    expect(screen.getByRole("button", { name: "Play: Ich sehe den Hund." })).toBeInTheDocument();

    // Because Speak replies defaults to OFF, no /api/speech request was made automatically.
    expect(speechCalls).toBe(0);
    expect(FakeAudio.instances).toHaveLength(0);

    // Clicking the reply's Listen button plays it on demand.
    fireEvent.click(screen.getByRole("button", { name: /Listen/i }));
    expect(await screen.findByRole("button", { name: /Stop audio/i })).toBeInTheDocument();
    expect(speechCalls).toBe(1);
    expect(FakeAudio.instances).toHaveLength(1);

    // Turning Speak replies ON persists in localStorage.
    fireEvent.click(speakToggle);
    expect(screen.getByRole("button", { name: /Speak replies: On/i })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(window.localStorage.getItem("tutor.speakReplies")).toBe("true");
  });

  it("keeps showing text reply when speech audio fails and supports Retry on tutor error", async () => {
    window.localStorage.setItem("tutor.speakReplies", "true");
    let askAttempt = 0;

    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/speech/usage") {
        return Promise.resolve(
          jsonResponse({
            today: { total_chars: 0, by_backend: {} },
            month: { total_chars: 0, by_backend: {} },
          }),
        );
      }
      if (url === "/api/tutor/ask") {
        askAttempt += 1;
        if (askAttempt === 1) {
          return Promise.resolve(jsonResponse({ detail: "The tutor is busy." }, 503));
        }
        return Promise.resolve(
          jsonResponse({ reply: "Use the accusative. {de:Ich habe einen Hund.}" }),
        );
      }
      if (url === "/api/speech") {
        return Promise.resolve(jsonResponse({ detail: "TTS down" }, 503));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <TutorChatPanel
          lessonId="A1-akk-01"
          focus={{ label: "Slide 1 – Intro", slideIndex: 0, exerciseId: null }}
          apiClient={apiClient}
          onLearnerActivity={() => undefined}
        />
      </AudioPlaybackProvider>,
    );

    fireEvent.change(screen.getByLabelText("Ask the tutor a question"), {
      target: { value: "Help me" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("The tutor is busy.");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    const tutorBubble = await screen.findByTestId("chat-message-tutor");
    expect(tutorBubble).toHaveTextContent("Use the accusative. Ich habe einen Hund.");
    expect(await screen.findByText("Audio unavailable")).toBeInTheDocument();
  });
});
