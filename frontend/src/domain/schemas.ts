/**
 * Zod schemas and TypeScript types mirroring content/schema/lesson-bundle.schema.json
 * and the Phase 5 REST API contract.
 */

import { z } from "zod";

import { parseSpeechMarkup, SpeechMarkupError } from "./speechMarkup";
import { caseFold, normalizeAnswer, tokenize } from "./text";

const ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
const PICTURE_ID_PATTERN = /^[a-z0-9]+(?:_[a-z0-9]+)*$/;
const CLOCK_TIME_PATTERN = /^(?:[01]\d|2[0-3]):[0-5]\d$/;

const MIN_MULTIPLE_CHOICE_OPTIONS = 2;
const MIN_CHECKS_PER_NARRATION = 1;
const MAX_CHECKS_PER_NARRATION = 2;
const MIN_VOCAB_GRID_ITEMS = 2;
const MAX_VOCAB_GRID_ITEMS = 24;
const MIN_PICTURE_SCENE_ITEMS = 1;
const MAX_PICTURE_SCENE_ITEMS = 8;
const MIN_DIALOGUE_LINES = 2;
const MAX_DIALOGUE_LINES = 12;
const MIN_WORD_ORDER_TOKENS = 2;
const MIN_DIFFICULTY = 1;
const MAX_DIFFICULTY = 5;

const NonEmptyTextSchema = z.string().min(1);
const IdSchema = z.string().regex(ID_PATTERN, "Invalid identifier format");
const PictureIdSchema = z
  .string()
  .regex(PICTURE_ID_PATTERN, "Picture id must be lowercase snake_case");

const SpeechMarkupTextSchema = NonEmptyTextSchema.superRefine((value, ctx) => {
  try {
    parseSpeechMarkup(value);
  } catch (error) {
    const message = error instanceof SpeechMarkupError ? error.message : "Invalid speech markup";
    ctx.addIssue({ code: "custom", message: `Invalid speech markup: ${message}` });
  }
});

function hasUniqueItems(values: readonly string[]): boolean {
  return new Set(values).size === values.length;
}

// --- Shared Enums ----------------------------------------------------------------------------

export const CefrLevelSchema = z.enum(["A1", "A2", "B1", "B2"]);
export type CefrLevel = z.infer<typeof CefrLevelSchema>;
export const CEFR_LEVELS: readonly CefrLevel[] = ["A1", "A2", "B1", "B2"];

export const ArticleSchema = z.enum(["der", "die", "das"]);
export type Article = z.infer<typeof ArticleSchema>;

export const CaseSchema = z.enum(["nominative", "accusative", "dative"]);
export type Case = z.infer<typeof CaseSchema>;

export const GenderSchema = z.enum(["masculine", "feminine", "neuter", "plural"]);
export type Gender = z.infer<typeof GenderSchema>;

export const ArticleRowSchema = z.enum(["definite", "indefinite", "negative", "possessive_mein"]);
export type ArticleRow = z.infer<typeof ArticleRowSchema>;

export const TenseSchema = z.enum(["present", "perfect", "praeteritum"]);
export type Tense = z.infer<typeof TenseSchema>;

export const CalloutToneSchema = z.enum(["tip", "warning", "culture", "memory_trick"]);
export type CalloutTone = z.infer<typeof CalloutToneSchema>;

export const WordRoleSchema = z.enum([
  "subject",
  "verb",
  "verb_part",
  "object",
  "time",
  "place",
  "manner",
  "question_word",
  "conjunction",
  "negation",
  "other",
]);
export type WordRole = z.infer<typeof WordRoleSchema>;

export const ConjugationKeySchema = z.enum(["ich", "du", "er_sie_es", "wir", "ihr", "sie_Sie"]);
export type ConjugationKey = z.infer<typeof ConjugationKeySchema>;

export const ExerciseModeSchema = z.enum(["speak", "write", "listen"]);
export type ExerciseMode = z.infer<typeof ExerciseModeSchema>;

export const ExerciseTypeSchema = z.enum([
  "fill_blank",
  "reorder",
  "translate",
  "read_aloud",
  "answer_question",
  "describe_picture",
  "roleplay",
  "multiple_choice",
  "dictation",
]);
export type ExerciseType = z.infer<typeof ExerciseTypeSchema>;

export const CueTargetSchema = z.enum(["title", "explanation", "example", "say_it", "block"]);
export type CueTarget = z.infer<typeof CueTargetSchema>;

// --- Blocks (12 types) -----------------------------------------------------------------------

export const NounCardBlockSchema = z
  .strictObject({
    type: z.literal("noun_card"),
    noun: NonEmptyTextSchema,
    article: ArticleSchema,
    plural: NonEmptyTextSchema.nullable(),
    en: NonEmptyTextSchema,
    picture: PictureIdSchema.nullable().default(null),
  })
  .superRefine((block, ctx) => {
    if (!/^\p{Lu}/u.test(block.noun)) {
      ctx.addIssue({
        code: "custom",
        path: ["noun"],
        message: "noun must start with a capital letter",
      });
    }
  });
export type NounCardBlock = z.infer<typeof NounCardBlockSchema>;

export const VocabGridItemSchema = z.strictObject({
  de: NonEmptyTextSchema,
  en: NonEmptyTextSchema,
  picture: PictureIdSchema.nullable().default(null),
});
export type VocabGridItem = z.infer<typeof VocabGridItemSchema>;

export const VocabGridBlockSchema = z.strictObject({
  type: z.literal("vocab_grid"),
  title_en: NonEmptyTextSchema.nullable().default(null),
  items: z.array(VocabGridItemSchema).min(MIN_VOCAB_GRID_ITEMS).max(MAX_VOCAB_GRID_ITEMS),
});
export type VocabGridBlock = z.infer<typeof VocabGridBlockSchema>;

export const PictureSceneItemSchema = z.strictObject({
  picture: PictureIdSchema,
  label_de: NonEmptyTextSchema.nullable().default(null),
});
export type PictureSceneItem = z.infer<typeof PictureSceneItemSchema>;

export const PictureSceneBlockSchema = z.strictObject({
  type: z.literal("picture_scene"),
  pictures: z
    .array(PictureSceneItemSchema)
    .min(MIN_PICTURE_SCENE_ITEMS)
    .max(MAX_PICTURE_SCENE_ITEMS),
  caption_en: NonEmptyTextSchema.nullable().default(null),
});
export type PictureSceneBlock = z.infer<typeof PictureSceneBlockSchema>;

export const ArticleTableBlockSchema = z
  .strictObject({
    type: z.literal("article_table"),
    case: CaseSchema,
    columns: z.array(GenderSchema).min(1).default(["masculine", "feminine", "neuter", "plural"]),
    rows: z.array(ArticleRowSchema).min(1).default(["definite", "indefinite", "negative"]),
    highlight_changes_from: CaseSchema.nullable().default(null),
  })
  .superRefine((block, ctx) => {
    if (!hasUniqueItems(block.columns)) {
      ctx.addIssue({ code: "custom", path: ["columns"], message: "columns must not repeat" });
    }
    if (!hasUniqueItems(block.rows)) {
      ctx.addIssue({ code: "custom", path: ["rows"], message: "rows must not repeat" });
    }
    if (block.highlight_changes_from === block.case) {
      ctx.addIssue({
        code: "custom",
        path: ["highlight_changes_from"],
        message: "highlight_changes_from must differ from case",
      });
    }
  });
export type ArticleTableBlock = z.infer<typeof ArticleTableBlockSchema>;

export const TransformBlockSchema = z
  .strictObject({
    type: z.literal("transform"),
    before: NonEmptyTextSchema,
    after: NonEmptyTextSchema,
    label_en: NonEmptyTextSchema.nullable().default(null),
  })
  .superRefine((block, ctx) => {
    if (block.before === block.after) {
      ctx.addIssue({ code: "custom", path: ["after"], message: "before and after must differ" });
    }
  });
export type TransformBlock = z.infer<typeof TransformBlockSchema>;

export const WordTokenSchema = z.strictObject({
  text: NonEmptyTextSchema,
  role: WordRoleSchema,
});
export type WordToken = z.infer<typeof WordTokenSchema>;

export const WordOrderBlockSchema = z
  .strictObject({
    type: z.literal("word_order"),
    tokens: z.array(WordTokenSchema).min(MIN_WORD_ORDER_TOKENS),
    highlight_position: z.number().int().nullable().default(null),
    caption_en: NonEmptyTextSchema.nullable().default(null),
  })
  .superRefine((block, ctx) => {
    if (!block.tokens.some((token) => token.role === "verb")) {
      ctx.addIssue({
        code: "custom",
        path: ["tokens"],
        message: "at least one token must have the role 'verb'",
      });
    }
    if (
      block.highlight_position !== null &&
      (block.highlight_position < 1 || block.highlight_position > block.tokens.length)
    ) {
      ctx.addIssue({
        code: "custom",
        path: ["highlight_position"],
        message: `highlight_position must be between 1 and ${String(block.tokens.length)}`,
      });
    }
  });
export type WordOrderBlock = z.infer<typeof WordOrderBlockSchema>;

export const SeparableVerbBlockSchema = z
  .strictObject({
    type: z.literal("separable_verb"),
    infinitive: NonEmptyTextSchema,
    prefix: NonEmptyTextSchema,
    sentence: NonEmptyTextSchema,
  })
  .superRefine((block, ctx) => {
    const foldedInf = caseFold(block.infinitive);
    const foldedPrefix = caseFold(block.prefix);
    if (!foldedInf.startsWith(foldedPrefix) || block.infinitive.length <= block.prefix.length) {
      ctx.addIssue({
        code: "custom",
        path: ["infinitive"],
        message: "infinitive must start with prefix and be longer than it",
      });
    }
    if (!tokenize(block.sentence).includes(foldedPrefix)) {
      ctx.addIssue({
        code: "custom",
        path: ["sentence"],
        message: "prefix must occur as a word in sentence",
      });
    }
  });
export type SeparableVerbBlock = z.infer<typeof SeparableVerbBlockSchema>;

export const ConjugationFormsSchema = z.strictObject({
  ich: NonEmptyTextSchema,
  du: NonEmptyTextSchema,
  er_sie_es: NonEmptyTextSchema,
  wir: NonEmptyTextSchema,
  ihr: NonEmptyTextSchema,
  sie_Sie: NonEmptyTextSchema,
});
export type ConjugationForms = z.infer<typeof ConjugationFormsSchema>;

export const ConjugationTableBlockSchema = z
  .strictObject({
    type: z.literal("conjugation_table"),
    verb: NonEmptyTextSchema,
    en: NonEmptyTextSchema,
    tense: TenseSchema,
    forms: ConjugationFormsSchema,
    highlight: z.array(ConjugationKeySchema).default([]),
    irregular_note_en: NonEmptyTextSchema.nullable().default(null),
  })
  .superRefine((block, ctx) => {
    if (!hasUniqueItems(block.highlight)) {
      ctx.addIssue({
        code: "custom",
        path: ["highlight"],
        message: "highlight must not repeat a key",
      });
    }
  });
export type ConjugationTableBlock = z.infer<typeof ConjugationTableBlockSchema>;

export const ContrastPairSideSchema = z.strictObject({
  de: NonEmptyTextSchema,
  en: NonEmptyTextSchema.nullable().default(null),
});
export type ContrastPairSide = z.infer<typeof ContrastPairSideSchema>;

export const ContrastRightSideSchema = z.strictObject({
  de: NonEmptyTextSchema,
  en: NonEmptyTextSchema,
});
export type ContrastRightSide = z.infer<typeof ContrastRightSideSchema>;

export const ContrastPairBlockSchema = z
  .strictObject({
    type: z.literal("contrast_pair"),
    wrong: ContrastPairSideSchema,
    right: ContrastRightSideSchema,
    note_en: NonEmptyTextSchema,
  })
  .superRefine((block, ctx) => {
    if (block.wrong.de === block.right.de) {
      ctx.addIssue({
        code: "custom",
        path: ["right", "de"],
        message: "wrong.de and right.de must differ",
      });
    }
  });
export type ContrastPairBlock = z.infer<typeof ContrastPairBlockSchema>;

export const DialogueVoiceSchema = z.enum(["female", "male"]);
export type DialogueVoice = z.infer<typeof DialogueVoiceSchema>;

export const DialogueLineSchema = z.strictObject({
  speaker: NonEmptyTextSchema,
  voice: DialogueVoiceSchema,
  avatar: PictureIdSchema.nullable().default(null),
  de: NonEmptyTextSchema,
  en: NonEmptyTextSchema,
  highlight: z.array(NonEmptyTextSchema).default([]),
});
export type DialogueLine = z.infer<typeof DialogueLineSchema>;

export const DialogueBlockSchema = z.strictObject({
  type: z.literal("dialogue"),
  title_en: NonEmptyTextSchema.nullable().default(null),
  lines: z.array(DialogueLineSchema).min(MIN_DIALOGUE_LINES).max(MAX_DIALOGUE_LINES),
});
export type DialogueBlock = z.infer<typeof DialogueBlockSchema>;

export const ClockBlockSchema = z.strictObject({
  type: z.literal("clock"),
  time: z.string().regex(CLOCK_TIME_PATTERN, "time must be 24-hour HH:MM"),
  formal_de: NonEmptyTextSchema,
  informal_de: NonEmptyTextSchema.nullable().default(null),
});
export type ClockBlock = z.infer<typeof ClockBlockSchema>;

export const CalloutBlockSchema = z.strictObject({
  type: z.literal("callout"),
  tone: CalloutToneSchema,
  text_en: NonEmptyTextSchema,
});
export type CalloutBlock = z.infer<typeof CalloutBlockSchema>;

export const BlockSchema = z.discriminatedUnion("type", [
  NounCardBlockSchema,
  VocabGridBlockSchema,
  PictureSceneBlockSchema,
  ArticleTableBlockSchema,
  TransformBlockSchema,
  WordOrderBlockSchema,
  SeparableVerbBlockSchema,
  ConjugationTableBlockSchema,
  ContrastPairBlockSchema,
  DialogueBlockSchema,
  ClockBlockSchema,
  CalloutBlockSchema,
]);
export type Block = z.infer<typeof BlockSchema>;

// --- Lesson, Narration, and Exercises --------------------------------------------------------

export const ExampleSchema = z.strictObject({
  de: NonEmptyTextSchema,
  en: NonEmptyTextSchema,
  highlight: z.array(NonEmptyTextSchema).default([]),
});
export type Example = z.infer<typeof ExampleSchema>;

export const NarrationCueSchema = z
  .strictObject({
    target: CueTargetSchema,
    index: z.number().int().min(0).nullable().default(null),
  })
  .superRefine((cue, ctx) => {
    const needsIndex = cue.target === "example" || cue.target === "block";
    if (needsIndex && cue.index === null) {
      ctx.addIssue({
        code: "custom",
        path: ["index"],
        message: `a '${cue.target}' cue needs an index`,
      });
    }
    if (!needsIndex && cue.index !== null) {
      ctx.addIssue({
        code: "custom",
        path: ["index"],
        message: `a '${cue.target}' cue takes no index`,
      });
    }
  });
export type NarrationCue = z.infer<typeof NarrationCueSchema>;

export const NarrationStepSchema = z.strictObject({
  say: SpeechMarkupTextSchema,
  cue: NarrationCueSchema.nullable().default(null),
});
export type NarrationStep = z.infer<typeof NarrationStepSchema>;

export const QuickCheckSchema = z.strictObject({
  question: SpeechMarkupTextSchema,
  expected: z.array(NonEmptyTextSchema).min(1),
  hint_en: NonEmptyTextSchema.nullable().default(null),
});
export type QuickCheck = z.infer<typeof QuickCheckSchema>;

export const NarrationSchema = z.strictObject({
  steps: z.array(NarrationStepSchema).min(1),
  checks: z.array(QuickCheckSchema).min(MIN_CHECKS_PER_NARRATION).max(MAX_CHECKS_PER_NARRATION),
});
export type Narration = z.infer<typeof NarrationSchema>;

export const SlideSchema = z.strictObject({
  title: NonEmptyTextSchema,
  explanation_en: NonEmptyTextSchema,
  examples: z.array(ExampleSchema).default([]),
  say_it: NonEmptyTextSchema.nullable().default(null),
  blocks: z.array(BlockSchema).default([]),
  narration: NarrationSchema.nullable().default(null),
});
export type Slide = z.infer<typeof SlideSchema>;

export const VocabItemSchema = z.strictObject({
  de: NonEmptyTextSchema,
  en: NonEmptyTextSchema,
  audio: z.boolean().default(false),
  picture: PictureIdSchema.nullable().default(null),
});
export type VocabItem = z.infer<typeof VocabItemSchema>;

export const LessonSchema = z.strictObject({
  lesson_id: IdSchema,
  skill_ids: z.array(IdSchema).min(1),
  level: CefrLevelSchema,
  goal: NonEmptyTextSchema,
  slides: z.array(SlideSchema).min(1),
  key_points: z.array(NonEmptyTextSchema).default([]),
  vocab: z.array(VocabItemSchema).default([]),
});
export type Lesson = z.infer<typeof LessonSchema>;

export const ExerciseSchema = z
  .strictObject({
    exercise_id: IdSchema,
    lesson_id: IdSchema,
    skill_id: IdSchema,
    mode: ExerciseModeSchema,
    type: ExerciseTypeSchema,
    prompt_en: NonEmptyTextSchema,
    prompt_de: NonEmptyTextSchema.nullable().default(null),
    expected: z.array(NonEmptyTextSchema).default([]),
    wrong_answers: z.array(NonEmptyTextSchema).default([]),
    accept_rule: NonEmptyTextSchema.nullable().default(null),
    hint_en: NonEmptyTextSchema.nullable().default(null),
    difficulty: z.number().int().min(MIN_DIFFICULTY).max(MAX_DIFFICULTY),
    blocks: z.array(BlockSchema).default([]),
    choices: z.array(NonEmptyTextSchema).default([]),
    audio_de: NonEmptyTextSchema.nullable().default(null),
  })
  .superRefine((exercise, ctx) => {
    if (exercise.type === "multiple_choice") {
      const normalizedChoices = new Set(exercise.choices.map((choice) => normalizeAnswer(choice)));
      if (
        normalizedChoices.size < MIN_MULTIPLE_CHOICE_OPTIONS ||
        normalizedChoices.size !== exercise.choices.length
      ) {
        ctx.addIssue({
          code: "custom",
          path: ["choices"],
          message: `multiple_choice needs at least ${String(MIN_MULTIPLE_CHOICE_OPTIONS)} distinct choices`,
        });
      }
      if (exercise.expected.length === 0) {
        ctx.addIssue({
          code: "custom",
          path: ["expected"],
          message: "multiple_choice needs at least one expected answer",
        });
      }
      for (const expectedAnswer of exercise.expected) {
        if (!exercise.choices.includes(expectedAnswer)) {
          ctx.addIssue({
            code: "custom",
            path: ["expected"],
            message: `expected answer '${expectedAnswer}' is not one of the choices`,
          });
        }
      }
    }
    if (
      exercise.mode === "listen" &&
      exercise.audio_de === null &&
      !exercise.blocks.some((block) => block.type === "dialogue")
    ) {
      ctx.addIssue({
        code: "custom",
        path: ["audio_de"],
        message: "a listen exercise needs audio_de or a dialogue block",
      });
    }
    if (exercise.type === "dictation") {
      if (exercise.mode !== "listen") {
        ctx.addIssue({
          code: "custom",
          path: ["mode"],
          message: "dictation must use mode 'listen'",
        });
      }
      if (exercise.audio_de === null) {
        ctx.addIssue({
          code: "custom",
          path: ["audio_de"],
          message: "dictation needs audio_de",
        });
      } else if (exercise.expected.length !== 1 || exercise.expected[0] !== exercise.audio_de) {
        ctx.addIssue({
          code: "custom",
          path: ["expected"],
          message: "dictation expected must be exactly [audio_de]",
        });
      }
    }
  });
export type Exercise = z.infer<typeof ExerciseSchema>;

export const LessonBundleSchema = z.strictObject({
  lesson: LessonSchema,
  exercises: z.array(ExerciseSchema),
});
export type LessonBundle = z.infer<typeof LessonBundleSchema>;

// --- API Contract Schemas --------------------------------------------------------------------

export const LessonStatusSchema = z.enum(["not_started", "in_progress", "done"]);
export type LessonStatus = z.infer<typeof LessonStatusSchema>;

export const LessonProgressSummarySchema = z.strictObject({
  slides_seen: z.number().int().min(0),
  exercises_done: z.number().int().min(0),
  exercises_correct: z.number().int().min(0),
  percent: z.number().int().min(0).max(100),
  status: LessonStatusSchema,
});
export type LessonProgressSummary = z.infer<typeof LessonProgressSummarySchema>;

export const LessonSummarySchema = z.strictObject({
  lesson_id: IdSchema,
  goal: NonEmptyTextSchema,
  skill_ids: z.array(IdSchema).min(1),
  slide_count: z.number().int().min(0),
  exercise_count: z.number().int().min(0),
  picture: PictureIdSchema.nullable().optional().default(null),
  progress: LessonProgressSummarySchema,
});
export type LessonSummary = z.infer<typeof LessonSummarySchema>;

export const LessonSummaryListSchema = z.array(LessonSummarySchema);

export const LevelProgressSummarySchema = z.strictObject({
  level: CefrLevelSchema,
  lesson_count: z.number().int().min(0),
  lessons_done: z.number().int().min(0),
  lessons_in_progress: z.number().int().min(0),
  percent: z.number().int().min(0).max(100),
});
export type LevelProgressSummary = z.infer<typeof LevelProgressSummarySchema>;

export const ExerciseMistakeSchema = z.strictObject({
  exercise_id: IdSchema,
  prompt_en: NonEmptyTextSchema,
  prompt_de: NonEmptyTextSchema.nullable().default(null),
  learner_answer: NonEmptyTextSchema,
  expected: z.array(NonEmptyTextSchema).default([]),
  corrected_on_retry: z.boolean(),
});
export type ExerciseMistake = z.infer<typeof ExerciseMistakeSchema>;

export const LessonProgressDetailSchema = z.strictObject({
  lesson_id: IdSchema,
  slide_count: z.number().int().min(0),
  max_slide_seen: z.number().int().min(0).nullable(),
  slides_seen: z.number().int().min(0),
  exercise_count: z.number().int().min(0),
  exercises_attempted: z.number().int().min(0),
  exercises_correct_first_try: z.number().int().min(0),
  exercises_correct: z.number().int().min(0),
  percent: z.number().int().min(0).max(100),
  status: LessonStatusSchema,
  completed_at: z.string().nullable(),
  mistakes: z.array(ExerciseMistakeSchema).default([]),
});
export type LessonProgressDetail = z.infer<typeof LessonProgressDetailSchema>;

export const SlideProgressRequestSchema = z.strictObject({
  slide_index: z.number().int().min(0),
});
export type SlideProgressRequest = z.infer<typeof SlideProgressRequestSchema>;

export const ExerciseCheckRequestSchema = z.strictObject({
  answer: z.string(),
  source: z.literal("typed"),
});
export type ExerciseCheckRequest = z.infer<typeof ExerciseCheckRequestSchema>;

export const ExerciseCheckResponseSchema = z.strictObject({
  correct: z.boolean(),
  matched: z.string().nullable(),
  expected: z.array(z.string()),
});
export type ExerciseCheckResponse = z.infer<typeof ExerciseCheckResponseSchema>;

export const TutorRoleSchema = z.enum(["learner", "tutor"]);
export type TutorRole = z.infer<typeof TutorRoleSchema>;

export const TutorTurnSchema = z.strictObject({
  role: TutorRoleSchema,
  text: NonEmptyTextSchema,
});
export type TutorTurn = z.infer<typeof TutorTurnSchema>;

export const MAX_TUTOR_QUESTION_CHARS = 500;
export const MAX_TUTOR_HISTORY_TURNS = 6;
export const MAX_SPEECH_MARKUP_CHARS = 1500;

export const TutorAskRequestSchema = z.strictObject({
  lesson_id: IdSchema,
  slide_index: z.number().int().min(0).nullable(),
  exercise_id: IdSchema.nullable(),
  question: z.string().trim().min(1).max(MAX_TUTOR_QUESTION_CHARS),
  history: z.array(TutorTurnSchema).max(MAX_TUTOR_HISTORY_TURNS),
});
export type TutorAskRequest = z.infer<typeof TutorAskRequestSchema>;

export const TutorAskResponseSchema = z.strictObject({
  reply: NonEmptyTextSchema,
});
export type TutorAskResponse = z.infer<typeof TutorAskResponseSchema>;

export const SpeechRequestSchema = z.strictObject({
  markup: z.string().trim().min(1).max(MAX_SPEECH_MARKUP_CHARS),
});
export type SpeechRequest = z.infer<typeof SpeechRequestSchema>;

export const MAX_SAY_TEXT_CHARS = 300;

export const UsageBucketSchema = z.strictObject({
  total_chars: z.number().int().min(0),
  by_backend: z.record(z.string(), z.number().int().min(0)),
});
export type UsageBucket = z.infer<typeof UsageBucketSchema>;

export const TtsUsageSummarySchema = z.strictObject({
  today: UsageBucketSchema,
  month: UsageBucketSchema,
});
export type TtsUsageSummary = z.infer<typeof TtsUsageSummarySchema>;

export const SttResponseSchema = z.strictObject({
  text: z.string(),
  backend: z.string(),
  language: NonEmptyTextSchema,
  duration_s: z.number().min(0),
  latency_s: z.number().min(0),
});
export type SttResponse = z.infer<typeof SttResponseSchema>;

// --- Audio & voice settings (GET/PUT /api/audio-settings) ----------------------------------

export const SttChoiceSchema = z.enum(["whisper", "google"]);

export const AudioChoicesSchema = z.strictObject({
  stt: SttChoiceSchema,
  google_persona: NonEmptyTextSchema,
  female_persona: NonEmptyTextSchema,
  male_persona: NonEmptyTextSchema,
});
export type AudioChoices = z.infer<typeof AudioChoicesSchema>;
export const AudioChoicesUpdateSchema = AudioChoicesSchema.partial();
export type AudioChoicesUpdate = z.infer<typeof AudioChoicesUpdateSchema>;

export const AudioOptionSchema = z.strictObject({
  value: NonEmptyTextSchema,
  label: NonEmptyTextSchema,
  available: z.boolean(),
  reason: z.string().nullable(),
  billed: z.boolean(),
});
export type AudioOption = z.infer<typeof AudioOptionSchema>;

const PersonaOptionSchema = z.strictObject({
  value: NonEmptyTextSchema,
  label: NonEmptyTextSchema,
});

export const AudioSettingsSchema = z.strictObject({
  current: AudioChoicesSchema,
  options: z.strictObject({
    stt: z.array(AudioOptionSchema),
    tts: AudioOptionSchema,
    google_personas: z.array(PersonaOptionSchema),
    female_personas: z.array(PersonaOptionSchema),
    male_personas: z.array(PersonaOptionSchema),
  }),
  stt_switching: SttChoiceSchema.nullable(),
});
export type AudioSettings = z.infer<typeof AudioSettingsSchema>;

// --- Learner Dictionary (Lexicon) Schemas ----------------------------------------------------

export const LexiconPosSchema = z.enum([
  "noun",
  "verb",
  "adjective",
  "adverb",
  "pronoun",
  "article",
  "preposition",
  "conjunction",
  "numeral",
  "interjection",
  "particle",
  "proper_noun",
  "phrase",
]);
export type LexiconPos = z.infer<typeof LexiconPosSchema>;

export const LexiconGenderSchema = z.enum(["m", "f", "n", "pl_only"]);
export type LexiconGender = z.infer<typeof LexiconGenderSchema>;

export const LexiconAuxiliarySchema = z.enum(["haben", "sein"]);
export type LexiconAuxiliary = z.infer<typeof LexiconAuxiliarySchema>;

export const LexiconEntrySchema = z.strictObject({
  lemma_id: NonEmptyTextSchema,
  lemma: NonEmptyTextSchema,
  pos: LexiconPosSchema,
  gender: LexiconGenderSchema.nullable().optional().default(null),
  plural: NonEmptyTextSchema.nullable().optional().default(null),
  genitive: NonEmptyTextSchema.nullable().optional().default(null),
  separable_prefix: NonEmptyTextSchema.nullable().optional().default(null),
  perfect_auxiliary: LexiconAuxiliarySchema.nullable().optional().default(null),
  participle: NonEmptyTextSchema.nullable().optional().default(null),
  irregular: z.boolean().optional().default(false),
  en: z.array(NonEmptyTextSchema).min(1).max(3),
  note_en: NonEmptyTextSchema.nullable().optional().default(null),
});
export type LexiconEntry = z.infer<typeof LexiconEntrySchema>;

export const LexiconFormLinkSchema = z.strictObject({
  lemma_id: NonEmptyTextSchema,
  note_en: NonEmptyTextSchema.nullable().optional().default(null),
});
export type LexiconFormLink = z.infer<typeof LexiconFormLinkSchema>;

export const LexiconSchema = z.strictObject({
  entries: z.record(z.string(), LexiconEntrySchema),
  forms: z.record(z.string(), z.array(LexiconFormLinkSchema)),
});
export type Lexicon = z.infer<typeof LexiconSchema>;
