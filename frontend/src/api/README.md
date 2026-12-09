# Frontend API Contract (Phase 5)

The frontend communicates with the FastAPI backend through the typed client in `client.ts`.
Every JSON payload is validated at the boundary using Zod schemas in `../domain/schemas.ts`,
mirrored from `content/schema/lesson-bundle.schema.json`.

## Endpoints

### 1. List lessons by CEFR level

- **Request:** `GET /api/lessons?level={A1|A2|B1|B2}`
- **Response (`200 OK`, `application/json`):** Array of lesson summaries (empty array `[]` when no lessons exist for the chosen level).

```json
[
  {
    "lesson_id": "A1-akk-01",
    "goal": "Use den/einen/keinen for masculine direct objects",
    "skill_ids": ["grammar.accusative.articles"],
    "slide_count": 6,
    "exercise_count": 20
  }
]
```

### 2. Fetch one lesson bundle

- **Request:** `GET /api/lessons/{lesson_id}`
- **Response (`200 OK`, `application/json`):** `LessonBundle` matching `content/schema/lesson-bundle.schema.json`:

```json
{
  "lesson": {
    "lesson_id": "A1-akk-01",
    "skill_ids": ["grammar.accusative.articles"],
    "level": "A1",
    "goal": "...",
    "slides": [],
    "key_points": [],
    "vocab": []
  },
  "exercises": []
}
```

### 3. Narration step audio

- **Request:** `GET /api/narration/{lesson_id}/{slide_index}/{step_index}.wav`
- **Response (`200 OK`, `audio/wav`):** Cached WAV audio for slide `slide_index` (0-based), narration step `step_index` (0-based).
- **Fallback:** If the audio fails to load or play, the slide player displays a non-blocking notice, renders the step captions with `{de:...}` markup stripped and styled, and lets the learner step through without getting stuck.

### 4. Quick-check question audio

- **Request:** `GET /api/narration/{lesson_id}/{slide_index}/check/{check_index}.wav`
- **Response (`200 OK`, `audio/wav`):** Cached WAV audio for slide `slide_index` (0-based), quick check `check_index` (0-based).
- Quick-check answers are checked in the browser using `normalizeAnswer` (NFC, case-folded including `ß -> ss`, punctuation dropped, whitespace collapsed), mirroring `backend/app/domain/text.py`.

### 5. Check a typed exercise answer

- **Request:** `POST /api/exercises/{exercise_id}/check`
- **Body (`application/json`):**

```json
{
  "answer": "Ich habe einen Hund.",
  "source": "typed"
}
```

- **Response (`200 OK`, `application/json`):**

```json
{
  "correct": true,
  "matched": "Ich habe einen Hund.",
  "expected": ["Ich habe einen Hund.", "Ich habe keinen Hund."]
}
```

## Static Assets

- **Pictures:** `GET /pictures/{picture_id}.svg` (served statically from `frontend/public/pictures/`).

## Error Handling & Validation

- Every request enforces a timeout (`DEFAULT_REQUEST_TIMEOUT_MS = 10_000`) and supports `AbortSignal`.
- Failures throw a typed `ApiError` with `kind`: `"network" | "timeout" | "http" | "validation"`, optional `status`, and `details`.
- Views surface validation and network errors directly to the learner with a retry action.
