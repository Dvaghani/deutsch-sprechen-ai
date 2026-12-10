import type { ApiClient } from "../api/client";
import { ApiError } from "../api/client";
import type { LiveSessionSnapshot } from "./schemas";

const STORAGE_KEY = "tutor.llmModel";
const HTTP_UNPROCESSABLE = 422;

/** Used when localStorage is unavailable (private window, blocked site data). */
let memoryChoice: string | null = null;

/** The tutor model this browser chose, or null for the server default. */
export function readStoredTutorModel(): string | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw !== null && raw !== "") {
      return raw;
    }
  } catch {
    // Storage is unavailable: fall back to memory.
  }
  return memoryChoice;
}

export function writeStoredTutorModel(model: string): void {
  memoryChoice = model;
  try {
    window.localStorage.setItem(STORAGE_KEY, model);
  } catch {
    // Kept in memory for this page only.
  }
}

export function clearStoredTutorModel(): void {
  memoryChoice = null;
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Nothing stored.
  }
}

/** The stored choice when the server still offers it, else the server default. */
export function effectiveTutorModel(
  stored: string | null,
  options: readonly { readonly value: string }[],
  serverDefault: string,
): string {
  return stored !== null && options.some((option) => option.value === stored)
    ? stored
    : serverDefault;
}

/**
 * Start a live session with this browser's chosen model. If the server no longer offers the
 * stored model (422), forget it and start with the server default instead.
 */
export async function startLiveSessionWithStoredModel(
  apiClient: ApiClient,
  lessonId: string,
  signal?: AbortSignal,
): Promise<LiveSessionSnapshot> {
  const stored = readStoredTutorModel();
  try {
    return await apiClient.startLiveSession(lessonId, signal, stored);
  } catch (error) {
    if (stored !== null && error instanceof ApiError && error.status === HTTP_UNPROCESSABLE) {
      clearStoredTutorModel();
      return apiClient.startLiveSession(lessonId, signal, null);
    }
    throw error;
  }
}
