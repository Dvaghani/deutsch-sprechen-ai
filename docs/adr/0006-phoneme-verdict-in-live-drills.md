# 0006: The phoneme verdict grades spoken answers in live drills

Status: accepted. Builds on [0003](0003-whisper-open-transcription-verified-clips.md).

## Context

In a live drill a spoken answer used to go browser, `POST /api/stt` (Google about 0.7 s), then
`POST /api/live/sessions/{id}/turn` with the transcript. Two problems:

- STT corrects about a third of my mistakes into correct German, so the transcript cannot grade a
  drill: I say "ein Hund" and get "einen Hund".
- An answer that is not an exact match of `expected` or `wrong_answers` went to a non-streaming
  `mistake_check` LLM call (about 2.7 s) before the tutor reply could even start streaming.

The phoneme CTC scorer (`CtcCandidateScorer`) already separates the expected sentence from the
known-wrong ones on my own clips. Measured here: 3.3 s to load, about 0.15 s of scoring per second
of audio (about 0.4 s for a 2 to 3 s answer).

## Decision

- **One audio turn endpoint:** `POST /api/live/sessions/{id}/turn-audio` takes the WAV, so the
  server has the audio when it grades. It streams the same SSE events as `/turn`, preceded by
  `transcript` (`text`, `stt_ms`, `check_ms`) or `no_speech`. The old `/api/stt` and `/turn` stay
  (typed answers, the speech settings dialog).
- **In parallel:** STT and phoneme scoring run at the same time in worker threads, so the check
  costs about the longer of the two, not the sum.
- **The phoneme verdict overrides the transcript** for drill grading when the transcript is an
  attempt at the item (shares at least half the words of a candidate; a help request, English or a
  side remark takes the normal path). The recorded mistake is the heard candidate sentence, not the
  possibly auto-corrected transcript, with the curated rule of the skill.
- **Soft feedback (ADR 0003):** a margin of at least `TUTOR_DRILL_UNSURE_MARGIN_NATS` (default 2.0)
  for the expected sentence is correct; the same margin for a known-wrong one is incorrect unless
  the two sentences differ only by a hard-to-hear contrast (umlauts, final -e/-n/-r); everything
  else is `unsure`. An unsure answer is not wrong: it does not advance the item, count as an
  attempt or break the streak. The tutor asks "did you mean ...?", says the target as a whole
  German sentence and asks me to say it once more (the front end offers a replay of my answer).
  After a confident wrong answer the tutor follows the correction policy (at A1, self-correction
  first) and asks me to say the corrected sentence once it has been given.
- **A phoneme verdict skips the `mistake_check` LLM call**, which removes about 2.7 s from the turn.
  Answers without a verdict (no known-wrong candidate, scorer failure, side remark) use the
  existing transcript path.
- **Timings:** every turn logs one `live_turn` line with ids and milliseconds only, and the `done`
  event carries `timings_ms`; `make live-roundtrip` measures a spoken turn with the real parts.

## Consequences

- Cost: the phoneme model is held in memory (about 2 GB of RAM) and loads in about 3 s at startup,
  on a laptop that is already tight. `TUTOR_DRILL_CHECKER=off` skips it; drills then grade the
  transcript as before. If the model or `espeak-ng` is missing the app logs
  `drill checker disabled` and starts without it.
- The checker needs known-wrong answers: items without them (and free conversation) are graded
  from the transcript.
- Scoring is bounded by the 20 s upload limit and at most 8 candidates, so it stays under about 3 s.
- Hard-to-hear pairs mean some real mistakes are answered with "did you mean" instead of a
  correction; that is intended, a wrong "wrong" costs more than a missed one.
- The accuracy numbers of ADR 0003 are on my 30 sentences (60 verified clips); the thresholds stay settings so they
  can move with more clips.

## Measured (2026-12-10, this laptop)

`make live-roundtrip --clip eval/stt_errors/01.wav --turns 3` (Google STT, `claude -p` sonnet,
drill item 1 of A1-akk-01; the clip is 6.3 s long including silence, so the check is slower than
for a VAD-trimmed answer). Median ms from the server receiving the audio:

| path | STT | check | evaluate | first word of the tutor | reply done |
| --- | --- | --- | --- | --- | --- |
| transcript + `mistake_check` (checker off) | 939 | - | 2002 | 4098 | 5560 |
| phoneme verdict | 1055 | 1089 | 0 | 2304 | 3984 |

So the first word arrives about 1.8 s sooner. The browser adds the VAD end-of-turn wait (1.2 s of
silence), the upload, and Google TTS of the first sentence before I hear anything.

One finding on the way: the first briefing told the tutor to "give the correction" after a
phoneme-graded wrong answer while the A1 correction policy said "do not give away the corrected
sentence yet". With the contradiction the LLM's own first word took 1.8 to 3.6 s instead of about
1.0 s; with the instruction deferring to the policy it is back to about 1.05 s. Contradictory
briefings cost latency, not only quality.

ONNX Runtime's idle worker threads are set not to spin (`session.intra_op.allow_spinning=0`), so a
finished scoring run does not keep cores busy while the LLM subprocess starts; it did not change
the scoring time.
