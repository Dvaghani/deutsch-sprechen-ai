# Developer guide

Reference for working on German Tutor Brain: every `make` target, setting and subsystem. For an
overview and the quick start, see the [README](../README.md). The full command list is also in
[CLAUDE.md](../CLAUDE.md#commands).

## exFAT drive note

If the repository lives on an exFAT drive (no symlink support), Python virtualenvs and the uv
cache cannot be created there. The Makefile therefore defaults to:

| Variable | Default |
| --- | --- |
| `UV_PROJECT_ENVIRONMENT` (venv) | `~/.cache/german-tutor/venv` |
| `UV_CACHE_DIR` | `~/.cache/german-tutor/uv` |
| `UV_LINK_MODE` | `copy` |
| `npm_config_cache` | `<repo>/.cache/npm` |

`frontend/.npmrc` sets `bin-links=false`, so npm scripts call tools by path (for example
`node ./node_modules/vite/bin/vite.js`). For manual `uv run ...` use, load the same variables with
`source scripts/env.sh`. Any of them can be overridden from the environment. See
[docs/adr/0001-venv-on-internal-disk.md](adr/0001-venv-on-internal-disk.md).

## Setup

```bash
make setup    # uv sync + npm ci
cp .env.example .env   # optional; every setting has a default
```

## Run

```bash
make dev-backend    # FastAPI on http://127.0.0.1:8000 (health: /api/health)
make dev-frontend   # Vite on http://localhost:5173, proxies /api to the backend
```

### Use the app (production mode)

```bash
make app   # migrates the database, loads content/, builds the front end, serves it and the API on http://127.0.0.1:8000
make narration-audio ARGS="--lesson A1-akk-01"   # optional: pre-generate one lesson's narration (--all for every lesson)
```

Open http://127.0.0.1:8000, pick a level, follow a narrated lesson with the interactive side transcript, practise speaking aloud (via browser Silero VAD and `POST /api/stt`), ask the AI tutor questions by voice or text, and answer exercises. Lessons and exercises are read from the database, which `make app` refreshes from `content/` on every start (`make migrate` and `make content-load` run first); per-learner progress (`lesson_progress`, `exercise_results`) is stored under `TUTOR_LEARNER_ID` (default `"me"`).
Speech-to-text is selected by `TUTOR_STT_BACKEND` (default `whisper`, local `faster-whisper` small int8, loaded once at startup; `google` optional and billed). If the STT model cannot load, the app still starts and `/api/stt` returns 503 while typing stays available everywhere.
Narration and tutor reply audio is generated on first request by Google Cloud Text-to-Speech (Chirp 3 HD,
billed per segment) and cached in `data/audio-cache/` (`TUTOR_AUDIO_CACHE_DIR`); the cache key includes the
text and the voice, so changing the voice regenerates, and nothing is prefetched. Without Google credentials
the app still starts: speech endpoints answer 503 with a clear message and the lesson shows captions instead. FastAPI serves
`frontend/dist` only when it exists (`TUTOR_FRONTEND_DIST_DIR`).

The gear icon in the header opens **Audio & voice settings**: output device and a test tone, microphone
(level meter, record-and-play-back, transcribe test), the Google voice (one Chirp 3 HD persona for both
languages, default Charon), the dialogue voices (one female and one male persona, default Kore and Orus,
never the narrator's) and the speech-recognition engine (`whisper`, `google`). Options whose
models or Google credentials are missing are shown disabled with the reason. A saved settings file
that names a removed local engine loads anyway: the invalid value
falls back to the default and a line is logged. Voice and engine choices are saved the moment you change them
(`GET`/`PUT /api/audio-settings`) to `data/audio-settings.json` (`TUTOR_AUDIO_SETTINGS_PATH`, gitignored),
overriding the env defaults; devices stay in this browser (localStorage). Switching engine loads the new
model in a worker thread while the old one keeps serving, then drops the old one, so one model stays in
memory. Google options are billed and only called when you press Test or use the app.

## Test and check

```bash
make check    # ruff format --check, ruff check, mypy, pytest, then prettier --check, eslint, tsc, vitest
make format   # ruff format and prettier --write
make test     # tests only
```

Tests marked `integration` (slow, need real models or hardware) are skipped by default.

## Database

Learner data (skills, error patterns, session summaries, facts) lives in SQLite at
`data/tutor.db` (gitignored; the folder is created on first use). Set `TUTOR_DATABASE_URL` to
use another SQLAlchemy URL. Create or update the tables with:

```bash
make migrate    # alembic upgrade head
```

Migrations are in `backend/migrations/`; the Alembic config is `backend/alembic.ini`. Repositories
are synchronous, so call them from plain `def` FastAPI endpoints (run in the thread pool).

## Content pipeline

The curriculum lives in `content/`: hand-written skill items in `content/skills/*.yaml` (see
`content/skills/README.md`) and generated, reviewed lessons with exercises in
`content/lessons/*.json` (see `content/lessons/README.md`).

```bash
make content-check   # validate all files and the rules between them; exit 1 on any error
make content-load    # validate, then mirror content/ into the database (run make migrate first)
```

Lessons are built from typed blocks (noun card, article table, word order, dialogue, ...). The
block catalog for the lesson-generating AI is `content/BLOCKS.md`, generated from the models:

```bash
make blocks-catalog     # rewrite content/BLOCKS.md and content/schema/lesson-bundle.schema.json
make pictures-manifest  # pin the Fluent Emoji picture list in content/pictures/manifest.json
make pictures           # download only the pictures content/ uses into frontend/public/pictures/
```

The content tables (`skill_items`, `lessons`, `exercises`) are shared by all learners and carry
no `learner_id`. The database always mirrors the files: `content-load` inserts new items, updates
changed ones and deletes the ones whose files are gone.

## Models and speech test

Speech models live in `models/` at the repository root (gitignored, never committed). Downloads
use `HF_HOME=<repo>/.cache/huggingface` (set by the Makefile and `scripts/env.sh`) so nothing
lands on the internal disk.

```bash
make models        # idempotent; downloads faster-whisper small (~490 MB) and the wav2vec2 espeak-phoneme CTC (~635 MB)
make roundtrip                                      # mic -> STT -> Google TTS -> speakers, seconds per stage (bills Google)
make roundtrip ARGS="--stt google --once"           # Google speech-to-text too (default whisper), one turn
make roundtrip ARGS="--input-wav some.wav --once --no-playback"   # measure latency without speaking
make speak ARGS='"Hund is masculine, so {de:der} becomes {de:den}."'   # mixed English and German (bills Google)
make test-integration                               # slow tests with the real models
```

### Voices

Text-to-speech is Google Cloud Chirp 3 HD behind the `TextToSpeech` port; there is no local voice.
A `MultilingualSpeaker` reads text where English is the default and German parts sit inside
`{de:...}`, joining the pieces into one clip with a short pause where the language changes. One
persona speaks both languages (default Charon; pick another in the Audio & voice settings, or set
`TUTOR_GOOGLE_TTS_VOICE_DE` / `_EN`). Dialogue lines speak in a female or male persona instead
(each line's `voice` in the lesson JSON; `GET /api/say?voice=female|male&variant=0|1`): the chosen
persona of that gender (defaults `TUTOR_GOOGLE_TTS_PERSONA_FEMALE` = Kore, `_MALE` = Orus) and, for a
second speaker of the same gender, the next one of a short list. The narrator's persona is always
skipped, and nothing is synthesised before a line is played. Another engine is added by a new value in `TtsBackend`
(settings) and a branch in `adapters/tts/factory.py`.

### Google Cloud speech

Text-to-speech needs Google Cloud Text-to-Speech (Chirp 3 HD voices), so spoken lessons need
internet and credentials. Speech-to-text defaults to local faster-whisper; Speech-to-Text v2
(`chirp_3`, location `eu`) is an optional engine. The drill-answer checker (phoneme CTC) always
stays local. **Text (and audio, for STT) leaves the laptop and is billed to your GCP project.**

1. In the Google Cloud console, create or pick a project with billing on, and enable the
   "Cloud Text-to-Speech API" and "Cloud Speech-to-Text API".
2. Create a service account (give it "Cloud Speech Client" for Speech-to-Text), create a JSON key
   and save it outside the repository.
3. Point the standard variable at it: `export GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json`
   (or `TUTOR_GOOGLE_CREDENTIALS_FILE` in `.env`). Set `TUTOR_GOOGLE_PROJECT_ID` if the key file
   has no project id. Never commit the key.
4. Voices: `TUTOR_GOOGLE_TTS_VOICE_DE` / `_EN` (default `de-DE-Chirp3-HD-Charon` /
   `en-US-Chirp3-HD-Charon`, speed `TUTOR_GOOGLE_TTS_SPEAKING_RATE`); optional speech-to-text with `--stt google` in
   `make roundtrip`, or `make stt-eval ARGS="--backends google"` (never part of the default
   comparison). Model and location: `TUTOR_GOOGLE_STT_MODEL`, `TUTOR_GOOGLE_STT_LOCATION`.
5. Try it: `make speak ARGS='"Listen. {de:Guten Tag.}"'`
   and `make test-integration` (the Google tests run only when credentials are set; they bill).

Missing credentials, rejected credentials, quota and network problems each raise a clear error.
Narration style: English narration and German examples hand over only at sentence boundaries
(see `narration_style_issues`); the handover pause is 0.45 s. Usage stays small: segments are cached
one by one, nothing is prefetched, and `GET /api/speech/usage` counts the characters sent. See
[docs/adr/0004-optional-google-cloud-speech.md](adr/0004-optional-google-cloud-speech.md) and
ADR 0005 (`docs/adr/`).

The STT error test measures whether deliberate learner mistakes survive transcription:

1. Read [eval/stt_errors/README.md](../eval/stt_errors/README.md) (30 sentences, recording tips).
2. `make record-clip N=01` for each clip (writes `eval/stt_errors/01.wav`, 16 kHz mono). The recordings are your own voice, so they
   stay local: `*.wav` is gitignored and never committed. Later, `make record-clip N=01 ARGS=--correct`
   records the corrected sentence as `01-correct.wav` (see below); `stt-eval` ignores those files.
3. `make review-clips` (verify what you recorded): plays each clip with its sentence and the target
   word highlighted; you answer matches / doesn't match. Verdicts go to the local, gitignored
   `eval/stt_errors/review.json`. Evals skip mismatches and, once `review.json` exists, use only
   verified clips (`ARGS=--include-unreviewed` to override). `make record-clip` plays each take back
   (keep / redo) and marks kept takes verified; `ARGS=--no-playback` skips that.
4. `make stt-eval` reports per clip and in total: survived / corrected / other, WER and
   real-time factor per backend, then one comparison table (with a count of transcripts that
   drifted into another language). Backends are loaded one after the other, never together.
   The default is `whisper`; pick others with `make stt-eval ARGS="--backends whisper google"`
   (`google` is billed).

### Drill-answer verification (candidate scoring)

Open transcription changes what a learner said toward correct German, so a drill answer is
checked differently: `make stt-candidates` scores a short list of candidate sentences
(`[spoken, corrected]`, built from each clip's `mistakes[0]`) as log P(candidate | audio) with a
wav2vec2 CTC phoneme model that has no language model, and the highest wins. Candidates are
phonemized with the `espeak-ng` command line. Why this model and not a character
model: [docs/adr/0002-stt-and-drill-verification.md](adr/0002-stt-and-drill-verification.md); results on verified clips and the current decision: [docs/adr/0003-whisper-open-transcription-verified-clips.md](adr/0003-whisper-open-transcription-verified-clips.md).

Sets: **A** your real clips (the sentence with the mistake: expect "spoken"); **B** your
`NN-correct.wav` clips (expect "corrected"), the control against a bias toward wrong forms.

Record the corrected versions after the mistake clips, one by one:

```bash
make record-clip N=01 ARGS=--correct   # shows the corrected sentence; writes eval/stt_errors/01-correct.wav
```

Read the corrected sentence naturally, as you would say it in a conversation. Existing files need
`ARGS="--correct --force"`. Missing correct clips are listed as "not recorded yet" and skipped.
Balanced accuracy is mean(A, B); the run stops with an error when no corrected clip is recorded. Options go through `ARGS`: `--margin 0 1 2 4` (unsure thresholds in nats),
`--phoneme-model FILE` (another ONNX file in the model folder), `--verbose`.

Settings (env prefix `TUTOR_`, see `.env.example`): `TUTOR_MODELS_DIR`, `TUTOR_STT_BACKEND`, `TUTOR_STT_THREADS`.

## LLM adapter

Code talks to the `LLMClient` port (`backend/app/ports/llm.py`): `generate(prompt_id, variables, ResponseModel)` returns a validated Pydantic instance. `TUTOR_LLM_BACKEND` picks the backend: `claude_code` (default) calls the `claude` CLI in print mode, signed in with the Pro plan; `agy` calls the Google Antigravity CLI (`agy -p`, Gemini or Claude models on the Antigravity plan; model ids from `agy models`); `groq` calls Groq's OpenAI-compatible API over HTTPS (`openai/gpt-oss-120b` by default, strict JSON schema output through constrained decoding, about half a second per small call; free tier of about 1000 requests per day and 8000 tokens per minute; the key comes from `GROQ_API_KEY`, never logged). The two CLI backends run in an empty temporary directory without tools, with API-key variables removed from the child environment, so neither bills an API key. Groq cannot stream structured output, so the live tutor gets each reply whole. `agy` has no system-prompt flag and takes the prompt as an argument, so the system prompt is a delimited block at the top of the prompt and `--sandbox` and `--disable-slash-commands` are set. Prompts are files in `backend/prompts/<name>.md`: first line `version: <n>`, then the text with `{{name}}` slots. An invalid answer is retried once with the validation error, then raises `LLMResponseValidationError`. Each call logs prompt id, version, model, attempts, latency and outcome at INFO; full prompts and raw output only at DEBUG.

```bash
make llm-latency ARGS="--calls 5 --model haiku"   # real calls; median and worst latency
make llm-latency ARGS="--backend agy --calls 3"   # same through the Antigravity CLI
make llm-latency ARGS="--backend groq --calls 5"  # same through Groq (uses the free tier)
```

Settings: `TUTOR_LLM_BACKEND`, `TUTOR_LLM_COMMAND`, `TUTOR_LLM_MODEL`, `TUTOR_LLM_TIMEOUT_S`, `TUTOR_AGY_COMMAND`, `TUTOR_AGY_MODEL`, `TUTOR_AGY_TIMEOUT_S`, `GROQ_API_KEY`, `TUTOR_GROQ_MODEL`, `TUTOR_GROQ_REASONING_EFFORT` (`low`, `medium`, `high`), `TUTOR_GROQ_TIMEOUT_S`, `TUTOR_LIVE_LLM_BACKEND`, `TUTOR_GEMINI_MODEL`, `TUTOR_GEMINI_LOCATION`, `TUTOR_GEMINI_TIMEOUT_S`, `TUTOR_GEMINI_THINKING_BUDGET`, `TUTOR_PROMPTS_DIR` (see `.env.example`).

## Live conversational tutor

Click **Start live lesson** on any lesson card (or switch to **Live lesson** in the workspace header) to learn through a live spoken conversation driven by the deterministic lesson conductor (`backend/app/domain/conductor.py`):

- **Six phases owned by code:** warm-up (resume + top recurring error patterns), present (whiteboard blocks), guided practice, drill, free use, and wrap-up.
- **Live LLM (`TUTOR_LIVE_LLM_BACKEND`):** `claude_code` by default (the `claude` CLI with `TUTOR_LLM_MODEL`, sonnet, streamed through `--output-format stream-json --include-partial-messages`: first words after about 1.1 s); `agy` works but takes about 14 s; `groq` does not stream (each reply arrives whole, then is spoken sentence by sentence). `gemini_vertex` streams through `google-genai` against Vertex AI (`gemini-3.8-flash`, location `global`, `thinkingBudget: 0`, ADC via `TUTOR_GOOGLE_PROJECT_ID`) but needs a paid billing account (the free trial gets 403). Turns reach the browser via Server-Sent Events (`POST /api/live/sessions/{id}/turn`) and speak sentence by sentence through `POST /api/speech` and the single global audio controller with barge-in on mic start.
- **Guards & memory:** drills/checks are evaluated in code first (`answer_check`), the LLM mistake engine runs only on other answers with strict `rule_id` validation, German output is checked against the taught vocabulary (`level_guard`) with one rewrite then scripted fallback, markdown is stripped and refused, and mistakes/patterns/mastery/session summaries persist per `learner_id` so errors return in the next session's warm-up.
- **Eval:** `make tutor-eval` runs the 11 scripted learner scenarios in `eval/tutor/scenarios.json` offline (pass `ARGS="--live --max-scenarios 3 --show"` for the configured live LLM, printing the conversation; in live mode a turn that falls back to a scripted line fails).

## Spoken drills and the drill checker

A spoken live answer goes to `POST /api/live/sessions/{id}/turn-audio` (a WAV `file`). The server transcribes it and, when the current item has known-wrong answers, scores the expected and wrong sentences against the audio with the phoneme model (`wav2vec2-lv-60-espeak-cv-ft` + `espeak-ng`) at the same time. A confident phoneme verdict grades the answer (right or wrong, with the heard sentence recorded as the mistake) and skips the LLM mistake check; a narrow margin or a hard-to-hear pair (-e/-er, umlauts, final -e/-n) becomes a soft "did you mean ...?" and the item stays open. The reply streams as SSE: `transcript`, then `delta`, `sentence`, `actions`, `done` (with `timings_ms`), or `no_speech` / `error`. The model is loaded once at startup (about 3 s, 2 GB of RAM): set `TUTOR_DRILL_CHECKER=off` to skip it (drills then grade the transcript). `TUTOR_DRILL_UNSURE_MARGIN_NATS` (default 2.0) is the margin. Design: `docs/adr/0006-phoneme-verdict-in-live-drills.md`. In the live screen the VAD-captured WAV goes straight to this endpoint (`streamLiveAudioTurn`); on an unsure or phoneme-flagged answer the check card shows "Play my answer" (the last recording, kept in memory only) and "Hear it correctly" (the target sentence, spoken only on click). In dev builds one `[live-turn]` console line per turn shows `timings_ms` and the browser wait from end of speech to the first tutor sentence event.

```bash
make live-roundtrip ARGS="--clip eval/stt_errors/01.wav --turns 3"   # real STT, checker and live LLM; throw-away database
```

## Public mode

`TUTOR_PUBLIC_MODE=true` makes one server process safe to host for anonymous visitors (frontend on a static host proxying `/api` to the VM). Local use is unchanged with the default `false`.

- **Learner identity.** The browser makes `web-` plus 32 hex characters once, keeps it in `localStorage` (`tutor.learnerId`, in-memory fallback when storage is blocked) and sends it as `X-Learner-Id` on every API request. In public mode the backend requires it (missing or malformed gives HTTP 400) and uses it as `learner_id`; `ensure_learner` creates the row on first use. Outside public mode the header is ignored and all data stays under `TUTOR_LEARNER_ID` (default `me`).
- **Locked settings.** `PUT /api/audio-settings` answers 403; `GET /api/audio-settings` carries `public_mode`, and the settings dialog shows the voice and recognition choices read-only (device pickers and the mic test stay usable). The only way to pick the billed Google STT backend per request is that endpoint, so it is closed too.
- **Daily limits** (UTC day, HTTP 429 with a friendly `detail`; only enforced in public mode): `TUTOR_DAILY_LIVE_TURNS_PER_LEARNER` (40, live `/turn` and `/turn-audio`), `TUTOR_DAILY_LIVE_SESSIONS_PER_LEARNER` (10), `TUTOR_DAILY_TUTOR_ASKS_PER_LEARNER` (20), `TUTOR_DAILY_STT_PER_LEARNER` (200) and `TUTOR_DAILY_TTS_CHARS_GLOBAL` (100000 characters actually sent to Google, cache hits are free; over the cap the speech endpoints answer 503 and the lesson shows captions). Counters live in memory (`DailyQuota`, `backend/app/domain/quota.py`) in one process, so a restart resets them; a second process would need a shared store.
- **LLM quota.** Groq's free tier answers 429 with a long `retry-after` when the day's tokens are gone. The adapter raises `LLMRateLimitError` (port-level, with `retry_after_s`); a wait over 60 s (or unknown) ends the live turn with an SSE `error` event, or `/api/tutor/ask` with 429, saying "The free tutor has used up today's AI quota. Please come back tomorrow." instead of a scripted line. Shorter limits keep the old behaviour (one short wait, then the scripted fallback). The end-of-session summary still falls back to its scripted text.
- **Source link.** Every header carries a "Source code" link (`SOURCE_CODE_URL` in `frontend/src/domain/publicSite.ts`), as the AGPL asks.
