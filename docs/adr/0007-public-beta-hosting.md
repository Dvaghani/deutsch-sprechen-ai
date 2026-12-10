# 0007: Public beta on one GCE VM with SQLite, front end on Vercel, LLM on Groq

Status: accepted (Phase 8a).

## Context

The project is open source (AGPL-3.0-or-later) and should be free for anyone to try while the GCP
free-trial credit lasts. Constraints:

- The live tutor needs the speech models in memory: faster-whisper `small` (about 0.5 GB) and the
  phoneme drill checker (about 2 GB, 3 s to load). They must load once, not per request.
- The `claude` CLI is tied to my own plan, so it cannot serve other people. Gemini on Vertex needs
  a paid billing account, which the free trial is not.
- The database is SQLite (a Fixed decision); Postgres comes later.
- It has to work tonight, with as little new code as possible.

## Decision

- **Backend:** one `e2-standard-2` VM (2 vCPU, 8 GB) in `europe-west3`, running the backend
  container (`Dockerfile`) and Caddy with Docker Compose (`deploy/`). SQLite, the audio cache and
  the models live on Docker volumes on the VM's disk. One uvicorn worker, so the models load once.
- **HTTPS:** a static IP with a Let's Encrypt IP-address certificate (six-day `shortlived`
  profile, renewed by Caddy). No domain is needed.
- **Front end:** Vercel builds `frontend/` and proxies `/api/*` to the VM (`frontend/vercel.json`),
  so the browser talks to one origin and no CORS is needed.
- **LLM:** Groq (`openai/gpt-oss-120b`) for both the offline and the live LLM. Free tier for now:
  about 200,000 tokens per day, or roughly 60 tutor turns for all visitors together. When it runs
  out, the app says "come back tomorrow" instead of falling back to scripted lines.
- **Google:** Text-to-Speech through the VM's service account (no key file); speech-to-text stays
  local (faster-whisper).
- **Public mode** (`TUTOR_PUBLIC_MODE=true`): an anonymous learner id per browser, fixed voice and
  speech settings, daily limits per learner and a global daily cap on TTS characters.
- **CI/CD:** `.github/workflows/ci-deploy.yml` runs `make check` on every push and pull request; on
  `main` it builds the image, pushes it to Artifact Registry and rolls it out over IAP SSH.
  Workload Identity Federation, restricted to this repository's `main` branch, means no keys in
  GitHub. Vercel deploys the front end from the same push.

## Consequences

- Cost: about $55-65 a month of credit for the VM, plus TTS characters (capped per day).
- One VM is a single point of failure, and a deploy restarts the app (a few seconds of downtime
  plus about 10 s to load the models). The daily limit counters live in memory and reset on
  restart.
- The Groq free tier is the real limit on how many people can learn per day. A paid Groq plan with
  a spend cap removes it without code changes.
- Moving to Postgres and Cloud Run later stays possible: the app is already a container, and the
  data access goes through repositories.
