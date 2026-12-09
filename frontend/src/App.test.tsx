import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "./api/client";
import App from "./App";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_BUNDLE = {
  lesson: {
    lesson_id: "A1-akk-01",
    skill_ids: ["grammar.accusative.articles"],
    level: "A1",
    goal: "Use den/einen/keinen for masculine direct objects",
    slides: [
      {
        title: "Who does what to whom",
        explanation_en: "The direct object changes der to den for masculine nouns.",
        examples: [{ de: "Ich sehe den Hund.", en: "I see the dog.", highlight: ["den"] }],
        say_it: "Ich habe einen Bruder.",
        blocks: [],
        narration: {
          steps: [
            {
              say: "Look at this example. {de:Ich sehe den Hund.}",
              cue: { target: "example", index: 0 },
            },
          ],
          checks: [{ question: "Say: I see the dog.", expected: ["Ich sehe den Hund."] }],
        },
      },
    ],
    key_points: ["der -> den"],
    vocab: [{ de: "der Hund", en: "dog", audio: false, picture: "dog" }],
  },
  exercises: [
    {
      exercise_id: "ex-1",
      lesson_id: "A1-akk-01",
      skill_id: "grammar.accusative.articles",
      mode: "write",
      type: "translate",
      prompt_en: "Translate: I see the dog.",
      expected: ["Ich sehe den Hund."],
      difficulty: 1,
    },
  ],
};

describe("App shell", () => {
  afterEach(() => {
    window.location.hash = "";
  });

  it("renders level picker, progress bars, slides-then-exercises workspace, tutor panel, and block gallery", async () => {
    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/lessons?level=A1") {
        return Promise.resolve(
          jsonResponse([
            {
              lesson_id: "A1-akk-01",
              goal: "Use den/einen/keinen for masculine direct objects",
              skill_ids: ["grammar.accusative.articles"],
              slide_count: 1,
              exercise_count: 1,
              progress: {
                slides_seen: 0,
                exercises_done: 0,
                exercises_correct: 0,
                percent: 0,
                status: "not_started",
              },
            },
          ]),
        );
      }
      if (url === "/api/levels/A1/progress") {
        return Promise.resolve(
          jsonResponse({
            level: "A1",
            lesson_count: 1,
            lessons_done: 0,
            lessons_in_progress: 0,
            percent: 0,
          }),
        );
      }
      if (url === "/api/lessons?level=A2") {
        return Promise.resolve(jsonResponse([]));
      }
      if (url === "/api/levels/A2/progress") {
        return Promise.resolve(
          jsonResponse({
            level: "A2",
            lesson_count: 0,
            lessons_done: 0,
            lessons_in_progress: 0,
            percent: 0,
          }),
        );
      }
      if (url === "/api/lessons/A1-akk-01") {
        return Promise.resolve(jsonResponse(SAMPLE_BUNDLE));
      }
      if (url === "/api/lessons/A1-akk-01/progress") {
        return Promise.resolve(
          jsonResponse({
            lesson_id: "A1-akk-01",
            slide_count: 1,
            max_slide_seen: null,
            slides_seen: 0,
            exercise_count: 1,
            exercises_attempted: 0,
            exercises_correct_first_try: 0,
            exercises_correct: 0,
            percent: 0,
            status: "not_started",
            completed_at: null,
            mistakes: [],
          }),
        );
      }
      if (url === "/api/progress/A1-akk-01/slide") {
        return Promise.resolve(
          jsonResponse({
            slides_seen: 1,
            exercises_done: 0,
            exercises_correct: 0,
            percent: 50,
            status: "in_progress",
          }),
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    render(<App apiClient={apiClient} />);

    // A1 lessons and level progress bar load.
    expect(
      await screen.findByText("Use den/einen/keinen for masculine direct objects"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("level-progress-card")).toBeInTheDocument();

    // Switching to A2 shows an empty state.
    fireEvent.click(screen.getByRole("tab", { name: "A2" }));
    expect(await screen.findByText("No A2 lessons yet")).toBeInTheDocument();

    // Opening the lesson shows Slides first + Transcript & Tutor panel (exercises come after).
    fireEvent.click(screen.getByRole("tab", { name: "A1" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start" }));
    expect(
      await screen.findByRole("heading", { name: "Who does what to whom" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("transcript-panel")).toBeInTheDocument();
    expect(screen.getByTestId("tutor-context-line")).toHaveTextContent(
      "Slide 1 – Who does what to whom",
    );
    expect(screen.queryByText("Translate: I see the dog.")).not.toBeInTheDocument();

    // Moving to Exercises stage reveals the centered exercise card.
    fireEvent.click(screen.getByRole("button", { name: "Start exercises" }));
    expect(await screen.findByText("Translate: I see the dog.")).toBeInTheDocument();

    // Return to catalog, then navigate to Block Gallery to render all 12 blocks.
    fireEvent.click(screen.getByRole("button", { name: "Lessons" }));
    fireEvent.click(await screen.findByRole("link", { name: "Block Gallery" }));
    expect(
      await screen.findByRole("heading", { name: "Lesson Block Gallery" }),
    ).toBeInTheDocument();
  });

  it("displays an error alert when the lesson list fails Zod validation", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ invalid: "payload" }));
    const apiClient = createApiClient({ fetchImpl: fetchMock });

    render(<App apiClient={apiClient} />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /did not match the expected schema/i,
    );
  });
});
