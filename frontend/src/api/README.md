# Frontend API Contract (Phase 5)

The frontend communicates with the FastAPI backend through the typed client in `client.ts`.
Every JSON payload is validated at the boundary using Zod schemas in `../domain/schemas.ts`,
mirrored from `content/schema/lesson-bundle.schema.json`.

## Endpoints

### 1. List lessons by CEFR level (with learner progress)

- **Request:** `GET /api/lessons?level={A1|A2|B1|B2}`
- **Response (`200 OK`, `application/json`):** Array of lesson summaries (empty array `[]` when no lessons exist for the chosen level). Each summary includes `progress` for the configured learner (`TUTOR_LEARNER_ID`, default `"me"`).

```json
[
  {
    "lesson_id": "A1-akk-01",
    "goal": "Use den/einen/keinen for masculine direct objects",
    "skill_ids": ["grammar.accusative.articles"],
    "slide_count": 8,
    "exercise_count": 25,
    "progress": {
      "slides_seen": 3,
      "exercises_done": 5,
      "exercises_correct": 4,
      "percent": 24,
      "status": "in_progress"
    }
  }
]
```

### 2. Overall level progress

- **Request:** `GET /api/levels/{level}/progress`
- **Response (`200 OK`, `application/json`):**

```json
{
  "level": "A1",
  "lesson_count": 37,
  "lessons_done": 2,
  "lessons_in_progress": 1,
  "percent": 7
}
```

### 3. Fetch one lesson bundle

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

### 4. Fetch detailed progress for one lesson (resume + summary)

- **Request:** `GET /api/lessons/{lesson_id}/progress`
- **Response (`200 OK`, `application/json`):**

```json
{
  "lesson_id": "A1-akk-01",
  "slide_count": 8,
  "max_slide_seen": 7,
  "slides_seen": 8,
  "exercise_count": 25,
  "exercises_attempted": 25,
  "exercises_correct_first_try": 21,
  "exercises_correct": 24,
  "percent": 100,
  "status": "done",
  "completed_at": "2026-12-09T19:00:00Z",
  "mistakes": [
    {
      "exercise_id": "A1-akk-01-ex-3",
      "prompt_en": "Translate: I see the dog.",
      "prompt_de": null,
      "learner_answer": "Ich sehe der Hund.",
      "expected": ["Ich sehe den Hund."],
      "corrected_on_retry": true
    }
  ]
}
```

### 5. Record a slide as seen

- **Request:** `POST /api/progress/{lesson_id}/slide`
- **Body (`application/json`):** `{"slide_index": 2}` (0-based slide index; server keeps the maximum seen)
- **Response (`200 OK`, `application/json`):** Updated `LessonProgressSummary`.

### 6. Narration step audio

- **Request:** `GET /api/narration/{lesson_id}/{slide_index}/{step_index}.wav`
- **Response (`200 OK`, `audio/wav`):** Cached WAV audio for slide `slide_index` (0-based), narration step `step_index` (0-based).
- **Fallback:** If the audio fails to load or play, the slide player displays a non-blocking notice, renders the step captions with `{de:...}` markup stripped and styled, and lets the learner step through without getting stuck.

### 7. Quick-check question audio

- **Request:** `GET /api/narration/{lesson_id}/{slide_index}/check/{check_index}.wav`
- **Response (`200 OK`, `audio/wav`):** Cached WAV audio for slide `slide_index` (0-based), quick check `check_index` (0-based).
- Quick-check answers are checked in the browser using `normalizeAnswer` (NFC, case-folded including `ß -> ss`, punctuation dropped, whitespace collapsed), mirroring `backend/app/domain/text.py`.

### 8. Check a typed exercise answer (auto-records progress)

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

Checking an exercise automatically persists the learner's attempt and updates `lesson_progress` (first-try correctness is fixed on the first attempt and never flipped by retries).

### 9. Ask the AI tutor

- **Request:** `POST /api/tutor/ask`
- **Body (`application/json`):**

```json
{
  "lesson_id": "A1-akk-01",
  "slide_index": 2,
  "exercise_id": null,
  "question": "Why does der become den here?",
  "history": [
    { "role": "learner", "text": "Hi!" },
    { "role": "tutor", "text": "Hello! Ask me anything about this lesson." }
  ]
}
```

- Constraints: `question` is 1–500 chars; `history` has at most 6 turns; pass at most one of `slide_index` or `exercise_id`.
- **Response (`200 OK`, `application/json`):**

```json
{
  "reply": "Masculine nouns change their article in the accusative. Listen to this example: {de:Ich sehe den Hund.}"
}
```

- **Errors:** LLM failures and timeouts return `503 Service Unavailable` with a friendly JSON `detail` message.

### 10. On-demand speech synthesis

- **Request:** `POST /api/speech`
- **Body (`application/json`):** `{"markup": "Listen to this example: {de:Ich sehe den Hund.}"}` (1–1500 chars, valid speech markup)
- **Response (`200 OK`, `audio/wav`):** Cached WAV audio synthesised per-segment by the configured `MultilingualSpeaker` and concatenated with language-switch pauses.
- **Fallback:** If synthesis fails (`503`), the chat still renders the tutor's text reply.

### 11. Single-sentence or word playback

- **Request:** `GET /api/say?lang={de|en}&text=...`
- **Constraints:** `lang` is `"de"` or `"en"`; `text` is 1–300 characters after trimming (`422` otherwise).
- **Response (`200 OK`, `audio/wav`):** Cached WAV audio through the shared per-segment cache, with `Cache-Control: public, max-age=31536000, immutable`. Used by all 🔊 replay buttons, listen exercises (`audio_de`), and dictionary popup lemmas.

### 12. TTS usage counters

- **Request:** `GET /api/speech/usage`
- **Response (`200 OK`, `application/json`):** Today and month-to-date billed characters per TTS backend (recorded on cache misses only in `data/tts-usage.jsonl`):

```json
{
  "today": { "total_chars": 1234, "by_backend": { "google": 1234 } },
  "month": { "total_chars": 5678, "by_backend": { "google": 5678 } }
}
```

### 13. Learner dictionary (lexicon)

- **Request:** `GET /api/lexicon` (supports `If-None-Match` → `304 Not Modified`)
- **Response (`200 OK`, `application/json`):** One JSON document `{ "entries": {...}, "forms": {...} }` loaded once at startup from `content/lexicon/`, served with `ETag` and `Cache-Control: public, max-age=300`. Validated with Zod on the client and kept in memory for zero-network word lookups.

## Static Assets

- **Pictures:** `GET /pictures/{picture_id}.svg` (served statically from `frontend/public/pictures/`).

## Error Handling & Validation

- Every request enforces a timeout (`DEFAULT_REQUEST_TIMEOUT_MS = 10_000`; `SPEECH_REQUEST_TIMEOUT_MS = 30_000`; `TUTOR_REQUEST_TIMEOUT_MS = 95_000`) and supports `AbortSignal`.
- Failures throw a typed `ApiError` with `kind`: `"network" | "timeout" | "http" | "validation"`, optional `status`, and `details`.
- Views surface validation, network, and server errors directly to the learner with a retry action.
