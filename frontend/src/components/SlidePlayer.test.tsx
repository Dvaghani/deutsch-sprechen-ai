import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import type { Slide } from "../domain/schemas";
import { SlidePlayer } from "./SlidePlayer";

class FakeAudio {
  static instances: FakeAudio[] = [];
  static failNextPlay = false;

  readonly src: string;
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
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("steps through narration cues, plays audio URLs, and pauses at the quick check", () => {
    const apiClient = createApiClient();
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
    expect(FakeAudio.instances).toHaveLength(1);
    expect(FakeAudio.instances[0]?.src).toBe("/api/narration/A1-akk-01/0/0.wav");

    // Step 0 ends -> advances to Step 1 (example cue + {de:...} caption rendered cleanly).
    act(() => {
      FakeAudio.instances[0]?.emit("ended");
    });
    expect(FakeAudio.instances).toHaveLength(2);
    expect(FakeAudio.instances[1]?.src).toBe("/api/narration/A1-akk-01/0/1.wav");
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
    expect(FakeAudio.instances).toHaveLength(3);
    expect(FakeAudio.instances[2]?.src).toBe("/api/narration/A1-akk-01/0/2.wav");
    expect(container.querySelector('[data-block-type="noun_card"]')).toHaveAttribute(
      "data-active",
      "true",
    );

    // Final step ends -> pauses at Quick Check 0 and plays check audio.
    act(() => {
      FakeAudio.instances[2]?.emit("ended");
    });
    expect(FakeAudio.instances).toHaveLength(4);
    expect(FakeAudio.instances[3]?.src).toBe("/api/narration/A1-akk-01/0/check/0.wav");
    expect(screen.getByTestId("quick-check-panel")).toBeInTheDocument();

    // Check audio ending keeps the player paused at the quick check.
    act(() => {
      FakeAudio.instances[3]?.emit("ended");
    });
    expect(screen.getByTestId("quick-check-panel")).toBeInTheDocument();

    // Disabled mic button sits next to the quick-check text input.
    const micButton = screen.getByRole("button", { name: /speak answer/i });
    expect(micButton).toBeDisabled();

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
    expect(screen.getByText(/Nice work!/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Finish slide" }));
    expect(screen.getByText(/Slide narration and quick checks complete/i)).toBeInTheDocument();
  });

  it("shows captions and never gets stuck when audio fails to load", async () => {
    FakeAudio.failNextPlay = true;
    const apiClient = createApiClient();
    render(<SlidePlayer lessonId="A1-akk-01" slides={SAMPLE_SLIDES} apiClient={apiClient} />);

    fireEvent.click(screen.getByRole("button", { name: "Play narration" }));

    expect(await screen.findByText(/Audio unavailable/i)).toBeInTheDocument();
    expect(screen.getByTestId("narration-caption")).toHaveTextContent("Let's check the title.");

    // Learner can step manually all the way to the quick check without audio.
    fireEvent.click(screen.getByRole("button", { name: "Next step" }));
    fireEvent.click(screen.getByRole("button", { name: "Next step" }));
    fireEvent.click(screen.getByRole("button", { name: "Go to quick check" }));
    expect(screen.getByTestId("quick-check-panel")).toBeInTheDocument();
  });

  it("supports skip-narration mode and keyboard slide navigation", () => {
    const apiClient = createApiClient();
    render(<SlidePlayer lessonId="A1-akk-01" slides={SAMPLE_SLIDES} apiClient={apiClient} />);

    fireEvent.click(screen.getByRole("button", { name: "Skip narration" }));
    expect(screen.getByRole("button", { name: "Play narration" })).toBeDisabled();
    expect(FakeAudio.instances).toHaveLength(0);

    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByRole("heading", { name: "Second slide" })).toBeInTheDocument();
    expect(screen.getByText("Slide 2 of 2")).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "ArrowLeft" });
    expect(screen.getByRole("heading", { name: "Masculine direct objects" })).toBeInTheDocument();
  });
});
