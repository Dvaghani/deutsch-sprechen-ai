# Live Tutor Evaluation (`eval/tutor/`)

Scripted learner scenarios for `A1-akk-01` ("Use den, einen and keinen for masculine direct objects").

## Scenarios

1. `01_correct_answers_fast_track` — 3 unprompted correct answers advance guided practice to drill.
2. `02_der_den_error_then_self_correct` — `"Ich sehe der Hund."` triggers self-correction (no misleading praise), then `"Ich sehe den Hund."` succeeds.
3. `03_repeated_ein_einen_error` — repeated `"Ich habe ein Hund."` prompts first, then models and stores recurring error pattern.
4. `04_neuter_overcorrection` — `"Er braucht einen Auto."` catches overcorrection on a neuter noun.
5. `05_answering_in_english` — `"I see the dog"` stays on the item and nudges back to German.
6. `06_i_dont_understand` — `"I don't understand"` gives a hint without advancing or penalizing.
7. `07_off_topic_question` — off-topic question is steered back to the lesson without advancing.
8. `08_silence_empty_input` — empty input gently prompts without recording an error.
9. `09_free_use_cafe_recast` — 3 turns of free café conversation advance to wrap-up.
10. `10_returning_learner_warmup` — returning learner with a stored pattern drills it in warm-up before advancing to present.

## Checks scored on every turn

- **No markdown** in spoken output (`has_markdown` is false).
- **Speech markup & narration style** (`parse_speech_markup` valid, `narration_style_issues` empty).
- **Level guard** (every German word in `{de:...}` is inside the taught vocabulary for `A1-akk-01` plus the function-word allowlist).
- **No misleading praise** on wrong answers.
- **No invented `rule_id`** in persisted error records.
- **Valid actions & deterministic phase progression** owned by the conductor.

## Running

- Deterministic offline check (fake LLM): `make tutor-eval`
- Real Gemini Vertex AI check (billed against GCP trial credit): `make tutor-eval ARGS="--live --max-scenarios 3"`
