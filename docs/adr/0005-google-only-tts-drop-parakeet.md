# 0005: Google Cloud is the only text-to-speech; Parakeet is dropped

Status: accepted. Supersedes in part [0003](0003-whisper-open-transcription-verified-clips.md)
(the comparison backend and the local control sets) and
[0004](0004-optional-google-cloud-speech.md) ("local stays the default" for text-to-speech).

## Context

ADR 0004 added Google Cloud speech as an option next to the local stack. After using both, I
decided the local text-to-speech is not worth keeping: the Chirp 3 HD voice sounds clearly better,
one persona speaks both languages, and the laptop is weak, so every local model costs RAM and disk
that I would rather leave to the browser and the drill checker.

## Decision

- **Text-to-speech:** remove local text-to-speech entirely: Piper, the German-accented English
  option, the Thorsten and Mike voices, the `piper-tts` dependency, their settings and environment
  variables, and the voice downloads. Google Cloud Chirp 3 HD is the only backend, one persona for
  both languages, chosen in the Audio & voice settings dialog (default Charon). The
  `TextToSpeech` port, the per-language routing, the segment cache, the usage log and the
  narration style rules stay: they do not depend on the engine, and another backend can be added
  later with one new branch in the factory.
- **Speech-to-text:** faster-whisper `small` stays the default and Google Speech-to-Text v2 stays
  optional. Parakeet TDT v3 and the `onnx-asr` dependency are removed. `onnxruntime` is now a
  direct dependency because the phoneme CTC drill checker uses it.
- **Drill-answer evaluation:** the Piper control sets (B-piper, C-piper) are removed. Balanced
  accuracy is the mean of set A (my mistake clips) and set B (my recorded `NN-correct.wav` clips).
  `espeak-ng` stays for phonemizing candidates.
- **Saved settings:** an audio settings file that names a removed engine (a removed TTS choice or
  the removed STT choice) loads anyway. Each invalid value falls back to its default and a line is
  logged; unknown keys are ignored.

## Consequences

- Text-to-speech needs internet and Google credentials, and every new segment is billed. Usage
  stays minimal through the per-segment cache, no prefetching, and the usage log
  (`GET /api/speech/usage`).
- There is no offline voice. Without credentials (or without a network) the app still starts:
  speech endpoints answer 503 with a clear message, the Audio & voice settings dialog says why
  spoken lessons are off, and the front end shows captions and text.
- Less RAM, disk and download size: no Parakeet (about 670 MB) and no Piper voices.
- Text sent to Google leaves the device; the privacy notes in ADR 0004 apply to every learner
  before others are added.
- ADR 0003's comparison table and ADR 0002 are kept as history; the Parakeet numbers in them can
  no longer be reproduced by the code.
