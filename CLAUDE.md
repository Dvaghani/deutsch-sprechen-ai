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
| Speech-to-text | faster-whisper `small` int8, language forced to German, for open transcription. Parakeet TDT 0.6B v3 int8 ONNX (`onnx-asr`) as the comparison backend only. Google Cloud (Speech-to-Text v2) as an optional backend chosen by settings; local stays the default. See `docs/adr/0003-whisper-open-transcription-verified-clips.md` |
| Drill answer verification | Phoneme CTC `wav2vec2-lv-60-espeak-cv-ft` (Apache-2.0, ONNX) scores the expected and known-wrong answers against the audio; candidates phonemized with `espeak-ng`. Soft feedback: never a hard "wrong" on an unsure margin or a hard-to-hear pair (-e/-er, umlauts, final -e/-n); ask "did you mean ...?" and offer a replay. See `docs/adr/0003-whisper-open-transcription-verified-clips.md` |
| Text-to-speech | Piper, one voice per language behind the `TextToSpeech` port, swappable by settings. German is always `de_DE-thorsten-medium` (CC0). English (explanations, narration) is `en_US-mike-medium` (CC0) by default, or Thorsten with a German accent (`piper_accented`: English phonemes mapped onto the German voice). Google Cloud (Text-to-Speech, Chirp 3 HD, one persona in both languages) as an optional backend chosen by settings; local stays the default. Narration style: the English teacher voice and the German voice hand over only at sentence boundaries (German only as whole sentences, never a German word inside an English sentence; `narration_style_issues` checks it). Don't use voices with non-commercial licences. See `docs/adr/0004-optional-google-cloud-speech.md` |
| End-of-turn detection | Silero VAD in the browser (web build) |
| LLM | Claude through my Pro plan by calling the `claude` CLI in print mode (`claude -p`) as a subprocess (default), OR Google Antigravity by calling `agy -p` (Gemini or Claude models through my Antigravity plan), selected by `TUTOR_LLM_BACKEND` (`claude_code` or `agy`). Check each CLI's `--help` for the exact flags the installed version supports; don't assume them |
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
- `make models`: download the allow-listed speech models into `models/` (idempotent; sets `HF_HOME` to `.cache/huggingface`)
- `make roundtrip ARGS="..."`: `speech_roundtrip.py`, mic (or `--input-wav`) to STT (default `--stt whisper`, `--stt parakeet` to compare) to Piper, seconds per stage
- `make speak ARGS='"..."'`: `speak.py`, speaks text where English is the default and German goes in `{de:...}` (e.g. `"Hund is masculine, so {de:der} becomes {de:den}."`) through `create_speaker` (Mike for English, Thorsten for German, voices from `TUTOR_TTS_VOICE_*`); plays it and/or `--out file.wav`; prints per-segment language, text and synthesis time
- `make stt-eval ARGS="..."`: `stt_error_test.py` over `eval/stt_errors`, both STT backends (parakeet, whisper) one at a time, then a comparison table (`--backends` to pick)
- `make stt-candidates ARGS="..."`: `candidate_scoring_eval.py`, the phoneme CTC drill-answer scorer picks `[spoken, corrected]` on set A (your mistake clips), set B-real (your `NN-correct.wav` clips, when recorded) and two Piper control sets; balanced accuracy is mean(A, B-real), or mean(A, B-piper) until correct clips exist. Also `--margin 0 1 2 4`, `--phoneme-model`, `--verbose`. Needs the `espeak-ng` command line
- `make record-clip N=01`: record one STT test clip with the target word highlighted, played back for keep/redo (`ARGS=--force` to overwrite, `--no-playback` to skip the confirm step; a kept take is marked verified in `eval/stt_errors/review.json`); `make record-clip N=01 ARGS=--correct` records the corrected sentence as `NN-correct.wav` (ignored by `stt-eval`)
- `make review-clips ARGS="..."`: `review_clips.py`, listen to every recorded clip and mark it matches / doesn't match (`--only mistakes|correct`, `--unreviewed`, `--start NN`); prints re-record commands for mismatches. `stt-eval` and `stt-candidates` skip mismatch clips and, once `review.json` exists, use only verified ones (`--include-unreviewed` to override)
- `make llm-latency ARGS="..."`: `llm_latency.py`, 5 sequential real calls through `create_llm` (`--backend claude_code|agy`, default from settings; uses plan usage) with the `latency_probe` prompt; prints per-call latency, median and worst (`--calls N`, `--model` passes to the chosen backend: haiku|sonnet|opus or an `agy models` id); exits non-zero if any call failed
- `make migrate`: Alembic `upgrade head` on `TUTOR_DATABASE_URL` (default `data/tutor.db`, gitignored); creates the file and tables
- `make content-check ARGS="..."`: `content_check.py`, validates `content/` (skill item YAML, lesson bundle JSON, cross-file rules); prints every error and warning with file and field, then counts; exits 1 on any error (`--content-dir` to point elsewhere)
- `make content-load ARGS="..."`: `content_load.py`, runs the same validation (refuses to load on any error), then mirrors `content/` into the database (`TUTOR_DATABASE_URL`, run `make migrate` first): inserts, updates and deletes in one transaction, prints counts; safe to run repeatedly
- `make blocks-catalog ARGS="..."`: `blocks_catalog.py`, regenerates `content/BLOCKS.md` (block catalog, lesson size rules and composition guide for the lesson-generating AI) and `content/schema/lesson-bundle.schema.json` (for the Phase 5 TS/zod mirror) from `backend/app/domain/blocks.py`; `--check` exits 1 if either is stale (a unit test also fails when they are)
- `make pictures-manifest ARGS="..."`: `pictures.py manifest`, writes `content/pictures/manifest.json` (picture id to Fluent Emoji SVG path, MIT, pinned to a commit; keeps the pinned commit unless `--latest` or `--commit SHA`); picture ids in content are validated against it
- `make pictures`: `pictures.py fetch`, downloads only the SVGs `content/` uses into `frontend/public/pictures/` (committed to git) with the MIT licence file; skips files already there
- `make test-integration`: pytest `-m integration` (needs the models; skipped by default)
- `source scripts/env.sh`: sets the same environment variables for interactive `uv run`
