# 0004: Optional Google Cloud speech backends

Status: accepted; superseded in part by [0005](0005-google-only-tts-drop-parakeet.md): Google is now the only text-to-speech backend (speech-to-text stays optional)

## Context

I have GCP credit, and cloud speech models are likely better than the local ones: Chirp 3 HD
voices sound more natural than Piper, and one voice persona exists in both German and English, which
removes the audible switch between an English and a German speaker. The local stack (Piper,
faster-whisper) stays: it is free, works offline and keeps the laptop usable without an account.

## Decision

- Add `google` as a backend for text-to-speech (both languages) and for open-transcription
  speech-to-text, chosen by settings. Local stays the default. Adapters implement the existing
  `TextToSpeech` and `SpeechToText` ports, so nothing else knows which backend runs.
- Text-to-speech: Chirp 3 HD, default voices `de-DE-Chirp3-HD-Charon` and
  `en-US-Chirp3-HD-Charon` (same persona in both locales), LINEAR16 at 24 kHz.
- Speech-to-text: Speech-to-Text v2 synchronous `Recognize`, model `chirp_3`, location `eu`
  (the multi-region that serves de-DE for that model), language forced to `de-DE`.
- The phoneme CTC drill checker stays local: it needs per-candidate likelihoods that Google does
  not offer.
- Credentials: a service-account key file through `GOOGLE_APPLICATION_CREDENTIALS` (or
  `TUTOR_GOOGLE_CREDENTIALS_FILE`). Libraries are imported lazily, clients created once.
- Narration style (independent of the engine): the English teacher voice and the German voice
  hand over only at sentence boundaries; German appears only as whole sentences.

## Consequences

- Privacy: audio (STT) and text (TTS) leave the device. Under GDPR that needs a legal basis and
  an entry in the privacy notice before other users are added; the `eu` location keeps STT
  processing in the EU. Self-use is unaffected while local stays the default.
- Cost: billed to the GCP project; credit covers self-use. Evals that call Google are never in a
  default run.
- Latency: a network round trip per call, plus a one-minute limit for synchronous recognition.
- Local default keeps offline use and the zero-cost path.
- Model and voice names were taken from Google's documentation but no real call has been made
  yet; the integration tests (skipped without credentials) are the first check.
