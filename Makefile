# Environment defaults: the drive holding the repo is exFAT (no symlinks), so the venv
# and the uv cache (which also uses symlinks) live on the internal disk. See docs/adr/0001-venv-on-internal-disk.md.
# Run make from the repo root (or `make -C <repo>`). $(CURDIR) is used because make cannot
# split paths that contain spaces.
ROOT := $(CURDIR)
export UV_PROJECT_ENVIRONMENT ?= $(HOME)/.cache/german-tutor/venv
export UV_CACHE_DIR ?= $(HOME)/.cache/german-tutor/uv
export UV_LINK_MODE ?= copy
export npm_config_cache ?= $(ROOT)/.cache/npm
# Hugging Face downloads stay on the repo drive, not on the nearly full internal disk.
export HF_HOME ?= $(ROOT)/.cache/huggingface

.PHONY: setup check check-backend check-frontend format test test-backend test-frontend \
	dev-backend dev-frontend models roundtrip stt-eval record-clip test-integration stt-candidates review-clips llm-latency migrate \
	speak content-check content-load blocks-catalog pictures-manifest pictures app narration-audio lexicon-forms tutor-eval live-roundtrip

setup:
	cd "$(ROOT)" && uv sync
	cd "$(ROOT)/frontend" && npm ci

check: check-backend check-frontend

check-backend:
	cd "$(ROOT)" && uv run ruff format --check
	cd "$(ROOT)" && uv run ruff check
	cd "$(ROOT)" && uv run mypy
	cd "$(ROOT)" && uv run pytest

check-frontend:
	cd "$(ROOT)/frontend" && npm run format:check
	cd "$(ROOT)/frontend" && npm run lint
	cd "$(ROOT)/frontend" && npm run typecheck
	cd "$(ROOT)/frontend" && npm run test

format:
	cd "$(ROOT)" && uv run ruff format
	cd "$(ROOT)/frontend" && npm run format

test: test-backend test-frontend

test-backend:
	cd "$(ROOT)" && uv run pytest

test-frontend:
	cd "$(ROOT)/frontend" && npm run test

dev-backend:
	cd "$(ROOT)" && uv run uvicorn app.main:app --reload --reload-dir backend \
		--host 127.0.0.1 --port 8000

dev-frontend:
	cd "$(ROOT)/frontend" && npm run dev

# Production mode: build the front end, then serve it and the API from one process.
app: migrate content-load
	cd "$(ROOT)/frontend" && npm run build
	cd "$(ROOT)" && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

# Pre-generate narration audio (warm the cache). Google voices cost money, so --all is explicit.
# Example: make narration-audio ARGS="--lesson A1-akk-01"
narration-audio:
	cd "$(ROOT)" && uv run python backend/scripts/narration_audio.py $(ARGS)

# Speech test (Phase 1). Extra arguments: make roundtrip ARGS="--stt whisper --once"
# make models downloads only faster-whisper small and the phoneme CTC model.
# roundtrip and speak call Google text-to-speech: they are billed.
models:
	cd "$(ROOT)" && uv run python backend/scripts/download_models.py

roundtrip:
	cd "$(ROOT)" && uv run python backend/scripts/speech_roundtrip.py $(ARGS)

# Speak mixed-language text. Example: make speak ARGS='"Hund is masculine, so {de:der} becomes {de:den}."'
speak:
	cd "$(ROOT)" && uv run python backend/scripts/speak.py $(ARGS)

stt-eval:
	cd "$(ROOT)" && uv run python backend/scripts/stt_error_test.py $(ARGS)

stt-candidates:
	cd "$(ROOT)" && uv run python backend/scripts/candidate_scoring_eval.py $(ARGS)

record-clip:
	@test -n "$(N)" || { echo "usage: make record-clip N=01 [ARGS=--force]"; exit 2; }
	cd "$(ROOT)" && uv run python backend/scripts/record_clip.py $(N) $(ARGS)

review-clips:
	cd "$(ROOT)" && uv run python backend/scripts/review_clips.py $(ARGS)

# LLM delay (real calls on the plan). Example: make llm-latency ARGS="--backend agy --calls 3"
llm-latency:
	cd "$(ROOT)" && uv run python backend/scripts/llm_latency.py $(ARGS)

# Live tutor evaluation scenarios (eval/tutor/scenarios.json). Offline fake by default; pass
# ARGS="--live --max-scenarios 3" to run against Vertex AI Gemini (billed).
tutor-eval:
	cd "$(ROOT)" && uv run python backend/scripts/tutor_eval.py $(ARGS)

# Server-side timing of a spoken live turn (real STT, phoneme checker and live LLM; throw-away
# database). Example: make live-roundtrip ARGS="--clip eval/stt_errors/01.wav --turns 3"
# --tts also times Google text-to-speech for the first sentence (billed).
live-roundtrip:
	cd "$(ROOT)" && uv run python backend/scripts/live_roundtrip.py $(ARGS)

test-integration:
	cd "$(ROOT)" && uv run pytest -m integration

# Create or update the database (Phase 3). URL: TUTOR_DATABASE_URL, default <repo>/data/tutor.db.
migrate:
	cd "$(ROOT)" && uv run alembic -c backend/alembic.ini upgrade head

# Content pipeline (Phase 4): validate content/ and mirror it into the database.
content-check:
	cd "$(ROOT)" && uv run python backend/scripts/content_check.py $(ARGS)

content-load:
	cd "$(ROOT)" && uv run python backend/scripts/content_load.py $(ARGS)

# Learner dictionary (content/lexicon/): list German words without an entry (--missing, --stats,
# --lesson ID, --format).
lexicon-forms:
	cd "$(ROOT)" && uv run python backend/scripts/lexicon.py $(ARGS)

# Block catalog for the lesson-generating AI: content/BLOCKS.md and content/schema/*.json.
blocks-catalog:
	cd "$(ROOT)" && uv run python backend/scripts/blocks_catalog.py $(ARGS)

# Pictures (Fluent Emoji, MIT): pin the manifest, then download what content/ uses.
pictures-manifest:
	cd "$(ROOT)" && uv run python backend/scripts/pictures.py manifest $(ARGS)

pictures:
	cd "$(ROOT)" && uv run python backend/scripts/pictures.py fetch $(ARGS)
