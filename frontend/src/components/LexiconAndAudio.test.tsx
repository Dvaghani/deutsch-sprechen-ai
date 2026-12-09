import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import { AudioPlaybackProvider } from "../contexts/AudioPlaybackProvider";
import { LexiconProvider } from "../contexts/LexiconProvider";
import type { Exercise, Lexicon, Slide } from "../domain/schemas";
import { SlidePlayer } from "./SlidePlayer";
import { TutorChatPanel } from "./TutorChatPanel";
import { WritingDrillPane } from "./WritingDrillPane";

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

function requireElement(selector: string): Element {
  const el = document.querySelector(selector);
  if (el === null) {
    throw new Error(`Expected element matching ${selector}`);
  }
  return el;
}

class FakeAudio {
  static instances: FakeAudio[] = [];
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

const SAMPLE_LEXICON: Lexicon = {
  entries: {
    Hund_n: {
      lemma_id: "Hund_n",
      lemma: "Hund",
      pos: "noun",
      gender: "m",
      plural: "Hunde",
      genitive: "Hundes",
      separable_prefix: null,
      perfect_auxiliary: null,
      participle: null,
      irregular: false,
      en: ["dog"],
      note_en: "Masculine noun.",
    },
    Eltern_n: {
      lemma_id: "Eltern_n",
      lemma: "Eltern",
      pos: "noun",
      gender: "pl_only",
      plural: null,
      genitive: null,
      separable_prefix: null,
      perfect_auxiliary: null,
      participle: null,
      irregular: false,
      en: ["parents"],
      note_en: null,
    },
    aufstehen_v: {
      lemma_id: "aufstehen_v",
      lemma: "aufstehen",
      pos: "verb",
      gender: null,
      plural: null,
      genitive: null,
      separable_prefix: "auf",
      perfect_auxiliary: "sein",
      participle: "aufgestanden",
      irregular: true,
      en: ["to get up", "to stand up"],
      note_en: null,
    },
    groß_adj: {
      lemma_id: "groß_adj",
      lemma: "groß",
      pos: "adjective",
      gender: null,
      plural: null,
      genitive: null,
      separable_prefix: null,
      perfect_auxiliary: null,
      participle: null,
      irregular: false,
      en: ["big", "tall"],
      note_en: null,
    },
    sie_pron: {
      lemma_id: "sie_pron",
      lemma: "sie",
      pos: "pronoun",
      gender: null,
      plural: null,
      genitive: null,
      separable_prefix: null,
      perfect_auxiliary: null,
      participle: null,
      irregular: false,
      en: ["she", "they"],
      note_en: null,
    },
    Sie_pron: {
      lemma_id: "Sie_pron",
      lemma: "Sie",
      pos: "pronoun",
      gender: null,
      plural: null,
      genitive: null,
      separable_prefix: null,
      perfect_auxiliary: null,
      participle: null,
      irregular: false,
      en: ["you (formal)"],
      note_en: null,
    },
  },
  forms: {
    hund: [{ lemma_id: "Hund_n", note_en: null }],
    eltern: [{ lemma_id: "Eltern_n", note_en: null }],
    aufstehen: [{ lemma_id: "aufstehen_v", note_en: "infinitive of aufstehen" }],
    gross: [{ lemma_id: "groß_adj", note_en: null }],
    sie: [
      { lemma_id: "sie_pron", note_en: "she / they" },
      { lemma_id: "Sie_pron", note_en: "formal you" },
    ],
  },
};

const SLIDES: readonly Slide[] = [
  {
    title: "Dictionary and audio test",
    explanation_en: "English explanation words should not be clickable.",
    examples: [
      {
        de: "Der Hund ist groß. Sie aufstehen Eltern Rätselwort.",
        en: "The dog is big.",
        highlight: ["Hund"],
      },
    ],
    say_it: "Ich sehe den Hund.",
    blocks: [],
    narration: {
      steps: [
        {
          say: "Look closely. {de:Ich sehe den Hund.}",
          cue: { target: "example", index: 0 },
        },
      ],
      checks: [{ question: "Say it.", expected: ["Ich sehe den Hund."], hint_en: null }],
    },
  },
];

describe("Learner dictionary popup and shared audio playback", () => {
  beforeEach(() => {
    FakeAudio.instances = [];
    vi.stubGlobal("Audio", FakeAudio);
    let urlCounter = 0;
    vi.spyOn(URL, "createObjectURL").mockImplementation(() => `blob:audio-${String(++urlCounter)}`);
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("loads lexicon once, shows noun/verb/ß/multi-lemma popups with zero per-click requests, and prefills tutor for unknown words", async () => {
    let lexiconFetches = 0;
    const sayFetches: string[] = [];

    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/lexicon") {
        lexiconFetches += 1;
        return Promise.resolve(jsonResponse(SAMPLE_LEXICON));
      }
      if (url === "/api/speech/usage") {
        return Promise.resolve(
          jsonResponse({
            today: { total_chars: 0, by_backend: {} },
            month: { total_chars: 0, by_backend: {} },
          }),
        );
      }
      if (url.startsWith("/api/say?")) {
        sayFetches.push(url);
        return Promise.resolve(wavResponse());
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });

    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <LexiconProvider apiClient={apiClient}>
          <SlidePlayer lessonId="A1-test" slides={SLIDES} apiClient={apiClient} />
          <TutorChatPanel
            lessonId="A1-test"
            focus={{ label: "Slide 1", slideIndex: 0, exerciseId: null }}
            apiClient={apiClient}
            onLearnerActivity={() => undefined}
          />
        </LexiconProvider>
      </AudioPlaybackProvider>,
    );

    // Wait for initial single lexicon load.
    await waitFor(() => {
      expect(lexiconFetches).toBe(1);
    });

    // English words in explanation are NOT clickable (.de-word).
    const explanation = screen.getByText("English explanation words should not be clickable.");
    expect(explanation.querySelectorAll(".de-word")).toHaveLength(0);

    // Click masculine noun "Hund" -> shows gender-der article, plural, gloss, note, and 🔊 button.
    fireEvent.click(requireElement('[data-de-word="hund"]'));

    const popup = await screen.findByTestId("lexicon-popup");
    expect(popup).toHaveTextContent("der");
    expect(popup).toHaveTextContent("Hund");
    expect(popup).toHaveTextContent("Pl. die Hunde");
    expect(popup).toHaveTextContent("dog");
    expect(popup).toHaveTextContent("Masculine noun.");

    // Lemma 🔊 button speaks "der Hund" ONLY when pressed.
    expect(sayFetches).toHaveLength(0);
    const speakLemma = screen.getByRole("button", { name: "Play: der Hund" });
    fireEvent.click(speakLemma);
    await waitFor(() => {
      expect(sayFetches).toEqual(["/api/say?lang=de&text=der+Hund"]);
    });

    // Click ß word "groß" -> folds to "gross" and finds entry.
    fireEvent.click(requireElement('[data-de-word="gross"]'));
    expect(screen.getByTestId("lexicon-popup")).toHaveTextContent("big; tall");

    // Click verb "aufstehen" -> shows separable prefix and perfect form.
    fireEvent.click(requireElement('[data-de-word="aufstehen"]'));
    const verbPopup = screen.getByTestId("lexicon-popup");
    expect(verbPopup).toHaveTextContent("Separable prefix: auf-");
    expect(verbPopup).toHaveTextContent("Perfect: sein aufgestanden");
    expect(verbPopup).toHaveTextContent("infinitive of aufstehen");

    // Click pl_only noun "Eltern" -> shows "die (pl.)".
    fireEvent.click(requireElement('[data-de-word="eltern"]'));
    expect(screen.getByTestId("lexicon-popup")).toHaveTextContent("die (pl.)");

    // Click multi-lemma word "Sie" -> lists both lemmas.
    fireEvent.click(requireElement('[data-de-word="sie"]'));
    expect(screen.getAllByTestId("lexicon-entry")).toHaveLength(2);

    // Escape closes the popup.
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("lexicon-popup")).not.toBeInTheDocument();

    // Unknown word -> "Not in the lesson dictionary yet" + "Ask the tutor" prefills without sending.
    fireEvent.click(requireElement('[data-de-word="rätselwort"]'));
    const unknownPopup = screen.getByTestId("lexicon-popup");
    expect(unknownPopup).toHaveTextContent("Not in the lesson dictionary yet");
    fireEvent.click(screen.getByRole("button", { name: "Ask the tutor" }));
    expect(screen.queryByTestId("lexicon-popup")).not.toBeInTheDocument();

    const tutorInput = screen.getByLabelText("Ask the tutor a question");
    expect(tutorInput).toHaveValue("What does 'Rätselwort' mean here?");
    // Did NOT auto-send.
    expect(screen.queryByTestId("chat-message-learner")).not.toBeInTheDocument();

    // Lexicon was still fetched only ONCE total.
    expect(lexiconFetches).toBe(1);
  });

  it("enforces exclusive playback across narration and 🔊 buttons, caches object URLs per session, and never prefetches", async () => {
    const requestedUrls: string[] = [];
    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      requestedUrls.push(url);
      if (url === "/api/lexicon") {
        return Promise.resolve(jsonResponse(SAMPLE_LEXICON));
      }
      return Promise.resolve(wavResponse());
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });

    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <LexiconProvider apiClient={apiClient}>
          <SlidePlayer lessonId="A1-test" slides={SLIDES} apiClient={apiClient} />
        </LexiconProvider>
      </AudioPlaybackProvider>,
    );

    // No audio prefetched on mount!
    expect(
      requestedUrls.filter((u) => u.startsWith("/api/narration") || u.startsWith("/api/say")),
    ).toHaveLength(0);

    // Start narration -> fetches step 0 only.
    fireEvent.click(screen.getByRole("button", { name: "Play narration" }));
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(1);
    });
    expect(requestedUrls).toContain("/api/narration/A1-test/0/0.wav");
    const narrationAudio = FakeAudio.instances[0];
    expect(narrationAudio?.paused).toBe(false);

    // Pressing the say_it 🔊 button stops narration immediately and plays the sentence.
    const sayItBtn = screen.getByRole("button", { name: "Play: Ich sehe den Hund." });
    fireEvent.click(sayItBtn);
    await waitFor(() => {
      expect(sayItBtn).toHaveAttribute("aria-pressed", "true");
    });
    expect(narrationAudio?.paused).toBe(true);
    expect(
      requestedUrls.filter((u) => u === "/api/say?lang=de&text=Ich+sehe+den+Hund."),
    ).toHaveLength(1);

    // Let it finish, then press the same 🔊 button again -> served from session object-URL cache!
    act(() => {
      FakeAudio.instances[1]?.emit("ended");
    });
    expect(sayItBtn).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(sayItBtn);
    await waitFor(() => {
      expect(sayItBtn).toHaveAttribute("aria-pressed", "true");
    });
    // Still only ONE server request for that sentence!
    expect(
      requestedUrls.filter((u) => u === "/api/say?lang=de&text=Ich+sehe+den+Hund."),
    ).toHaveLength(1);
  });

  it("does not trigger parent multiple-choice selection when clicking a German word inside a choice", async () => {
    const checkCalls: string[] = [];
    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/lexicon") {
        return Promise.resolve(jsonResponse(SAMPLE_LEXICON));
      }
      if (url.includes("/check")) {
        checkCalls.push(url);
        return Promise.resolve(
          jsonResponse({ correct: true, matched: "Ich sehe den Hund.", expected: [] }),
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const exercises: readonly Exercise[] = [
      {
        exercise_id: "ex-mc",
        lesson_id: "A1-test",
        skill_id: "grammar.a",
        mode: "write",
        type: "multiple_choice",
        prompt_en: "Pick the right sentence.",
        prompt_de: "Der Hund schläft.",
        expected: ["Ich sehe den Hund."],
        wrong_answers: [],
        accept_rule: null,
        hint_en: null,
        difficulty: 1,
        blocks: [],
        choices: ["Ich sehe der Hund.", "Ich sehe den Hund."],
        audio_de: null,
      },
    ];

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <LexiconProvider apiClient={apiClient}>
          <WritingDrillPane lessonId="A1-test" exercises={exercises} apiClient={apiClient} />
        </LexiconProvider>
      </AudioPlaybackProvider>,
    );

    // Wait for lexicon to load.
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith("/api/lexicon", expect.anything());
    });

    // prompt_de has its own 🔊 button.
    expect(screen.getByRole("button", { name: "Play: Der Hund schläft." })).toBeInTheDocument();

    // Click "Hund" inside a multiple-choice option -> opens popup, does NOT submit answer!
    const choiceWords = document.querySelectorAll('.mc-options [data-de-word="hund"]');
    expect(choiceWords.length).toBe(2);
    fireEvent.click(requireElement('.mc-options [data-de-word="hund"]'));

    expect(await screen.findByTestId("lexicon-popup")).toHaveTextContent("dog");
    expect(checkCalls).toHaveLength(0);
  });
});
