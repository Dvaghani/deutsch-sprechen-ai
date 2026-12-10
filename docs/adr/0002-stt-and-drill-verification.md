# 0002: Parakeet for open transcription, a phoneme CTC for drill answers

Status: superseded by [0003](0003-whisper-open-transcription-verified-clips.md). The numbers below came from recordings that were never checked by ear; several did not contain the form they were meant to. Kept for history only. Parakeet and the Piper control sets were removed entirely in [0005](0005-google-only-tts-drop-parakeet.md).

## Context

The tutor exists to catch a learner's mistakes, so a mistake has to survive speech recognition.
The spec lists the risk: a model that silently "fixes" `ein Hund` to `einen Hund` hides the very
error the learner needs to see. Two jobs follow from this:

1. **Open transcription** (free speech): get the words, accept some correcting.
2. **Drill answers**: the expected answer and the known wrong answers are known in advance, so the
   question is "which of these did the learner say?", and it must not lean toward grammatical
   German.

All numbers below come from my 30 recordings (one speaker, each sentence read aloud with one
deliberate case or ending mistake), run on the laptop CPU.

## Options and measured results

Open transcription (survived / corrected / other; the mistake is kept only when it survives):

| backend | survived | corrected | other | mean WER | mean STT s | notes |
| --- | --- | --- | --- | --- | --- | --- |
| parakeet (int8 ONNX) | 10 | 8 | 12 | 0.349 | 0.42 | 4 clips drifted to another language |
| whisper small | 10 | 8 | 12 | 0.340 | 2.3 | |
| whisper medium | 10 | 12 | 8 | 0.215 | 6.2 | |
| canary-1b-v2 | 4 | 19 | 7 | 0.309 | 0.91 | |
| primeline-parakeet int8 | - | - | - | - | - | empty output on all 30 clips (broken export) |

Candidate scoring: pick `[spoken, corrected]` by log P(candidate | audio). Set A is my real clips
(spoken sentence expected); B is Piper saying the corrected sentence (corrected expected); C is
Piper saying the wrong sentence (spoken expected). Balanced accuracy is the mean of A and B.

| scorer | A real | B piper corrected | C piper spoken | balanced (A+B)/2 |
| --- | --- | --- | --- | --- |
| parakeet (TDT candidate scoring) | 46.7% | 93.3% | 53.3% | 70.0% |
| chars (wav2vec2-xlsr-53-german-cv9 CTC) | 56.7% | 100% | 80.0% | 78.3% |
| phoneme (wav2vec2-lv-60-espeak-cv-ft CTC) | 96.7% | 83.3% | 100% | 90.0% |

Cost: phoneme scoring takes about 1.2 s per real clip (the forward pass on 5-7 s clips that start
with about 2 s of silence) and peaks around 2.3 GB RSS; Parakeet takes about 0.4 s and 1.4 GB.

## Why

Models with an internal language model pull the output toward grammatical German: Parakeet's TDT
prediction network, and the decoders of Whisper and Canary. Even a character CTC prefers the
correct spelling. The phoneme CTC has no orthographic or grammatical prior, so it reports the
sounds that are in the audio, and `einen` versus `ein` stays a difference of sounds.

## Decision

- **Parakeet** (with faster-whisper `small` as the comparison backend) for open transcription.
- **The phoneme CTC** (`wav2vec2-lv-60-espeak-cv-ft`, Apache-2.0, ONNX export by sadda-speech)
  for drill answers. Candidates (the expected answer and the known wrong answers) are phonemized
  with `espeak-ng` and scored against the audio; the highest log-likelihood wins. When the margin
  between the best and the second best is below about 2 nats, the answer is unsure and the tutor
  asks the learner to repeat.
- The `CandidateScorer` port keeps the model replaceable. The Parakeet candidate scorer and the
  character CTC scorer were removed.

## Consequences

- `espeak-ng` becomes a runtime dependency that has to be bundled before shipping.
- Set B weakness: a weakly articulated unstressed `-en` or `-e` (as Piper says it) can be judged as
  the wrong form (83.3% on set B). Measure this with my real corrected clips (set B-real, recorded
  with `make record-clip N=NN ARGS=--correct`) before trusting it.
- Latency must be measured in Phase 7 on VAD-trimmed audio; the 1.2 s above includes the leading
  silence of these recordings.
- This is a 30-clip, single-speaker sample. Treat the percentages as indicative, not as error rates.
