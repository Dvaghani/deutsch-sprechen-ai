# German Tutor Brain — Design Spec
 
Dec 8, 2026 · Dhruvit
 
## Vision
 
The product is a speaking-first German tutor whose "brain" remembers every learner across sessions and steers each lesson toward natural, native-like speech. Writing supports speaking; it is not the goal.
 
Three principles shape every design choice:
 
- **Speaking is the default mode.** Every lesson ends in spoken output, and most exercises are answered by voice. Writing is used to make a rule visible, then the learner says it.
- **The tutor brain owns the plan, the LLM does the talking.** A deterministic layer (curriculum, learner memory, scheduler) decides *what* to teach next. The LLM decides *how* to say it. This keeps the model from drifting or teaching wrong grammar.
- **Every mistake is remembered and comes back.** An error is not just corrected; it becomes an item the brain re-tests until the learner produces the correct form unprompted, in fast speech.
 
The classroom flow per session: resume where the last session stopped, warm up on recurring mistakes, teach one new point on the left-side slides, drill it by speaking and writing, then a free conversation that uses it. Explanations are in English; practice and conversation are in German, with English fading as the level rises.
 
## System architecture
 
The system has three layers: the learner's screen and voice, speech and language models that do the talking, and the tutor brain that decides what happens next and remembers everything.
 
**Components**
 
| Layer | Component | Role |
| --- | --- | --- |
| Learner | Lesson slides (left pane) | Rule in English, German examples, say-it lines |
| Learner | Tutor pane + avatar (right pane) | Drills, writing, conversation, talking tutor |
| Learner | Microphone | Learner answers by voice; barge-in stops the tutor |
| Speech | Speech-to-text + scoring | Raw transcript and word timings; phoneme scores in parallel |
| Speech | Text-to-speech | Streams the reply sentence by sentence, with visemes |
| Models | Lesson generator | Slides and exercises for the item the brain picks |
| Models | Mistake engine | Error records tied to a curated `rule_id` |
| Models | Tutor LLM | Recasts, explains in English, asks the next question |
| Brain | Curriculum | Skill items, rules and prerequisites, hand-written |
| Brain | Learner memory | Mastery, error patterns, session summaries, facts |
| Brain | Scheduler | Resume, warm-up, reviews, next item, LLM briefing |
 
**Data flow**
 
- One spoken turn: Microphone → (voice) → Speech-to-text → (transcript) → Mistake engine → (errors) → Tutor LLM → (reply) → Text-to-speech → (audio + visemes) → Tutor pane.
- Lesson flow: Brain → (next item) → Lesson generator → (slides + exercises) → Lesson slides and tutor pane.
- Memory: Brain → (briefing) → Tutor LLM; Mistake engine → (error records) → Brain.
 
The brain picks each lesson item and briefs the tutor LLM, and the mistake engine writes every error back into its memory. Typed answers from the tutor pane go to the mistake engine by the same path as transcribed speech.
 
## The speaking loop
 
A spoken turn must feel like talking to a teacher: the tutor should start answering within about 1–1.5 s of the learner going quiet. That rules out waiting for each stage to finish; every stage streams into the next.
 
1. **Voice activity detection (VAD)** decides when the learner has finished. Learners pause mid-sentence while searching for words, so allow a longer silence window (around 1.2 s) than for native speakers, and a "hold on" gesture or button.
2. **Speech-to-text (STT)** transcribes German. Keep the raw transcript; do not let the STT clean up grammar, or errors disappear before the mistake engine sees them. Store word-level timestamps for fluency metrics.
3. **Pronunciation scoring** runs in parallel on the same audio, scoring phonemes against the expected or transcribed text (ü, ö, ch, r, final-consonant devoicing, word stress).
4. **Mistake engine** compares the transcript with the exercise target and returns structured error records (see schemas). Runs on a fast model.
5. **Tutor LLM** gets the learner's turn, the error records and the brain's context, and writes the reply: a short recast, an explanation if needed, and the next prompt.
6. **Text-to-speech (TTS)** streams the reply sentence by sentence, with viseme timings for the avatar. Support slowed speech (0.8x) for new material.
7. **Avatar** lip-syncs from visemes. Optional; the loop must work with voice only.
 
| Stage | Target latency | Choice (see Next steps) |
| --- | --- | --- |
| VAD end-of-turn | 0.6–1.2 s silence | Silero VAD, in the browser |
| STT | under 1 s after end of turn (measured RTF 0.32: about 0.6 s for a 2 s answer) | faster-whisper small int8, German forced, local (Google Chirp 3 optional: about 0.76 s per clip); drills check the answer with a phoneme scorer |
| Mistake engine + tutor LLM first token | under 600 ms | Claude (`claude -p`) or Gemini/Claude through Antigravity (`agy -p`); code-based comparison first in drills |
| TTS first audio | under 300 ms | Piper locally (Mike for English, Thorsten for German), or Google Chirp 3 HD Charon (about 0.55 s per sentence, so narration audio is generated once and cached) |
 
Two paths keep latency down. Conversation practice can send the reply first and run the mistake engine on the transcript in the background; feedback then arrives at the end of the exchange. Drills use the full pipeline, because there feedback is the point.
 
The learner can interrupt the tutor at any time (barge-in): TTS stops, and the brain logs the reply as unheard.
 
## The tutor brain: learner memory
 
The brain is a database plus a scheduler, not a long chat history. The LLM never sees past transcripts directly; it sees a compact briefing the brain builds before each session and each turn.
 
**What the brain stores**
 
- **Learner profile:** level per skill (speaking, listening, grammar, vocabulary, pronunciation), goals ("speak naturally at work", "pass telc B1"), interests for topic choice, native language (predicts typical errors).
- **Skill graph:** every curriculum item (grammar point, vocabulary set, sound, chunk like "Ich hätte gern…") with a mastery score from 0 to 1, last practised date and next review date.
- **Error log:** every mistake as a structured record, grouped into **error patterns** ("uses *der* instead of *den* after accusative verbs"). A pattern has a count, first and last seen, and a status: active, improving, or resolved.
- **Session summaries:** one short summary per session: what was taught, what went well, open patterns, where the learner stopped, and a line on how they felt (frustrated, confident).
- **Personal facts the learner shares** ("works as an engineer", "has a sister in Munich"), used to make conversation topics personal.
 
**How it decides what comes next**
 
1. **Resume:** start from the last session summary ("Last time we did Perfekt with *sein*; you stopped in the speaking drill").
2. **Warm-up:** pick the 2–3 active error patterns with the highest count × recency and drill them first, in speech.
3. **Due reviews:** skills whose next review date has passed (spaced repetition: the interval grows after each correct unprompted use, resets after an error).
4. **New material:** the next curriculum item whose prerequisites have mastery above about 0.7.
5. **Free conversation:** a topic from the learner's interests that naturally forces the new point and one active pattern.
 
**When a pattern counts as resolved:** correct in 3 separate sessions, at least once in free conversation, not only in a drill. Drill accuracy alone overstates mastery; spontaneous speech is the real test.
 
**What the LLM receives each turn** is a briefing of a few hundred tokens: the learner's level, today's lesson goal, the current exercise, the 3 most relevant active patterns, and any personal facts that fit the topic. After the session, an LLM call writes the session summary and proposes pattern updates; the brain validates and stores them.
 
## JSON schemas
 
Five records carry the whole system. The LLM produces lessons, exercises, errors and summaries as structured output that matches these shapes; the brain owns the learner profile and patterns. Field names are a starting point.
 
**Lesson** — generated per curriculum item; `key_points` feeds the exercise generator.
 
```json
{
  "lesson_id": "A1-akk-01",
  "skill_ids": ["grammar.accusative.articles"],
  "level": "A1",
  "goal": "Use den/einen/keinen for masculine direct objects",
  "slides": [
    {
      "title": "Who does what to whom",
      "explanation_en": "The direct object changes der to den, only for masculine nouns.",
      "examples": [
        {"de": "Ich sehe den Hund.", "en": "I see the dog.", "highlight": ["den"]}
      ],
      "say_it": "Ich habe einen Bruder.",
      "blocks": [
        {
          "type": "contrast_pair",
          "wrong": {"de": "Ich sehe der Hund."},
          "right": {"de": "Ich sehe den Hund.", "en": "I see the dog."},
          "note_en": "Hund is masculine, so the object takes den."
        }
      ]
    }
  ],
  "key_points": ["der -> den (masc. accusative)", "die/das unchanged"],
  "vocab": [{"de": "der Hund", "en": "dog", "audio": true, "picture": "dog"}]
}
```
 
**Exercise** — each one names the key point and skill it tests, so results update the right mastery score.
 
```json
{
  "exercise_id": "ex-8812",
  "lesson_id": "A1-akk-01",
  "skill_id": "grammar.accusative.articles",
  "mode": "speak",
  "type": "answer_question",
  "prompt_en": "Say what pets you have.",
  "prompt_de": "Hast du Haustiere?",
  "expected": ["Ich habe einen Hund.", "Ich habe keinen Hund."],
  "wrong_answers": ["Ich habe ein Hund.", "Ich habe kein Hund."],
  "accept_rule": "any sentence with correct masc. accusative article",
  "hint_en": "Hund is masculine.",
  "difficulty": 2,
  "blocks": [
    {
      "type": "picture_scene",
      "pictures": [{"picture": "dog"}, {"picture": "cat"}],
      "caption_en": "Which pets do you see?"
    }
  ]
}
```
 
`mode` is `speak`, `write` or `listen`; `type` covers fill_blank, reorder, translate, read_aloud, answer_question, describe_picture, roleplay, multiple_choice, dictation.

A slide's `blocks` and an exercise's `blocks` list interactive elements from the block catalog (noun card, article table, transform, word order, separable verb, conjugation table, dialogue, vocab grid, picture scene, contrast pair, clock, callout): each is `{"type": "<name>", ...props}`, validated against typed schemas and described in `content/BLOCKS.md` (generated by `make blocks-catalog`). Pictures (`picture` on a vocab item or block, `avatar` on a dialogue line) are ids of Fluent Emoji (MIT) in `content/pictures/manifest.json`. A `multiple_choice` exercise has at least two distinct `choices` and every `expected` answer is one of them. `audio_de` is the German text the app speaks in a listening exercise: a `listen` exercise needs `audio_de` or a `dialogue` block, and a `dictation` (mode `listen`) has `expected` exactly `[audio_de]`.

`wrong_answers` (optional) lists answers a learner typically gives that are wrong; the drill checker scores them against `expected` on the audio, and they must never overlap with `expected`.
 
**Error record** — one per mistake, returned by the mistake engine.
 
```json
{
  "error_id": "err-30431",
  "session_id": "s-0142",
  "exercise_id": "ex-8812",
  "source": "speech",
  "learner_said": "Ich habe ein Hund.",
  "correct": "Ich habe einen Hund.",
  "category": "grammar",
  "subtype": "case.accusative.article",
  "span": {"wrong": "ein", "right": "einen"},
  "rule_id": "grammar.accusative.articles",
  "explanation_en": "haben takes an accusative object; masculine ein becomes einen.",
  "severity": "meaning_ok",
  "pattern_id": "pat-akk-masc"
}
```
 
`category` is grammar, vocabulary, word_order, pronunciation or naturalness ("correct but no native would say it"). `severity` is meaning_ok, meaning_unclear or meaning_wrong.
 
**Learner profile with patterns** — owned by the brain, never written by the LLM directly.
 
```json
{
  "learner_id": "u-1",
  "native_language": "en",
  "goals": ["speak naturally at work"],
  "interests": ["cars", "cooking"],
  "levels": {"speaking": "A2", "grammar": "A2", "pronunciation": 0.62},
  "skills": {
    "grammar.accusative.articles": {"mastery": 0.55, "last_seen": "2026-12-07", "next_review": "2026-12-09"}
  },
  "patterns": [
    {
      "pattern_id": "pat-akk-masc",
      "description": "Uses ein/der instead of einen/den for masculine objects",
      "count": 14,
      "first_seen": "2026-11-20",
      "last_seen": "2026-12-07",
      "correct_streak_sessions": 1,
      "seen_in_free_talk": false,
      "status": "active"
    }
  ],
  "facts": ["works as an engineer"]
}
```
 
**Session summary** — written by the LLM at session end, validated by the brain.
 
```json
{
  "session_id": "s-0142",
  "date": "2026-12-08",
  "taught": ["A1-akk-01"],
  "stopped_at": {"lesson_id": "A1-akk-01", "phase": "speaking_drill", "exercise_id": "ex-8815"},
  "wins": ["pronounced ich correctly all session"],
  "pattern_updates": [{"pattern_id": "pat-akk-masc", "change": "improving"}],
  "fluency": {"words_per_min": 62, "mean_pause_s": 1.4},
  "mood": "motivated",
  "next_time": "Warm up on einen/keinen, then start Dativ prepositions"
}
```
 
## Mistake handling and feedback style
 
How the tutor corrects depends on the phase: interrupt for every error in a drill, almost never in conversation. Correcting every slip mid-conversation makes learners stop talking, which defeats the speaking goal.
 
| Phase | When to correct | How |
| --- | --- | --- |
| Drill (speaking or writing) | Immediately, every error on the target point | Show the wrong span, the right form and a one-line rule; learner repeats the corrected sentence aloud |
| Guided practice | After the turn, only target-point and meaning errors | Short recast, then the next prompt |
| Free conversation | Not during; only if meaning breaks down | Natural recast inside the reply ("Ah, du hast *einen* Hund! Wie heißt er?"); full review at the end |
| End-of-session review | Top 3 errors of the session | Explain, show 2 more examples, learner says each correct sentence once |
 
**A good correction has four parts:** what you said, what a native says, why (one rule, in English), and one more way to say it. The last part matters for the native-speech goal: learners should hear the natural alternative, such as *Ich hätte gern einen Kaffee* next to *Ich will einen Kaffee*.
 
**Naturalness errors get their own category.** A sentence can be grammatical and still sound like a textbook ("Ich bin gegangen zu dem Supermarkt" vs "Ich war einkaufen"). These are flagged gently and only once the learner reaches about A2, since early on correctness comes first.
 
**Pronunciation feedback stays narrow:** at most one sound per turn, chosen from the learner's active pronunciation patterns, with a slowed model recording and a minimal pair (Hunde / Hünde).
 
**Guarding against wrong explanations:** the explanation cites a `rule_id` from the curated curriculum, and the explanation text is generated from that rule's stored description. If the mistake engine cannot map an error to a rule, it corrects the sentence without explaining, rather than inventing a rule.
 
## Measuring progress toward native-like speaking
 
"Speaks natively" is tracked as four measurable dimensions, computed from every spoken turn in free conversation (drills inflate scores, so they are excluded).
 
| Dimension | Metric | Computed from |
| --- | --- | --- |
| Fluency | Speech rate (words per minute), mean pause length, pauses inside clauses, self-repairs | STT word timestamps |
| Accuracy | Errors per 100 words, by category; share of error-free turns | Error records |
| Pronunciation | Phoneme score per sound; word stress; overall intelligibility | Pronunciation scorer |
| Complexity and naturalness | Subordinate clauses per turn, verb-final order used, variety of vocabulary, native chunks used (*na ja*, *eigentlich*, *ich hätte gern*), naturalness flags | Transcript + error records |
 
Native speakers in casual conversation run at very roughly 120–180 words per minute; beginners are often under 60. The useful number is the learner's own trend, shown session by session, not a comparison with natives.
 
A monthly **speaking check** gives a clean benchmark: the same 5-minute task format (describe your weekend, argue a small opinion, handle a role-play) graded on the four dimensions and mapped to an approximate CEFR level. The learner sees the trend; the brain uses it to adjust difficulty.
 
## MVP build plan
 
Build the brain and the speaking loop first; the avatar comes last because it adds the least learning value and the most latency and cost. Each phase ends with a test you can run on yourself.
 
1. **Curriculum + schemas.** Write 10–15 A1/A2 skill items by hand (rule text, prerequisites, example sentences). Implement the five schemas and the lesson and exercise generators. *Done when:* one lesson renders on the left as slides and generates 8 valid exercises.
2. **Writing drills + mistake engine.** Typed answers, error records, the four-part correction. *Done when:* the engine catches and explains the errors in a test set of 50 hand-written wrong sentences, with no invented rules.
3. **Speaking drills.** Mic in, STT, the same mistake engine, TTS out, read-aloud and answer-question types. *Done when:* a spoken drill round trip feels under 2 s.
4. **The brain.** Learner profile, error patterns, spaced review, session summaries, resume. *Done when:* after three sessions the tutor opens with your actual recurring mistakes and the place you stopped.
5. **Free conversation.** Voice conversation with background error capture, end-of-session review, fluency metrics. *Done when:* a 5-minute chat produces a review with your top 3 errors and your words per minute.
6. **Pronunciation scoring.** Phoneme-level feedback on 5–6 hard German sounds.
7. **Avatar.** Viseme-driven 2D face first; a 3D or photoreal avatar only if users ask for it.
 
**Stack:** a local web app: a Python (FastAPI) backend on the laptop that runs speech-to-text and text-to-speech, a browser front end with the two-pane layout (slides left, tutor and exercises right), and SQLite for the brain, moving to Postgres when it goes online. Claude is the LLM; details are in Next steps. Keep the STT, TTS and LLM behind small interfaces so each can be swapped without touching the rest.
 
**Decisions**
 
- **Web app first**; mobile comes later.
- **The learner picks their level** (A1 to B2) at sign-up and can change it any time; the scheduler starts from the chosen level's curriculum items. Content is written for the creator's own level first, other levels after.
- **Self-use first, then sold as a product.** Sign-in, per-user data and per-user API cost tracking are built from the start, so selling later is not a rewrite.
- **Speech runs locally by default:** Piper for text-to-speech, faster-whisper small for open speech-to-text, and a phoneme CTC model to check drill answers (see Next steps for why). Google Cloud text-to-speech and speech-to-text are optional backends chosen in settings; the drill checker always stays local.
- **Claude through the Pro subscription while it is self-use only** (or Gemini/Claude through the Antigravity CLI, chosen in settings), switching to an API key before anyone else uses the app.
 
## Next steps
 
By default everything except the LLM runs on the laptop's CPU, with no GPU needed: faster-whisper small needs about 1 GB of RAM, the phoneme drill checker about 2 GB, and Piper far less. Google Cloud speech is optional and billed to the GCP project. Claude runs through the Pro subscription (or a model through the Antigravity plan) while the app is self-use only.
 
| Part | Runs where | Choice | Why |
| --- | --- | --- | --- |
| Speech-to-text | Laptop CPU | faster-whisper small, int8, language forced to German | Measured on 30 verified learner clips (`docs/adr/0003-whisper-open-transcription-verified-clips.md`): kept 11 of 30 mistakes against Parakeet's 8, lower word error rate, and never drifted to another language (Parakeet did on 5 clips). About 1.7 s per 5–7 s clip on this laptop. MIT licence |
| Drill answer check | Laptop CPU | Phoneme CTC `wav2vec2-lv-60-espeak-cv-ft` (ONNX), candidates phonemized with espeak-ng | Has no language model, so it does not correct the learner. It scores the expected answer and the known wrong answers against the audio: 93% on mistake clips, 77% on correct clips. It is weak on hard-to-hear pairs (-e/-er, umlauts, final -e/-n), so feedback there is soft ("did you mean ...?"). Apache-2.0 |
| Speech-to-text comparison | Laptop CPU | Parakeet TDT 0.6B v3, int8 ONNX, through onnx-asr | Faster (about 0.3 s per clip) but cannot force German and corrected as many mistakes; kept only for comparison runs |
| Speech-to-text (optional) | Google Cloud | Speech-to-Text v2, `chirp_3`, `de-DE`, EU region | On the same 30 clips: kept the same 11 mistakes as Whisper, lower word error rate (0.17 against 0.26), about 0.76 s per clip. Audio leaves the laptop and is billed (`docs/adr/0004-optional-google-cloud-speech.md`) |
| Text-to-speech | Laptop CPU | Piper, one voice per language: Thorsten (`de_DE-thorsten-medium`) for German, Mike (`en_US-mike-medium`) for English, or Thorsten with a German accent for English | Runs offline on weak hardware. Both voices are CC0, so they are safe to sell; many other Piper voices are non-commercial, so check each voice's licence. Narration hands over between the English and German voice only at sentence boundaries; a German word inside an English sentence sounds like two people interrupting each other |
| Text-to-speech (optional) | Google Cloud | Chirp 3 HD, the Charon voice in both `de-DE` and `en-US` | One speaker in both languages, more natural; about 0.55 s per sentence, billed. Signed in with `gcloud auth application-default login` (service-account keys are blocked by the organisation policy) |
| End of turn | Browser | Silero VAD, web build | Detects when the learner stops speaking before audio is sent |
| LLM | Anthropic, through Pro | `claude -p`, signed in with the Pro plan (default) | Uses Pro usage limits, shared with normal Claude and Claude Code use. Not allowed for other people's requests, so switch to an API key before selling. About 2.3 s per call |
| LLM (alternative) | Google Antigravity | `agy -p` with a Gemini or Claude model, signed in with the Antigravity plan | Chosen by `TUTOR_LLM_BACKEND=agy`. About 7.7 s per call with `gemini-4-neon-low`, so better for slower tasks (session summaries) than live conversation |
| Database | Laptop | SQLite | No setup; the same tables move to Postgres later |
| Front end | Browser | React (Vite), served by FastAPI | Light enough for a weak laptop |
 
**Using Claude through Pro**
 
- **Generate lessons and exercises ahead of time, not live.** Use Claude Code during development to write the lesson and exercise JSON for each skill item, review it, and store it. Live calls are then only the mistake engine and the tutor reply, which saves Pro usage.
- **Expect start-up delay.** Each `claude -p` call starts a new process. For conversation, keep one Agent SDK session open and send turns into it; measure the delay before building on it.
- **Ask for JSON that matches the schemas** and validate every response; retry once on failure.
- **One `LLMClient` interface, several backends:** Claude Code and the Antigravity CLI now, the Anthropic API before selling. Nothing else in the app knows which one is running.
 
**The speech-to-text risk**
 
Faithfulness matters more than speed. *Ein Hund* and *einen Hund* differ by one short syllable, and models trained on correct German tend to hear what a native would say. A study of non-native English speech found that all three systems tested corrected wrong verb and noun forms, Whisper most of all. The error test on verified clips confirmed it: Whisper small and Parakeet each turned about a third of the deliberate mistakes into correct German. Three defences:
 
- Show the learner what the tutor heard ("I heard: *Ich habe ein Hund*") before correcting, so a transcription slip is not blamed on them.
- In drills the expected answer is known, so a phoneme model with no language model scores the expected answer and the known wrong answers against the audio instead of trusting the transcript.
- When that check is unsure, or the two answers differ only by a hard-to-hear sound, the tutor never says "wrong": it asks "I heard X, did you mean Y?" and offers a replay.
 
**First steps, in order**
 
1. **Check the laptop:** RAM and CPU model. About 8 GB of RAM is comfortable; with 4 GB, run only the speech-to-text model and close the browser's other tabs.
2. **Speech test (one evening):** install a local speech-to-text model and Piper with the Thorsten voice, then write a script that records, transcribes and speaks the text back. Measure seconds per sentence.
3. **Error test:** record 30 sentences with deliberate case and ending mistakes and count how many survive transcription with each model. This picks the speech-to-text model.
4. **Claude test:** call `claude -p` from Python with one lesson prompt and JSON output; measure the delay per call.
5. **Hand-write the first 10 skill items** for your own level: rule text, 3–5 example sentences, prerequisites.
6. **Generate their lessons and exercises with Claude Code,** review them, and save them as JSON.
7. **Scaffold the app:** FastAPI + React, level picker, two-pane layout, SQLite tables from the schemas.
8. **Writing drill + mistake engine,** checked against the 50-sentence test set.
9. **Speaking drill** through the local speech-to-text and text-to-speech.
10. **Use it yourself daily for two weeks** and write down everything that annoys you.
 
**Before selling**
 
- Switch the LLM backend to an Anthropic API key and log cost per user.
- Move speech-to-text and text-to-speech to a server. Both run on CPUs, so start with a CPU server and measure how many learners it serves at once before paying for more.
- Voice recordings count as personal data under GDPR. Processing speech on your own server helps, because audio never goes to a third party; the optional Google Cloud speech backends send audio to Google, so they need a data processing agreement and an EU region before other people use them. Still plan for consent at sign-up, EU hosting, a delete-my-data button, and keeping raw audio only as long as the analysis needs it.
- Licences: faster-whisper and the Whisper weights are MIT; the phoneme CTC model is Apache-2.0; the Thorsten and Mike voices are CC0; Parakeet (CC BY 4.0, comparison only) needs attribution if it ships. espeak-ng is GPL-3.0, so check before bundling it in a downloadable app. The current piper-tts Python package is GPL, which is fine for running on your own server; check before shipping it inside a downloadable app.
 
