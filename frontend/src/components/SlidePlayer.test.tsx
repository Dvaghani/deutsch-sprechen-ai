import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import type { Slide } from "../domain/schemas";
import { SlidePlayer } from "./SlidePlayer";

function wavResponse(): Response {
  return new Response(new Uint8Array([82, 73, 70, 70]), {
    status: 200,
    headers: { "Content-Type": "audio/wav" },
  });
}

class FakeAudio {
  static instances: FakeAudio[] = [];
  static failNextPlay = false;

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
    if (FakeAudio.failNextPlay) {
      FakeAudio.failNextPlay = false;
      return Promise.reject(new Error("Audio load failed"));
    }
    this.paused = false;
    return Promise.resolve();
  }

  pause(): void {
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

const SAMPLE_SLIDES: readonly Slide[] = [
  {
    title: "Masculine direct objects",
    explanation_en: "Only masculine articles change from der to den.",
    examples: [
      {
        de: "Ich sehe den Hund.",
        en: "I see the dog.",
        highlight: ["den"],
      },
    ],
    say_it: "Ich habe einen Hund.",
    blocks: [
      {
        type: "noun_card",
        noun: "Hund",
        article: "der",
        plural: "Hunde",
        en: "dog",
        picture: "dog",
      },
    ],
    narration: {
      steps: [
        { say: "Let's check the title.", cue: { target: "title", index: null } },
        { say: "Listen closely. {de:Ich sehe den Hund.}", cue: { target: "example", index: 0 } },
        { say: "Look at the noun card below.", cue: { target: "block", index: 0 } },
      ],
      checks: [
        {
          question: "How do you say: I see the dog?",
          expected: ["Ich sehe den Hund."],
          hint_en: "Hund is masculine.",
        },
      ],
    },
  },
  {
    title: "Second slide",
    explanation_en: "Feminine and neuter stay the same.",
    examples: [],
    say_it: null,
    blocks: [],
    narration: null,
  },
];

describe("SlidePlayer", () => {
  beforeEach(() => {
    FakeAudio.instances = [];
    FakeAudio.failNextPlay = false;
    vi.stubGlobal("Audio", FakeAudio);
    let urlCounter = 0;
    vi.spyOn(URL, "createObjectURL").mockImplementation(
      () => `blob:narration-${String(++urlCounter)}`,
    );
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("steps through narration cues, pauses at Say it aloud, and runs quick checks with enabled mic", async () => {
    const requestedUrls: string[] = [];
    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      requestedUrls.push(url);
      return Promise.resolve(wavResponse());
    });
    const apiClient = createApiClient({ fetchImpl: fetchMock });

    const { container } = render(
      <SlidePlayer lessonId="A1-akk-01" slides={SAMPLE_SLIDES} apiClient={apiClient} />,
    );

    // Step 0 highlights the title cue.
    expect(screen.getByRole("heading", { name: "Masculine direct objects" })).toHaveAttribute(
      "data-cue-active",
      "true",
    );

    // Start narration playback.
    fireEvent.click(screen.getByRole("button", { name: "Play narration" }));
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(1);
    });
    expect(requestedUrls[0]).toBe("/api/narration/A1-akk-01/0/0.wav");

    // Step 0 ends -> advances to Step 1 (example cue + {de:...} caption rendered cleanly).
    act(() => {
      FakeAudio.instances[0]?.emit("ended");
    });
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(2);
    });
    expect(requestedUrls[1]).toBe("/api/narration/A1-akk-01/0/1.wav");
    expect(container.querySelector('[data-example-index="0"]')).toHaveAttribute(
      "data-cue-active",
      "true",
    );
    expect(screen.getByTestId("narration-caption").textContent).toContain("Ich sehe den Hund.");
    expect(screen.getByTestId("narration-caption").textContent).not.toContain("{de:");

    // Step 1 ends -> advances to Step 2 (block cue).
    act(() => {
      FakeAudio.instances[1]?.emit("ended");
    });
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(3);
    });
    expect(requestedUrls[2]).toBe("/api/narration/A1-akk-01/0/2.wav");
    expect(container.querySelector('[data-block-type="noun_card"]')).toHaveAttribute(
      "data-active",
      "true",
    );

    // Final step ends -> pauses narration and displays the calm "Your turn" Say it aloud card.
    act(() => {
      FakeAudio.instances[2]?.emit("ended");
    });
    expect(await screen.findByTestId("say-it-card")).toBeInTheDocument();
    expect(FakeAudio.instances).toHaveLength(3); // narration paused for learner turn

    // Continuing past Say it aloud moves to Quick Check 0 and plays its audio.
    fireEvent.click(screen.getByRole("button", { name: "Skip" }));
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(4);
    });
    expect(requestedUrls[3]).toBe("/api/narration/A1-akk-01/0/check/0.wav");
    expect(screen.getByTestId("quick-check-panel")).toBeInTheDocument();

    // Check audio ending keeps the player paused at the quick check.
    act(() => {
      FakeAudio.instances[3]?.emit("ended");
    });
    expect(screen.getByTestId("quick-check-panel")).toBeInTheDocument();

    // Working mic button sits next to the quick-check text input.
    const micButton = screen.getByRole("button", { name: /speak answer/i });
    expect(micButton).toBeEnabled();

    // Wrong answer receives soft feedback (never harsh "wrong") and offers retry.
    const input = screen.getByLabelText("Quick check answer in German");
    fireEvent.change(input, { target: { value: "Ich sehe der Hund" } });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(screen.getByText(/Almost there/i)).toBeInTheDocument();
    expect(screen.queryByText(/\bwrong\b/i)).not.toBeInTheDocument();

    // Retrying with case/punctuation differences matches via normalizeAnswer.
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    fireEvent.change(input, { target: { value: "ich sehe den hund" } });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(screen.getByText(/Nice work/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Finish slide" }));
    expect(screen.getByText(/Slide complete/i)).toBeInTheDocument();
  });

  it("shows captions and never gets stuck when audio fails to load", async () => {
    FakeAudio.failNextPlay = true;
    const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(wavResponse()));
    const apiClient = createApiClient({ fetchImpl: fetchMock });
    render(<SlidePlayer lessonId="A1-akk-01" slides={SAMPLE_SLIDES} apiClient={apiClient} />);

    fireEvent.click(screen.getByRole("button", { name: "Play narration" }));

    expect(await screen.findByText(/Audio unavailable/i)).toBeInTheDocument();
    expect(screen.getByTestId("narration-caption")).toHaveTextContent("Let's check the title.");

    // Learner can step manually through steps -> say_it -> quick check without audio.
    fireEvent.click(screen.getByRole("button", { name: "Next step" }));
    fireEvent.click(screen.getByRole("button", { name: "Next step" }));
    fireEvent.click(screen.getByRole("button", { name: "Go to quick check" }));
    expect(screen.getByTestId("say-it-card")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Skip" }));
    expect(screen.getByTestId("quick-check-panel")).toBeInTheDocument();
  });

  it("supports mute-narration mode and keyboard slide navigation", () => {
    const apiClient = createApiClient();
    render(<SlidePlayer lessonId="A1-akk-01" slides={SAMPLE_SLIDES} apiClient={apiClient} />);

    fireEvent.click(screen.getByRole("button", { name: "Mute narration" }));
    expect(screen.getByRole("button", { name: "Play narration" })).toBeDisabled();
    expect(FakeAudio.instances).toHaveLength(0);

    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByRole("heading", { name: "Second slide" })).toBeInTheDocument();
    expect(screen.getByText("2 / 2")).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "ArrowLeft" });
    expect(screen.getByRole("heading", { name: "Masculine direct objects" })).toBeInTheDocument();
  });
});
