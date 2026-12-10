# German Tutor Brain

A speaking-first AI German tutor. You learn German by talking: a live tutor teaches each lesson in
a spoken conversation, listens to your answers, corrects you gently and remembers the mistakes you
keep making so they come back in the next session.

> **Status:** early and under active development. The curriculum covers **A1** (37 lessons) and the
> tutor explains in English. Expect rough edges and breaking changes.

## Features

- **Live spoken lessons.** A lesson conductor in code walks through six phases (warm-up, present,
  guided practice, drill, free use, wrap-up) while the LLM does the talking. Replies stream
  sentence by sentence, and you can interrupt the tutor by starting to speak.
- **Hands-free speaking.** Voice activity detection (Silero VAD) runs in the browser and decides
  when you have finished a sentence, so there is no record button to hold.
- **Mistakes that are really checked.** Speech-to-text tends to "fix" what a learner said. For
  drill answers, a phoneme model scores the correct sentence and the known wrong ones against your
  actual audio. When it is unsure, or the difference is hard to hear (-e/-er, umlauts, final
  -e/-n), the tutor asks "did you mean ...?" instead of marking you wrong.
- **Memory of your errors.** Mistakes, recurring error patterns, mastery and session summaries are
  stored per learner, and the next session's warm-up starts from them.
- **Guard rails.** The tutor's German is checked against the vocabulary taught so far, and the
  check cards on screen come from code, not from the LLM.
- **Reviewed curriculum.** Lessons are generated ahead of time from hand-written skill items,
  reviewed and committed as JSON. The app never invents lesson content live.
- **A built-in dictionary.** Click any German word in a lesson to see its lemma, gender, plural
  and meaning.

## How it works

```
browser (React + Vite)                         server (FastAPI)
  mic -> Silero VAD -> WAV  ----------------->  speech-to-text (faster-whisper, local)
                                                + phoneme drill checker (wav2vec2 CTC, local)
                                                -> lesson conductor (state machine, in code)
                                                -> LLM (Claude CLI locally, or Groq)
  speakers <- audio <- sentences (SSE)  <-----  -> Google Cloud Text-to-Speech (cached)
```

The backend follows ports and adapters: speech-to-text, text-to-speech, the LLM and the
repositories are interfaces, and the domain core does no I/O. The LLM backend is chosen by
settings, so nothing outside its adapter knows which one runs.

| Part | Technology |
| --- | --- |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2.0 + Alembic (SQLite), Pydantic v2, uv |
| Front end | React + TypeScript (Vite), zod |
| Speech-to-text | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) `small` int8 (local); Google Speech-to-Text v2 optional |
| Drill checker | `wav2vec2-lv-60-espeak-cv-ft` (ONNX) with `espeak-ng` |
| Text-to-speech | Google Cloud Text-to-Speech, Chirp 3 HD voices |
| LLM | `claude` CLI in print mode (default), or Groq (`openai/gpt-oss-120b`) |

## Quick start

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.12), Node.js 22 with npm, GNU
make, git and the `espeak-ng` system package. Linux is the tested platform.

```bash
git clone https://github.com/Dvaghani/deutsch-sprechen-ai.git
cd deutsch-sprechen-ai
make setup             # uv sync + npm ci
make models            # local speech models into models/ (about 1.1 GB)
cp .env.example .env   # then fill in the settings below
make app               # migrate, load content, build, serve on http://127.0.0.1:8000
```

Open http://127.0.0.1:8000, pick a lesson and press **Start live lesson**. Allow the microphone
when the browser asks. For development with hot reload, run `make dev-backend` and
`make dev-frontend` (http://localhost:5173) instead.

### Choose an LLM

| Setting | Use | Notes |
| --- | --- | --- |
| `TUTOR_LLM_BACKEND=claude_code` (default) | local use | Calls the `claude` CLI, signed in with your own plan. Streams, first words after about 1 s |
| `TUTOR_LLM_BACKEND=groq` | servers, or no Claude plan | Set `GROQ_API_KEY`. Each reply arrives whole in under a second. The free tier (about 1000 requests a day, 8000 tokens a minute) is enough for one learner |

Set `TUTOR_LIVE_LLM_BACKEND` the same way for the live tutor. Other backends (`agy`,
`gemini_vertex`) are described in the [developer guide](docs/DEVELOPMENT.md#llm-adapter).

### Google credentials (voice)

The tutor speaks through Google Cloud Text-to-Speech, which is billed to your own Google Cloud
project. Enable the Text-to-Speech API, create a service account key, keep it outside the
repository and set `GOOGLE_APPLICATION_CREDENTIALS` (or `TUTOR_GOOGLE_CREDENTIALS_FILE`) to its
path. Audio is generated only when needed and cached in `data/audio-cache/`, so a lesson is
billed once. Step by step: [Google Cloud speech](docs/DEVELOPMENT.md#google-cloud-speech).

Without credentials the app still runs: the tutor's replies are shown as text, and speech
recognition stays local.

### Hardware

The speech models stay in memory: the drill checker needs about 2 GB of RAM and faster-whisper
about 0.5 GB more. On a small machine, `TUTOR_DRILL_CHECKER=off` skips the drill checker, and
drills are then graded from the transcript.

## Hosting

The public beta runs on one Google Compute Engine VM (backend container, SQLite, Caddy with
HTTPS), with the front end on Vercel and the LLM on Groq. `TUTOR_PUBLIC_MODE=true` gives every
browser its own anonymous learner and enforces daily limits. Every push to `main` that passes
`make check` deploys automatically. Setup and costs:
[docs/adr/0007-public-beta-hosting.md](docs/adr/0007-public-beta-hosting.md); files in
[deploy/](deploy/), [Dockerfile](Dockerfile) and
[.github/workflows/ci-deploy.yml](.github/workflows/ci-deploy.yml).

## Documentation

| Document | What is in it |
| --- | --- |
| [docs/SPEC.md](docs/SPEC.md) | What the product does and the five data shapes |
| [docs/PLAN.md](docs/PLAN.md) | Build phases and what each one delivered |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Every `make` target and setting: database, content pipeline, speech, LLM, live tutor, evals |
| [docs/adr/](docs/adr/) | Architecture decisions (speech-to-text, drill verification, voices) |
| [docs/research/](docs/research/) | Research behind the live tutor |
| [content/BLOCKS.md](content/BLOCKS.md) | Lesson block catalog for writing new lessons |

## Contributing

Issues and pull requests are welcome. Before you open a pull request:

- run `make check` (formatting, lint, types and tests for backend and front end) and make sure it
  passes;
- add or update tests for what you changed;
- for lesson content, run `make content-check`; lessons are reviewed JSON, generated ahead of
  time, never at runtime;
- never commit secrets (`.env`, service account keys) or voice recordings (`*.wav` is ignored).

By contributing you agree that your work is licensed under the AGPL-3.0-or-later, like the rest
of the project.

## License

Copyright (C) 2026 Dhruvit Vaghani

This program is free software: you can redistribute it and/or modify it under the terms of the
GNU Affero General Public License as published by the Free Software Foundation, either version 3
of the License, or (at your option) any later version. It is distributed in the hope that it will
be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
FITNESS FOR A PARTICULAR PURPOSE. See [LICENSE](LICENSE) for the full text.

If you run a modified version on a server that other people use, the AGPL requires you to offer
those users the source code of your version.

### Third-party components

- **wav2vec2-lv-60-espeak-cv-ft** (phoneme model) by Meta AI, Apache-2.0; ONNX export
  (`sadda-speech/wav2vec2-espeak-ctc`) by sadda-speech.
- **faster-whisper `small`** (Systran conversions of OpenAI Whisper), MIT.
- **Silero VAD** (model MIT) through `@ricky0123/vad-web` (ISC), on `onnxruntime-web` (MIT).
- **Fluent Emoji** (flat style SVGs in `frontend/public/pictures/`) by Microsoft Corporation, MIT,
  from `github.com/microsoft/fluentui-emoji`; the licence text ships next to the pictures
  (`LICENSE-fluentui-emoji.txt`).
- `onnxruntime` and `sounddevice` are MIT licensed.
- **Google Cloud Text-to-Speech** and **Speech-to-Text**, **Groq** and **Claude** are cloud
  services used under their providers' terms; they are not part of this repository.
