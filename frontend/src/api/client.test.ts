import { describe, expect, it, vi } from "vitest";

import { ApiError, createApiClient } from "./client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("createApiClient", () => {
  it("lists lessons with progress and validates payload with Zod", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse([
        {
          lesson_id: "A1-akk-01",
          goal: "Use den/einen/keinen",
          skill_ids: ["grammar.accusative.articles"],
          slide_count: 6,
          exercise_count: 20,
          progress: {
            slides_seen: 2,
            exercises_done: 4,
            exercises_correct: 3,
            percent: 23,
            status: "in_progress",
          },
        },
      ]),
    );
    const client = createApiClient({ fetchImpl: fetchMock });

    const lessons = await client.listLessons("A1");
    expect(lessons).toHaveLength(1);
    expect(lessons[0]?.lesson_id).toBe("A1-akk-01");
    expect(lessons[0]?.progress.percent).toBe(23);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/lessons?level=A1",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("fetches level progress, lesson progress, and records slides seen", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse({
          level: "A1",
          lesson_count: 37,
          lessons_done: 2,
          lessons_in_progress: 1,
          percent: 7,
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          lesson_id: "A1-akk-01",
          slide_count: 6,
          max_slide_seen: 2,
          slides_seen: 3,
          exercise_count: 10,
          exercises_attempted: 1,
          exercises_correct_first_try: 0,
          exercises_correct: 1,
          percent: 25,
          status: "in_progress",
          completed_at: null,
          mistakes: [],
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          slides_seen: 4,
          exercises_done: 1,
          exercises_correct: 1,
          percent: 31,
          status: "in_progress",
        }),
      );
    const client = createApiClient({ fetchImpl: fetchMock });

    const levelProg = await client.getLevelProgress("A1");
    expect(levelProg.percent).toBe(7);

    const detail = await client.getLessonProgress("A1-akk-01");
    expect(detail.max_slide_seen).toBe(2);

    const updated = await client.recordSlideSeen("A1-akk-01", 3);
    expect(updated.slides_seen).toBe(4);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/progress/A1-akk-01/slide",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ slide_index: 3 }),
      }),
    );
  });

  it("checks typed exercise answers with POST /api/exercises/{id}/check", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse({
        correct: true,
        matched: "Ich habe einen Hund.",
        expected: ["Ich habe einen Hund."],
      }),
    );
    const client = createApiClient({ fetchImpl: fetchMock });

    const result = await client.checkExercise("ex-8812", "Ich habe einen Hund.");
    expect(result.correct).toBe(true);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/exercises/ex-8812/check",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ answer: "Ich habe einen Hund.", source: "typed" }),
      }),
    );
  });

  it("asks the AI tutor and synthesises speech WAV", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse({ reply: "Only masculine changes. {de:Ich sehe den Hund.}" }),
      )
      .mockResolvedValueOnce(
        new Response(new Uint8Array([82, 73, 70, 70]), {
          status: 200,
          headers: { "Content-Type": "audio/wav" },
        }),
      );
    const client = createApiClient({ fetchImpl: fetchMock });

    const tutorReply = await client.askTutor({
      lesson_id: "A1-akk-01",
      slide_index: 0,
      exercise_id: null,
      question: "Why den?",
      history: [],
    });
    expect(tutorReply.reply).toContain("{de:Ich sehe den Hund.}");

    const wav = await client.synthesizeSpeech(tutorReply.reply);
    expect(wav.size).toBe(4);
  });

  it("throws a typed validation ApiError when Zod validation fails", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse([{ lesson_id: "A1-akk-01", goal: "" }]));
    const client = createApiClient({ fetchImpl: fetchMock });

    await expect(client.listLessons("A1")).rejects.toSatisfy(
      (error: unknown) => error instanceof ApiError && error.kind === "validation",
    );
  });

  it("throws a typed http ApiError with server detail on non-2xx responses", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse({ detail: "The tutor is busy." }, 503));
    const client = createApiClient({ fetchImpl: fetchMock });

    await expect(client.getLesson("A1-akk-01")).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof ApiError &&
        error.kind === "http" &&
        error.status === 503 &&
        error.message === "The tutor is busy.",
    );
  });

  it("throws a typed network ApiError when fetch rejects", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockRejectedValue(new TypeError("Failed to fetch"));
    const client = createApiClient({ fetchImpl: fetchMock });

    await expect(client.listLessons("A1")).rejects.toSatisfy(
      (error: unknown) => error instanceof ApiError && error.kind === "network",
    );
  });

  it("builds narration, say, and picture URLs according to the contract", () => {
    const client = createApiClient();
    expect(client.narrationStepAudioUrl("A1-akk-01", 2, 1)).toBe(
      "/api/narration/A1-akk-01/2/1.wav",
    );
    expect(client.narrationCheckAudioUrl("A1-akk-01", 2, 0)).toBe(
      "/api/narration/A1-akk-01/2/check/0.wav",
    );
    expect(client.sayAudioUrl("de", "  Ich  sehe den Hund. ")).toBe(
      "/api/say?lang=de&text=Ich+sehe+den+Hund.",
    );
    expect(client.sayAudioUrl("de", "Hallo!", { role: "male", variant: 1 })).toBe(
      "/api/say?lang=de&text=Hallo%21&voice=male&variant=1",
    );
    expect(client.pictureUrl("red_apple")).toBe("/pictures/red_apple.svg");
  });

  it("fetches and Zod-validates GET /api/lexicon and GET /api/speech/usage", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse({
          entries: {
            Hund_n: {
              lemma_id: "Hund_n",
              lemma: "Hund",
              pos: "noun",
              gender: "m",
              plural: "Hunde",
              en: ["dog"],
            },
          },
          forms: {
            hund: [{ lemma_id: "Hund_n" }],
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          today: { total_chars: 42, by_backend: { google: 42 } },
          month: { total_chars: 120, by_backend: { google: 120 } },
        }),
      );
    const client = createApiClient({ fetchImpl: fetchMock });

    const lexicon = await client.getLexicon();
    expect(lexicon.entries.Hund_n?.lemma).toBe("Hund");
    expect(lexicon.entries.Hund_n?.irregular).toBe(false);
    expect(lexicon.forms.hund?.[0]?.note_en).toBeNull();

    const usage = await client.getSpeechUsage();
    expect(usage.today.total_chars).toBe(42);
    expect(usage.month.by_backend.google).toBe(120);
  });
});
