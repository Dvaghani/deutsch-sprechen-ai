# Research: a live conversational tutor that teaches the curriculum

Dec 10, 2026 · research by Claude (pedagogy, architecture, products) and Gemini (models, fine-tuning,
hosting). Status: proposal, nothing decided. Section 8 lists the decisions it needs.

## 1. The question

The original idea: **an LLM holds the curriculum as guidance and teaches the learner in a live spoken
conversation, like a human teacher, level by level, from easy to hard.** What we built so far is a
slide player with pre-written, cached narration; the LLM only answers side questions. This document
answers how to get from here to the original idea, including whether to use open-weight models that
we fine-tune and host.

**Short answer:** the idea is sound, and both research and products converge on the same pattern.
Code owns the lesson plan, and the LLM talks inside it. That is already the first principle in
`docs/SPEC.md`: "the tutor brain owns the plan, the LLM does the talking". The 37 lessons are not wasted.
They become the tutor's lesson guide. What changes is the runtime: a **lesson conductor** (a state
machine that runs a conversation) replaces the slide player. The model choice comes second, and the
first blocker is latency. A live turn needs a streaming API, not the `claude -p` CLI.

## 2. What the evidence says

**Prompting alone does not keep a tutor at the learner's level.** CEFR-prompted tutors start at the
right level and drift upward during a dialogue. Prompted with A1 Spanish, 7B to 12B open models
held strict A1 compliance at only about 70% by the ninth turn ([Almasi & Kristensen-McLachlan, BEA
2025](https://arxiv.org/abs/2505.08351)). The approaches that hold are generating, then validating
against a level inventory and rephrasing ([POLKE, BEA 2025](https://aclanthology.org/2025.bea-1.74.pdf)),
or training for it. Prompting, guided decoding and instruction tuning all fail to guarantee compliance
on their own ([NAACL 2025](https://aclanthology.org/2025.naacl-long.495.pdf);
[difficulty control in dialogue](https://arxiv.org/abs/2506.04072)).

**The working architecture is an explicit plan layer plus an LLM inside each state.**
- ScaffoldLM (ACL 2026) builds a stepwise teaching plan, assesses every learner turn, and keeps an
  "assessment-driven memory" (plan, step progress, learner state) that steers the next move
  ([paper](https://aclanthology.org/2026.acl-long.325/)).
- Deterministic state machine plus a local LLM as a tutoring agent ([BDCC 2026](https://doi.org/10.3390/bdcc10070219)).
- Hybrid FSM-LLM dialogue agents ([arXiv 2602.20486](https://arxiv.org/html/2602.20486v1)).

**Products do the same.**
- [Praktika](https://openai.com/index/praktika) (Jan 2026) uses a *Lesson Agent* that talks, with
  personality, lesson context, goals and recent conversations. A background *Student Progress Agent*
  adjusts the plan, and both share a memory. It reports +24% day-1 retention.
- [Duolingo Video Call](https://blog.duolingo.com/ai-and-video-call) uses a system prompt carrying the
  learner's CEFR level, per-level openers, a purpose for each call and memory of past calls. It does
  no model training on user data.
- [Speak](https://speak.com/blog/live-roleplays) teaches phrases, drills them, then applies them in
  open conversation. Its live roleplays run on OpenAI's Realtime API.

**Teaching-specific training works, even for small models.**
- [TACT](https://arxiv.org/abs/2608.03952) (Aug 2026) post-trains **Qwen3.5-4B** with SFT and
  taxonomy-grounded GRPO, on 260 real ESL teacher-student conversations with 13 tutor strategies. It
  claims to beat proprietary models on its benchmark, and the data, benchmark and weights are released.
- Google's [LearnLM](https://arxiv.org/abs/2412.16429) trains "pedagogical instruction following", where
  the system prompt names the teaching behaviour wanted.
- In a UK classroom RCT, human tutors still edited about 25% of LearnLM's messages, mostly for pacing and
  warmth ([arXiv 2512.23633](https://arxiv.org/abs/2512.23633)).

**How to correct matters.** In second-language research, *prompts* (making the learner self-correct:
"der or den?") beat *recasts* (just repeating the sentence correctly), especially for beginners
([Lyster & Saito 2010 meta-analysis](https://www.cambridge.org/core/product/4999EE1C8379B2BF026B148EAF373CA1)).
So at A1/A2 the tutor should prompt first and then give the model sentence, never silently recast.

**Evaluating a tutor is its own problem.**
- [BEA 2025 shared task](https://arxiv.org/abs/2507.10579) measures mistake identification, location,
  guidance and actionability. The best systems are still far from human agreement.
- Role-played "students" are too capable and make unrealistic errors; fine-tuned or data-seeded
  simulators are much better ([arXiv 2601.04025](https://arxiv.org/abs/2601.04025),
  [StudentSim](https://www.microsoft.com/en-us/research/blog/studentSim)).

## 3. Proposed architecture: the lesson conductor

```
learner voice -> VAD -> STT (raw transcript) -> mistake engine (errors) ─┐
                                                                          v
 lesson JSON + learner memory -> CONDUCTOR (state machine) -> briefing -> tutor LLM (streams)
                       ^                                                    |  tool calls
                       └──────────── phase updates, attempts ───────────────┘  show_block, ask, advance
 tutor text -> level/grammar guard -> TTS by sentence -> speaker      board (left pane) shows blocks
```

- **Phases, generated from each lesson JSON:**
  1. warm-up: resume, plus 2–3 recurring mistakes;
  2. present: the rule, using the slide's blocks as the *board*;
  3. guided practice: quick checks and say-it lines;
  4. drill: the exercises;
  5. free use: a short conversation that forces the point;
  6. wrap-up: the session summary.

  Each phase has a goal, exit criteria such as "3 correct unprompted in a row", allowed moves and a
  turn budget. Code decides when to move on, not the LLM.
- **The LLM speaks only inside the current phase.** Each turn gets a compact briefing: level, phase
  goal, the current item, the learner's last answer with its error records, and 3 active patterns.
  It acts on the screen through tools: `show_block(slide, block)`, `ask_check(id)`,
  `record_attempt(...)`, `request_advance()`, `explain_rule(rule_id)`. The slides survive as the
  teacher's whiteboard, driven by the conversation instead of a Next button.
- **Correction policy, in code:**
  - drills correct immediately (prompt first, then the model sentence);
  - free use recasts lightly and defers feedback to the end;
  - an unsure STT result asks "did you mean …?" (ADR 0003).
- **Level control (validator plus rewrite):**
  - Tag the lexicon (698 entries) and the skill items with a CEFR level, then check each German
    sentence the tutor produces against what the learner has been taught plus the current lesson.
  - Above level, the conductor asks for a rewrite once, then falls back to a scripted line from the
    lesson JSON.
  - English fades by level: explanations are in English at A1, and German dominates by B1.
- **Correctness of the tutor's own German:**
  - Lesson facts come from reviewed content.
  - Free LLM German passes a grammar check: self-hosted [LanguageTool](https://dev.languagetool.org/java-api),
    which is open source and strong for German. Its German image is about 3 GB, too heavy for this
    laptop next to Whisper, so it belongs on the server or in the eval at first.
- **Memory** is unchanged from SPEC: error patterns, spaced reviews and session summaries. A
  progress step runs after each session, Praktika's second agent in a simpler form.

## 4. Models (Gemini's research, spot-checked)

**The live turn budget rules out the CLI.** SPEC asks for the first LLM token in under 600 ms. We
measured `claude -p` at about 2.3 s per call and `agy -p` at about 7.7 s, with no streaming into TTS.
A live tutor needs a streaming HTTP API behind the `LLMClient` port. That changes a Fixed decision
(see Section 8).

**Open-weight shortlist (Apache-2.0, commercial use OK):**

| Model | Why | Caveat |
| --- | --- | --- |
| Gemma 4 26B-A4B (MoE, ~4B active) or Gemma 4 31B | Top German EuroEval rank (31B about 1.84, 26B about 2.13; lower is better), function calling, 256k context | Keep thinking mode off for live turns |
| Qwen3.5-35B-A3B (MoE, 3B active) | German rank about 1.87, fast, strong tool calling; TACT shows the Qwen family fine-tunes well for tutoring | Hybrid attention needs serving tuning |
| Mistral Small 3.2 24B | German rank about 1.92, EU company, fits one 48 GB GPU, predictable latency | Slightly behind the two above |

The German ranks come from a second-hand copy of the EuroEval table
([source](https://christophkind.de/blog/ollama-deutsch-beste-modelle)); re-check them on euroeval.com
before choosing.

Models to avoid:
- **Llama 4:** its licence withholds the multimodal model rights from EU-domiciled users.
- **gpt-oss:** English-skewed.
- **Teuken, Pharia, LeoLM:** too small, non-commercial, or dated.
- **EuroLLM-22B:** worth watching, but behind on reasoning and tool use.

**A frontier API is the cheapest way to start.** Claude Haiku 5.5 is $0.10 in and $0.50 out per
million tokens (Anthropic price list). At an assumed 100 turns per hour with about 1.2k-token
briefings, that is about **$0.02–0.03 per learner-hour**. Gemma 4 26B on Vertex AI is in the same range.
Self-hosting on an EU L40S (about $1.6/h) only becomes cheaper at roughly 25–30 learners talking at
once. The cost estimates are Gemini's, with stated assumptions; treat them as order of magnitude.

**The real cost is text-to-speech, not the LLM.** Live tutor replies can't be pre-cached the way
narration can. Chirp 3 HD costs [$30 per million characters](https://cloud.google.com/text-to-speech/pricing),
so 100 replies of about 250 characters per hour is about **$0.75 per learner-hour**, 15–35 times the
LLM. This matters for the limited GCP credit. Two open German-capable TTS models (both checked) could
cut it by about 90% if they sound good enough:
- [Qwen3-TTS](https://arxiv.org/abs/2601.15621): Apache-2.0, German, about 97 ms first packet;
- [Kyutai Pocket TTS](https://github.com/kyutai-labs/pocket-tts): German, runs on CPU.

That would reverse ADR 0005, so it is a later decision, made with listening tests.

**Speech-to-speech models: not for the core loop.** Open omni models (Moshi, MiniCPM-o, GLM-4-Voice)
are weak in German. The good ones (Qwen3-Omni, OpenAI Realtime, Gemini Live) answer faster, but they
hide the learner's exact words and mistakes, which the mistake engine and memory need. Keep the
cascade (VAD → raw STT → LLM → TTS) and close the latency gap by streaming the LLM sentence by sentence
into TTS.

## 5. Fine-tuning: later, and on evidence

- **Not first.** With the plan in code and good briefings, a strong prompted model gets most of the
  way. Fine-tune when the eval shows a repeatable gap that prompting doesn't fix: level drift,
  lecturing instead of prompting, overlong turns, or wrong `rule_id` mapping. That needs logged real
  sessions, a few hundred rather than a handful.
- **Recipe when we do:**
  - LoRA SFT on 3–10k curriculum-grounded tutor episodes;
  - then DPO or GRPO with rubric rewards: level compliance, grammar-checker clean, prompt-before-recast,
    turn length, valid tool calls;
  - TACT is the template.
  - Tools: Unsloth or TRL.
  - A LoRA on a 24–35B model costs roughly $10–25 of GPU time per run; data and evaluation are the
    real cost.
- **Data licences:**
  - Not usable commercially: the Teacher-Student Chatroom Corpus and the BEA 2023 data (non-commercial).
  - Usable: Falko (CC BY), CIMA (CC BY), MathDial (CC BY).
  - MERLIN is CC BY-SA, so use it for evaluation and error taxonomy, not for training data.
  - Goethe word lists are copyrighted: reference only. Our own curriculum stays the source.
  - Synthetic dialogues: generate them with an open Apache-2.0 teacher model, or check the provider's
    terms before training on Claude or Gemini outputs.

## 6. Evaluation harness (build it before choosing a model)

The harness goes in `eval/tutor/`, next to `eval/mistakes/`. It runs each candidate model through the
same lessons with simulated learners, seeded from real error patterns and our STT clips rather than a
bare "pretend to be A1" prompt. It scores:

1. German errors in the tutor's own output: LanguageTool, an LLM judge, and spot checks by a native
   speaker. Ship gate: about 0 on curriculum items.
2. Level compliance: lemmas inside the taught or level lexicon, plus sentence complexity.
3. Teaching moves: mistake identified, prompt before recast, no answer given away, turn length (the
   BEA/MRBench dimensions).
4. Protocol: valid tool calls, no invented `rule_id`, phase exit respected, narration style rule.
5. Latency: time to the first spoken word.

## 7. Recommended path

1. **Conductor first, in text.** Turn one lesson JSON into phases, add the state machine and tool
   calls, and have the tutor teach in chat with the board driven by tools. Use a streaming API model
   (Claude Haiku 5.5 or Sonnet 5.5) behind `LLMClient`. Prove the teaching loop before adding voice.
2. **Add voice** on the existing Silero VAD → Whisper path, with sentence-streamed TTS.
3. **Build the eval harness**, then run the shortlist: Haiku 5.5, Gemma 4 26B-A4B (Vertex),
   Qwen3.5-35B-A3B and Mistral Small 3.2, through an OpenAI-compatible adapter (vLLM, SGLang or a
   hosted API).
4. **Log every session.** Fine-tune only on evidence, as in Section 5.
5. **Before selling:** decide the TTS cost (open TTS versus Chirp), and self-host the chosen model in
   the EU (Scaleway, OVH or Hetzner) with SGLang or vLLM once concurrency justifies it.

This reorders `docs/PLAN.md`. The mistake engine (Phase 6) and the speaking drill (Phase 7) fold into
the conductor. The pre-generated slide player remains for review mode.

## 8. Decisions

**Decided (Dec 10, 2026).** The app is for the owner's own use and is not for sale. It runs on Google
Cloud with the **$300, 90-day free trial**. The live tutor model is **Gemini Flash on Vertex AI**
(streaming, Google's own model, so the trial credit covers it). Consequences:
- **No GPUs and no Claude-on-Vertex during the trial.** Self-hosting an open model would need an
  upgrade to a paid account plus GPU quota. That is deferred, and Section 5 stays the later path.
- **No surprise charges.** The trial cannot charge the card unless the account is upgraded. When the
  credit or the 90 days run out, Google services stop.
- **Budget:** live voice costs about $0.75 per hour for Chirp 3 HD and about $0.15–0.45 per hour for
  Gemini Flash, so roughly $1 per hour of conversation, or about 250 hours on the credit.
- **Before building:** enable the Vertex AI API on the project, and set an ADC quota project.

Still open, and originally proposed as follows:

1. **The LLM for live turns.** Allow a streaming API backend (Anthropic API, or an OpenAI-compatible
   endpoint for open models) in addition to `claude -p` and `agy -p`. This is a Fixed-decision change;
   the CLIs are too slow for a conversation.
2. **The plan.** Replace Phases 6–8 with "lesson conductor (text) → voice → eval harness → model
   bake-off".
3. **The first model to build against.** Claude Haiku 5.5 is cheapest and needs no hosting. An open
   model from day one (Gemma 4 26B-A4B on Vertex or a rented GPU) is the alternative.
4. **The TTS budget for live conversation.** Chirp 3 HD costs about $0.75 per learner-hour. Revisit
   open TTS later, or now?

## Sources

Pedagogy and architecture: links inline in sections 2–3.
Models and infrastructure:
- EuroEval [euroeval.com](https://euroeval.com/)
- Gemma 4, Qwen3.5 and Mistral Small 3.2 model cards on [huggingface.co](https://huggingface.co/)
- [Llama 4 use policy](https://www.llama.com/llama4/use-policy/)
- [Qwen3-Omni](https://arxiv.org/abs/2509.17765), [Qwen3-TTS](https://arxiv.org/abs/2601.15621) and
  [Pocket TTS](https://github.com/kyutai-labs/pocket-tts)
- [vLLM](https://github.com/vllm-project/vllm), [SGLang](https://github.com/sgl-project/sglang),
  [Unsloth](https://github.com/unslothai/unsloth) and [TRL](https://github.com/huggingface/trl)
- [Google TTS pricing](https://cloud.google.com/text-to-speech/pricing) and
  [Vertex AI pricing](https://cloud.google.com/vertex-ai/generative-ai/pricing)
- GPU prices: [RunPod](https://www.runpod.io/pricing), [Scaleway](https://www.scaleway.com/en/gpu-instances/),
  [Hetzner](https://www.hetzner.com/dedicated-rootserver/matrix-gpu/)
- Corpora: [TSCC](https://aclanthology.org/2020.nlp4call-1.2/), [CIMA](https://github.com/kstats/CIMA),
  [MathDial](https://github.com/eth-nlped/mathdial), [MERLIN](https://www.merlin-platform.eu/) and
  [Falko](https://www.linguistik.hu-berlin.de/en/institut-en/professuren-en/korpuslinguistik/research/falko)

Gemini's full report with all 67 references is in the T3 thread "Research open-weight LLMs for a live
German tutor". Its GPU latency and throughput tables come from general vLLM and SGLang figures and
were not re-measured.

**Revised (Dec 10, 2026, same day).** Gemini on Vertex AI answers 403 "Access requires an eligible
paid billing account" for the free trial (all regions tried; a few early calls went through). The
owner chose not to upgrade. So:
- **Now:** the live tutor runs on `claude -p` (sonnet) with the Pro plan. Measured with
  `make tutor-eval --live`: about 2.7 s per whole reply (no streaming), and it followed the
  correction policy in 3/3 scenarios. Haiku was slower (about 4.4 s) and weaker; `agy` took about
  14 s. The `gemini_vertex` adapter stays, selectable with `TUTOR_LIVE_LLM_BACKEND`.
- **Later:** self-host Gemma 4 on GCP (Section 5). Note that GPU VMs, like Gemini, need a paid
  billing account: the free trial has no GPU quota. Gemma on CPU only is too slow for live turns.
