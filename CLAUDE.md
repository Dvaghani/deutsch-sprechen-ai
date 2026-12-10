# German Tutor Brain

A speaking-first AI German tutor: a live tutor teaches each lesson in a spoken conversation,
checks the learner's answers and remembers recurring mistakes. Open source (AGPL-3.0-or-later),
hosted as a free public beta at https://deutsch-sprechen-ai.vercel.app/.

Use the `production-code` skill (`.claude/skills/production-code/`) for every coding task. The
rules below are specific to this repository and win over the skill where they are stricter.

## Working rules

- Ask before you install system packages, download a model file over 200 MB, create or change
  billable cloud resources, or change anything under "Fixed decisions". Otherwise make the
  reasonable choice and note it in the report.
- Commit or push only when asked. A push to `main` deploys to the public site, so `make check`
  must pass locally first.
- Detect the OS (Windows, macOS or Linux) and use commands that work on it.
- The development laptop is weak: load heavy models once at startup, never per request; run
  CPU-bound inference outside the async event loop; add no background services nobody asked for.
- The repository lives on an exFAT drive that can silently zero files. Never use `git stash`.
  After editing files, run `sync` and check every changed file for NUL bytes and zero length.

## Engineering rules

**Architecture**
- `backend/app/domain/` is pure: no database, network, filesystem, environment or clock access.
  Time comes in as an argument or an injected clock.
- External systems sit behind the ports in `backend/app/ports/` (`SpeechToText`, `TextToSpeech`,
  `LLMClient`, repositories) and are built in `adapters/` factories. Nothing outside
  `adapters/llm/` may know which LLM backend runs; it handles only the port's exception types
  (`LLMError`, `LLMRateLimitError`, ...).
- Routers in `backend/app/api/` stay thin: parse, call a service or repository, map errors to
  HTTP. Blocking repositories are called from plain `def` endpoints (thread pool).
- Settings are read only through the typed `Settings` object (`backend/app/settings.py`, env
  prefix `TUTOR_`). Every new setting gets a default, validation and a line in `.env.example`.

**Data**
- Every learner-data table carries `learner_id`; shared curriculum tables (skill items, lessons,
  exercises) do not. Endpoints get the learner only from `LearnerIdDep`, never from the body.
- Every schema change ships with a new Alembic migration. Never edit a migration that has run.
- API payloads are Pydantic v2 models with `extra="forbid"`; the front end mirrors them in
  `frontend/src/domain/schemas.ts` and validates every response with zod.

**Public mode (the hosted site)**
- Anything that costs money or CPU per request (LLM, TTS, STT, new sessions) goes through a
  daily limit in `backend/app/api/limits.py`; TTS goes only through the budgeted speaker
  (`adapters/tts/budget.py`). Limits answer 429 with a friendly sentence the front end shows.
- Public mode never lets a visitor change server-side state shared with other visitors
  (settings, content).

**LLM and tutor**
- Prompts live in `backend/prompts/<name>.md` with a `version:` first line; bump it whenever the
  text changes. Output is always structured and validated; one retry with the validation error.
- The conductor in code owns phases, check cards and grading; the LLM only words the replies.
  The tutor's German stays within the taught vocabulary (`level_guard`), German appears only as
  whole sentences (`narration_style_issues`), and a spoken sentence is never retracted.
- Drill answers: never a hard "wrong" on an unsure phoneme margin or a hard-to-hear pair; ask
  "did you mean ...?".
- Run `make tutor-eval` after changing a prompt, the conductor or the live service.

**Speech**
- Google TTS is billed: synthesise lazily, cache per segment, never prefetch, never re-synthesise
  cached text. Tests never call Google.

**Front end**
- The live lesson screen never scrolls: content scales to fit (`useFitScale`). Check every UI
  change at 1366x768 and 2560x1440.
- All requests go through `frontend/src/api/client.ts` (it adds `X-Learner-Id`). Every data
  view handles loading, error and empty states. Accessible by default: labels, keyboard, focus.

**Tests**
- Unit tests are offline and deterministic: fakes for ports, no real models, network or clock.
  Real-model tests are marked `integration` and skipped by default.
- Tests must pass on Linux CI as well as on the exFAT drive: never depend on directory listing
  order, timezone, locale or machine speed. Sort listings; give long UI flows an explicit
  timeout.
- Every bug fix starts with a test that reproduces it. Never weaken or delete a test to pass.

**Content**
- Lessons are generated ahead of time, reviewed and committed as JSON in `content/lessons/`;
  the app never generates lesson content live. `make content-check` must pass.
- After changing `backend/app/domain/blocks.py`, run `make blocks-catalog`.

**Security**
- Secrets only in `.env` locally and `/opt/tutor/.env` on the VM, never in git or logs. Voice
  recordings (`*.wav`) never go into git.
- Log ids, durations and outcomes, never learner text or audio. Check the size and type of every
  upload.

## Fixed decisions

| Area | Decision |
| --- | --- |
| Backend | Python 3.12, FastAPI, uv for environment and dependencies, one `pyproject.toml` |
| Front end | React + TypeScript (Vite). Served by FastAPI locally (`make app`); hosted on Vercel in the public deployment |
| Database | SQLite through SQLAlchemy 2.0, Alembic migrations from the first table (Postgres later) |
| Speech-to-text | faster-whisper `small` int8, language forced to German (default). Google Speech-to-Text v2 as an optional backend chosen by settings |
| Drill answer verification | Phoneme CTC `wav2vec2-lv-60-espeak-cv-ft` (Apache-2.0, ONNX) scores the expected and known-wrong answers against the audio; candidates phonemized with `espeak-ng` |
| Text-to-speech | Google Cloud Text-to-Speech (Chirp 3 HD), one persona in both languages (default Charon); dialogue lines use a separate female or male persona, never the narrator's. No local TTS, no voices with non-commercial licences |
| End-of-turn detection | Silero VAD in the browser |
| LLM | Selected by `TUTOR_LLM_BACKEND` and `TUTOR_LIVE_LLM_BACKEND`. Locally: the `claude` CLI in print mode (`claude_code`, live replies streamed). Public deployment: Groq (`groq`, `TUTOR_GROQ_MODEL=qwen/qwen3.8-27b`; the code default stays `openai/gpt-oss-120b`). Also built: `agy` and `gemini_vertex`. Check each CLI's `--help` for the flags the installed version supports |
| Hosting | One GCE VM (`e2-standard-2`, `europe-west3`) running the backend container and Caddy (Let's Encrypt IP certificate) with SQLite on a volume; front end on Vercel proxying `/api`; GitHub Actions runs `make check` and deploys `main` through Workload Identity Federation |
| Lesson content | Generated ahead of time in a Claude Code session and committed as reviewed JSON |

## Repository layout

```
backend/
  app/
    domain/        # pure logic: models, conductor, scheduler, mastery, pattern rules, quotas
    ports/         # interfaces (Protocols)
    adapters/      # stt/, tts/, llm/, db/, audio/
    services/      # live session orchestration
    api/           # FastAPI routers, thin
    settings.py    # typed settings from env
  prompts/         # versioned prompt files, one per task
  migrations/      # Alembic
  tests/           # unit (fast, default) and integration (marked, slow)
  scripts/         # benchmarks, eval runners, content tools
frontend/          # React app; vercel.json for the hosted build
content/
  skills/          # hand-written skill items (YAML)
  lessons/         # generated lesson + exercise JSON, reviewed and committed
  lexicon/         # learner dictionary
eval/              # STT clips (local only), mistake set, tutor scenarios
deploy/            # VM: compose.yaml, Caddyfile, entrypoint and deploy scripts
Dockerfile         # backend image
.github/workflows/ # CI and deploy
```

## Commands

Run from the repo root. The Makefile sets the uv and npm environment variables (the venv and uv cache live on the internal disk because exFAT has no symlinks); for manual `uv run` use, `source scripts/env.sh` first.

- `make setup`: `uv sync` and `npm ci`
- `make check`: backend `ruff format --check`, `ruff check`, `mypy`, `pytest`; frontend `format:check` (prettier), `lint` (eslint), `typecheck` (tsc), `test` (vitest). Fails if any step fails
- `make format`: `ruff format` and `prettier --write`
- `make test`: backend and frontend tests only
- `make dev-backend`: uvicorn with reload on 127.0.0.1:8000
- `make dev-frontend`: Vite dev server on localhost:5173, proxying `/api` to the backend
- `make app`: production mode. `npm run build` in `frontend` (which also syncs local Silero VAD / ONNX WASM assets to `frontend/public/vad/`), then uvicorn on 127.0.0.1:8000 serving the API (`/api/lessons`, `/api/levels/{level}/progress`, `/api/progress/{lesson_id}/slide`, `/api/narration`, `/api/exercises/{id}/check`, `/api/tutor/ask`, `/api/live/sessions`, `/api/live/sessions/{id}`, `/api/live/sessions/{id}/turn`, `/api/live/sessions/{id}/turn-audio` (multipart WAV `file`: server-side STT plus the phoneme drill checker in parallel, same SSE events plus `transcript` and `no_speech`), `/api/live/sessions/{id}/end`, `/api/speech`, `/api/speech/usage`, `/api/say` (optional `voice=narrator|female|male` and `variant=0|1`), `/api/stt`, `/api/lexicon`, `/api/audio-settings`) and `frontend/dist` at `/` (served only when it exists). Live conversational lessons use `TUTOR_LIVE_LLM_BACKEND` (`claude_code` default with `TUTOR_LLM_MODEL`; `groq` is also available for both LLM settings: key in `GROQ_API_KEY`, `TUTOR_GROQ_MODEL` default `openai/gpt-oss-120b`, `TUTOR_GROQ_REASONING_EFFORT`, `TUTOR_GROQ_TIMEOUT_S`; it cannot stream, so the live service falls back to `generate`; for `gemini_vertex`: `TUTOR_GEMINI_MODEL=gemini-3.8-flash`, `TUTOR_GEMINI_LOCATION=global`, `TUTOR_GEMINI_THINKING_BUDGET=0`, `TUTOR_GEMINI_TIMEOUT_S=30`). STT is configured by `TUTOR_STT_BACKEND` (`whisper` default or `google`, loaded once at startup). The phoneme drill checker is loaded once at startup when `TUTOR_DRILL_CHECKER=phoneme` (default; about 3 s and 2 GB of RAM; `off` skips it and drills grade the transcript; a failed load only logs `drill checker disabled` and the app starts); `TUTOR_DRILL_UNSURE_MARGIN_NATS` (default 2.0) is the margin below which a spoken drill answer gets a soft "did you mean ...?". Without Google credentials the app still starts: speech endpoints answer 503 with a clear message and the front end shows text. The in-app Audio & voice settings (`GET`/`PUT /api/audio-settings`; `GET` also lists the live tutor models in `llm`, which a learner picks per browser and sends as `llm_model` in `POST /api/live/sessions`; `TUTOR_LIVE_LLM_MODELS` (JSON list) sets the allow-list; `TUTOR_GOOGLE_ADC_AVAILABLE=true` marks Google credentials that come from the environment, such as a GCE VM service account; saved to `TUTOR_AUDIO_SETTINGS_PATH`, default `data/audio-settings.json`) override the STT backend and Google voice persona env defaults at runtime (an unknown saved value, such as a removed engine, falls back to the default with a log line); one STT model is held in memory, and a switch loads the new one in a worker thread before dropping the old. It runs `make migrate` and `make content-load` first (idempotent), so the database always matches `content/`
- `make narration-audio ARGS="--lesson A1-akk-01"`: `narration_audio.py`, pre-generates the narration audio of one lesson (or `--all` lessons, explicit because Google voices are billed) into the cache `data/audio-cache/` (`TUTOR_AUDIO_CACHE_DIR`); segments are cached individually (`seg-<lang>-<hash>.wav`, keyed by language, resolved voice config and normalized text) and concatenated into `step-<hash>.wav`; prints counts and seconds
- `make models`: download the two local speech models into `models/` (faster-whisper `small` and the phoneme CTC model; idempotent; sets `HF_HOME` to `.cache/huggingface`). Text-to-speech needs no download
- `make roundtrip ARGS="..."`: `speech_roundtrip.py`, mic (or `--input-wav`) to STT (default `--stt whisper`) to Google TTS, seconds per stage. Bills Google for every spoken turn (and for STT with `--stt google`)
- `make speak ARGS='"..."'`: `speak.py`, speaks text where English is the default and German goes in `{de:...}` (e.g. `"Hund is masculine, so {de:der} becomes {de:den}."`) through `create_speaker` (Google Chirp 3 HD, voices from `TUTOR_GOOGLE_TTS_VOICE_*`); plays it and/or `--out file.wav`; prints per-segment language, text and synthesis time. Bills Google for every run
- `make stt-eval ARGS="..."`: `stt_error_test.py` over `eval/stt_errors`, the chosen STT backends one at a time (default `whisper`; `google` is billed), then a comparison table (`--backends` to pick)
- `make stt-candidates ARGS="..."`: `candidate_scoring_eval.py`, the phoneme CTC drill-answer scorer picks `[spoken, corrected]` on set A (your mistake clips) and set B (your `NN-correct.wav` clips); balanced accuracy is mean(A, B). Also `--margin 0 1 2 4`, `--phoneme-model`, `--verbose`. Needs the `espeak-ng` command line
- `make record-clip N=01`: record one STT test clip with the target word highlighted, played back for keep/redo (`ARGS=--force` to overwrite, `--no-playback` to skip the confirm step; a kept take is marked verified in `eval/stt_errors/review.json`); `make record-clip N=01 ARGS=--correct` records the corrected sentence as `NN-correct.wav` (ignored by `stt-eval`)
- `make review-clips ARGS="..."`: `review_clips.py`, listen to every recorded clip and mark it matches / doesn't match (`--only mistakes|correct`, `--unreviewed`, `--start NN`); prints re-record commands for mismatches. `stt-eval` and `stt-candidates` skip mismatch clips and, once `review.json` exists, use only verified ones (`--include-unreviewed` to override)
- `make llm-latency ARGS="..."`: `llm_latency.py`, 5 sequential real calls through `create_llm` (`--backend claude_code|agy|gemini_vertex|groq`, default from settings; uses plan usage, or the Groq free tier) with the `latency_probe` prompt; prints per-call latency, median and worst (`--calls N`, `--model` passes to the chosen backend: haiku|sonnet|opus, an `agy models` id or a Groq model id); exits non-zero if any call failed
- `make live-roundtrip ARGS="--clip PATH ..."`: `live_roundtrip.py`, measures the server side of a spoken live turn in-process with the real STT, phoneme checker and live LLM against a throw-away database (`--clip` 16 kHz mono WAV, required; `--lesson` default `A1-akk-01`; `--phase` default `drill`; `--turns` default 3; `--tts` also times Google synthesis of the first sentence and bills Google); prints stt, check, evaluate, first delta, first sentence and total (ms) per turn, then median and worst; exits non-zero if a turn errored or fell back. Uses plan usage for the live LLM
- `make tutor-eval ARGS="..."`: `tutor_eval.py`, runs the 11 scripted learner scenarios in `eval/tutor/scenarios.json` on `A1-akk-01` (offline deterministic fake LLM by default; `--live --max-scenarios N` calls the configured live LLM and fails any turn that fell back to a scripted line; `--show` prints the conversation)
- `make migrate`: Alembic `upgrade head` on `TUTOR_DATABASE_URL` (default `data/tutor.db`, gitignored); creates the file and tables
- `make content-check ARGS="..."`: `content_check.py`, validates `content/` (skill item YAML, lesson bundle JSON, cross-file rules); prints every error and warning with file and field, then counts; exits 1 on any error (`--content-dir` to point elsewhere)
- `make content-load ARGS="..."`: `content_load.py`, runs the same validation (refuses to load on any error), then mirrors `content/` into the database (`TUTOR_DATABASE_URL`, run `make migrate` first): inserts, updates and deletes in one transaction, prints counts; safe to run repeatedly
- `make lexicon-forms ARGS="..."`: `lexicon.py`, the learner dictionary in `content/lexicon/` (`entries.json`: lemma_id to entry; `forms.json`: lower-cased surface form, as `tokenize` gives it, to links `{lemma_id, note_en}`). `--missing` lists German words of `content/` with no form link (JSON or `--output tsv`, with count, lessons and one example; words used only in deliberate mistakes and digits are skipped); `--stats` prints coverage overall and per lesson; `--lesson ID` (repeatable) limits both to some lessons so writers can split the work; `--format` rewrites both files in canonical sorted format (a unit test fails when they are not). `make content-check` validates the lexicon (links resolve, unused entries warn, every word has a form link, noun gender/plural and perfect auxiliary agree with vocab and noun cards); `content-load` ignores the "every word has a form" rule
- `make blocks-catalog ARGS="..."`: `blocks_catalog.py`, regenerates `content/BLOCKS.md` (block catalog, lesson size rules and composition guide for the lesson-generating AI) and `content/schema/lesson-bundle.schema.json` from `backend/app/domain/blocks.py`; `--check` exits 1 if either is stale (a unit test also fails when they are)
- `make pictures-manifest ARGS="..."`: `pictures.py manifest`, writes `content/pictures/manifest.json` (picture id to Fluent Emoji SVG path, MIT, pinned to a commit; keeps the pinned commit unless `--latest` or `--commit SHA`); picture ids in content are validated against it
- `make pictures`: `pictures.py fetch`, downloads only the SVGs `content/` uses into `frontend/public/pictures/` (committed to git) with the MIT licence file; skips files already there
- `make test-integration`: pytest `-m integration` (needs the models; skipped by default)
- `source scripts/env.sh`: sets the same environment variables for interactive `uv run`
