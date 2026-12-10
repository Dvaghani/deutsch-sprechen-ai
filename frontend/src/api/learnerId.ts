/**
 * The anonymous learner id of this browser, sent as `X-Learner-Id` (the public site keeps each
 * visitor's progress under it). Made once, kept in localStorage; when storage is blocked or
 * unavailable the id lives in memory for the page's lifetime.
 */

export const LEARNER_ID_STORAGE_KEY = "tutor.learnerId";
export const LEARNER_ID_HEADER = "X-Learner-Id";
export const LEARNER_ID_PATTERN = /^web-[0-9a-f]{32}$/;

const ID_BYTES = 16;

export function generateLearnerId(): string {
  const bytes = new Uint8Array(ID_BYTES);
  globalThis.crypto.getRandomValues(bytes);
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `web-${hex}`;
}

export type LearnerIdStorage = Pick<Storage, "getItem" | "setItem">;

function browserStorage(): LearnerIdStorage | null {
  try {
    return globalThis.localStorage;
  } catch {
    return null;
  }
}

function readStored(getStorage: () => LearnerIdStorage | null): string | null {
  try {
    return getStorage()?.getItem(LEARNER_ID_STORAGE_KEY) ?? null;
  } catch {
    return null;
  }
}

/** A function returning this browser's id; it reads or creates the id on first use only. */
export function createLearnerIdProvider(
  getStorage: () => LearnerIdStorage | null = browserStorage,
): () => string {
  let cached: string | null = null;
  return () => {
    if (cached !== null) {
      return cached;
    }
    const stored = readStored(getStorage);
    if (stored !== null && LEARNER_ID_PATTERN.test(stored)) {
      cached = stored;
      return stored;
    }
    const fresh = generateLearnerId();
    try {
      getStorage()?.setItem(LEARNER_ID_STORAGE_KEY, fresh);
    } catch {
      // Storage is blocked or full: the id stays in memory for this page.
    }
    cached = fresh;
    return fresh;
  };
}

export const getLearnerId = createLearnerIdProvider();
