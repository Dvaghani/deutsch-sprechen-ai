/**
 * Typed HTTP API client for the backend.
 *
 * Every JSON response is validated at the boundary with Zod.
 * Network calls enforce a bounded timeout and support caller cancellation.
 */

import { z } from "zod";

import {
  AudioChoicesUpdateSchema,
  AudioSettingsSchema,
  EndLiveSessionResponseSchema,
  ExerciseCheckRequestSchema,
  ExerciseCheckResponseSchema,
  LessonBundleSchema,
  LessonProgressDetailSchema,
  LessonProgressSummarySchema,
  LessonSummaryListSchema,
  LevelProgressSummarySchema,
  LexiconSchema,
  LiveActionsEventSchema,
  LiveDeltaEventSchema,
  LiveDoneEventSchema,
  LiveErrorEventSchema,
  LiveNoSpeechEventSchema,
  LiveReplaceEventSchema,
  LiveSentenceEventSchema,
  LiveSessionSnapshotSchema,
  LiveTranscriptEventSchema,
  SlideProgressRequestSchema,
  SpeechRequestSchema,
  SttResponseSchema,
  TtsUsageSummarySchema,
  TutorAskRequestSchema,
  TutorAskResponseSchema,
  type AudioChoicesUpdate,
  type AudioSettings,
  type CefrLevel,
  type EndLiveSessionResponse,
  type ExerciseCheckResponse,
  type LessonBundle,
  type LessonProgressDetail,
  type LessonProgressSummary,
  type LessonSummary,
  type LevelProgressSummary,
  type Lexicon,
  type LiveActionsEvent,
  type LiveDoneEvent,
  type LiveSessionSnapshot,
  type LiveTranscriptEvent,
  type SttResponse,
  type TtsUsageSummary,
  type TutorAskRequest,
  type TutorAskResponse,
} from "../domain/schemas";
import { LEARNER_ID_HEADER, getLearnerId } from "./learnerId";
import type { SayVoice } from "../domain/dialogueVoices";
import type { SpeechLanguage } from "../domain/speechMarkup";

export const DEFAULT_REQUEST_TIMEOUT_MS = 10_000;
export const SPEECH_REQUEST_TIMEOUT_MS = 30_000;
export const TUTOR_REQUEST_TIMEOUT_MS = 95_000;
// Switching speech model loads it from disk, which can take a while on a slow laptop.
export const AUDIO_SWITCH_TIMEOUT_MS = 120_000;

export type ApiErrorKind = "network" | "timeout" | "http" | "validation";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly details: string | null;

  constructor(
    kind: ApiErrorKind,
    message: string,
    options?: { readonly status?: number; readonly details?: string; readonly cause?: unknown },
  ) {
    super(message, { cause: options?.cause });
    this.name = "ApiError";
    this.kind = kind;
    this.status = options?.status ?? null;
    this.details = options?.details ?? null;
  }
}

/** GET /api/say query; no voice means the narrator, which the server also assumes. */
function sayQuery(lang: SpeechLanguage, text: string, voice?: SayVoice): URLSearchParams {
  const query = new URLSearchParams({ lang, text: text.trim().replace(/\s+/g, " ") });
  if (voice !== undefined) {
    query.set("voice", voice.role);
    query.set("variant", String(voice.variant));
  }
  return query;
}

export interface LiveTurnStreamRequest {
  readonly text: string;
  readonly source?: "text" | "speech";
  readonly opening?: boolean;
}

export interface LiveTurnStreamHandlers {
  /** Audio turns only: the recognised text, always the first event. */
  readonly onTranscript?: (event: LiveTranscriptEvent) => void;
  /** Audio turns only: nothing intelligible was said; the stream ends and nothing was saved. */
  readonly onNoSpeech?: () => void;
  readonly onDelta?: (text: string) => void;
  readonly onSentence?: (index: number, markup: string) => void;
  readonly onReplace?: (say: string) => void;
  readonly onActions?: (event: LiveActionsEvent) => void;
  readonly onDone?: (event: LiveDoneEvent) => void;
  readonly onError?: (detail: string) => void;
}

export interface ApiClient {
  listLessons(level: CefrLevel, signal?: AbortSignal): Promise<readonly LessonSummary[]>;
  getLevelProgress(level: CefrLevel, signal?: AbortSignal): Promise<LevelProgressSummary>;
  getLesson(lessonId: string, signal?: AbortSignal): Promise<LessonBundle>;
  getLessonProgress(lessonId: string, signal?: AbortSignal): Promise<LessonProgressDetail>;
  recordSlideSeen(
    lessonId: string,
    slideIndex: number,
    signal?: AbortSignal,
  ): Promise<LessonProgressSummary>;
  checkExercise(
    exerciseId: string,
    answer: string,
    signal?: AbortSignal,
  ): Promise<ExerciseCheckResponse>;
  askTutor(request: TutorAskRequest, signal?: AbortSignal): Promise<TutorAskResponse>;
  startLiveSession(
    lessonId: string,
    signal?: AbortSignal,
    llmModel?: string | null,
  ): Promise<LiveSessionSnapshot>;
  getLiveSession(sessionId: string, signal?: AbortSignal): Promise<LiveSessionSnapshot>;
  endLiveSession(sessionId: string, signal?: AbortSignal): Promise<EndLiveSessionResponse>;
  streamLiveTurn(
    sessionId: string,
    request: LiveTurnStreamRequest,
    handlers: LiveTurnStreamHandlers,
    signal?: AbortSignal,
  ): Promise<void>;
  /** Spoken turn: uploads the 16 kHz mono WAV; the backend transcribes, checks and streams the reply. */
  streamLiveAudioTurn(
    sessionId: string,
    wavBlob: Blob,
    handlers: LiveTurnStreamHandlers,
    signal?: AbortSignal,
  ): Promise<void>;
  synthesizeSpeech(markup: string, signal?: AbortSignal): Promise<Blob>;
  transcribeSpeech(wavBlob: Blob, signal?: AbortSignal): Promise<SttResponse>;
  getLexicon(signal?: AbortSignal): Promise<Lexicon>;
  getAudioSettings(signal?: AbortSignal): Promise<AudioSettings>;
  updateAudioSettings(update: AudioChoicesUpdate, signal?: AbortSignal): Promise<AudioSettings>;
  getSpeechUsage(signal?: AbortSignal): Promise<TtsUsageSummary>;
  sayAudioUrl(lang: SpeechLanguage, text: string, voice?: SayVoice): string;
  fetchSayAudio(
    lang: SpeechLanguage,
    text: string,
    signal?: AbortSignal,
    voice?: SayVoice,
  ): Promise<Blob>;
  fetchAudioUrl(url: string, signal?: AbortSignal): Promise<Blob>;
  narrationStepAudioUrl(lessonId: string, slideIndex: number, stepIndex: number): string;
  narrationCheckAudioUrl(lessonId: string, slideIndex: number, checkIndex: number): string;
  pictureUrl(pictureId: string): string;
}

export interface ApiClientOptions {
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof fetch;
  readonly timeoutMs?: number;
  /** The id sent as X-Learner-Id on every request; defaults to this browser's stored id. */
  readonly learnerId?: () => string;
}

/** Request options whose headers are a plain record, so the learner id header can be added. */
type PlainHeadersInit = Omit<RequestInit, "headers"> & {
  readonly headers?: Readonly<Record<string, string>>;
};

function formatZodIssues(error: z.ZodError): string {
  return error.issues
    .map((issue) => {
      const path = issue.path.length > 0 ? issue.path.join(".") : "(root)";
      return `${path}: ${issue.message}`;
    })
    .join("; ");
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

function normalizeBaseUrl(baseUrl: string): string {
  return baseUrl.endsWith("/") ? baseUrl.slice(0, -1) : baseUrl;
}

async function readErrorDetail(response: Response): Promise<string | null> {
  try {
    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.includes("application/json")) {
      return null;
    }
    const body: unknown = await response.json();
    if (
      body !== null &&
      typeof body === "object" &&
      "detail" in body &&
      typeof body.detail === "string" &&
      body.detail.trim().length > 0
    ) {
      return body.detail;
    }
  } catch {
    return null;
  }
  return null;
}

function dispatchSseBlock(rawBlock: string, handlers: LiveTurnStreamHandlers): void {
  let eventName = "message";
  const dataLines: string[] = [];
  for (const rawLine of rawBlock.split(/\r?\n/)) {
    if (rawLine.startsWith("event:")) {
      eventName = rawLine.slice("event:".length).trim();
    } else if (rawLine.startsWith("data:")) {
      dataLines.push(rawLine.slice("data:".length).trimStart());
    }
  }
  if (dataLines.length === 0) {
    return;
  }
  let parsedJson: unknown;
  try {
    parsedJson = JSON.parse(dataLines.join("\n"));
  } catch {
    return;
  }
  if (eventName === "transcript") {
    const res = LiveTranscriptEventSchema.safeParse(parsedJson);
    if (res.success) {
      handlers.onTranscript?.(res.data);
    }
  } else if (eventName === "no_speech") {
    if (LiveNoSpeechEventSchema.safeParse(parsedJson).success) {
      handlers.onNoSpeech?.();
    }
  } else if (eventName === "delta") {
    const res = LiveDeltaEventSchema.safeParse(parsedJson);
    if (res.success) {
      handlers.onDelta?.(res.data.text);
    }
  } else if (eventName === "sentence") {
    const res = LiveSentenceEventSchema.safeParse(parsedJson);
    if (res.success) {
      handlers.onSentence?.(res.data.index, res.data.markup);
    }
  } else if (eventName === "replace") {
    const res = LiveReplaceEventSchema.safeParse(parsedJson);
    if (res.success) {
      handlers.onReplace?.(res.data.say);
    }
  } else if (eventName === "actions") {
    const res = LiveActionsEventSchema.safeParse(parsedJson);
    if (res.success) {
      handlers.onActions?.(res.data);
    }
  } else if (eventName === "done") {
    const res = LiveDoneEventSchema.safeParse(parsedJson);
    if (res.success) {
      handlers.onDone?.(res.data);
    }
  } else if (eventName === "error") {
    const res = LiveErrorEventSchema.safeParse(parsedJson);
    if (res.success) {
      handlers.onError?.(res.data.detail);
    }
  }
}

export function pictureUrl(pictureId: string): string {
  return `/pictures/${encodeURIComponent(pictureId)}.svg`;
}

export function createApiClient(options: ApiClientOptions = {}): ApiClient {
  const baseUrl = normalizeBaseUrl(options.baseUrl ?? "");
  const fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis);
  const defaultTimeoutMs = options.timeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS;
  const learnerId = options.learnerId ?? getLearnerId;

  async function executeFetch(
    path: string,
    init: PlainHeadersInit,
    callerSignal?: AbortSignal,
    overrideTimeoutMs?: number,
  ): Promise<Response> {
    const timeoutMs = overrideTimeoutMs ?? defaultTimeoutMs;
    const controller = new AbortController();
    const timeoutState = { timedOut: false };

    const onCallerAbort = () => {
      controller.abort();
    };
    if (callerSignal?.aborted) {
      controller.abort();
    } else if (callerSignal !== undefined) {
      callerSignal.addEventListener("abort", onCallerAbort, { once: true });
    }

    const timer = globalThis.setTimeout(() => {
      timeoutState.timedOut = true;
      controller.abort();
    }, timeoutMs);

    let response: Response;
    try {
      response = await fetchImpl(`${baseUrl}${path}`, {
        ...init,
        headers: { ...init.headers, [LEARNER_ID_HEADER]: learnerId() },
        signal: controller.signal,
      });
    } catch (error) {
      if (timeoutState.timedOut) {
        throw new ApiError("timeout", `Request timed out after ${String(timeoutMs)} ms (${path})`, {
          cause: error,
        });
      }
      if (isAbortError(error) && callerSignal?.aborted) {
        throw error;
      }
      throw new ApiError(
        "network",
        "Could not reach the tutor backend. Make sure the server is running and try again.",
        { details: error instanceof Error ? error.message : String(error), cause: error },
      );
    } finally {
      globalThis.clearTimeout(timer);
      callerSignal?.removeEventListener("abort", onCallerAbort);
    }

    if (!response.ok) {
      const detail = await readErrorDetail(response);
      throw new ApiError(
        "http",
        detail ??
          `Server returned HTTP ${String(response.status)} ${response.statusText || "Error"}`,
        { status: response.status, details: path },
      );
    }

    return response;
  }

  async function requestJson<TSchema extends z.ZodType>(
    path: string,
    schema: TSchema,
    init: PlainHeadersInit,
    callerSignal?: AbortSignal,
    overrideTimeoutMs?: number,
  ): Promise<z.infer<TSchema>> {
    const response = await executeFetch(path, init, callerSignal, overrideTimeoutMs);

    let rawData: unknown;
    try {
      rawData = await response.json();
    } catch (error) {
      throw new ApiError("validation", "Server returned invalid JSON.", {
        details: error instanceof Error ? error.message : String(error),
        cause: error,
      });
    }

    const parsed = schema.safeParse(rawData);
    if (!parsed.success) {
      throw new ApiError("validation", "Server response did not match the expected schema.", {
        details: formatZodIssues(parsed.error),
        cause: parsed.error,
      });
    }

    return parsed.data;
  }

  async function streamSse(
    path: string,
    init: PlainHeadersInit,
    handlers: LiveTurnStreamHandlers,
    signal?: AbortSignal,
  ): Promise<void> {
    const response = await executeFetch(
      path,
      init,
      signal,
      options.timeoutMs ?? TUTOR_REQUEST_TIMEOUT_MS,
    );

    if (response.body === null) {
      const fullText = await response.text();
      for (const block of fullText.split(/\r?\n\r?\n/)) {
        if (block.trim().length > 0) {
          dispatchSseBlock(block, handlers);
        }
      }
      return;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    try {
      let finished = false;
      while (!finished) {
        const { done, value } = await reader.read();
        if (done) {
          finished = true;
          continue;
        }
        buffer += decoder.decode(value, { stream: true });
        const blocks = buffer.split(/\r?\n\r?\n/);
        buffer = blocks.pop() ?? "";
        for (const block of blocks) {
          if (block.trim().length > 0) {
            dispatchSseBlock(block, handlers);
          }
        }
      }
      buffer += decoder.decode();
      if (buffer.trim().length > 0) {
        dispatchSseBlock(buffer, handlers);
      }
    } finally {
      try {
        reader.releaseLock();
      } catch {
        // Reader may already be closed/released on abort.
      }
    }
  }

  return {
    listLessons(level: CefrLevel, signal?: AbortSignal): Promise<readonly LessonSummary[]> {
      const query = new URLSearchParams({ level });
      return requestJson(
        `/api/lessons?${query.toString()}`,
        LessonSummaryListSchema,
        { method: "GET", headers: { Accept: "application/json" } },
        signal,
      );
    },

    getLevelProgress(level: CefrLevel, signal?: AbortSignal): Promise<LevelProgressSummary> {
      return requestJson(
        `/api/levels/${encodeURIComponent(level)}/progress`,
        LevelProgressSummarySchema,
        { method: "GET", headers: { Accept: "application/json" } },
        signal,
      );
    },

    getLesson(lessonId: string, signal?: AbortSignal): Promise<LessonBundle> {
      return requestJson(
        `/api/lessons/${encodeURIComponent(lessonId)}`,
        LessonBundleSchema,
        { method: "GET", headers: { Accept: "application/json" } },
        signal,
      );
    },

    getLessonProgress(lessonId: string, signal?: AbortSignal): Promise<LessonProgressDetail> {
      return requestJson(
        `/api/lessons/${encodeURIComponent(lessonId)}/progress`,
        LessonProgressDetailSchema,
        { method: "GET", headers: { Accept: "application/json" } },
        signal,
      );
    },

    recordSlideSeen(
      lessonId: string,
      slideIndex: number,
      signal?: AbortSignal,
    ): Promise<LessonProgressSummary> {
      const payload = SlideProgressRequestSchema.parse({ slide_index: slideIndex });
      return requestJson(
        `/api/progress/${encodeURIComponent(lessonId)}/slide`,
        LessonProgressSummarySchema,
        {
          method: "POST",
          headers: {
            Accept: "application/json",
            "Content-Type": "application/json",
          },
          body: JSON.stringify(payload),
        },
        signal,
      );
    },

    checkExercise(
      exerciseId: string,
      answer: string,
      signal?: AbortSignal,
    ): Promise<ExerciseCheckResponse> {
      const payload = ExerciseCheckRequestSchema.parse({ answer, source: "typed" });
      return requestJson(
        `/api/exercises/${encodeURIComponent(exerciseId)}/check`,
        ExerciseCheckResponseSchema,
        {
          method: "POST",
          headers: {
            Accept: "application/json",
            "Content-Type": "application/json",
          },
          body: JSON.stringify(payload),
        },
        signal,
      );
    },

    askTutor(request: TutorAskRequest, signal?: AbortSignal): Promise<TutorAskResponse> {
      const payload = TutorAskRequestSchema.parse(request);
      return requestJson(
        "/api/tutor/ask",
        TutorAskResponseSchema,
        {
          method: "POST",
          headers: {
            Accept: "application/json",
            "Content-Type": "application/json",
          },
          body: JSON.stringify(payload),
        },
        signal,
        options.timeoutMs ?? TUTOR_REQUEST_TIMEOUT_MS,
      );
    },

    startLiveSession(
      lessonId: string,
      signal?: AbortSignal,
      llmModel?: string | null,
    ): Promise<LiveSessionSnapshot> {
      return requestJson(
        "/api/live/sessions",
        LiveSessionSnapshotSchema,
        {
          method: "POST",
          headers: {
            Accept: "application/json",
            "Content-Type": "application/json",
          },
          body: JSON.stringify(
            llmModel !== undefined && llmModel !== null
              ? { lesson_id: lessonId, llm_model: llmModel }
              : { lesson_id: lessonId },
          ),
        },
        signal,
      );
    },

    getLiveSession(sessionId: string, signal?: AbortSignal): Promise<LiveSessionSnapshot> {
      return requestJson(
        `/api/live/sessions/${encodeURIComponent(sessionId)}`,
        LiveSessionSnapshotSchema,
        { method: "GET", headers: { Accept: "application/json" } },
        signal,
      );
    },

    endLiveSession(sessionId: string, signal?: AbortSignal): Promise<EndLiveSessionResponse> {
      return requestJson(
        `/api/live/sessions/${encodeURIComponent(sessionId)}/end`,
        EndLiveSessionResponseSchema,
        { method: "POST", headers: { Accept: "application/json" } },
        signal,
        options.timeoutMs ?? TUTOR_REQUEST_TIMEOUT_MS,
      );
    },

    streamLiveTurn(
      sessionId: string,
      request: LiveTurnStreamRequest,
      handlers: LiveTurnStreamHandlers,
      signal?: AbortSignal,
    ): Promise<void> {
      return streamSse(
        `/api/live/sessions/${encodeURIComponent(sessionId)}/turn`,
        {
          method: "POST",
          headers: {
            Accept: "text/event-stream",
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            text: request.text,
            source: request.source ?? "text",
            opening: request.opening ?? false,
          }),
        },
        handlers,
        signal,
      );
    },

    streamLiveAudioTurn(
      sessionId: string,
      wavBlob: Blob,
      handlers: LiveTurnStreamHandlers,
      signal?: AbortSignal,
    ): Promise<void> {
      const formData = new FormData();
      formData.append("file", wavBlob, "speech.wav");
      return streamSse(
        `/api/live/sessions/${encodeURIComponent(sessionId)}/turn-audio`,
        {
          method: "POST",
          headers: { Accept: "text/event-stream" },
          body: formData,
        },
        handlers,
        signal,
      );
    },

    async synthesizeSpeech(markup: string, signal?: AbortSignal): Promise<Blob> {
      const payload = SpeechRequestSchema.parse({ markup });
      const response = await executeFetch(
        "/api/speech",
        {
          method: "POST",
          headers: {
            Accept: "audio/wav",
            "Content-Type": "application/json",
          },
          body: JSON.stringify(payload),
        },
        signal,
        options.timeoutMs ?? SPEECH_REQUEST_TIMEOUT_MS,
      );
      return response.blob();
    },

    transcribeSpeech(wavBlob: Blob, signal?: AbortSignal): Promise<SttResponse> {
      const formData = new FormData();
      formData.append("file", wavBlob, "speech.wav");
      return requestJson(
        "/api/stt",
        SttResponseSchema,
        {
          method: "POST",
          headers: { Accept: "application/json" },
          body: formData,
        },
        signal,
        options.timeoutMs ?? SPEECH_REQUEST_TIMEOUT_MS,
      );
    },

    getAudioSettings(signal?: AbortSignal): Promise<AudioSettings> {
      return requestJson(
        "/api/audio-settings",
        AudioSettingsSchema,
        { method: "GET", headers: { Accept: "application/json" } },
        signal,
      );
    },

    updateAudioSettings(update: AudioChoicesUpdate, signal?: AbortSignal): Promise<AudioSettings> {
      const payload = AudioChoicesUpdateSchema.parse(update);
      return requestJson(
        "/api/audio-settings",
        AudioSettingsSchema,
        {
          method: "PUT",
          headers: { Accept: "application/json", "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
        signal,
        options.timeoutMs ?? AUDIO_SWITCH_TIMEOUT_MS,
      );
    },

    getLexicon(signal?: AbortSignal): Promise<Lexicon> {
      return requestJson(
        "/api/lexicon",
        LexiconSchema,
        { method: "GET", headers: { Accept: "application/json" } },
        signal,
      );
    },

    getSpeechUsage(signal?: AbortSignal): Promise<TtsUsageSummary> {
      return requestJson(
        "/api/speech/usage",
        TtsUsageSummarySchema,
        { method: "GET", headers: { Accept: "application/json" } },
        signal,
      );
    },

    sayAudioUrl(lang: SpeechLanguage, text: string, voice?: SayVoice): string {
      const query = sayQuery(lang, text, voice);
      return `${baseUrl}/api/say?${query.toString()}`;
    },

    async fetchSayAudio(
      lang: SpeechLanguage,
      text: string,
      signal?: AbortSignal,
      voice?: SayVoice,
    ): Promise<Blob> {
      const query = sayQuery(lang, text, voice);
      const response = await executeFetch(
        `/api/say?${query.toString()}`,
        { method: "GET", headers: { Accept: "audio/wav" } },
        signal,
        options.timeoutMs ?? SPEECH_REQUEST_TIMEOUT_MS,
      );
      return response.blob();
    },

    async fetchAudioUrl(url: string, signal?: AbortSignal): Promise<Blob> {
      const path = baseUrl.length > 0 && url.startsWith(baseUrl) ? url.slice(baseUrl.length) : url;
      const response = await executeFetch(
        path,
        { method: "GET", headers: { Accept: "audio/wav" } },
        signal,
        options.timeoutMs ?? SPEECH_REQUEST_TIMEOUT_MS,
      );
      return response.blob();
    },

    narrationStepAudioUrl(lessonId: string, slideIndex: number, stepIndex: number): string {
      return `${baseUrl}/api/narration/${encodeURIComponent(lessonId)}/${String(slideIndex)}/${String(stepIndex)}.wav`;
    },

    narrationCheckAudioUrl(lessonId: string, slideIndex: number, checkIndex: number): string {
      return `${baseUrl}/api/narration/${encodeURIComponent(lessonId)}/${String(slideIndex)}/check/${String(checkIndex)}.wav`;
    },

    pictureUrl,
  };
}

export const defaultApiClient: ApiClient = createApiClient();
