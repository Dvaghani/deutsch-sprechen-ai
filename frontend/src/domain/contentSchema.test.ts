import { describe, expect, it } from "vitest";

import { LessonBundleSchema } from "./schemas";

// Every committed lesson must pass the client schema, so the zod mirror cannot drift from the
// backend models that validate the same files (`make content-check`).
const lessonFiles = import.meta.glob<unknown>("../../../content/lessons/*.json", {
  eager: true,
  import: "default",
});

describe("committed lesson content", () => {
  it("finds the lesson files", () => {
    expect(Object.keys(lessonFiles).length).toBeGreaterThan(0);
  });

  it.each(Object.entries(lessonFiles))("%s matches LessonBundleSchema", (_path, bundle) => {
    const result = LessonBundleSchema.safeParse(bundle);
    expect(result.success ? [] : result.error.issues).toEqual([]);
  });
});
