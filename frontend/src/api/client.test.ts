import { describe, expect, it, vi } from "vitest";

import { ApiError, createApiClient } from "./client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("createApiClient", () => {
  it("lists lessons and validates payload with Zod", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse([
        {
          lesson_id: "A1-akk-01",
          goal: "Use den/einen/keinen",
          skill_ids: ["grammar.accusative.articles"],
          slide_count: 6,
          exercise_count: 20,
        },
      ]),
    );
    const client = createApiClient({ fetchImpl: fetchMock });

    const lessons = await client.listLessons("A1");
    expect(lessons).toHaveLength(1);
    expect(lessons[0]?.lesson_id).toBe("A1-akk-01");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/lessons?level=A1",
      expect.objectContaining({ method: "GET" }),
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

  it("throws a typed validation ApiError when Zod validation fails", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse([{ lesson_id: "A1-akk-01", goal: "" }]));
    const client = createApiClient({ fetchImpl: fetchMock });

    await expect(client.listLessons("A1")).rejects.toSatisfy(
      (error: unknown) => error instanceof ApiError && error.kind === "validation",
    );
  });

  it("throws a typed http ApiError on non-2xx responses", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({}, 503));
    const client = createApiClient({ fetchImpl: fetchMock });

    await expect(client.getLesson("A1-akk-01")).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof ApiError && error.kind === "http" && error.status === 503,
    );
  });

  it("throws a typed network ApiError when fetch rejects", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockRejectedValue(new TypeError("Failed to fetch"));
    const client = createApiClient({ fetchImpl: fetchMock });

    await expect(client.listLessons("A1")).rejects.toSatisfy(
      (error: unknown) => error instanceof ApiError && error.kind === "network",
    );
  });

  it("builds narration and picture URLs according to the contract", () => {
    const client = createApiClient();
    expect(client.narrationStepAudioUrl("A1-akk-01", 2, 1)).toBe(
      "/api/narration/A1-akk-01/2/1.wav",
    );
    expect(client.narrationCheckAudioUrl("A1-akk-01", 2, 0)).toBe(
      "/api/narration/A1-akk-01/2/check/0.wav",
    );
    expect(client.pictureUrl("red_apple")).toBe("/pictures/red_apple.svg");
  });
});
