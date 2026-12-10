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
| 6. The tutor brain teaches a lesson live | in progress |
| 7. Voice polish and the drill checker | in progress |
| 8. The brain across the whole curriculum | not started |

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

## Phase 6: The tutor brain teaches a lesson live

The original idea: the LLM holds the curriculum as guidance and teaches me in a live conversation, like a human teacher, while the brain (curriculum, learner memory, scheduler) decides what comes next. Research and design: `docs/research/live-conversational-tutor.md`. This phase replaces the old "mistake engine" Phase 6 and folds the mistake engine in.

- [x] **Live LLM:** `claude -p` (sonnet) by default for now (`TUTOR_LIVE_LLM_BACKEND=claude_code`), streamed with `--output-format stream-json --include-partial-messages` so the first words arrive after about 1.1 s (`cli_stream.py`; the CLI schema drops pydantic's `discriminator` keyword, which its strict mode rejects). Also a `gemini_vertex` adapter (`backend/app/adapters/llm/gemini_vertex.py` + `json_stream.py`) behind the `LLMClient` port (`generate` and `generate_stream`). Uses `google-genai` against Vertex AI (`gemini-3.8-flash`, location `global`, `thinkingBudget: 0`) via ADC, chosen by `TUTOR_LIVE_LLM_BACKEND`; `agy` raises `LLMUnsupportedError` for streaming and the service falls back to `generate`.
- [x] **Lesson conductor (pure domain, no I/O):** `backend/app/domain/conductor.py` builds the six phases (warm-up, present, guided practice, drill, free use, wrap-up) from lesson JSON + `SessionPlan`, enforces exit criteria, turn budgets and correction policies by phase/level (prompt self-correction first at A1/A2, never praise wrong answers), and owns every transition in code.
- [x] **Tutor turn:** compact briefing + `backend/prompts/tutor_turn.md` (plus `mistake_check.md`, `tutor_rewrite.md`, `session_summary.md`), structured `TutorTurnReply` (`say` + typed `actions`), validated with Pydantic with one retry and scripted fallback.
- [x] **Guards:**
  - Code-first answer check (`backend/app/domain/mistake_engine.py`); LLM mistake engine runs only on other answers and strips any `rule_id` not in curated skills.
  - Level guard (`backend/app/domain/level_guard.py`) checks German tokens against lessons up to and including the current one plus a function-word allowlist, with one rewrite then scripted fallback.
  - Markdown stripped/refused, misleading praise rejected on wrong answers, and `narration_style_issues` enforced.
- [x] **Memory:** attempts, `error_records`, `patterns`, `skill_states`, `live_sessions` (Alembic migration `0005`), and `session_summaries` persist per `learner_id` using Phase 3 domain rules; the next session's warm-up loads recurring patterns and resume point via `plan_session_start`.
- [x] **UI and voice:** "Start live lesson" on lesson cards and "Live lesson" in the workspace header (`LiveLessonView.tsx`), whiteboard on the left (`BlockRenderer`), a voice-first tutor presence on the right (`TutorPresence.tsx`: an orb that listens, thinks and speaks and doubles as the talk button; hands-free turn-taking opens the mic when the tutor has finished speaking; a soft "Mhm." after a spoken turn; transcript and typing hidden behind toggles), tutor-made tables and example lists (`show_visual` action, `LiveVisual.tsx`, animated, German checked by `keep_level_safe_visuals`), SSE streaming (`POST /api/live/sessions/{id}/turn`), sentence-by-sentence TTS queue through `/api/speech` and the global `AudioController` with barge-in, thin phase progress line; slide player stays as review mode.
- [x] **Eval:** 11 scripted learner scenarios on `A1-akk-01` in `eval/tutor/scenarios.json` (`make tutor-eval`, offline unit test passing 11/11) plus `@pytest.mark.integration` test in `backend/tests/integration/test_live_tutor_gemini.py` (needs a paid billing account: Vertex AI answers 403 for the free trial). `make tutor-eval ARGS="--live"` on streaming `claude_code` passed 11/11 scenarios with real replies (mean first words 1.1 s).

**Done when** I can do lesson A1-akk-01 as a live spoken conversation with the tutor from warm-up to wrap-up, my mistakes are stored and come back in the next session's warm-up, and the eval passes.

## Phase 7: Voice polish and the drill checker

- Measure and cut the spoken round trip: streaming STT if needed, a faster live LLM (Gemini on Vertex or self-hosted Gemma 4), starting TTS on the first sentence, barge-in.
- The phoneme CTC drill-answer checker (`wav2vec2-lv-60-espeak-cv-ft` + `espeak-ng`) inside live drills, with soft feedback on hard-to-hear pairs and immediate repetition of the corrected sentence.

Built:

- [x] **Drill rules (pure domain):** `backend/app/domain/drill_check.py` builds the candidates (expected, item wrong answers and curated common errors, at most 8), knows hard-to-hear pairs, turns phoneme log-likelihoods into a `correct` / `incorrect` / `unsure` verdict (margin `TUTOR_DRILL_UNSURE_MARGIN_NATS`, default 2.0) and guards against scoring a side remark as an answer.
- [x] **Evaluation:** `AnswerEvaluation` gains kind `unsure`, `checked_by="phoneme"`, `heard` and `target`; an unsure answer never advances the item, counts as an attempt or breaks the streak; `tutor_turn.md` version 3 and the scripted fallback ask "did you mean ...?" and for one repetition.
- [x] **`POST /api/live/sessions/{id}/turn-audio`:** one request per spoken answer; STT and phoneme scoring run in parallel worker threads, the phoneme verdict overrides the transcript for drill grading (and skips the `mistake_check` LLM call), SSE `transcript` / `no_speech` events and `done.timings_ms`, one `live_turn` log line per turn. The scorer loads once at startup (`TUTOR_DRILL_CHECKER`, `off` to skip); ADR 0006.
- [x] **Measuring:** `make live-roundtrip` times a spoken turn on the laptop with the real STT, checker and live LLM (throw-away database).
- [x] **Front end:** spoken live turns post the WAV to `/turn-audio` (`useSpeechCapture` `onAudio`, `apiClient.streamLiveAudioTurn`); the learner message appears when the `transcript` event arrives; `no_speech` shows a hint; on an unsure answer the check card offers "Play my answer" (kept in memory only) and "Hear it correctly" (TTS on click only); after a confident wrong answer only "Play my answer", so self-correction stays possible.
- [x] **Measured** (`make live-roundtrip`, Google STT, `claude -p` sonnet, median from the server receiving the audio): tutor's first word 2.3 s with the phoneme verdict against 4.1 s on the old transcript + `mistake_check` path (STT 0.9-1.1 s and check about 1.1 s in parallel, no LLM check, LLM first word about 1.05 s). The browser adds the 1.2 s VAD end-of-turn wait and the first sentence's TTS. Details in ADR 0006.
- [ ] Not done: Smart Turn v3 (end-of-turn model instead of the fixed 1.2 s silence), Google streaming TTS for the first sentence, a faster live LLM (needs paid GCP billing).

**Done when** a live drill uses the phoneme checker and the round-trip time on my laptop is measured and reported.

## Phase 8a: Open-source public beta

Host the app for free for anyone while the GCP credit lasts, and publish the code under the AGPL. Decision and costs: ADR 0007.

- AGPL-3.0-or-later licence, an open-source README, commit emails on the GitHub noreply address.
- Public mode (`TUTOR_PUBLIC_MODE`): one anonymous learner id per browser (`X-Learner-Id`), voice and speech settings fixed, daily limits per learner and a global daily cap on Google TTS characters, a friendly "come back tomorrow" when Groq's free daily quota is gone, a "Source code" link on every screen.
- Deployment: front end on Vercel (proxies `/api` to the VM), backend container on one GCE VM with SQLite and the models on disk volumes, Caddy with a Let's Encrypt IP certificate, LLM on Groq.
- CI/CD: GitHub Actions runs `make check` on every push and pull request; a push to `main` that passes builds the image and rolls it out on the VM (Workload Identity Federation, no keys). Vercel deploys the front end from the same push.

**Done when** a stranger can open the Vercel URL, do a live lesson with voice, come back the next day to their own progress, and a push to `main` updates the site.

## Phase 8: The brain across the whole curriculum

- The conductor runs every lesson; the brain picks the next lesson level by level from mastery and prerequisites (≥ 0.7), with spaced reviews of earlier points mixed in.
- A tutor eval harness across levels: German errors in the tutor's output, level compliance, teaching moves, valid actions and latency (research doc, section 6).

**Done when** after three sessions the tutor opens with my actual recurring mistakes and the place I stopped, and moves me on to the next lesson only when the brain says I'm ready.

## Later (not before Phase 8 is done)

Free conversation, pronunciation scoring, avatar.