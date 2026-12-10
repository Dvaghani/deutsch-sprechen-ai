# Build plan

One phase at a time. Each phase ends with the full `check` command passing, a report in the production-code format, and a stop for review.

| Phase | Status |
| --- | --- |
| 0. Setup and hardware check | done |
| 1. Speech test | done |
| 2. LLM adapter | done |
| 3. Domain core and database | done |
| 4. Content pipeline | done |
| 4b. Lesson proofreading and narration scripts | done |
| 5. Web app shell and writing drill | done |
| 6. Mistake engine | not started |
| 7. Speaking drill end to end | not started |
| 8. The brain in the app | not started |

Update the status column at the end of each phase.

## Phase 0: Setup and hardware check

- Report CPU model, core count, RAM and free disk space.
- Scaffold the layout from `CLAUDE.md`: `pyproject.toml` (ruff, mypy strict, pytest), the Vite app (strict TypeScript, ESLint, Prettier, Vitest), and one `check` command (Makefile or script that works on this OS) that runs format check, lint, type check and tests for both sides.
- Fill in the Commands section of `CLAUDE.md`.
- Write `.gitignore` (models, audio, `.env`, the SQLite file), `.env.example` and a README with setup and run steps.

**Done when** `check` passes on the empty project.

## Phase 1: Speech test (no web app yet)

- `SpeechToText` and `TextToSpeech` ports; faster-whisper and Google Cloud adapters (the earlier local adapters were dropped, see ADR 0005). Each returns timings; STT returns word timestamps when the model provides them.
- `scripts/speech_roundtrip.py`: record from the microphone until silence, transcribe, print the transcript, speak it back with Google Cloud text-to-speech. Print seconds per stage.
- `scripts/stt_error_test.py`: reads `eval/stt_errors/*.wav` with an expected-transcript file per clip, runs the chosen STT backends, and reports per clip and in total how many deliberate mistakes survived transcription, plus word error rate.
- `eval/stt_errors/README.md`: recording instructions and 30 sentences for me to read aloud, each with a deliberate case or ending mistake (such as "Ich habe ein Hund").

**Done when** both scripts run on my laptop and report latency per stage. I then record the clips, and we choose the STT model from the numbers.

Chosen (on verified clips): faster-whisper `small` for open transcription, and the phoneme CTC (`wav2vec2-lv-60-espeak-cv-ft`) with soft feedback to verify drill answers; see `docs/adr/0003-whisper-open-transcription-verified-clips.md` (supersedes 0002).

## Phase 2: LLM adapter

- `LLMClient` port with one method that takes a prompt id, variables and a Pydantic response model, and returns a validated instance.
- Claude Code backend: calls `claude -p` as a subprocess with a timeout, requests JSON output, validates it, retries once with the validation error, then raises a typed error.
- Prompts in `backend/prompts/<name>.md` with a version line at the top. Log prompt id, version, latency and outcome; never the full prompt at info level.
- `scripts/llm_latency.py`: 5 calls, reports median and worst latency.
- Unit tests use a fake `LLMClient` and recorded responses, never real calls.

**Done when** the latency script runs and the adapter's unit tests pass.

## Phase 3: Domain core and database

- Pydantic models for the five schemas; SQLAlchemy tables and the first Alembic migration; repository adapters.
- Pure domain logic, fully unit tested:
    - mastery updates and spaced-review intervals
    - grouping errors into patterns, and the "resolved" rule (correct in 3 separate sessions, at least once in free conversation)
    - session-start order: resume, warm-up on the top 2–3 active patterns, due reviews, new item whose prerequisites have mastery ≥ 0.7

**Done when** the domain tests cover every rule above and the migration creates the database.

## Phase 4: Content pipeline

- A YAML format for hand-written skill items (id, level, rule text in English, 3–5 example sentences, prerequisites), a validator, and 2 example items for me to copy. I write the rest.
- Generate lessons and exercises for my skill items in the Claude Code session, not through `claude -p`. Write them as JSON to `content/lessons/` and validate them against the schemas. Show me one lesson to review before generating the rest.
- A loader that imports validated content into the database.

**Done when** all my skill items have validated lessons and exercises loaded into the database.

## Phase 4b: Lesson proofreading and narration scripts

- One pass per lesson: proofread the German as a teacher, then write the narration script for each slide (inline markup: English by default, German inside `{de:...}`), with cues that point at the slide's examples and blocks and 1–2 quick-check questions with expected answers.
- Narration fields added to the lesson schema and checked by `make content-check`.
- Narration is validated with `narration_style_issues` (`app/domain/speech_markup.py`): German only as whole sentences at sentence boundaries, never a German word inside an English sentence (the English and German voices hand over only between sentences).

**Done when** all lessons are proofread and every slide has a validated narration script.

## Phase 5: Web app shell and writing drill

- Level picker (A1–B2) with per-lesson and overall level progress bars, backed by `lesson_progress` and `exercise_results` in the database (scoped by `learner_id`, default `"me"` via `TUTOR_LEARNER_ID`).
- Full-viewport (`100vh`) lesson workspace with no desktop page scrolling (stacks below 900 px) and a three-stage stepper: **Slides 1..N** first (wide-screen two-column slide card, compact bottom narration bar, key points & vocabulary in a drawer), then **Exercises** (centred exercise card with progress bar), then **Summary** (slides seen, first-try vs total correct, mistakes review list, repeat / next lesson). Reopening a lesson resumes at the last slide seen, with a "Start over" option.
- Typed API client; every view handles loading, error and empty states.
- Writing drill on the exercises of one lesson (attempts recorded automatically on `/api/exercises/{id}/check`).
- The React components for the lesson blocks (`content/BLOCKS.md`) and a gallery page to preview each one.
- Slide player with narration: each slide's scripted narration is spoken (English by the English voice, German by the same persona, see the TTS row in `CLAUDE.md`), audio generated once and cached; narration cues highlight words and start block animations; quick-check pauses take a spoken or typed answer, checked in code.
- **Ask the tutor** (moved from Phase 6): persistent collapsible & resizable right-hand panel with **Transcript** (clickable lines with live cue sync and "Your turn" quick checks) and **Tutor** tabs (`POST /api/tutor/ask` via `LLMClient` and versioned `backend/prompts/tutor_ask.md`, spoken via `POST /api/speech` through the cached speaker). Shows current slide/exercise context, stops narration while asking, renders German like captions, gives hints during active exercises, and handles errors with retry.
- **Speech input (moved from Phase 7):** browser microphone capture with Silero VAD (`@ricky0123/vad-web` + `onnxruntime-web`, local static assets, ~1.2 s end-of-turn silence, push-to-talk and 15 s cap) posting 16 kHz mono WAV to `POST /api/stt` (backed by `TUTOR_STT_BACKEND`, default local `whisper` loaded once at startup). Powers "Say it aloud" ("Your turn" card with soft "I heard: …" word-diff feedback), quick checks, exercises, and voice tutor questions (auto-send with cancel). Typing stays available beside every microphone button.
- **Audio & voice settings:** gear icon in both headers opens a dialog for output device (browser test tone), microphone (level meter, record-and-play-back, transcribe test), the Google Chirp 3 HD persona (one voice for both languages) and STT engine (`whisper` or `google`), backed by `GET`/`PUT /api/audio-settings` (persisted to `data/audio-settings.json`, one STT model in memory, unavailable options shown with the reason).
- **Dialogue voices:** each dialogue line carries `voice: female|male`; lines play in a female or male Chirp 3 HD persona that is never the narrator's (two per gender, chosen in the Audio & voice settings), with a "Play conversation" button that plays the whole dialogue through the single audio controller.

**Done when** I can pick a level, follow a narrated lesson, ask the tutor questions, answer its written exercises in the browser, and see my progress saved across sessions.

## Phase 6: Mistake engine

- Takes the exercise, the learner's answer and the curated rule list; returns error records. Explanations come from the stored rule text for the `rule_id`; if no rule matches, it corrects without explaining.
- Drill answers are first compared word by word with the expected answers in code; the LLM is only called when the answer is neither an exact match nor a known wrong form.
- `eval/mistakes/`: 50 wrong sentences with expected errors (draft them; I review them) and `scripts/eval_mistakes.py`, which reports precision, recall and any invented rule.
- Extending Ask the tutor (built in Phase 5) with the learner's stored error patterns and optional block attachments from the catalog (for example a `contrast_pair`).

**Done when** the eval runs and its numbers are in the report.

## Phase 7: Speaking drill end to end

- Speech input (Silero VAD, `POST /api/stt`, say-it-aloud, quick checks and voice tutor questions) moved into Phase 5.
- Phase 7 adds the phoneme CTC drill-answer checker (`wav2vec2-lv-60-espeak-cv-ft` + `espeak-ng`) and the full speaking drill loop: spoken answer → phoneme scoring + mistake engine → tutor reply → Google audio back, with soft feedback on hard-to-hear pairs and immediate learner repetition of the corrected sentence.

**Done when** a spoken drill works end to end with the phoneme drill checker and mistake engine in the browser and the round-trip time on my laptop is measured.

## Phase 8: The brain in the app

- Session flow from Phase 3 wired into the UI.
- Session summary written at the end of each session.
- The next session opens where the last one stopped and warms up on my real recurring mistakes.

**Done when** after three sessions, the tutor opens with my actual recurring mistakes and the place I stopped.

## Later (not before Phase 8 is done)

Free conversation, pronunciation scoring, avatar.