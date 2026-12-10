import { describe, expect, it, vi } from "vitest";

import {
  LEARNER_ID_PATTERN,
  LEARNER_ID_STORAGE_KEY,
  createLearnerIdProvider,
  generateLearnerId,
  type LearnerIdStorage,
} from "./learnerId";

function memoryStorage(initial: Record<string, string> = {}): LearnerIdStorage & {
  data: Record<string, string>;
} {
  const data = { ...initial };
  return {
    data,
    getItem: (key) => data[key] ?? null,
    setItem: (key, value) => {
      data[key] = value;
    },
  };
}

describe("learner id", () => {
  it("generates web- plus 32 lowercase hex characters, different each time", () => {
    const first = generateLearnerId();
    expect(first).toMatch(LEARNER_ID_PATTERN);
    expect(generateLearnerId()).not.toBe(first);
  });

  it("creates the id once and stores it", () => {
    const storage = memoryStorage();
    const provider = createLearnerIdProvider(() => storage);
    const id = provider();
    expect(storage.data[LEARNER_ID_STORAGE_KEY]).toBe(id);
    expect(provider()).toBe(id);
  });

  it("reuses a valid stored id (a later page load)", () => {
    const stored = `web-${"c".repeat(32)}`;
    const provider = createLearnerIdProvider(() =>
      memoryStorage({ [LEARNER_ID_STORAGE_KEY]: stored }),
    );
    expect(provider()).toBe(stored);
  });

  it("replaces a malformed stored id", () => {
    const storage = memoryStorage({ [LEARNER_ID_STORAGE_KEY]: "not-an-id" });
    const id = createLearnerIdProvider(() => storage)();
    expect(id).toMatch(LEARNER_ID_PATTERN);
    expect(storage.data[LEARNER_ID_STORAGE_KEY]).toBe(id);
  });

  it("falls back to an in-memory id when storage throws", () => {
    const getStorage = vi.fn((): LearnerIdStorage => {
      throw new Error("blocked");
    });
    const provider = createLearnerIdProvider(getStorage);
    const id = provider();
    expect(id).toMatch(LEARNER_ID_PATTERN);
    expect(provider()).toBe(id);
  });

  it("keeps the id in memory when writing fails", () => {
    const storage: LearnerIdStorage = {
      getItem: () => null,
      setItem: () => {
        throw new Error("quota");
      },
    };
    const provider = createLearnerIdProvider(() => storage);
    const id = provider();
    expect(provider()).toBe(id);
  });

  it("works without any storage", () => {
    const provider = createLearnerIdProvider(() => null);
    expect(provider()).toMatch(LEARNER_ID_PATTERN);
  });
});
