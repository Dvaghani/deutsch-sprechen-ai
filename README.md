# German Tutor Brain

A speaking-first AI German tutor: you talk, it listens, corrects and teaches. It is built for
self-use first and structured (ports and adapters, `learner_id` on every table) so that adding
users later means extending the code. What it does is in [docs/SPEC.md](docs/SPEC.md); the build
order is in [docs/PLAN.md](docs/PLAN.md).

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you)
- Node.js 22 and npm
- GNU make and git
- `espeak-ng` (system package; the drill-answer scorer phonemizes candidate sentences with it)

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
[docs/adr/0001-venv-on-internal-disk.md](docs/adr/0001-venv-on-internal-disk.md).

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

## Test and check

```bash
make check    # ruff format --check, ruff check, mypy, pytest, then prettier --check, eslint, tsc, vitest
make format   # ruff format and prettier --write
make test     # tests only
```

Tests marked `integration` (slow, need real models or hardware) are skipped by default.

## Database (Phase 3)

Learner data (skills, error patterns, session summaries, facts) lives in SQLite at
`data/tutor.db` (gitignored; the folder is created on first use). Set `TUTOR_DATABASE_URL` to
use another SQLAlchemy URL. Create or update the tables with:

```bash
make migrate    # alembic upgrade head
```

Migrations are in `backend/migrations/`; the Alembic config is `backend/alembic.ini`. Repositories
are synchronous, so call them from plain `def` FastAPI endpoints (run in the thread pool).

## Content pipeline (Phase 4)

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

## Models and speech test (Phase 1)

Speech models live in `models/` at the repository root (gitignored, never committed). Downloads
use `HF_HOME=<repo>/.cache/huggingface` (set by the Makefile and `scripts/env.sh`) so nothing
lands on the internal disk.

```bash
make models        # idempotent; downloads Parakeet int8 (~670 MB), faster-whisper small (~490 MB), Piper voices Thorsten and Mike (~63 MB each), wav2vec2 espeak-phoneme CTC (~635 MB)
make roundtrip                                      # mic -> STT -> Piper -> speakers, seconds per stage
make roundtrip ARGS="--stt parakeet --once"          # comparison backend (default whisper), one turn
make roundtrip ARGS="--input-wav some.wav --once --no-playback"   # measure latency without speaking
make speak ARGS='"Hund is masculine, so {de:der} becomes {de:den}."'   # mixed English and German, two voices
make test-integration                               # slow tests with the real models
```

### Voices

Text-to-speech uses one Piper voice per language behind the `TextToSpeech` port: German
`de_DE-thorsten-medium`, English `en_US-mike-medium`. A `MultilingualSpeaker` reads text where
English is the default and German parts sit inside `{de:...}`, joining the pieces into one clip
with a short pause where the language changes. Change a voice with `TUTOR_TTS_VOICE_DE` /
`TUTOR_TTS_VOICE_EN` (a Piper model name under `models/piper/`); another engine is added by a new
value in `TtsBackend` / `TtsBackendEn` (settings) and a branch in `adapters/tts/factory.py`.

English can also be spoken by Thorsten with a German accent: `TUTOR_TTS_BACKEND_EN=piper_accented`,
`TUTOR_TTS_VOICE_EN=de_DE-thorsten-medium` (the model that speaks), and
`TUTOR_TTS_ACCENT_PHONEMIZER=en_US-mike-medium` (used only to turn English text into phonemes,
which are then mapped onto sounds German has). This is a style option and is less intelligible than
Mike. Try it for one run with `make speak ARGS='--en-backend piper_accented "..."'`.

### Google Cloud speech (optional)

Local models stay the default and work offline. Google Cloud Text-to-Speech (Chirp 3 HD voices)
and Speech-to-Text v2 (`chirp_3`, location `eu`) can replace them, chosen by settings. The
drill-answer checker (phoneme CTC) always stays local. **Audio and text leave the laptop and are
billed to your GCP project.**

1. In the Google Cloud console, create or pick a project with billing on, and enable the
   "Cloud Text-to-Speech API" and "Cloud Speech-to-Text API".
2. Create a service account (give it "Cloud Speech Client" for Speech-to-Text), create a JSON key
   and save it outside the repository.
3. Point the standard variable at it: `export GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json`
   (or `TUTOR_GOOGLE_CREDENTIALS_FILE` in `.env`). Set `TUTOR_GOOGLE_PROJECT_ID` if the key file
   has no project id. Never commit the key.
4. Choose backends: `TUTOR_TTS_BACKEND_DE=google` and/or `TUTOR_TTS_BACKEND_EN=google` (voices
   `TUTOR_GOOGLE_TTS_VOICE_DE` / `_EN`, default `de-DE-Chirp3-HD-Charon` / `en-US-Chirp3-HD-Charon`,
   speed `TUTOR_GOOGLE_TTS_SPEAKING_RATE`); speech-to-text with `--stt google` in
   `make roundtrip`, or `make stt-eval ARGS="--backends google"` (never part of the default
   comparison). Model and location: `TUTOR_GOOGLE_STT_MODEL`, `TUTOR_GOOGLE_STT_LOCATION`.
5. Try it: `make speak ARGS='--de-backend google --en-backend google "Listen. {de:Guten Tag.}"'`
   and `make test-integration` (the Google tests run only when credentials are set).

Missing credentials, rejected credentials, quota and network problems each raise a clear error.
Narration style: English narration and German examples hand over only at sentence boundaries
(see `narration_style_issues`); the handover pause is 0.45 s. See
[docs/adr/0004-optional-google-cloud-speech.md](docs/adr/0004-optional-google-cloud-speech.md).

The STT error test measures whether deliberate learner mistakes survive transcription:

1. Read [eval/stt_errors/README.md](eval/stt_errors/README.md) (30 sentences, recording tips).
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
   drifted into another language). The two backends (`parakeet`, `whisper`) are loaded
   one after the other, never together. Pick one with `make stt-eval ARGS="--backends parakeet"`.

### Drill-answer verification (candidate scoring)

Open transcription changes what a learner said toward correct German, so a drill answer is
checked differently: `make stt-candidates` scores a short list of candidate sentences
(`[spoken, corrected]`, built from each clip's `mistakes[0]`) as log P(candidate | audio) with a
wav2vec2 CTC phoneme model that has no language model, and the highest wins. Candidates are
phonemized with the `espeak-ng` command line. Why this model and not Parakeet or a character
model: [docs/adr/0002-stt-and-drill-verification.md](docs/adr/0002-stt-and-drill-verification.md); results on verified clips and the current decision: [docs/adr/0003-whisper-open-transcription-verified-clips.md](docs/adr/0003-whisper-open-transcription-verified-clips.md).

Sets: **A** your real clips (the sentence with the mistake: expect "spoken"); **B-real** your
`NN-correct.wav` clips (expect "corrected"); **B** Piper saying the corrected sentence and **C**
Piper saying the wrong one, as deterministic controls. Piper audio stays in memory.

Record the corrected versions after the mistake clips, one by one:

```bash
make record-clip N=01 ARGS=--correct   # shows the corrected sentence; writes eval/stt_errors/01-correct.wav
```

Read the corrected sentence naturally, as you would say it in a conversation. Existing files need
`ARGS="--correct --force"`. Missing correct clips are listed as "not recorded yet" and skipped.
Balanced accuracy is mean(A, B-real) when any correct clips exist, otherwise mean(A, B), and the
output says which. Options go through `ARGS`: `--margin 0 1 2 4` (unsure thresholds in nats),
`--phoneme-model FILE` (another ONNX file in the model folder), `--verbose`.

Settings (env prefix `TUTOR_`, see `.env.example`): `TUTOR_MODELS_DIR`, `TUTOR_STT_THREADS`.

## LLM adapter (Phase 2)

Code talks to the `LLMClient` port (`backend/app/ports/llm.py`): `generate(prompt_id, variables, ResponseModel)` returns a validated Pydantic instance. `TUTOR_LLM_BACKEND` picks the backend: `claude_code` (default) calls the `claude` CLI in print mode, signed in with the Pro plan; `agy` calls the Google Antigravity CLI (`agy -p`, Gemini or Claude models on the Antigravity plan; model ids from `agy models`). Both run in an empty temporary directory without tools, with API-key variables removed from the child environment, so neither bills an API key. `agy` has no system-prompt flag and takes the prompt as an argument, so the system prompt is a delimited block at the top of the prompt and `--sandbox` and `--disable-slash-commands` are set. Prompts are files in `backend/prompts/<name>.md`: first line `version: <n>`, then the text with `{{name}}` slots. An invalid answer is retried once with the validation error, then raises `LLMResponseValidationError`. Each call logs prompt id, version, model, attempts, latency and outcome at INFO; full prompts and raw output only at DEBUG.

```bash
make llm-latency ARGS="--calls 5 --model haiku"   # real calls; median and worst latency
make llm-latency ARGS="--backend agy --calls 3"   # same through the Antigravity CLI
```

Settings: `TUTOR_LLM_BACKEND`, `TUTOR_LLM_COMMAND`, `TUTOR_LLM_MODEL`, `TUTOR_LLM_TIMEOUT_S`, `TUTOR_AGY_COMMAND`, `TUTOR_AGY_MODEL`, `TUTOR_AGY_TIMEOUT_S`, `TUTOR_PROMPTS_DIR` (see `.env.example`).

## Attribution and licences

- **Parakeet TDT 0.6B v3** speech-to-text model by NVIDIA, licensed CC BY 4.0
  (ONNX conversion by istupakov, `istupakov/parakeet-tdt-0.6b-v3-onnx`).
- **Thorsten voice** (`de_DE-thorsten-medium`, Thorsten Mueller) for Piper, CC0.
- **Mike voice** (`en_US-mike-medium`) for Piper, CC0: OHF-Voice voice-datasets
  (`github.com/OHF-Voice/voice-datasets`), packaged in `rhasspy/piper-voices`.
- **wav2vec2-lv-60-espeak-cv-ft** (phoneme model) by Meta AI, Apache-2.0; ONNX export
  (`sadda-speech/wav2vec2-espeak-ctc`) by sadda-speech.
- **faster-whisper `small`** (Systran conversions of OpenAI Whisper), MIT; used for comparison only.
- **piper-tts** (the Python package) is GPL-3.0. That is fine for running on your own machine
  or server; check before shipping it inside a downloadable app.
- `onnx-asr` and `sounddevice` are MIT licensed.
- **Fluent Emoji** (flat style SVGs in `frontend/public/pictures/`) by Microsoft Corporation,
  MIT, from `github.com/microsoft/fluentui-emoji`; the licence text ships next to the pictures
  (`LICENSE-fluentui-emoji.txt`).
