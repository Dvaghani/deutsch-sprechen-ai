# STT error test: recordings and sentences

Goal: find out whether a speech-to-text model keeps a learner's grammar mistake or silently
"fixes" it. Each sentence below contains exactly one deliberate case or ending mistake. You read
it aloud **as written, mistake included**; `stt_error_test.py` then counts, per model, whether the
mistake survived, was corrected, or came out as something else.

## Recording

- Quiet room, normal speaking speed, the same microphone for all 30 clips. Note which one you
  used (the default here is the Bluetooth headset; a wired or laptop mic is fine, but stay
  consistent).
- Read the sentence exactly as printed. Do **not** say the correct form, do not pause on the
  wrong word, do not stress it.
- Wait about half a second after starting the recorder before you speak (it measures the room
  noise for the first 0.3 s). Recording stops after 1.2 s of silence.
- Record one clip: `make record-clip N=01` (prints the sentence with the word to say between
  » and «, records, plays the take back and asks `[k]eep / [r]edo / [p]lay again / [q]uit`;
  only keep writes `01.wav` at 16 kHz mono; add `ARGS=--force` to re-record, `ARGS=--no-playback`
  to skip the confirm step). Do this for `01` to `30`.

The `.wav` recordings are your own voice and stay **local only**: `*.wav` is gitignored, so they
are never committed or pushed. Only the sentences and the `NN.json` files are in git.

### Correct versions (for the drill-answer scorer)

After the mistake clips, record each sentence again **with the mistake corrected**:
`make record-clip N=01 ARGS=--correct` shows the corrected sentence and writes `01-correct.wav`
(add `--force` in `ARGS` to re-record). Read it naturally, at your normal pace, as you would say it
in a conversation: do not stress the corrected word. `make stt-candidates` uses these clips as
set B-real (the scorer should pick the corrected sentence); `make stt-eval` ignores them, since
they are not mistake clips. They are your voice and stay local, like the other `.wav` files.

## Verify your recordings

Listen to every clip before you trust any eval number. When you read many sentences with wrong
forms in a row, the wrong forms stick: you end up saying the correct form on a mistake clip, or
the mistake on a correct clip (it has happened: `20-correct`, `23-correct` and `26-correct` held
the wrong forms). The evals cannot tell, so they would score the wrong ground truth.

```bash
make review-clips                      # every NN.wav and NN-correct.wav, one by one
make review-clips ARGS="--unreviewed"  # only clips without a verdict yet
make review-clips ARGS="--only correct --start 15"   # --only mistakes|correct, --start NN
```

Each clip is played with its sentence on screen (the word to hear is between » and «). Answer
`y` (matches), `n` (doesn't match), `p` (play again), `s` (skip) or `q` (quit). Every answer is saved
at once to `eval/stt_errors/review.json` (local and gitignored, like the recordings), so quitting
loses nothing. At the end the tool prints the mismatches and the `make record-clip ...` commands to
re-record them; a clip you keep in `record-clip` is marked `ok` automatically (a take written with
`--no-playback` drops the old verdict, since the file changed).

`make stt-eval` and `make stt-candidates` never use clips marked `mismatch`. Once `review.json`
exists they use only clips marked `ok` (`--verified-only`, the default); `--include-unreviewed`
also uses clips nobody reviewed yet. Both print the mode, the clips used and the excluded names;
accuracy is over the clips actually used.

## Run the test

```bash
make stt-eval                         # both backends over eval/stt_errors, then a comparison table
make stt-eval ARGS="--backends parakeet"
```

Clips without a `.json`, and `.json` files without a recording yet, are reported and skipped.
Outcomes per mistake: **survived** (the transcript has the wrong form: good, the STT is
faithful), **corrected** (the transcript has the right form: bad, the error is hidden), **other**
(anything else, including a missing word).

`NN.json` holds the sentence and the mistake: `index` is the position of the wrong word in the
lowercased, punctuation-free word list; `wrong` and `right` are written in that normalised
form (lowercase).

## Sentences

| No. | Sentence (read exactly like this) | Wrong → right | Kind |
| --- | --- | --- | --- |
| 01 | Ich habe ein Hund zu Hause. | ein → einen | accusative article |
| 02 | Er kauft ein Kuchen für die Party. | ein → einen | accusative article |
| 03 | Ich sehe der Mann vor dem Haus. | der → den | accusative article |
| 04 | Sie hat kein Bruder, aber zwei Schwestern. | kein → keinen | accusative article |
| 05 | Ich spiele mit meinen Freunde Fußball. | freunde → freunden | dative plural -n |
| 06 | Ich trinke jeden Morgen ein Tee mit Milch. | ein → einen | accusative article |
| 07 | Ich fahre mit der Bus zur Arbeit. | der → dem | dative after preposition |
| 08 | Ich gehe mit meine Schwester ins Kino. | meine → meiner | dative possessive |
| 09 | Er spricht mit der Kind auf dem Spielplatz. | der → dem | dative after preposition |
| 10 | Ich wohne bei mein Onkel in Hamburg. | mein → meinem | dative possessive |
| 11 | Das ist mein Mutter, sie kommt aus Spanien. | mein → meine | possessive ending |
| 12 | Wo sind mein Schlüssel? | mein → meine | possessive ending (plural noun) |
| 13 | Ich kenne dein Schwester gut. | dein → deine | possessive ending |
| 14 | Das ist ein gute Film. | gute → guter | adjective ending |
| 15 | Ich habe eine neu Wohnung. | neu → neue | adjective ending (missing -e) |
| 16 | Sie hat ein schöne Kleid. | schöne → schönes | adjective ending |
| 17 | Ich lese ein interessant Buch. | interessant → interessantes | adjective ending (missing ending) |
| 18 | Er hat einen alte Wagen. | alte → alten | adjective ending |
| 19 | Du mache das sehr gut. | mache → machst | verb ending |
| 20 | Er spielen jeden Tag Gitarre. | spielen → spielt | verb ending |
| 21 | Ich lernt seit zwei Jahren Deutsch. | lernt → lerne | verb ending |
| 22 | Wir gehst heute ins Kino. | gehst → gehen | verb ending |
| 23 | Ihr kommen morgen zu uns. | kommen → kommt | verb ending |
| 24 | Er arbeite in einem Büro. | arbeite → arbeitet | verb ending (missing -t) |
| 25 | Ich habe zwei Bruder und eine Schwester. | bruder → brüder | plural ending |
| 26 | Die Kind spielen im Garten. | kind → kinder | plural ending |
| 27 | Wir kaufen drei Apfel auf dem Markt. | apfel → äpfel | plural ending |
| 28 | Wir haben zwei Katze zu Hause. | katze → katzen | plural ending (missing -n) |
| 29 | Ich helfe den Kinder bei den Hausaufgaben. | kinder → kindern | dative plural (missing final -n) |
| 30 | Wir müssen heute früh aufstehe. | aufstehe → aufstehen | infinitive (missing final -n) |
