import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import type { Exercise } from "../domain/schemas";
import { WritingDrillPane } from "./WritingDrillPane";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_EXERCISES: readonly Exercise[] = [
  {
    exercise_id: "ex-1",
    lesson_id: "A1-akk-01",
    skill_id: "grammar.accusative.articles",
    mode: "speak",
    type: "translate",
    prompt_en: "Say: I see the dog.",
    prompt_de: null,
    expected: ["Ich sehe den Hund."],
    wrong_answers: ["Ich sehe der Hund."],
    accept_rule: null,
    hint_en: "Hund is masculine.",
    difficulty: 1,
    blocks: [],
    choices: [],
    audio_de: null,
  },
  {
    exercise_id: "ex-2",
    lesson_id: "A1-akk-01",
    skill_id: "grammar.accusative.articles",
    mode: "write",
    type: "multiple_choice",
    prompt_en: "Choose the correct sentence.",
    prompt_de: null,
    expected: ["Ich habe einen Hund."],
    wrong_answers: [],
    accept_rule: null,
    hint_en: null,
    difficulty: 1,
    blocks: [],
    choices: ["Ich habe ein Hund.", "Ich habe einen Hund."],
    audio_de: null,
  },
  {
    exercise_id: "ex-3",
    lesson_id: "A1-akk-01",
    skill_id: "grammar.accusative.articles",
    mode: "listen",
    type: "dictation",
    prompt_en: "Type what you hear.",
    prompt_de: null,
    expected: ["Guten Morgen."],
    wrong_answers: [],
    accept_rule: null,
    hint_en: null,
    difficulty: 2,
    blocks: [],
    choices: [],
    audio_de: "Guten Morgen.",
  },
];

describe("WritingDrillPane", () => {
  it("runs typed, multiple-choice, and listen exercises against the check API", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse({
          correct: false,
          matched: null,
          expected: ["Ich sehe den Hund."],
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          correct: true,
          matched: "Ich sehe den Hund.",
          expected: ["Ich sehe den Hund."],
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          correct: true,
          matched: "Ich habe einen Hund.",
          expected: ["Ich habe einen Hund."],
        }),
      );

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    render(
      <WritingDrillPane lessonId="A1-akk-01" exercises={SAMPLE_EXERCISES} apiClient={apiClient} />,
    );

    // Exercise 1: working mic next to text input.
    expect(screen.getByRole("button", { name: /speak answer/i })).toBeEnabled();
    const input = screen.getByLabelText("Your German exercise answer");
    fireEvent.change(input, { target: { value: "Ich sehe der Hund." } });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    // Soft feedback on incorrect answer.
    const feedback = await screen.findByRole("status");
    expect(feedback).toHaveTextContent(/Almost there/i);
    expect(feedback).toHaveTextContent("Ich sehe den Hund.");

    // Retry with correct answer.
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    fireEvent.change(input, { target: { value: "Ich sehe den Hund." } });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText(/Nice work/i)).toBeInTheDocument();

    // Advance to Exercise 2 (multiple choice).
    fireEvent.click(screen.getByRole("button", { name: "Next exercise" }));
    expect(screen.getByText("2 / 3")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Ich habe einen Hund." }));
    expect(await screen.findByText(/Nice work/i)).toBeInTheDocument();

    // Advance to Exercise 3 (listen dictation with enabled play button using German TTS).
    fireEvent.click(screen.getByRole("button", { name: "Next exercise" }));
    expect(screen.getByRole("button", { name: "Play listening prompt audio" })).toBeEnabled();
  });

  it("shows a clear error state when the API response fails Zod validation", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ wrong_shape: true }));
    const apiClient = createApiClient({ fetchImpl: fetchMock });

    render(
      <WritingDrillPane
        lessonId="A1-akk-01"
        exercises={SAMPLE_EXERCISES.slice(0, 1)}
        apiClient={apiClient}
      />,
    );

    fireEvent.change(screen.getByLabelText("Your German exercise answer"), {
      target: { value: "Ich sehe den Hund." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /did not match the expected schema/i,
    );
  });
});
