import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import { AudioSettingsSchema } from "./schemas";
import {
  clearStoredTutorModel,
  effectiveTutorModel,
  readStoredTutorModel,
  startLiveSessionWithStoredModel,
  writeStoredTutorModel,
} from "./tutorModel";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SNAPSHOT = {
  session_id: "live-1",
  lesson_id: "A1-akk-01",
  level: "A1",
  lesson_goal: "Goal",
  phase: "warmup",
  completed: false,
  phases: [],
  messages: [],
  board: [],
  active_check: null,
  summary: null,
};

beforeEach(() => {
  window.localStorage.clear();
  clearStoredTutorModel();
});

afterEach(() => {
  vi.restoreAllMocks();
});

function sentBody(fetchMock: ReturnType<typeof vi.fn<typeof fetch>>, call: number): unknown {
  const body = fetchMock.mock.calls[call]?.[1]?.body;
  return JSON.parse(typeof body === "string" ? body : "null");
}

describe("stored tutor model", () => {
  it("round-trips through localStorage", () => {
    writeStoredTutorModel("gpt");
    expect(readStoredTutorModel()).toBe("gpt");
    clearStoredTutorModel();
    expect(readStoredTutorModel()).toBeNull();
  });

  it("falls back to memory when localStorage throws", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    writeStoredTutorModel("gpt");
    expect(readStoredTutorModel()).toBe("gpt");
  });

  it("prefers the stored model only while the server still offers it", () => {
    const options = [{ value: "a" }, { value: "b" }];
    expect(effectiveTutorModel("b", options, "a")).toBe("b");
    expect(effectiveTutorModel("gone", options, "a")).toBe("a");
    expect(effectiveTutorModel(null, options, "a")).toBe("a");
  });
});

describe("starting a live session with the stored model", () => {
  it("sends llm_model when a model is stored and omits it otherwise", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockImplementation(() => Promise.resolve(jsonResponse(SNAPSHOT, 201)));
    const client = createApiClient({ fetchImpl: fetchMock });

    await startLiveSessionWithStoredModel(client, "A1-akk-01");
    writeStoredTutorModel("gpt");
    await startLiveSessionWithStoredModel(client, "A1-akk-01");

    expect(sentBody(fetchMock, 0)).toEqual({ lesson_id: "A1-akk-01" });
    expect(sentBody(fetchMock, 1)).toEqual({ lesson_id: "A1-akk-01", llm_model: "gpt" });
  });

  it("forgets a model the server rejects and retries with the default", async () => {
    writeStoredTutorModel("retired");
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ detail: "Unknown tutor model" }, 422))
      .mockResolvedValueOnce(jsonResponse(SNAPSHOT, 201));
    const client = createApiClient({ fetchImpl: fetchMock });

    const snapshot = await startLiveSessionWithStoredModel(client, "A1-akk-01");

    expect(snapshot.session_id).toBe("live-1");
    expect(sentBody(fetchMock, 1)).toEqual({ lesson_id: "A1-akk-01" });
    expect(readStoredTutorModel()).toBeNull();
  });
});

describe("audio settings schema", () => {
  const base = {
    current: {
      stt: "whisper",
      google_persona: "Charon",
      female_persona: "Kore",
      male_persona: "Orus",
    },
    options: {
      stt: [],
      tts: { value: "google", label: "G", available: true, reason: null, billed: true },
      google_personas: [],
      female_personas: [],
      male_personas: [],
    },
    stt_switching: null,
    public_mode: false,
  };

  it("parses the llm options", () => {
    const parsed = AudioSettingsSchema.parse({
      ...base,
      llm: { default: "a", options: [{ value: "a", label: "Model A" }] },
    });
    expect(parsed.llm.options[0]?.label).toBe("Model A");
  });

  it("rejects a response without llm or with unknown fields", () => {
    expect(AudioSettingsSchema.safeParse(base).success).toBe(false);
    expect(
      AudioSettingsSchema.safeParse({
        ...base,
        llm: { default: "a", options: [{ value: "a", label: "A", extra: 1 }] },
      }).success,
    ).toBe(false);
  });
});
