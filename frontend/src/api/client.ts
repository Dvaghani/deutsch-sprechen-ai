/**
 * Typed HTTP API client for the Phase 5 backend contract.
 *
 * Every JSON response is validated at the boundary with Zod.
 * Network calls enforce a bounded timeout and support caller cancellation.
 */

import { z } from "zod";

import {
  ExerciseCheckRequestSchema,
  ExerciseCheckResponseSchema,
  LessonBundleSchema,
  LessonSummaryListSchema,
  type CefrLevel,
  type ExerciseCheckResponse,
  type LessonBundle,
  type LessonSummary,
} from "../domain/schemas";

export const DEFAULT_REQUEST_TIMEOUT_MS = 10_000;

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

export interface ApiClient {
  listLessons(level: CefrLevel, signal?: AbortSignal): Promise<readonly LessonSummary[]>;
  getLesson(lessonId: string, signal?: AbortSignal): Promise<LessonBundle>;
  checkExercise(
    exerciseId: string,
    answer: string,
    signal?: AbortSignal,
  ): Promise<ExerciseCheckResponse>;
  narrationStepAudioUrl(lessonId: string, slideIndex: number, stepIndex: number): string;
  narrationCheckAudioUrl(lessonId: string, slideIndex: number, checkIndex: number): string;
  pictureUrl(pictureId: string): string;
}

export interface ApiClientOptions {
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof fetch;
  readonly timeoutMs?: number;
}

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

export function pictureUrl(pictureId: string): string {
  return `/pictures/${encodeURIComponent(pictureId)}.svg`;
}

export function createApiClient(options: ApiClientOptions = {}): ApiClient {
  const baseUrl = normalizeBaseUrl(options.baseUrl ?? "");
  const fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis);
  const timeoutMs = options.timeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS;

  async function requestJson<TSchema extends z.ZodType>(
    path: string,
    schema: TSchema,
    init: RequestInit,
    callerSignal?: AbortSignal,
  ): Promise<z.infer<TSchema>> {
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
      throw new ApiError(
        "http",
        `Server returned HTTP ${String(response.status)} ${response.statusText || "Error"}`,
        { status: response.status, details: path },
      );
    }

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

    getLesson(lessonId: string, signal?: AbortSignal): Promise<LessonBundle> {
      return requestJson(
        `/api/lessons/${encodeURIComponent(lessonId)}`,
        LessonBundleSchema,
        { method: "GET", headers: { Accept: "application/json" } },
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
