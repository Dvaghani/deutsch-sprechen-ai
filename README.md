# German Tutor Brain

A speaking-first AI German tutor: you talk, it listens, corrects and teaches. It is built for
self-use first and structured (ports and adapters, `learner_id` on every table) so that adding
users later means extending the code. What it does is in [docs/SPEC.md](docs/SPEC.md); the build
order is in [docs/PLAN.md](docs/PLAN.md).

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you)
- Node.js 22 and npm
- GNU make and git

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

## Models

Speech models will live in `models/` at the repository root. The directory is gitignored; model
files are never committed.
