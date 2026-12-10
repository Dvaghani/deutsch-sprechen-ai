# German Tutor Brain
 
A speaking-first AI German tutor. Self-use for now, sold as a product later: adding users must mean extending the code, not rewriting it.
 
- What the product does: `docs/SPEC.md`
- What to build, in which order: `docs/PLAN.md`
- How to write code: the `production-code` skill (`.claude/skills/production-code/`). Use it for every coding task.
 
## Working rules
 
- Work one phase of `docs/PLAN.md` at a time. At the end of a phase, run the full `check` command, report in the skill's format, and stop. Don't start the next phase until I say so.
- Ask before you install system packages, download a model file over 200 MB, or change anything under "Fixed decisions". For anything else, make the reasonable choice and note it in the report.
- The laptop is weak. Load heavy models once at startup, never per request. Run CPU-bound inference outside the async event loop. Don't add background services I didn't ask for.
- Detect the OS (Windows, macOS or Linux) and use commands that work on it.
- Where `docs/SPEC.md` and this file disagree on a technical choice, this file wins. Tell me so I can fix the spec.
 
## Fixed decisions
 
| Area | Decision |
| --- | --- |
| Backend | Python 3.12, FastAPI, uv for environment and dependencies, one `pyproject.toml` |
| Front end | React + TypeScript (Vite), served by FastAPI in production mode |
| Database | SQLite through SQLAlchemy 2.0, Alembic migrations from the first table (moves to Postgres later). Every learner-data table carries `learner_id`; shared curriculum tables (skill items, lessons, exercises) do not |
| Speech-to-text | faster-whisper `small` int8, language forced to German, for open transcription (default). Google Cloud (Speech-to-Text v2) as an optional backend chosen by settings. See `docs/adr/0003-whisper-open-transcription-verified-clips.md` and ADR 0005 in `docs/adr/` |
| Drill answer verification | Phoneme CTC `wav2vec2-lv-60-espeak-cv-ft` (Apache-2.0, ONNX) scores the expected and known-wrong answers against the audio; candidates phonemized with `espeak-ng`. Soft feedback: never a hard "wrong" on an unsure margin or a hard-to-hear pair (-e/-er, umlauts, final -e/-n); ask "did you mean ...?" and offer a replay. See `docs/adr/0003-whisper-open-transcription-verified-clips.md` |
| Text-to-speech | Google Cloud Text-to-Speech (Chirp 3 HD), one persona in both languages behind the `TextToSpeech` port, chosen in the Audio & voice settings; no local TTS (default persona Charon); dialogue lines use a separate female or male persona, never the narrator's. Narration style: the English teacher voice and the German voice hand over only at sentence boundaries (German only as whole sentences, never a German word inside an English sentence; `narration_style_issues` checks it). Don't use voices with non-commercial licences. See `docs/adr/0004-optional-google-cloud-speech.md` and ADR 0005 in `docs/adr/` |
| End-of-turn detection | Silero VAD in the browser (web build) |
| LLM | Claude through my Pro plan by calling the `claude` CLI in print mode (`claude -p`) as a subprocess (default), OR Google Antigravity by calling `agy -p` (Gemini or Claude models through my Antigravity plan), selected by `TUTOR_LLM_BACKEND` (`claude_code` or `agy`), for offline and non-live tasks. Check each CLI's `--help` for the exact flags the installed version supports; don't assume them. The live conversational tutor uses `claude -p` (sonnet) for now, streamed with `--output-format stream-json --include-partial-messages` (first words after about 1.1 s), chosen by `TUTOR_LIVE_LLM_BACKEND` (`agy` does not stream and takes about 14 s). Gemini Flash on Vertex (`gemini_vertex`, streaming) stays built but needs a paid billing account, which the GCP free trial is not. Later: self-hosted Gemma 4 on GCP. See `docs/research/live-conversational-tutor.md` |
| Architecture | Ports and adapters: `SpeechToText`, `TextToSpeech`, `LLMClient` and repositories are interfaces; the domain core has no I/O. A second `LLMClient` backend for the Anthropic API comes before selling, so nothing outside the adapter may know which backend runs |
| Data shapes | The five schemas in `docs/SPEC.md` (lesson, exercise, error record, learner profile with patterns, session summary) as Pydantic v2 models, mirrored as TypeScript types with zod validation on the client |
| Lesson content | Generated ahead of time in a Claude Code session and committed as reviewed JSON, never generated live by the app |
 
## Repository layout
 
```
backend/
  app/
    domain/        # pure logic: models, scheduler, mastery, pattern rules
    ports/         # interfaces (Protocols)
    adapters/      # stt/, tts/, llm/, db/
    api/           # FastAPI routers, thin
    settings.py    # typed settings from env
  prompts/         # versioned prompt files, one per task
  tests/           # unit (fast, default) and integration (marked, slow)
  scripts/         # benchmarks, eval runners, content tools
frontend/
content/
  skills/          # hand-written skill items (YAML), my curriculum
  lessons/         # generated lesson + exercise JSON, reviewed and committed
eval/
  stt_errors/      # my recordings + expected transcripts
  mistakes/        # 50-sentence mistake-engine test set
docs/
  SPEC.md
  PLAN.md
  adr/
CLAUDE.md
```
 
## Commands

Run from the repo root. The Makefile sets the uv and npm environment variables (see `docs/adr/0001-venv-on-internal-disk.md`); for manual `uv run` use, `source scripts/env.sh` first.

- `make setup`: `uv sync` and `npm ci`
- `make check`: backend `ruff format --check`, `ruff check`, `mypy`, `pytest`; frontend `format:check` (prettier), `lint` (eslint), `typecheck` (tsc), `test` (vitest). Fails if any step fails
- `make format`: `ruff format` and `prettier --write`
- `make test`: backend and frontend tests only
- `make dev-backend`: uvicorn with reload on 127.0.0.1:8000
- `make dev-frontend`: Vite dev server on localhost:5173, proxying `/api` to the backend
- `make app`: production mode. `npm run build` in `frontend` (which also syncs local Silero VAD / ONNX WASM assets to `frontend/public/vad/`), then uvicorn on 127.0.0.1:8000 serving the API (`/api/lessons`, `/api/levels/{level}/progress`, `/api/progress/{lesson_id}/slide`, `/api/narration`, `/api/exercises/{id}/check`, `/api/tutor/ask`, `/api/live/sessions`, `/api/live/sessions/{id}`, `/api/live/sessions/{id}/turn`, `/api/live/sessions/{id}/turn-audio` (multipart WAV `file`: server-side STT plus the phoneme drill checker in parallel, same SSE events plus `transcript` and `no_speech`), `/api/live/sessions/{id}/end`, `/api/speech`, `/api/speech/usage`, `/api/say` (optional `voice=narrator|female|male` and `variant=0|1`), `/api/stt`, `/api/lexicon`, `/api/audio-settings`) and `frontend/dist` at `/` (served only when it exists). Live conversational lessons use `TUTOR_LIVE_LLM_BACKEND` (`claude_code` default with `TUTOR_LLM_MODEL`; `groq` is also available for both LLM settings: key in `GROQ_API_KEY`, `TUTOR_GROQ_MODEL` default `openai/gpt-oss-120b`, `TUTOR_GROQ_REASONING_EFFORT`, `TUTOR_GROQ_TIMEOUT_S`; it cannot stream, so the live service falls back to `generate`; for `gemini_vertex`: `TUTOR_GEMINI_MODEL=gemini-3.8-flash`, `TUTOR_GEMINI_LOCATION=global`, `TUTOR_GEMINI_THINKING_BUDGET=0`, `TUTOR_GEMINI_TIMEOUT_S=30`). STT is configured by `TUTOR_STT_BACKEND` (`whisper` default or `google`, loaded once at startup). The phoneme drill checker is loaded once at startup when `TUTOR_DRILL_CHECKER=phoneme` (default; about 3 s and 2 GB of RAM; `off` skips it and drills grade the transcript; a failed load only logs `drill checker disabled` and the app starts); `TUTOR_DRILL_UNSURE_MARGIN_NATS` (default 2.0) is the margin below which a spoken drill answer gets a soft "did you mean ...?" (see `docs/adr/0006-phoneme-verdict-in-live-drills.md`). Without Google credentials the app still starts: speech endpoints answer 503 with a clear message and the front end shows text. The in-app Audio & voice settings (`GET`/`PUT /api/audio-settings`, saved to `TUTOR_AUDIO_SETTINGS_PATH`, default `data/audio-settings.json`) override the STT backend and Google voice persona env defaults at runtime (an unknown saved value, such as a removed engine, falls back to the default with a log line); one STT model is held in memory, and a switch loads the new one in a worker thread before dropping the old. It runs `make migrate` and `make content-load` first (idempotent), so the database always matches `content/`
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
- `make blocks-catalog ARGS="..."`: `blocks_catalog.py`, regenerates `content/BLOCKS.md` (block catalog, lesson size rules and composition guide for the lesson-generating AI) and `content/schema/lesson-bundle.schema.json` (for the Phase 5 TS/zod mirror) from `backend/app/domain/blocks.py`; `--check` exits 1 if either is stale (a unit test also fails when they are)
- `make pictures-manifest ARGS="..."`: `pictures.py manifest`, writes `content/pictures/manifest.json` (picture id to Fluent Emoji SVG path, MIT, pinned to a commit; keeps the pinned commit unless `--latest` or `--commit SHA`); picture ids in content are validated against it
- `make pictures`: `pictures.py fetch`, downloads only the SVGs `content/` uses into `frontend/public/pictures/` (committed to git) with the MIT licence file; skips files already there
- `make test-integration`: pytest `-m integration` (needs the models; skipped by default)
- `source scripts/env.sh`: sets the same environment variables for interactive `uv run`
