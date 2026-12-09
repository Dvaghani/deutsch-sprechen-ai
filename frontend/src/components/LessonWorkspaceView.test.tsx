import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import { LessonWorkspaceView } from "./LessonWorkspaceView";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const BUNDLE = {
  lesson: {
    lesson_id: "A1-akk-01",
    skill_ids: ["grammar.accusative.articles"],
    level: "A1",
    goal: "Use den/einen/keinen for masculine direct objects",
    slides: [
      {
        title: "Slide one",
        explanation_en: "Explanation one.",
        examples: [],
        say_it: null,
        blocks: [],
        narration: null,
      },
      {
        title: "Slide two",
        explanation_en: "Explanation two.",
        examples: [],
        say_it: null,
        blocks: [],
        narration: null,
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

describe("LessonWorkspaceView", () => {
  it("resumes at max_slide_seen, opens Key points drawer, runs Exercises, and displays Summary mistakes", async () => {
    const onSelectLesson = vi.fn();
    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/lessons/A1-akk-01") {
        return Promise.resolve(jsonResponse(BUNDLE));
      }
      if (url === "/api/lessons/A1-akk-01/progress") {
        return Promise.resolve(
          jsonResponse({
            lesson_id: "A1-akk-01",
            slide_count: 2,
            max_slide_seen: 1,
            slides_seen: 2,
            exercise_count: 1,
            exercises_attempted: 1,
            exercises_correct_first_try: 0,
            exercises_correct: 1,
            percent: 100,
            status: "done",
            completed_at: "2026-12-09T19:00:00Z",
            mistakes: [
              {
                exercise_id: "ex-1",
                prompt_en: "Translate: I see the dog.",
                prompt_de: null,
                learner_answer: "Ich sehe der Hund.",
                expected: ["Ich sehe den Hund."],
                corrected_on_retry: true,
              },
            ],
          }),
        );
      }
      if (url === "/api/lessons?level=A1") {
        return Promise.resolve(
          jsonResponse([
            {
              lesson_id: "A1-akk-01",
              goal: "Use den/einen/keinen for masculine direct objects",
              skill_ids: ["grammar.accusative.articles"],
              slide_count: 2,
              exercise_count: 1,
              progress: {
                slides_seen: 2,
                exercises_done: 1,
                exercises_correct: 1,
                percent: 100,
                status: "done",
              },
            },
            {
              lesson_id: "A1-dativ-01",
              goal: "Use dative prepositions",
              skill_ids: ["grammar.dative"],
              slide_count: 4,
              exercise_count: 10,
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
      if (url === "/api/progress/A1-akk-01/slide") {
        return Promise.resolve(
          jsonResponse({
            slides_seen: 2,
            exercises_done: 1,
            exercises_correct: 1,
            percent: 100,
            status: "done",
          }),
        );
      }
      if (url === "/api/exercises/ex-1/check") {
        return Promise.resolve(
          jsonResponse({
            correct: true,
            matched: "Ich sehe den Hund.",
            expected: ["Ich sehe den Hund."],
          }),
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    render(
      <LessonWorkspaceView
        lessonId="A1-akk-01"
        apiClient={apiClient}
        onBack={() => undefined}
        onSelectLesson={onSelectLesson}
      />,
    );

    // Resumes at Slide 2 (index 1 from max_slide_seen).
    expect(await screen.findByRole("heading", { name: "Slide two" })).toBeInTheDocument();

    // Key points & vocab opens as an overlay dialog, not inline below the slide.
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Key points & vocab/i }));
    expect(screen.getByRole("dialog")).toHaveTextContent("der -> den");
    fireEvent.click(screen.getByRole("button", { name: /Close key points/i }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // Start over jumps back to Slide 1.
    fireEvent.click(screen.getByRole("button", { name: "Start over" }));
    expect(screen.getByRole("heading", { name: "Slide one" })).toBeInTheDocument();

    // Stage stepper switches to Exercises with exercise context in tutor panel.
    fireEvent.click(screen.getByRole("button", { name: "Exercises" }));
    expect(screen.getByText("1 / 1")).toBeInTheDocument();
    expect(screen.getByTestId("tutor-context-line")).toHaveTextContent(
      "Exercise 1 – Translate: I see the dog.",
    );

    // Complete exercise -> Summary stage shows stats, mistakes, Repeat lesson, and Next lesson.
    fireEvent.change(screen.getByLabelText("Your German exercise answer"), {
      target: { value: "Ich sehe den Hund." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    fireEvent.click(await screen.findByRole("button", { name: "See summary" }));

    expect(await screen.findByRole("heading", { name: "Review mistakes" })).toBeInTheDocument();
    expect(document.body).toHaveTextContent("Ich sehe der Hund.");
    expect(document.body).toHaveTextContent("Ich sehe den Hund.");

    fireEvent.click(screen.getByRole("button", { name: "Next lesson" }));
    expect(onSelectLesson).toHaveBeenCalledWith("A1-dativ-01");
  });
});
