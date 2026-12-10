import { describe, expect, it } from "vitest";

import { BLOCK_GALLERY_ENTRIES } from "../fixtures/blockGalleryFixture";
import {
  BlockSchema,
  ExerciseCheckResponseSchema,
  ExerciseSchema,
  LessonBundleSchema,
  LessonSummaryListSchema,
  LiveDoneEventSchema,
  LiveEvaluationViewSchema,
  LiveTranscriptEventSchema,
  NarrationCueSchema,
  NarrationSchema,
} from "./schemas";

function validLessonBundle() {
  return {
    lesson: {
      lesson_id: "A1-akk-01",
      skill_ids: ["grammar.accusative.articles"],
      level: "A1",
      goal: "Use den/einen/keinen for masculine direct objects",
      slides: [
        {
          title: "Masculine direct object",
          explanation_en: "Only masculine articles change in the accusative.",
          examples: [
            {
              de: "Ich sehe den Hund.",
              en: "I see the dog.",
              highlight: ["den"],
            },
          ],
          say_it: "Ich habe einen Hund.",
          blocks: BLOCK_GALLERY_ENTRIES.map((entry) => entry.block),
          narration: {
            steps: [
              { say: "Look at this sentence.", cue: { target: "title" } },
              { say: "{de:Ich sehe den Hund.}", cue: { target: "example", index: 0 } },
              { say: "Notice the card below.", cue: { target: "block", index: 0 } },
            ],
            checks: [
              {
                question: "How do you say: I see the dog?",
                expected: ["Ich sehe den Hund."],
                hint_en: "Hund is masculine.",
              },
            ],
          },
        },
      ],
      key_points: ["der -> den"],
      vocab: [{ de: "der Hund", en: "dog", audio: true, picture: "dog" }],
    },
    exercises: [
      {
        exercise_id: "ex-1",
        lesson_id: "A1-akk-01",
        skill_id: "grammar.accusative.articles",
        mode: "write",
        type: "fill_blank",
        prompt_en: "Complete with the accusative article.",
        prompt_de: "Ich sehe ___ Hund.",
        expected: ["den"],
        difficulty: 1,
      },
      {
        exercise_id: "ex-2",
        lesson_id: "A1-akk-01",
        skill_id: "grammar.accusative.articles",
        mode: "write",
        type: "multiple_choice",
        prompt_en: "Choose the right sentence.",
        expected: ["Ich habe einen Hund."],
        choices: ["Ich habe ein Hund.", "Ich habe einen Hund."],
        difficulty: 1,
      },
      {
        exercise_id: "ex-3",
        lesson_id: "A1-akk-01",
        skill_id: "grammar.accusative.articles",
        mode: "listen",
        type: "dictation",
        prompt_en: "Type what you hear.",
        audio_de: "Ich sehe den Hund.",
        expected: ["Ich sehe den Hund."],
        difficulty: 2,
      },
    ],
  };
}

describe("Zod schema validation", () => {
  it("parses a valid lesson bundle containing all 12 block types", () => {
    const parsed = LessonBundleSchema.parse(validLessonBundle());
    expect(parsed.lesson.lesson_id).toBe("A1-akk-01");
    expect(parsed.lesson.slides[0]?.blocks).toHaveLength(12);
    expect(parsed.exercises).toHaveLength(3);
  });

  it("parses valid lesson summaries and exercise check responses", () => {
    const summaries = LessonSummaryListSchema.parse([
      {
        lesson_id: "A1-akk-01",
        goal: "Use den/einen/keinen",
        skill_ids: ["grammar.accusative.articles"],
        slide_count: 6,
        exercise_count: 20,
        progress: {
          slides_seen: 2,
          exercises_done: 5,
          exercises_correct: 4,
          percent: 27,
          status: "in_progress",
        },
      },
    ]);
    expect(summaries).toHaveLength(1);
    expect(summaries[0]?.progress.status).toBe("in_progress");

    const check = ExerciseCheckResponseSchema.parse({
      correct: false,
      matched: null,
      expected: ["Ich sehe den Hund."],
    });
    expect(check.correct).toBe(false);
  });

  it("rejects unknown extra fields on strict models", () => {
    const badBundle = {
      ...validLessonBundle(),
      unexpected_extra: true,
    };
    expect(LessonBundleSchema.safeParse(badBundle).success).toBe(false);
  });

  it("rejects invalid narration cues (missing or forbidden index)", () => {
    expect(NarrationCueSchema.safeParse({ target: "example" }).success).toBe(false);
    expect(NarrationCueSchema.safeParse({ target: "block" }).success).toBe(false);
    expect(NarrationCueSchema.safeParse({ target: "title", index: 0 }).success).toBe(false);
    expect(NarrationCueSchema.safeParse({ target: "say_it", index: 0 }).success).toBe(false);
  });

  it("rejects malformed narration speech markup and invalid check counts", () => {
    expect(
      NarrationSchema.safeParse({
        steps: [{ say: "Unclosed {de:Hund." }],
        checks: [{ question: "Say it.", expected: ["Ja."] }],
      }).success,
    ).toBe(false);

    expect(
      NarrationSchema.safeParse({
        steps: [{ say: "Hello." }],
        checks: [],
      }).success,
    ).toBe(false);

    expect(
      NarrationSchema.safeParse({
        steps: [{ say: "Hello." }],
        checks: [
          { question: "Q1?", expected: ["Ja."] },
          { question: "Q2?", expected: ["Ja."] },
          { question: "Q3?", expected: ["Ja."] },
        ],
      }).success,
    ).toBe(false);
  });

  it("rejects invalid block invariants across block types", () => {
    // Uncapitalised noun_card
    expect(
      BlockSchema.safeParse({
        type: "noun_card",
        noun: "hund",
        article: "der",
        plural: "Hunde",
        en: "dog",
      }).success,
    ).toBe(false);

    // article_table highlighting changes from the same case
    expect(
      BlockSchema.safeParse({
        type: "article_table",
        case: "accusative",
        highlight_changes_from: "accusative",
      }).success,
    ).toBe(false);

    // transform with identical before and after
    expect(
      BlockSchema.safeParse({
        type: "transform",
        before: "Ich gehe.",
        after: "Ich gehe.",
      }).success,
    ).toBe(false);

    // word_order without a verb
    expect(
      BlockSchema.safeParse({
        type: "word_order",
        tokens: [
          { text: "Ich", role: "subject" },
          { text: "heute", role: "time" },
        ],
      }).success,
    ).toBe(false);

    // separable_verb whose prefix is missing from sentence
    expect(
      BlockSchema.safeParse({
        type: "separable_verb",
        infinitive: "aufstehen",
        prefix: "auf",
        sentence: "Ich stehe um sieben Uhr.",
      }).success,
    ).toBe(false);

    // clock with invalid time
    expect(
      BlockSchema.safeParse({
        type: "clock",
        time: "25:99",
        formal_de: "invalid",
      }).success,
    ).toBe(false);
  });

  it("rejects invalid multiple_choice, listen, and dictation exercises", () => {
    // multiple_choice with expected outside choices
    expect(
      ExerciseSchema.safeParse({
        exercise_id: "ex-bad-mc",
        lesson_id: "A1-akk-01",
        skill_id: "grammar.accusative.articles",
        mode: "write",
        type: "multiple_choice",
        prompt_en: "Pick one.",
        choices: ["der", "die"],
        expected: ["den"],
        difficulty: 1,
      }).success,
    ).toBe(false);

    // listen exercise without audio_de or dialogue block
    expect(
      ExerciseSchema.safeParse({
        exercise_id: "ex-bad-listen",
        lesson_id: "A1-akk-01",
        skill_id: "grammar.accusative.articles",
        mode: "listen",
        type: "answer_question",
        prompt_en: "Listen and answer.",
        expected: ["Ja."],
        difficulty: 1,
      }).success,
    ).toBe(false);

    // dictation where expected !== [audio_de]
    expect(
      ExerciseSchema.safeParse({
        exercise_id: "ex-bad-dictation",
        lesson_id: "A1-akk-01",
        skill_id: "grammar.accusative.articles",
        mode: "listen",
        type: "dictation",
        prompt_en: "Write what you hear.",
        audio_de: "Guten Morgen.",
        expected: ["Hallo."],
        difficulty: 1,
      }).success,
    ).toBe(false);
  });
});

describe("live turn event schemas", () => {
  const oldEvaluation = { kind: "correct", correct: true, checked_by: "llm", error_count: 0 };

  it("parses an old evaluation without heard/target and defaults them to null", () => {
    const parsed = LiveEvaluationViewSchema.parse(oldEvaluation);
    expect(parsed.heard).toBeNull();
    expect(parsed.target).toBeNull();
  });

  it("parses a phoneme evaluation and an unsure result with null correct", () => {
    const parsed = LiveEvaluationViewSchema.parse({
      kind: "unsure",
      correct: null,
      checked_by: "phoneme",
      error_count: 0,
      heard: "der Hund",
      target: "den Hund",
    });
    expect(parsed.kind).toBe("unsure");
    expect(parsed.correct).toBeNull();
    expect(parsed.target).toBe("den Hund");
  });

  it("still rejects unknown keys on the evaluation", () => {
    expect(LiveEvaluationViewSchema.safeParse({ ...oldEvaluation, surprise: 1 }).success).toBe(
      false,
    );
  });

  it("parses done events with and without timings_ms", () => {
    const base = { session_id: "s1", phase: "warmup", completed: false, say: "Gut." };
    expect(LiveDoneEventSchema.parse(base).timings_ms).toEqual({});
    expect(
      LiveDoneEventSchema.parse({ ...base, timings_ms: { stt: 3, total: 9 } }).timings_ms,
    ).toEqual({
      stt: 3,
      total: 9,
    });
    expect(LiveDoneEventSchema.safeParse({ ...base, timings_ms: { stt: "x" } }).success).toBe(
      false,
    );
    expect(LiveDoneEventSchema.safeParse({ ...base, extra: 1 }).success).toBe(false);
  });

  it("parses transcript events with a null or numeric check_ms", () => {
    expect(
      LiveTranscriptEventSchema.parse({ text: "hallo", stt_ms: 12, check_ms: null }).check_ms,
    ).toBeNull();
    expect(
      LiveTranscriptEventSchema.parse({ text: "hallo", stt_ms: 12, check_ms: 4 }).check_ms,
    ).toBe(4);
    expect(LiveTranscriptEventSchema.safeParse({ text: "x", stt_ms: 1, other: 1 }).success).toBe(
      false,
    );
  });
});
