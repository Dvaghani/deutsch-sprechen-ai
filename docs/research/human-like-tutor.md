# Research: making the AI German tutor feel human

Dec 10, 2026. Builds on [live-conversational-tutor.md](live-conversational-tutor.md) (lesson conductor, CEFR drift, open-weight LLM shortlist, Chirp 3 HD costs) and does not repeat it.

## 1. Summary

1. **Nuance Labs (Nuplex) is not a fit today:** its beta API is English-only, has no published pricing, watermarks video, and excludes education and under-18 uses.
2. **The "chatbot feel" is mostly a UX and streaming problem, not a missing photoreal avatar.** Clicking a mic button, staring at chat bubbles and typing dots, and waiting 4–5 seconds in dead silence creates the robot feel.
3. **Keep the cascaded architecture for core lessons** (VAD/turn-detector → raw STT → conductor + LLM → streaming TTS). Native speech-to-speech models silently normalize learner errors, breaking the mistake engine and spaced memory.
4. **Learning science favors a warm voice plus lightweight animated presence over a photoreal face.** Stylized movement lowers speaking anxiety without uncanny-valley distraction.
5. **Hiding the running transcript by default is evidence-backed.** Full concurrent transcripts act as a reading crutch for beginners; keyword tables and examples on the whiteboard help without hurting listening.
6. **L2 learner pauses are the hardest turn-taking trap.** Fixed silence timers cut learners off mid-thought; German-capable audio turn detectors (Pipecat Smart Turn v3, LiveKit Turn Detector) plus phase-aware timers fix most of it.
7. **Generative UI already has a foothold here:** `conductor.py` has a first, uncommitted `ShowVisualAction` model (`table`, `examples`); the `level_guard` check and the UI are not built yet. Extending this pre-registered component catalog (A2UI pattern) beats raw HTML generation on speed and safety.
8. **Tier 0 ($0 extra) unlocks the biggest jump right now:** test `claude -p` streaming JSON + persistent session, switch Chirp 3 HD to `StreamingSynthesize`, play cached micro-backchannels during LLM latency, add an audio-reactive orb, auto-open the mic, and hide the transcript by default.
9. **Tier 1 (cheap paid APIs) cuts total turn latency to ~0.8–1.3 s for ~$0.40–$1.20/learner-hour** (or ~$1.40–$4.20/hr with a Simli/Hedra avatar layer).
10. **Tier 2 (GCP GPU later) runs open German weights on one L4 (~$0.71–$0.85/hr) or L40S (~$1.40–$1.85/hr)** using Gemma 4 26B-A4B + Qwen3-TTS (Apache-2.0) + Smart Turn v3.

---

## 2. What Nuance Labs is and whether it fits

**Nuance Labs** is a Seattle startup founded in early 2025 by ex-Apple AI researchers Fangchang Ma, Edward Zhang, and Karren Yang ([GeekWire](https://www.geekwire.com/2025/ex-apple-phds-raise-10m-choose-seattle-to-build-an-ai-foundation-model-that-understands-emotion/)). It raised a $10M seed (Accel) and a $50M Series A in September 2026 led by Lightspeed with NVIDIA NVentures ([SiliconANGLE](https://siliconangle.com/2026/09/14/nuance-labs-bags-50m-in-funding-to-fix-the-awkwardness-of-ai-avatars/); [Lightspeed](https://lsvp.com/stories/the-missing-emotional-layer-in-ai-our-investment-in-nuance-labs/)).

### What Nuplex actually does
- **Single unified model:** Instead of chaining STT → LLM → TTS → lip-sync renderer, **Nuplex 1.0** is a single full-duplex audiovisual foundation model predicting audio and visual tokens simultaneously ([Nuance Labs](https://nuancelabs.ai/); [SiliconANGLE](https://siliconangle.com/2026/09/14/nuance-labs-bags-50m-in-funding-to-fix-the-awkwardness-of-ai-avatars/)).
- **Active listening while the user talks:** It perceives speech, tone, gaze, gestures, and timing, and streams facial reactions (nodding, smiling, blinking) and vocal backchannels in real time ([Nuance Labs](https://nuancelabs.ai/)).
- **Public demos:** Browser personas (*Emma*, *Nora*) can be tried free without an account ([Nuance Labs](https://nuancelabs.ai/)).

### Specs, terms, and verification status

| Dimension | Status as of Dec 2026 | Notes |
| --- | --- | --- |
| **German support** | **No — English only** | Both speech input and output are English-only in the current beta; multilingual support is unscheduled roadmap ([Nuance Labs](https://nuancelabs.ai/)). |
| **Latency** | **~500 ms floor** (*vendor self-report*) | Nuance frames 500 ms as a deliberate natural-pacing floor rather than chasing 0 ms ([Nuance Labs](https://nuancelabs.ai/)). |
| **Turn-timing benchmark** | **Nuplex 89% vs PersonaPlex 35%, GPT-Live 32%, Moshi 17%** (*unverified vendor self-report*) | Internal blind test across 1,785 questions; methodology, prompts, and audio clips have not been independently audited or peer-reviewed ([SiliconANGLE](https://siliconangle.com/2026/09/14/nuance-labs-bags-50m-in-funding-to-fix-the-awkwardness-of-ai-avatars/)). |
| **API availability** | **Gated developer beta** | Sign-up portal at [platform.nuancelabs.ai](https://platform.nuancelabs.ai/). Solo developers can apply, but self-serve instant production access is not publicly open (*unverified whether solo hobbyists are approved quickly*). |
| **Pricing** | **Not publicly published** | Commercial/credit terms are negotiated directly; per-minute API rates could not be verified from primary docs ([platform.nuancelabs.ai](https://platform.nuancelabs.ai/)). |
| **Terms & restrictions** | **Strict beta exclusions + watermark** | Video streams carry a visible watermark. Adults 18+ only. Healthcare, under-18 uses, companions, and education are reported as excluded during beta; blocked in CO, CT, IL, TX, and Quebec, though EU/Germany access is allowed ([Nuance Labs](https://nuancelabs.ai/)). *Exact current enterprise ToS text for adult self-study could not be independently verified without signing up.* |

### Verdict: does Nuance Labs fit this project?
**No — four independent blockers:**
1. **No German.** It cannot teach or evaluate German speech.
2. **No curriculum or error engine control.** A black-box audiovisual model does not expose raw accented transcripts to `mistake_engine.py`, `level_guard.py`, or the six-phase conductor.
3. **Terms and opacity.** Beta exclusions around education, mandatory watermarks, and unpublished pricing make it unusable for a product roadmap and impractical for a solo developer.
4. **What *is* worth copying from Nuance:** its UX insight — **continuous presence while listening**, **no dead-air freezes**, and **natural ~500 ms conversational pacing** instead of a turn-by-turn text chat box.

---

## 3. Landscape of "feels human" conversational AI (late 2026)

### 3a. Full-duplex and speech-to-speech (S2S) models

| Model | German support | Latency | Price or hardware | Licence | Availability | Fit for this tutor |
| --- | --- | --- | --- | --- | --- | --- |
| **Kyutai Moshi** ([arXiv:2410.00037](https://arxiv.org/abs/2410.00037), [GitHub](https://github.com/kyutai-labs/moshi)) | Poor (English-focused) | ~200 ms theoretical / ~160–240 ms | 7B; 1× 16–24 GB GPU | Apache-2.0 (code) / CC-BY-4.0 (weights) | Open weights | No (weak German, weak tool/curriculum control) |
| **Kyutai Hibiki / Hibiki-Zero** ([arXiv:2502.03382](https://arxiv.org/abs/2502.03382), [GitHub](https://github.com/kyutai-labs/hibiki)) | **DE → EN translation only** | Sub-second simultaneous | 1× GPU (similar to Moshi) | Open weights (Kyutai) | Open weights | No (simultaneous translator, not a dialogue tutor) |
| **Kyutai Unmute** ([GitHub](https://github.com/kyutai-labs/unmute)) | **Via any German LLM** (but Kyutai STT is EN/FR) | Low-latency cascaded | GPU for STT/TTS + LLM | Open source (MIT/Apache-2.0) | Open source | Cascaded wrapper; see Section 3c |
| **NVIDIA PersonaPlex** (`personaplex-7b-v1`, [arXiv:2602.06053](https://arxiv.org/abs/2602.06053), [HF](https://huggingface.co/nvidia/personaplex-7b-v1)) | Weak (trained mostly on English Fisher + synthetic dialogues) | Full-duplex (~200–300 ms, *vendor report*) | 7B; A100/H100 or high-end RTX (≥16–24 GB VRAM; CPU offload too slow) | NVIDIA Open Model License (commercial OK) | Open weights | No (English-centric; hides raw error transcripts) |
| **OpenAI Realtime API** (`gpt-realtime-2.1` / `mini`, [docs](https://platform.openai.com/docs/guides/realtime), [pricing](https://openai.com/api/pricing/)) | **Strong German** | Sub-second WebRTC | Flagship: $32/1M audio in, $64/1M out (~$0.07–0.18/min). Mini: $10 in / $20 out (~$0.02/min) | Proprietary API | GA (self-serve) | Good for `free_use` only; expensive at flagship, masks raw learner errors |
| **Gemini Live API** (`gemini-3.8-live` / `4-live`, [docs](https://ai.google.dev/gemini-api/docs/live), [pricing](https://ai.google.dev/gemini-api/docs/pricing)) | **Strong German** | ~390 ms TTFA paid (*vendor/third-party report*); throttled on free tier | ~$3/1M audio in (~$0.005/min), ~$12/1M out (~$0.018/min); free AI Studio tier exists but throttled & trains on data (EU privacy issue) | Proprietary API | GA (Vertex needs paid billing) | Cheapest S2S for `free_use` later; same error-masking caveat |
| **Hume EVI** (EVI 2 / EVI 3, [docs](https://dev.hume.ai/)) | **Yes (multilingual incl. German)** | ~380–500 ms + ~100 ms EU→US RTT | ~$0.04–0.07/active min (*market tracker; verify on current plan*) | Proprietary API | GA (self-serve) | Great prosody/emotion, pricey ($2.40–4.20/hr), US-centric routing |
| **Sesame CSM-1B** ([HF](https://huggingface.co/sesame/csm-1b), [GitHub](https://github.com/SesameAILabs/csm)) | **No** (English-trained out of the box) | Low-latency streaming | 1B; fits 1× consumer GPU (~$7/1M chars on API routers) | Apache-2.0 (weights); consumer app Maya is personal-only | Open weights | No (not reliable in German without fine-tuning) |
| **Qwen3-Omni** (`30B-A3B`, [arXiv:2509.17765](https://arxiv.org/abs/2509.17765), [GitHub](https://github.com/QwenLM/Qwen3-Omni)) | **Yes** (1 of 10 native speech output languages) | ~234 ms cold first packet (*vendor report*) | MoE 30B (3B active); **~15 GB VRAM at INT4** (fits 1× L4 24 GB) | Apache-2.0 | Open weights | Best open S2S candidate for Tier 2 `free_use` experiments |
| **MiniCPM-o 2.6 / 4.5** ([GitHub](https://github.com/OpenBMB/MiniCPM-V)) | Limited (EN/ZH primary; Whisper encoder gives partial DE) | Real-time full-duplex streaming | 8B–9B; quantized runs on 16–24 GB GPU / high-end edge | Apache-2.0 | Open weights | Weak German speech output compared to Qwen3-Omni |

### 3b. Real-time avatars and lightweight embodied presence

| Option | German lip-sync / voice | Latency | Price or hardware | Licence | Availability | Fit for this tutor |
| --- | --- | --- | --- | --- | --- | --- |
| **Nuance Nuplex** ([nuancelabs.ai](https://nuancelabs.ai/)) | No (English only) | ~500 ms floor (*self-report*) | Unpublished | Proprietary | Gated beta | No (see Section 2) |
| **Tavus CVI** (Phoenix-4.5 + Sparrow-2 + Raven-2, [tavus.io](https://www.tavus.io/)) | Yes via BYO/multilingual stack | <600 ms E2E; Sparrow <100–500 ms (*vendor report*) | Free 25 test mins; Starter $59/mo (100 mins) + usage; Growth $397/mo | Proprietary API | GA | Too costly for self-use ($0.59+/min on Starter) |
| **HeyGen LiveAvatar** (replaces Interactive Avatar, [heygen.com](https://www.heygen.com/)) | Yes (FULL or LITE BYO voice) | Sub-second to ~1 s WebRTC | Paid plans from $99/mo + ~$0.10–0.20/min ($6–12/hr) | Proprietary API | GA | Too costly for solo self-use |
| **Simli** ([simli.com](https://www.simli.com/)) | **Language-agnostic** (takes your TTS audio) | ~150 ms audio-to-video (*vendor report*) | ~$0.009–0.05/min (**$0.54–$3.00/hr**); bills connected time incl. silence | Proprietary API | GA (LiveKit & Pipecat plugins) | Best cheap photoreal layer if you ever want a face (Tier 1b) |
| **Hedra Live** ([hedra.com](https://www.hedra.com/)) | **Language-agnostic** (takes your audio) | <100 ms render (*vendor report*) | ~$0.05/min (**~$3.00/hr**) | Proprietary API | GA (LiveKit plugin) | Good stylized/photoreal alternative to Simli |
| **D-ID Agents** ([d-id.com](https://www.d-id.com/)) | Yes (DACH enterprise presence) | <500 ms–2 s E2E (*vendor report*) | ~$0.78/min (~$47/hr) | Proprietary API | GA | Far too expensive |
| **Web Audio `AnalyserNode` + SVG/Canvas Orb** | Language-agnostic | **<16 ms** (60 fps local) | **$0**, negligible CPU on Linux laptop | Own code / MIT | Ready now | **Best Tier 0 choice:** listens, thinks, speaks, pulses with voice |
| **Rive State Machine** (`@rive-app/react-canvas`, [rive.app](https://rive.app/), [GitHub](https://github.com/rive-app/rive-react)) | Language-agnostic | **<16 ms** (vector/WASM local) | **$0** runtime (free editor tier for solo assets) | **MIT** runtime | Ready now | **Best polished Tier 0/1 upgrade:** expressive stylized character/orb with state inputs (`listening`, `thinking`, `speaking`, `audioLevel`, `nod`) |
| **Lottie** (`lottie-web`, [GitHub](https://github.com/airbnb/lottie-web)) | Language-agnostic | <16 ms local | **$0**, tiny CPU | MIT | Ready now | Simpler than Rive, weaker dynamic audio-level reactivity |
| **TalkingHead 3D** ([GitHub](https://github.com/met4citizen/TalkingHead)) | Yes (visemes + Google/Azure TTS) | Local WebGL | **$0**, but WebGL 3D avatar can strain a no-GPU laptop | MIT | Open source | Test CPU/fan load before committing; Rive is safer on weak hardware |

### 3c. Low-latency cascaded stacks (orchestrators, streaming STT, streaming TTS)

#### Orchestration frameworks
- **Pipecat** ([GitHub](https://github.com/pipecat-ai/pipecat)): BSD-2-Clause, transport-agnostic Python frame pipeline (WebSocket, WebRTC, Daily, LiveKit). Includes **Smart Turn v3** for German turn-taking. Fits a local FastAPI app well without needing a separate media server.
- **LiveKit Agents** ([GitHub](https://github.com/livekit/agents), [docs](https://docs.livekit.io/agents/)): Apache-2.0 server/framework (turn-detector weights under LiveKit Model License). Best-in-class WebRTC jitter/echo handling if self-hosting a LiveKit server or using LiveKit Cloud, but heavier than needed for a single-user localhost app right now.
- **Kyutai Unmute** ([GitHub](https://github.com/kyutai-labs/unmute)): Open-source voice wrapper around any text LLM. Good architecture reference, but Kyutai's bundled streaming STT (`stt-1b-en_fr`) is English/French only, not German ([Kyutai](https://kyutai.org/)).

#### Streaming STT with German

| Engine | German support | Latency | Price or hardware | Licence | Notes for learner German |
| --- | --- | --- | --- | --- | --- |
| **faster-whisper `small` int8** (current) | Yes (forced `de`) | ~1 s batch on weak CPU | **$0** (local CPU) | MIT | Preserves deliberate A1 errors (ADR 0003); not streaming yet |
| **WhisperLiveKit** ([GitHub](https://github.com/QuentinFuxa/WhisperLiveKit)) | Yes (wraps faster-whisper) | Streaming partials over WS | **$0** (local CPU/GPU) | MIT | Cuts perceived wait on weak CPU by transcribing *while* user talks; test WER on `eval/stt_errors/` before switching |
| **Deepgram Nova-3** ([pricing](https://deepgram.com/pricing)) | Yes (multilingual) | ~150–300 ms streaming | ~$0.0048–0.0092/min (~$0.29–0.55/open hr) | Proprietary | Fast, cheap; test whether it auto-corrects beginner grammar errors |
| **AssemblyAI Realtime** ([pricing](https://www.assemblyai.com/pricing)) | Yes (multilingual) | Sub-300 ms streaming | $0.30/hr standard; $0.45/hr `-Realtime-Agent` | Proprietary | Billed by open WebSocket hour |
| **Speechmatics (Linden 1 / Melia 1)** ([pricing](https://www.speechmatics.com/pricing)) | Yes (strong European accents) | Low-latency agent tier | $0.24–0.45/hr ($0.30/hr Linden 1) | Proprietary | Strong non-native accent handling (*verify on `eval/stt_errors/`*) |
| **Google Cloud STT v2 (Chirp 2/3)** ([pricing](https://cloud.google.com/speech-to-text/pricing)) | Yes (`de-DE`, `de-AT`, `de-CH`) | Streaming gRPC | ~$0.016/min (~$0.96/audio hr), billed per second | Proprietary | Already wired as optional backend; covered by GCP credit |
| **Azure AI Speech STT** ([pricing](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/speech-services/)) | Yes (`de-DE`) | Streaming WS | $1.00/audio hr | Proprietary | More expensive than Deepgram/Speechmatics |

#### Streaming TTS with German

| Engine | German quality | First-byte latency | Price or hardware | Licence | Commercial OK? |
| --- | --- | --- | --- | --- | --- |
| **Google Chirp 3 HD (`StreamingSynthesize`)** ([docs](https://cloud.google.com/text-to-speech/docs/chirp3-hd), [pricing](https://cloud.google.com/text-to-speech/pricing)) | High native German + English same persona | Streaming PCM/Opus (no SSML in streaming mode) | $30/1M chars (~$0.75/learner-hr); 1M chars/mo free tier | Proprietary | Yes (already in app; switch to streaming RPC) |
| **Cartesia Sonic 3.5/3.6** ([pricing](https://cartesia.ai/pricing)) | Native German (`de`) | ~90 ms claimed; ~307 ms median real-world ([Coval](https://cartesia.ai/)) | Free tier; Pro $5/mo (~133 TTS mins); Startup $49/mo | Proprietary | Yes — very fast, cheap for solo use |
| **ElevenLabs Flash v2.5** ([pricing](https://elevenlabs.io/pricing)) | Strong German (32 langs) | ~75 ms model; ~306 ms real-world TTFB | ~$40/1M chars (~$1.00/learner-hr) | Proprietary | Yes |
| **Azure Neural / HD TTS** ([pricing](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/speech-services/)) | Strong German (`de-DE`) | Streaming WS v2 (cold starts slower) | $15/1M chars (~$0.38/learner-hr); 0.5M chars/mo free | Proprietary | Yes — half Chirp 3 HD price |
| **Qwen3-TTS (0.6B / 1.7B)** ([arXiv:2601.15621](https://arxiv.org/abs/2601.15621)) | Native German (10 langs) | **~97 ms** first packet (*vendor report*) | 1× GPU (~2–4 GB VRAM) | **Apache-2.0** | **Yes — top Tier 2 choice** |
| **Kyutai Pocket TTS (100M)** ([GitHub](https://github.com/kyutai-labs/pocket-tts)) | German officially added | Real-time on **CPU** | **$0** (local CPU) | Open weights | Yes — worth a German listening test on this laptop (would revisit ADR 0005) |
| **Chatterbox Multilingual** ([GitHub](https://github.com/resemble-ai/chatterbox)) | 23+ langs incl. German | GPU streaming | 1× GPU | MIT (audio watermarked) | Yes |
| **Mistral Voxtral-4B-TTS** ([HF](https://huggingface.co/mistralai/Voxtral-4B-TTS-2603)) | Native German (9 langs) | Low-latency streaming | 4B; 1× GPU (~8–10 GB VRAM) | **CC BY-NC 4.0** | **No** — ruled out by `CLAUDE.md` commercial-voice rule |
| **Kokoro-82M / Orpheus-3B** ([HF](https://huggingface.co/hexgrad/Kokoro-82M), [GitHub](https://github.com/canopyai/Orpheus-TTS)) | Weak/limited native German | Fast (CPU / GPU) | Tiny / 3B GPU | Apache-2.0 | Yes, but German quality lags Qwen3-TTS |

---

## 4. Turn-taking research

### End-of-turn (EOT) prediction
Native speakers switch turns with gaps of only **200–250 ms**, projecting turn endings before the speaker stops ([LiveKit](https://docs.livekit.io/agents/build/turns/)). Energy-only VAD (like Silero VAD alone) cannot tell a completed sentence from a mid-sentence pause; it forces a bad trade-off between cutting the user off (short timeout) or feeling sluggish (long timeout).

Three milestones changed turn-taking:
1. **Voice Activity Projection (VAP):** Ekstedt & Skantze ([Interspeech 2022, arXiv:2205.09812](https://arxiv.org/abs/2205.09812)) trained a self-supervised transformer directly on raw audio to predict upcoming voice activity over a 2-second window. It predicts turn shifts, holds, and backchannel slots without waiting for ASR text, and has been extended to multilingual audio encoders.
2. **Pipecat Smart Turn v2 / v3** ([GitHub](https://github.com/pipecat-ai/smart-turn)): Open-source audio-native EOT classifier supporting **German** and 20+ languages. **Smart Turn v3** ships as a quantized int8 ONNX model (~8 MB) running locally on **CPU in 10–50 ms** alongside Silero VAD. It reads prosodic contours and German hesitation markers (*"ähm"*, *"äh"*) to keep holding the floor.
3. **LiveKit Turn Detector v1 / v1.1** ([HF](https://huggingface.co/livekit/turn-detector), [docs](https://docs.livekit.io/agents/build/turns/)): Open-weights fused audio-semantic end-of-turn model with native **German** support and dynamic `min_delay`/`max_delay` endpointing.

### Backchannels, barge-in, and overlap
- **Barge-in (user interrupts tutor):** Already solved in engineering — stop TTS playback and abort the LLM stream when browser VAD detects user speech (already wired in `LiveLessonView.tsx` on mic click; needs acoustic echo cancellation `echoCancellation: true` to stay active *during* playback without self-triggering).
- **Backchannels (*"mhm"*, *"genau"*, *"alles klar"*):** Easy to approximate in a cascaded stack via pre-cached 200–400 ms clips triggered on silence-hold or immediately on turn submission, though *truly contextual* mid-sentence backchanneling (nodding at the exact clause boundary) still requires full-duplex audio modeling.
- **True overlap (both speaking simultaneously):** Only solved by full-duplex models (Nuplex, Moshi, PersonaPlex). Rarely needed—and often counterproductive—for an A1 language learner who needs clear, uncluttered input.

### What matters most for an L2 learner who pauses mid-sentence
L2 learners do not speak like native speakers. They make long **formulation pauses** (1–4+ seconds) to search for gender (*der/die/das*), verb-end word order, or vocabulary, alongside filled pauses (*"ähm"*), false starts, and self-repairs ([LiveKit](https://docs.livekit.io/agents/build/turns/)).
- Standard 500–800 ms VAD cutoffs cause **false interruptions**, spike anxiety, and push learners into rushed, shortened utterances or "supported monologue" where the AI dominates the floor.
- **What works for A1–B1 German learners:**
  1. **Audio + syntactic EOT (Smart Turn v3):** holds the floor when intonation stays flat/rising or the utterance ends on an incomplete constituent (*"Ich habe einen..."*).
  2. **Phase-aware patience:** longer silence window in `drill` and `free_use` (~1.8–2.5 s when EOT says "incomplete", ~0.8–1.0 s when EOT says "complete"), shorter in simple yes/no checks.
  3. **Visual "still listening" reassurance:** the orb stays gently open/pulsing during a 2-second thinking pause instead of abruptly flipping to "Transcribing…".
  4. **Explicit "I need help" escape hatch:** if silence exceeds ~5–6 s after a prompt, the tutor gently offers a hint rather than treating silence as a wrong answer.

---

## 5. Generative UI for teaching

### Three patterns in 2026
1. **App-defined tool calls → React components (Vercel AI SDK pattern):** The LLM invokes typed tools (`showTable`, `showExamples`), and React maps tool results to native components ([Vercel AI SDK](https://ai-sdk.dev/docs/ai-sdk-ui/generative-user-interfaces)). Fast, type-safe, zero security risk.
2. **Protocol-driven component catalogs (Google A2UI + AG-UI):** The client registers a trusted catalog of UI components (`catalog.json`), and the agent streams flat declarative JSON describing layout and data updates ([a2ui.org](https://a2ui.org/), [GitHub](https://github.com/google/A2UI)). No arbitrary HTML/JS execution, portable across platforms.
3. **Full LLM-generated HTML/mini-apps:** Google Research's *Generative UI* ([arXiv:2604.09577](https://arxiv.org/abs/2604.09577), [demos](https://generativeui.github.io/)) shows frontier LLMs can synthesize custom interactive web apps per prompt, strongly preferred over walls of text. However, full HTML generation adds multi-second latency, risks visual bugs, and cannot be checked cleanly by `level_guard`.

### How language-learning products do presence, visuals, and turn-taking

| Product | Presence | Visuals & transcript | Turn-taking & feedback |
| --- | --- | --- | --- |
| **Praktika** ([OpenAI case study](https://openai.com/index/praktika), [praktika.ai](https://praktika.ai/)) | Photorealistic 3D avatars with persona/accent | Face-to-face video frame; live subtitles optional; post-session mistake review | Gentle in-turn hints for major blocks; detailed grammar/vocab summary after session |
| **Duolingo Video Call / Max** ([Duolingo blog](https://blog.duolingo.com/ai-and-video-call)) | **Stylized 2D/3D animated character (Lily)** — notably *not* photoreal | Phone-call framing; **no live clutter** during call; transcript & feedback shown *after* the call | Level-calibrated openers and pacing; short conversational calls |
| **Speak** ([Speak blog](https://speak.com/blog/live-roleplays)) | Voice-first card UI (no heavy photoreal avatar) | Structured phrase cards → live roleplay prompt; tap-for-hints & transcript toggle | Powered by OpenAI Realtime API for sub-second spoken roleplays |
| **Univerbal** ([univerbal.app](https://www.univerbal.app/)) | Clean chat/voice interface | Adaptive scenario goals; on-demand hints, grammar notes, and translations | Flexible voice/text switching with per-turn feedback |
| **TalkPal** ([talkpal.ai](https://talkpal.ai/)) | Character cards / roleplay modes | Toggleable live subtitles and translations | Push-to-talk or auto-send voice modes with post-turn corrections |

### Fit for this repository
**This repo is already halfway to the A2UI catalog pattern.**
- `backend/app/domain/blocks.py` defines a typed, validated catalog rendered by `BlockRenderer` (`noun_card`, `vocab_grid`, tables, contrasts, transforms).
- `backend/app/domain/conductor.py` has a first, uncommitted `ShowVisualAction` model (`kind: "table" | "examples"`, capped at 4 cols × 8 rows or 6 examples). Still to build: a `level_guard` check that drops a visual with untaught German, the prompt rules, and the whiteboard component.
- **Why it still feels static:** once built, a visual would only appear *after* the whole turn completes, has no enter/highlight animations synced to speech, and only covers two visual kinds. Adding **animated staggered reveals**, **click-to-pronounce** on generated German examples, **highlight sync** to the spoken sentence, and two more catalog kinds (`contrast` for *der vs den* side-by-side diffs, `conjugation` for verb tables) gives true generative teaching UI with zero XSS risk and full `level_guard` compliance.

---

## 6. Learning science

### Does an embodied/animated tutor or human-like voice actually help adult learners?
**Yes — with a crucial caveat against chasing photorealism.**
- **The Persona Effect:** Lester et al. ([CHI 1997, DOI:10.1145/258549.258797](https://doi.org/10.1145/258549.258797)) showed that an animated pedagogical agent meaningfully boosts learner motivation and perceived learning experience.
- **Meta-analytic learning gains:** Schroeder et al. ([2013, DOI:10.2190/EC.49.1.a](https://doi.org/10.2190/EC.49.1.a)) and Castro-Alonso et al. ([2021, DOI:10.1007/s10648-020-09587-1](https://doi.org/10.1007/s10648-020-09587-1)) found consistent small-to-medium positive learning effects for pedagogical agents. Specifically for language learning, a September 2026 three-level meta-analysis of **Digital Pedagogical Agents in Second Language Acquisition** (31 studies, 112 effect sizes; *Behavioral Sciences*, [DOI:10.3390/bs16091583](https://doi.org/10.3390/bs16091583)) found a moderate-to-large positive effect (**Hedges' *g* = 0.607**), driven by Social Agency Theory.
- **Voice and responsive motion matter more than photorealism:** Under Mayer's **Voice Principle** and **Embodiment Principle** ([Cambridge Handbook of Multimedia Learning](https://doi.org/10.1017/9781108894333)), a warm, natural human voice and responsive movement/gestures create social agency and deeper processing. Photorealism is *not* required — Castro-Alonso et al. ([2021](https://doi.org/10.1007/s10648-020-09587-1)) note that 2D/stylized agents perform as well as or better than high-realism 3D faces, avoiding the uncanny-valley penalty and extraneous visual load when lip-sync or micro-expressions lag.
- **Foreign Language Speaking Anxiety (FLSA):** Adult learners often freeze with human tutors from fear of negative evaluation. Empirical studies of LLM-backed voice/embodied agents report measurable drops in FLSA and higher willingness to speak when the agent is non-judgmental and calibrated to the learner's CEFR level ([Frontiers in Education 2026, DOI:10.3389/feduc.2026.1799269](https://doi.org/10.3389/feduc.2026.1799269); [arXiv:2607.21887](https://arxiv.org/abs/2607.21887)).

### Do transcripts and visuals help or hurt?
**Full running transcripts hurt listening if always on; selective visuals and on-demand transcripts help.**
- **Why full transcripts help *comprehension*:** Montero Perez et al.'s meta-analysis ([System 2013, DOI:10.1016/j.system.2013.07.013](https://doi.org/10.1016/j.system.2013.07.013)) found captioned input strongly improves comprehension and vocabulary uptake by easing bottom-up sound decoding.
- **Why full transcripts hurt *speaking/listening skill*:** Under Mayer's **Redundancy Principle** ([DOI:10.1017/9781108894333](https://doi.org/10.1017/9781108894333)), concurrent verbatim text and audio split attention and overload working memory. Worse, beginners tune out the audio and **read instead of listening**, turning speaking practice into reading practice ([Montero Perez et al., LLT 2014, DOI:10.64152/10125/44357](https://doi.org/10.64152/10125/44357)).
- **The winning middle ground — keyword visuals + toggleable transcript:** Montero Perez, Peters & Desmet ([ReCALL 2014, DOI:10.1017/S0958344013000256](https://doi.org/10.1017/S0958344013000256)) showed **keyword captions** deliver comprehension support with less distraction than full verbatim captions. This directly validates the owner's instinct:
  - **Hide the running transcript by default** during spoken exchanges, with a one-click **"Show what tutor said"** / **"Replay slower"** escape hatch when comprehension breaks down.
  - **Use the whiteboard for structured visual anchors** (case tables, highlighted target words, short examples), never a wall of prose.

---

## 7. Solved engineering vs genuinely unsolved research

| Area | Already-available engineering (buildable now) | Genuinely unsolved research (do not bet the app on it) |
| --- | --- | --- |
| **Latency & flow** | Sub-second cascaded streaming (streaming STT + streaming LLM + streaming TTS); pre-cached micro-backchannels masking 500–1,500 ms waits. | Zero-gap full-duplex audiovisual German models that also obey a deterministic CEFR curriculum and tool schema. |
| **Turn-taking** | Audio-native German EOT on CPU (Smart Turn v3, 8 MB ONNX); phase-aware patience timers; browser AEC + instant barge-in. | Reliably distinguishing L2 lexical-search silence vs "I gave up, help me" vs completed broken German (*"Ich... äh... Hund"*) with mixed English code-switching. |
| **Presence** | 60 fps audio-reactive Rive/SVG orb or stylized character tied to listening/thinking/speaking/nodding states. | Photorealistic, zero-uncanny-valley facial micro-expressions synced to live German pedagogical intonation at solo-dev cost. |
| **Error detection** | Raw local STT (`faster-whisper`) + phoneme CTC verification (`wav2vec2-lv-60-espeak-cv-ft`) + `mistake_engine.py`. | Stopping end-to-end speech-to-speech omni models from silently auto-correcting beginner errors (*"ein Hund"* → *"einen Hund"*) inside latent audio tokens. |
| **Pedagogical prosody** | Whole-sentence EN/DE voice handoffs (`Chirp 3 HD`), speed control, curated prompt-before-recast wording. | Sub-word contrastive stress in TTS on demand (e.g., stressing *den* vs *der* inside an encouraging micro-recast without robotic SSML hacks). |
| **Generative UI** | Pre-registered validated component catalogs (`BlockRenderer`, `ShowVisualAction`, A2UI pattern) filtered by `level_guard`. | Unrestricted on-the-fly HTML/interactive simulation generation that stays strictly inside A1 vocabulary and renders in <500 ms. |

---

## 8. Options for this project in tiers

### Tier 0 (T0): Free now with the current stack ($0 extra)
Uses the existing Claude Pro plan (`claude -p`), local CPU (`faster-whisper small`), browser Silero VAD, and GCP free-trial credit for Chirp 3 HD.

| Concrete change | What it fixes | Expected impact & caveat |
| --- | --- | --- |
| **1. Stream `claude -p` & reuse one subprocess** | Currently `claude_cli.py` spawns a fresh CLI per turn (`--output-format json`), adding ~1–2 s cold start and blocking TTS until the whole reply finishes. The installed CLI supports `--input-format stream-json --output-format stream-json --include-partial-messages`. | Feeds the existing `json_stream.py` sentence splitter so TTS starts on sentence 1 instead of the full reply. *Needs a 10-minute local benchmark first: verify how `--json-schema` behaves with `--include-partial-messages` (or prompt-enforced JSON + Pydantic validation).* |
| **2. Switch Chirp 3 HD to `StreamingSynthesize`** | Currently waits for full-sentence WAV synthesis (~1 s). Google Chirp 3 HD supports bidirectional streaming PCM/Opus ([docs](https://cloud.google.com/text-to-speech/docs/chirp3-hd)). | Starts audio playback after ~200–350 ms instead of ~1 s, at the exact same $30/1M-char trial-credit rate. |
| **3. Pre-cached micro-acknowledgements** | Masks the remaining ~1.0–1.8 s thinking gap after the learner finishes speaking. | Play a subtle, randomized 250 ms cached clip (*"Mhm."*, *"Okay."*, *"Alles klar."*) if LLM first audio isn't ready within 450 ms. $0 recurring TTS cost once cached. Keep optional/toggleable so it never annoys during rapid drills. |
| **4. Tutor presence stage (orb / Rive)** | Replaces chat bubbles and `typing-dots` with a visible listening/thinking/speaking presence. | Build an audio-reactive SVG/Canvas orb or MIT-licensed Rive state machine driven by mic RMS (listening), gentle pulse (thinking), TTS `AnalyserNode` amplitude (speaking), and phase transitions. Runs at 60 fps on weak CPU. |
| **5. Hands-free auto-mic + Smart Turn v3** | Eliminates clicking the mic button every turn and cuts premature cutoffs during learner pauses. | After TTS playback ends + 250 ms guard, auto-arm the mic (`echoCancellation: true`) with barge-in. Add `pipecat-ai/smart-turn` v3 (~8 MB int8 ONNX, CPU, German) or phase-aware Silero silence timers (1.8–2.2 s in `drill`/`free_use`, 1.0 s in quick checks) + a "still thinking" indicator. |
| **6. Hide transcript by default** | Removes the "chatbot" visual cue and stops reading-instead-of-listening. | Collapse the chat log into a slide-over **"Transcript"** drawer; show only the presence stage + whiteboard + a subtle **"What did you say?"** peek button and **Replay** button. |
| **7. Upgrade `ShowVisualAction` on the whiteboard** | Turns static lesson blocks into live generative visuals when the learner says *"give me more examples"*. | Animate new blocks in, highlight examples as TTS speaks them, add click-to-pronounce on every German cell/example, and add `contrast` and `conjugation` kinds to `ShowVisualAction` (validated by `level_guard`). |
| **8. Optional CPU experiments (verify before adopting)** | Cuts ~1 s STT wait and/or $0.75/hr TTS credit burn. | Test **WhisperLiveKit** (streaming `faster-whisper small` partials while speaking) on `eval/stt_errors/`, and run a German listening test on **Kyutai Pocket TTS** (100M CPU, German) — keep ADR 0005 unless audio quality clearly matches Chirp 3 HD. |

*Net T0 outcome:* perceived dead silence drops from **4–5 s** to **<0.5 s** (with backchannel + orb) and **~1.5–2.2 s** true speech-to-first-tutor-word (if `claude -p` streaming + persistent session works cleanly), with a completely different voice-first UX for **$0 extra**.

### Tier 1 (T1): Cheap paid APIs (when ready to spend ~$5–15/mo)
Assumptions (aligned with [live-conversational-tutor.md](live-conversational-tutor.md)): **100 turns/learner-hour**, ~1.2k-token briefings, ~25k TTS characters/hr (~15–20 min tutor audio), ~20–25 min active learner speech.

| Setup | Components | End-to-end latency | Rough cost / learner-hour | Pros / Cons |
| --- | --- | --- | --- | --- |
| **T1a: Fast cascaded (recommended paid upgrade)** | Local `faster-whisper` ($0) + **Claude Haiku 5.5** ($0.02–0.03/hr) or **Gemini Flash on paid Vertex** ($0.15–0.45/hr) + **Azure Neural TTS** ($0.38/hr) or **Cartesia Sonic** (~$0.50–0.80/hr) or **Chirp 3 HD** ($0.75/hr) + local Smart Turn v3 + Rive orb | **~0.8–1.3 s** | **$0.40–$1.20 / hr** | Preserves 100% of conductor, `mistake_engine`, `level_guard`, raw error transcripts, and generative whiteboard. Adding cloud streaming STT (Deepgram Nova-3 / Speechmatics) adds ~$0.30–$0.45/open hr and shaves ~0.4 s. |
| **T1b: Cascaded + photoreal avatar** | T1a + **Simli** ($0.54–$3.00/hr) or **Hedra Live** (~$3.00/hr) | **~1.0–1.5 s** | **$1.40–$4.20 / hr** | Real talking face without changing the tutor brain. Simli bills idle connected minutes too. |
| **T1c: Hybrid S2S for `free_use` only** | T1a for phases 1–4, plus **Gemini Live API paid** (~$0.70–$1.50/hr depending on context length) or **OpenAI `gpt-realtime-2.1-mini`** (~$1.20/hr) during `free_use` | **~0.4–0.6 s** in `free_use` | **~$0.70–$1.50 / hr** (for `free_use` slice) | Most human-like open conversation, while keeping drills/grammar checks on the exact-transcript cascade. Flagship `gpt-realtime-2.1` ($4.20–$10.80/hr) is overkill. |

### Tier 2 (T2): Self-hosted open weights on GCP GPU (later)
Requires upgrading GCP to a paid billing account and requesting EU GPU quota (e.g., `europe-west4`). Spin the VM up only during study sessions (1 hr/day ≈ 30 hrs/mo).

| Setup | Open-weight stack (all commercial-OK) | GCP GPU & rough hourly cost | Latency & notes |
| --- | --- | --- | --- |
| **T2a: Single-L4 solo stack (recommended T2)** | **Gemma 4 26B-A4B** (INT4/FP8 via vLLM/SGLang, Apache-2.0) + **Qwen3-TTS 0.6B/1.7B** (Apache-2.0, German, ~97 ms) + **faster-whisper `large-v3-turbo`** (MIT) + **Smart Turn v3** (CPU) | **1× NVIDIA L4 (24 GB)** (`g2-standard-4`, `europe-west4`): **~$0.71–$0.85/hr** on-demand ([GCP GPU pricing](https://cloud.google.com/compute/gpus-pricing)) | **~0.6–1.0 s** E2E. Fits 1 solo user tightly in 24 GB VRAM (or offload TTS to CPU Pocket TTS for extra KV-cache headroom). ~$22–26/mo at 1 hr/day. |
| **T2b: L40S multi-user / full-precision stack** | **Gemma 4 26B-A4B** or **Qwen3.5-35B-A3B** (FP8/BF16) + **Qwen3-TTS 1.7B** + **faster-whisper `large-v3-turbo`** + **LanguageTool** German grammar check | **1× NVIDIA L40S (48 GB)** (GCP / EU GPU cloud like Scaleway/Hetzner): **~$1.40–$1.85/hr** ([GCP](https://cloud.google.com/compute/gpus-pricing)) | Comfortable VRAM headroom; as shown in `live-conversational-tutor.md`, beats paid APIs economically once ~25–30 learners talk concurrently. |
| **T2c: Open S2S experiment (`free_use`)** | **Qwen3-Omni-30B-A3B** (Apache-2.0, INT4 **~15 GB VRAM**, native German speech) | **1× NVIDIA L4 (24 GB)**: **~$0.71–$0.85/hr** | ~234 ms cold first packet (*vendor report*). Still run parallel STT if you want error records from free conversation. |

---

## 9. Recommended path (and first 3 concrete steps)

**Strategy:** Do **not** chase photoreal avatars or black-box full-duplex APIs now. Fix the **interaction loop and visual presence in T0 first** ($0 extra), keep the conductor + raw-STT cascade intact, and graduate to **T1a** (streaming LLM API) or **T2a** (GCP L4) once the UX feels genuinely conversational.

### First 3 concrete steps
1. **Benchmark and wire streaming + persistent `claude -p` + Chirp 3 HD `StreamingSynthesize` (backend latency pass):**
   - Measure `claude -p --input-format stream-json --output-format stream-json --include-partial-messages` on 5 real `tutor_turn` prompts to see if cold-start drops and sentence-1 arrives early into `json_stream.py`.
   - Switch Google TTS from whole-sentence batch synthesis to `StreamingSynthesize` (PCM/Opus), and add a small cache of 4–6 neutral micro-backchannel clips triggered only if first audio exceeds ~450 ms.
2. **Redesign `LiveLessonView` into a voice-first presence stage (frontend UX pass):**
   - Hide the chat bubble history behind a toggleable **Transcript** drawer (plus a one-tap "What did you say?" caption peek).
   - Replace `typing-dots` with a centered audio-reactive **tutor orb** (SVG/Canvas or MIT Rive state machine) showing explicit *Listening / Thinking / Speaking* states driven by mic and TTS `AnalyserNode` levels.
   - Turn on **hands-free auto-mic** (auto-reopen after TTS ends + 250 ms guard, `echoCancellation: true`, instant barge-in) and integrate **Pipecat Smart Turn v3** (8 MB CPU ONNX, German) or phase-aware Silero silence thresholds so mid-sentence L2 pauses are respected.
3. **Make the whiteboard feel alive during speech (generative UI pass):**
   - Animate `ShowVisualAction` and `ShowBlockAction` entries, add click-to-pronounce on every German example/cell, sync active highlights to TTS sentences, and add `contrast` and `conjugation` visual kinds under `level_guard`.
   - Only after steps 1–3 feel smooth, decide whether to unlock **T1a** (~$0.40–$1.20/hr, sub-second LLM) or **T2a** (GCP L4 ~$0.75/hr for Gemma 4 + Qwen3-TTS).

---

## 10. Risks

- **Echo / self-barge-in in hands-free mode:** Auto-reopening the mic on laptop speakers without headphones can trigger browser VAD on the tutor's own voice, even with `echoCancellation: true`. *Mitigation:* require a short post-TTS guard (250 ms), offer a "Headphones / Speaker" sensitivity toggle, and keep push-to-talk / spacebar fallback one keypress away.
- **`claude -p` streaming JSON + schema friction:** `--json-schema` in `stream-json` mode may buffer structured output or emit tool-use envelopes that differ from raw text streaming. *Mitigation:* benchmark before refactoring `claude_cli.py`; if `--json-schema` buffers until end-of-turn, test prompt-formatted JSON (matching `gemini_vertex.py` + `json_stream.py`) with Pydantic retry, or accept that sub-second LLM streaming truly begins at T1a/T2a.
- **Over-eager or annoying backchannels:** Playing *"Mhm"* or *"Okay"* before a correction can sound like false praise (violating the correction policy in `conductor.py`). *Mitigation:* use strictly neutral, non-evaluative fillers (soft breath/hum or *"Moment…"* / visual thinking pulse only) during drills, never *"Gut"* or *"Genau"*.
- **CPU contention on the weak Linux laptop:** Running `faster-whisper small`, `wav2vec2` phoneme CTC, Smart Turn v3, and a heavy WebGL avatar simultaneously can cause audio stutters and fan spin. *Mitigation:* keep the presence UI lightweight (SVG/Canvas or 2D Rive, not WebGL 3D), keep Smart Turn v3 quantized int8 ONNX (~8 MB), and measure total CPU load under `make app`.
- **GCP free-trial credit burn:** Switching to hands-free auto-mic makes sessions flow faster, increasing turns/hour and Chirp 3 HD spend (~$0.75/hr). *Mitigation:* monitor `/api/speech/usage`, keep the 1M-char/mo Chirp free allowance in mind, and run a listening test on Azure Neural ($15/1M chars) or local CPU Kyutai Pocket TTS before scaling up.
- **Unverified vendor claims & fast-moving 2026 pricing:** Nuance Labs' 89% timing benchmark, Simli/Hedra/Cartesia latency numbers, and several API prices come from vendor self-reports or third-party trackers. *Mitigation:* treat all latency figures as hypotheses until measured from this machine in Europe, and keep adapters strictly behind the existing `SpeechToText`, `TextToSpeech`, and `LLMClient` ports.
