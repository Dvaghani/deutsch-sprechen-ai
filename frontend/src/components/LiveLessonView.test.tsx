import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import {
  setMicPermissionGrantedForTests,
  setSpeechCaptureStarterForTests,
  type SpeechCaptureCallbacks,
} from "../audio/speechCapture";
import { AudioPlaybackProvider } from "../contexts/AudioPlaybackProvider";
import { LexiconProvider } from "../contexts/LexiconProvider";
import { LiveLessonView } from "./LiveLessonView";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function sseResponse(
  events: readonly { readonly event: string; readonly data: unknown }[],
): Response {
  const payload = events
    .map((e) => `event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`)
    .join("");
  return new Response(payload, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

const PHASES_WARMUP = [
  { phase: "warmup", label: "Warm-up", status: "active" },
  { phase: "present", label: "Present", status: "pending" },
  { phase: "guided_practice", label: "Guided practice", status: "pending" },
  { phase: "drill", label: "Drill", status: "pending" },
  { phase: "free_use", label: "Free use", status: "pending" },
  { phase: "wrap_up", label: "Wrap-up", status: "pending" },
];

const PHASES_PRESENT = [
  { phase: "warmup", label: "Warm-up", status: "done" },
  { phase: "present", label: "Present", status: "active" },
  { phase: "guided_practice", label: "Guided practice", status: "pending" },
  { phase: "drill", label: "Drill", status: "pending" },
  { phase: "free_use", label: "Free use", status: "pending" },
  { phase: "wrap_up", label: "Wrap-up", status: "pending" },
];

const WORD_ORDER_BOARD_ITEM = {
  slide_index: 0,
  block_index: 0,
  slide_title: "Who does what to whom",
  block: {
    type: "word_order",
    tokens: [
      { text: "Der Mann", role: "subject" },
      { text: "sieht", role: "verb" },
      { text: "den Hund", role: "object" },
    ],
    highlight_position: 3,
    caption_en: "Den Hund is the direct object.",
  },
};

class MockAudioElement {
  static instances: MockAudioElement[] = [];
  src: string;
  paused = false;
  private listeners = new Map<string, Set<() => void>>();

  constructor(src = "") {
    this.src = src;
    MockAudioElement.instances.push(this);
  }

  addEventListener(type: string, fn: () => void) {
    let set = this.listeners.get(type);
    if (set === undefined) {
      set = new Set();
      this.listeners.set(type, set);
    }
    set.add(fn);
  }

  removeEventListener(type: string, fn: () => void) {
    this.listeners.get(type)?.delete(fn);
  }

  play() {
    this.paused = false;
    return Promise.resolve();
  }

  pause() {
    this.paused = true;
  }

  removeAttribute() {
    this.src = "";
  }

  emit(type: string) {
    for (const fn of [...(this.listeners.get(type) ?? [])]) {
      fn();
    }
  }
}

describe("LiveLessonView", () => {
  beforeEach(() => {
    MockAudioElement.instances = [];
    window.localStorage.removeItem("tutor.liveSpeakReplies");
    window.localStorage.removeItem("tutor.liveHandsFree");
    window.localStorage.removeItem("tutor.liveTranscript");
    setSpeechCaptureStarterForTests(null);
    vi.stubGlobal("Audio", MockAudioElement);
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-audio");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
  });

  afterEach(() => {
    setSpeechCaptureStarterForTests(null);
    setMicPermissionGrantedForTests(false);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("streams opening turn, speaks sentences sequentially, renders whiteboard blocks, advances phase, and ends cleanly", async () => {
    window.localStorage.setItem("tutor.liveHandsFree", "false");
    const speechMarkups: string[] = [];
    let turnCount = 0;

    const fetchMock = vi.fn<typeof fetch>((input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/lexicon") {
        return Promise.resolve(jsonResponse({ entries: {}, forms: {} }));
      }
      if (url === "/api/live/sessions") {
        return Promise.resolve(
          jsonResponse(
            {
              session_id: "live-abc123",
              lesson_id: "A1-akk-01",
              lesson_goal: "Use den, einen and keinen for masculine direct objects",
              level: "A1",
              phase: "warmup",
              phases: PHASES_WARMUP,
              board: [],
              active_check: null,
              messages: [],
              active_patterns: [
                {
                  pattern_id: "pat-akk-masc",
                  description: "Uses der instead of den for masculine objects",
                  count: 2,
                  first_seen: "2026-12-09",
                  last_seen: "2026-12-10",
                  correct_streak_sessions: 0,
                  seen_in_free_talk: false,
                  status: "active",
                },
              ],
              resume_note: "Last session stopped in A1-akk-01 (speaking_drill)",
              completed: false,
              summary: null,
              stats: { total_turns: 0 },
            },
            201,
          ),
        );
      }
      if (url === "/api/live/sessions/live-abc123/turn") {
        turnCount += 1;
        if (turnCount === 1) {
          return Promise.resolve(
            sseResponse([
              { event: "delta", data: { text: "Welcome back! " } },
              { event: "sentence", data: { index: 0, markup: "Welcome back!" } },
              { event: "delta", data: { text: "{de:Ich sehe den Hund.}" } },
              { event: "sentence", data: { index: 1, markup: "{de:Ich sehe den Hund.}" } },
              {
                event: "actions",
                data: {
                  actions: [{ type: "show_block", slide_index: 0, block_index: 0 }],
                  board: [WORD_ORDER_BOARD_ITEM],
                  active_check: null,
                  phase: "warmup",
                  phases: PHASES_WARMUP,
                  evaluation: null,
                },
              },
              {
                event: "done",
                data: {
                  session_id: "live-abc123",
                  phase: "warmup",
                  completed: false,
                  say: "Welcome back! {de:Ich sehe den Hund.}",
                  summary: null,
                },
              },
            ]),
          );
        }
        return Promise.resolve(
          sseResponse([
            { event: "delta", data: { text: "Good work! Now let us look at the rule." } },
            {
              event: "sentence",
              data: { index: 0, markup: "Good work! Now let us look at the rule." },
            },
            {
              event: "actions",
              data: {
                actions: [],
                board: [WORD_ORDER_BOARD_ITEM],
                active_check: null,
                phase: "present",
                phases: PHASES_PRESENT,
                evaluation: {
                  kind: "correct",
                  correct: true,
                  checked_by: "code",
                  error_count: 0,
                },
              },
            },
            {
              event: "done",
              data: {
                session_id: "live-abc123",
                phase: "present",
                completed: false,
                say: "Good work! Now let us look at the rule.",
                summary: null,
              },
            },
          ]),
        );
      }
      if (url === "/api/speech") {
        const rawBody = typeof init?.body === "string" ? init.body : "{}";
        const parsed = JSON.parse(rawBody) as { markup?: string };
        speechMarkups.push(parsed.markup ?? "");
        return Promise.resolve(
          new Response(new Uint8Array([82, 73, 70, 70]), {
            status: 200,
            headers: { "Content-Type": "audio/wav" },
          }),
        );
      }
      if (url === "/api/live/sessions/live-abc123/end") {
        return Promise.resolve(
          jsonResponse({
            session_id: "live-abc123",
            completed: true,
            summary: {
              session_id: "live-abc123",
              date: "2026-12-10",
              taught: ["A1-akk-01"],
              wins: ["Used den Hund accurately"],
              mood: "confident",
              next_time: "Review ein vs einen next time.",
            },
          }),
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    const onReviewSlides = vi.fn();

    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <LexiconProvider apiClient={apiClient}>
          <LiveLessonView
            lessonId="A1-akk-01"
            lessonGoal="Use den, einen and keinen for masculine direct objects"
            apiClient={apiClient}
            onReviewSlides={onReviewSlides}
            onBackToCatalog={() => undefined}
          />
        </LexiconProvider>
      </AudioPlaybackProvider>,
    );

    // Wait for opening turn, whiteboard block, and memory banner.
    expect(await screen.findByTestId("board-block-0-0")).toBeInTheDocument();
    expect(screen.getByTestId("live-memory-banner")).toHaveTextContent(
      "Uses der instead of den for masculine objects",
    );
    // Voice first: the transcript stays hidden until asked for.
    expect(screen.queryByTestId("live-transcript")).not.toBeInTheDocument();
    expect(screen.getByTestId("tutor-presence")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Transcript" }));
    expect(screen.getByTestId("live-msg-tutor")).toHaveTextContent("Welcome back!");

    // First sentence was sent to /api/speech immediately.
    await waitFor(() => {
      expect(speechMarkups).toEqual(["Welcome back!"]);
    });

    // When sentence 0 ends, sentence 1 starts playing automatically.
    MockAudioElement.instances[0]?.emit("ended");
    await waitFor(() => {
      expect(speechMarkups).toEqual(["Welcome back!", "{de:Ich sehe den Hund.}"]);
    });

    // Learner replies -> barge-in stops current audio and streams next turn advancing to Present.
    fireEvent.click(screen.getByRole("button", { name: "Type" }));
    const input = screen.getByLabelText("Reply to the live tutor");
    fireEvent.change(input, { target: { value: "Ich sehe den Hund." } });
    fireEvent.click(screen.getByRole("button", { name: "Send reply" }));

    expect(await screen.findByText(/Good work! Now let us look at the rule/)).toBeInTheDocument();
    expect(screen.getByTestId("live-phase-bar")).toHaveTextContent("Present");

    // End session -> displays summary card and "Review slides" works.
    fireEvent.click(screen.getByRole("button", { name: /End session/i }));
    expect(await screen.findByTestId("live-session-summary")).toHaveTextContent(
      "Used den Hund accurately",
    );
    fireEvent.click(screen.getByRole("button", { name: "Review slides" }));
    expect(onReviewSlides).toHaveBeenCalledTimes(1);
  });

  it("opens the mic hands-free after the tutor finishes speaking and shows the tutor's own table", async () => {
    const speechMarkups: string[] = [];
    const captureStarts: SpeechCaptureCallbacks[] = [];
    setMicPermissionGrantedForTests(true);
    setSpeechCaptureStarterForTests((callbacks) => {
      captureStarts.push(callbacks);
      return Promise.resolve({
        stopAndSubmit: () => Promise.resolve(new Float32Array(1600)),
        cancel: () => Promise.resolve(),
      });
    });

    const fetchMock = vi.fn<typeof fetch>((input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/lexicon") {
        return Promise.resolve(jsonResponse({ entries: {}, forms: {} }));
      }
      if (url === "/api/live/sessions") {
        return Promise.resolve(
          jsonResponse(
            {
              session_id: "live-hf",
              lesson_id: "A1-akk-01",
              lesson_goal: "Use den for masculine direct objects",
              level: "A1",
              phase: "present",
              phases: PHASES_PRESENT,
              board: [],
              active_check: null,
              messages: [],
              active_patterns: [],
              resume_note: null,
              completed: false,
              summary: null,
              stats: {},
            },
            201,
          ),
        );
      }
      if (url === "/api/live/sessions/live-hf/turn") {
        return Promise.resolve(
          sseResponse([
            { event: "sentence", data: { index: 0, markup: "Look at this table." } },
            {
              event: "actions",
              data: {
                actions: [
                  {
                    type: "show_visual",
                    kind: "table",
                    title: "Masculine articles",
                    columns: ["Subject", "Object"],
                    rows: [{ label: "the", cells: ["der Hund", "den Hund"] }],
                    examples: [],
                  },
                ],
                board: [],
                active_check: null,
                phase: "present",
                phases: PHASES_PRESENT,
                evaluation: null,
              },
            },
            {
              event: "done",
              data: {
                session_id: "live-hf",
                phase: "present",
                completed: false,
                say: "Look at this table.",
                summary: null,
              },
            },
          ]),
        );
      }
      if (url === "/api/speech") {
        const rawBody = typeof init?.body === "string" ? init.body : "{}";
        speechMarkups.push((JSON.parse(rawBody) as { markup?: string }).markup ?? "");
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
        <LexiconProvider apiClient={apiClient}>
          <LiveLessonView
            lessonId="A1-akk-01"
            lessonGoal="Use den for masculine direct objects"
            apiClient={apiClient}
            onReviewSlides={() => undefined}
            onBackToCatalog={() => undefined}
          />
        </LexiconProvider>
      </AudioPlaybackProvider>,
    );

    const visual = await screen.findByTestId("live-visual");
    expect(visual).toHaveTextContent("Masculine articles");
    expect(visual).toHaveTextContent("den Hund");

    // While the tutor speaks the mic stays closed; it opens once the last sentence ends.
    await waitFor(() => {
      expect(speechMarkups).toEqual(["Look at this table."]);
    });
    expect(captureStarts).toHaveLength(0);
    MockAudioElement.instances[0]?.emit("ended");
    await waitFor(() => {
      expect(captureStarts).toHaveLength(1);
    });
    await waitFor(() => {
      expect(screen.getByTestId("tutor-presence")).toHaveAttribute("data-state", "listening");
    });
  });

  it("shows one focus item at a time (newest wins), navigates stage history, submits check choices, and windows transcript to last 3 lines with expand", async () => {
    window.localStorage.setItem("tutor.liveHandsFree", "false");
    window.localStorage.setItem("tutor.liveSpeakReplies", "false");
    window.localStorage.setItem("tutor.liveTranscript", "true");

    const submittedTurns: string[] = [];
    let turnCount = 0;

    const fetchMock = vi.fn<typeof fetch>((input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/lexicon") {
        return Promise.resolve(jsonResponse({ entries: {}, forms: {} }));
      }
      if (url === "/api/live/sessions") {
        return Promise.resolve(
          jsonResponse(
            {
              session_id: "live-stage-test",
              lesson_id: "A1-akk-01",
              lesson_goal: "Use den for masculine direct objects",
              level: "A1",
              phase: "present",
              phases: PHASES_PRESENT,
              board: [],
              active_check: null,
              messages: [],
              active_patterns: [],
              resume_note: null,
              completed: false,
              summary: null,
              stats: {},
            },
            201,
          ),
        );
      }
      if (url === "/api/live/sessions/live-stage-test/turn") {
        turnCount += 1;
        if (typeof init?.body === "string") {
          const parsed = JSON.parse(init.body) as { text?: string };
          if (parsed.text !== undefined && parsed.text.length > 0) {
            submittedTurns.push(parsed.text);
          }
        }
        if (turnCount === 1) {
          return Promise.resolve(
            sseResponse([
              {
                event: "actions",
                data: {
                  actions: [{ type: "show_block", slide_index: 0, block_index: 0 }],
                  board: [WORD_ORDER_BOARD_ITEM],
                  active_check: null,
                  phase: "present",
                  phases: PHASES_PRESENT,
                  evaluation: null,
                },
              },
              {
                event: "done",
                data: {
                  session_id: "live-stage-test",
                  phase: "present",
                  completed: false,
                  say: "First message. {de:Der Mann sieht den Hund.}",
                  summary: null,
                },
              },
            ]),
          );
        }
        if (turnCount === 2) {
          return Promise.resolve(
            sseResponse([
              {
                event: "actions",
                data: {
                  actions: [
                    {
                      type: "show_visual",
                      kind: "examples",
                      title: "Masculine examples",
                      columns: [],
                      rows: [],
                      examples: [
                        {
                          de: "Ich sehe den Hund.",
                          en: "I see the dog.",
                          highlight: "den Hund",
                        },
                      ],
                    },
                  ],
                  board: [WORD_ORDER_BOARD_ITEM],
                  active_check: null,
                  phase: "present",
                  phases: PHASES_PRESENT,
                  evaluation: null,
                },
              },
              {
                event: "done",
                data: {
                  session_id: "live-stage-test",
                  phase: "present",
                  completed: false,
                  say: "Second tutor reply.",
                  summary: null,
                },
              },
            ]),
          );
        }
        return Promise.resolve(
          sseResponse([
            {
              event: "actions",
              data: {
                actions: [{ type: "ask_check", item_id: "chk-akk-1" }],
                board: [WORD_ORDER_BOARD_ITEM],
                active_check: {
                  item_id: "chk-akk-1",
                  title: "Choose the article",
                  prompt_en: "Which sentence means I see the dog?",
                  prompt_de: null,
                  choices: ["Ich sehe der Hund.", "Ich sehe den Hund."],
                  blocks: [],
                },
                phase: "guided_practice",
                phases: PHASES_PRESENT,
                evaluation: null,
              },
            },
            {
              event: "done",
              data: {
                session_id: "live-stage-test",
                phase: "guided_practice",
                completed: false,
                say: "Third tutor reply.",
                summary: null,
              },
            },
          ]),
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });

    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <LexiconProvider apiClient={apiClient}>
          <LiveLessonView
            lessonId="A1-akk-01"
            lessonGoal="Use den for masculine direct objects"
            apiClient={apiClient}
            onReviewSlides={() => undefined}
            onBackToCatalog={() => undefined}
          />
        </LexiconProvider>
      </AudioPlaybackProvider>,
    );

    // Turn 1: board block is on stage; no history nav yet for a single item.
    expect(await screen.findByTestId("board-block-0-0")).toBeInTheDocument();
    expect(screen.queryByTestId("live-stage-nav")).not.toBeInTheDocument();

    // Left rail precedes right stage in DOM order.
    const rail = screen.getByLabelText("Live tutor conversation");
    const board = screen.getByTestId("live-board");
    expect(rail.compareDocumentPosition(board) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    // Turn 2: learner types -> tutor shows examples visual -> newest wins on stage.
    fireEvent.click(screen.getByRole("button", { name: "Type" }));
    const input = screen.getByLabelText("Reply to the live tutor");
    fireEvent.change(input, { target: { value: "Show me examples" } });
    fireEvent.click(screen.getByRole("button", { name: "Send reply" }));

    expect(await screen.findByTestId("live-visual")).toHaveTextContent("Masculine examples");
    expect(screen.queryByTestId("board-block-0-0")).not.toBeInTheDocument();
    expect(screen.getByTestId("live-stage-nav")).toBeInTheDocument();

    // Previous button brings back the earlier board block.
    fireEvent.click(screen.getByRole("button", { name: "Previous stage item" }));
    expect(screen.getByTestId("board-block-0-0")).toBeInTheDocument();
    expect(screen.queryByTestId("live-visual")).not.toBeInTheDocument();

    // Turn 3: tutor asks a check -> active check card wins focus; total messages = 5 -> transcript shows last 3.
    fireEvent.change(input, { target: { value: "Ready for a check" } });
    fireEvent.click(screen.getByRole("button", { name: "Send reply" }));

    const checkCard = await screen.findByTestId("live-active-check");
    expect(checkCard).toHaveTextContent("Choose the article");

    // Transcript window shows only the last 3 messages, hiding the first 2 until expanded.
    const transcript = screen.getByTestId("live-transcript");
    expect(transcript).not.toHaveTextContent("First message.");
    expect(transcript).toHaveTextContent("Third tutor reply.");

    // Expand full history inside the rail.
    fireEvent.click(screen.getByRole("button", { name: "All (5)" }));
    expect(screen.getByTestId("live-transcript")).toHaveTextContent("First message.");
    fireEvent.click(screen.getByRole("button", { name: "Recent" }));
    expect(screen.getByTestId("live-transcript")).not.toHaveTextContent("First message.");

    // Clicking a check choice submits that choice as a learner turn.
    fireEvent.click(screen.getByRole("button", { name: "Ich sehe den Hund." }));
    await waitFor(() => {
      expect(submittedTurns).toContain("Ich sehe den Hund.");
    });
  });
});
