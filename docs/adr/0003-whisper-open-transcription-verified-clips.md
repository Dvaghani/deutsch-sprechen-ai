# 0003: Whisper for open transcription, phoneme CTC with soft feedback for drills

Status: accepted (supersedes [0002](0002-stt-and-drill-verification.md)); superseded in part by [0005](0005-google-only-tts-drop-parakeet.md): Parakeet and the Piper control sets are gone, Whisper and the phoneme CTC stay

## Context

ADR 0002 picked Parakeet and the phoneme CTC from my first 30 recordings. Those recordings were
never checked by ear, and many of them did not say what the eval assumed. For example, three
"correct" clips said *spielen*, *kommen* and *Kind*, the wrong forms. So every number in 0002 is
unreliable.

I re-recorded all 60 clips (30 with the deliberate mistake, 30 corrected). Each take was played
back and kept only when the target word was the intended form (`make record-clip`,
`make review-clips`). The evals now use only those verified clips. This is still one speaker and
30 sentences, so the numbers are indicative, not error rates.

## Open transcription (30 verified mistake clips)

| backend | survived | corrected | other | non-German | mean WER | mean STT s | RTF |
| --- | --- | --- | --- | --- | --- | --- | --- |
| parakeet TDT 0.6B v3 int8 | 8 | 8 | 14 | 5 | 0.395 | 0.33 | 0.06 |
| faster-whisper small int8 (de) | 11 | 10 | 9 | 0 | 0.260 | 1.74 | 0.32 |

Parakeet v3 has no way to force the language. On 5 clips it switched to English, so
"Wo sind mein Schlüssel?" came out as "Was in my solution." Whisper with `language="de"` never
left German, kept more of the mistakes, and had a lower WER.

Both models still turn about a third of the mistakes into correct German. Open transcription
alone cannot be trusted to show grammar errors in free speech.

## Drill answers: phoneme CTC candidate scoring

The scorer picks `[spoken, corrected]` by CTC log P(candidate | audio). The sets are:

- **A**: my mistake clips (expect "spoken").
- **B-real**: my corrected clips (expect "corrected").
- **B-piper** and **C-piper**: Piper controls.

| set | accuracy | mean margin (nats) |
| --- | --- | --- |
| A real | 93.3% (28/30) | 7.91 |
| B real corrected | 76.7% (23/30) | 6.44 |
| B piper corrected | 83.3% | 6.62 |
| C piper spoken | 100% | 8.45 |
| balanced (A + B-real) / 2 | 85.0% | |

With an unsure threshold of 2 nats:

- A is 96% accurate with 7% unsure.
- B-real is 81% accurate with 13% unsure.
- Six of the 60 answers (10%) are wrong with a confident margin: B-real 14, 15, 25, 27 and 29, and A 26.

Almost every error falls on a contrast that is hard to hear:

- **-e versus -er**: *gute/guter*, *meine/meiner*. espeak gives ə versus ɐ, which sound nearly the same.
- **Umlauts**: *Bruder/Brüder*, *Apfel/Äpfel*. A learner's ü or ä may really sound like u or a.
- **Final -e or -n**: *neu/neue*, *Kinder/Kindern*, *mein/meine*, *gehst/gehen*.

The checker is not simply biased toward shorter candidates. Adding a per-phoneme length bonus
gives 86.7% balanced under leave-one-sentence-out cross-validation, against 85.0% without it, so
it was not adopted.

## Decision

- **Open transcription**: faster-whisper `small` int8 with the language forced to German.
  Parakeet stays as the comparison backend. `make roundtrip` now defaults to `--stt whisper`.
- **Drill answers**: the phoneme CTC `wav2vec2-lv-60-espeak-cv-ft`, with soft feedback:
  - The tutor never gives a hard "wrong" when the margin is below about 2 nats, or when the
    expected and wrong answers differ only by a hard-to-hear contrast (-e/-er, umlaut, final -e/-n).
    It says "I heard X, did you mean Y?" and offers a replay of the learner's audio next to
    the model answer.
  - A clear, confident pick on an easy contrast (*ein/einen*, *der/den*, verb endings such as
    *spielen/spielt*) is reported as right or wrong.

## Consequences

- **Latency**: SPEC.md targets under 300 ms for STT after the end of a turn. Whisper's measured
  RTF of 0.32 means about 0.6 s for a 2 s utterance on VAD-trimmed audio, so the spec target
  needs updating. Measure it end to end in Phase 7.
- **Grammar errors in free conversation**: the mistake engine cannot rely on the transcript
  alone. Free-speech feedback should prefer drills that target the learner's known patterns.
- **Drill design**: exercise data needs a way to mark hard-to-hear contrasts. This is decided
  in the drill phase.
- **Runtime dependency**: `espeak-ng` still has to be bundled before shipping.
