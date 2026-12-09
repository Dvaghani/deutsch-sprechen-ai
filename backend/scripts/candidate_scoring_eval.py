"""Pick what the learner said from [spoken, corrected] by scoring both against the audio.

The scorer is the wav2vec2 espeak-phoneme CTC model (no language model), the drill-answer
verifier chosen in docs/adr/0002-stt-and-drill-verification.md. Sets:

Set A: the learner's real clips (spoken sentence expected).
Set B-real: the learner's real ``NN-correct.wav`` clips (corrected sentence expected). Clips not
       recorded yet (``make record-clip N=01 ARGS=--correct``) are listed and skipped.
Set B: Piper speaking the corrected sentence (corrected expected): control against a bias toward
       wrong forms.
Set C: Piper speaking the spoken (wrong) sentence (spoken expected).
Piper runs without sampling noise and each sentence is synthesised once. Piper audio is
resampled in memory and never written to disk. Balanced accuracy is mean(A, B-real) when
corrected clips exist, otherwise mean(A, B).
"""

import argparse
import gc
import logging
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from app.adapters.audio.clips import Clip, discover
from app.adapters.audio.resample import resample_linear
from app.adapters.audio.review_cli import add_review_arguments, apply_review_filter
from app.adapters.audio.review_store import ReviewStoreError
from app.adapters.audio.wav import read_wav
from app.adapters.stt.ctc import CtcCandidateScorer
from app.adapters.stt.ctc_models import MODEL_FILE, create_phoneme_scorer
from app.adapters.tts.piper import PiperTextToSpeech
from app.domain.candidate_eval import (
    CORRECTED_INDEX,
    DEFAULT_MARGINS_NATS,
    SPOKEN_INDEX,
    ScoredClip,
    corrected_sentence,
    margin_table,
    summarize,
)
from app.domain.candidate_report import (
    SET_A,
    SET_B,
    SET_B_REAL,
    SET_C,
    ScorerRun,
    balanced_for,
    comparison_table,
)
from app.domain.text_compare import word_error_rate
from app.ports.speech import STT_SAMPLE_RATE, AudioClip, SpeechError
from app.settings import REPO_ROOT, Settings, get_settings

logger = logging.getLogger("candidate_scoring_eval")

DEFAULT_CLIPS_DIR = REPO_ROOT / "eval" / "stt_errors"
PICK_LABELS = {SPOKEN_INDEX: "spoken", CORRECTED_INDEX: "corrected"}
EXPECTED_PICK = {
    SET_A: SPOKEN_INDEX,
    SET_B_REAL: CORRECTED_INDEX,
    SET_B: CORRECTED_INDEX,
    SET_C: SPOKEN_INDEX,
}
KB_PER_MB = 1024
SET_TAGS = {SET_A: "A", SET_B_REAL: "B-real", SET_B: "B", SET_C: "C"}
CLEAR_REFS = Path("/proc/self/clear_refs")
PROC_STATUS = Path("/proc/self/status")


@dataclass(frozen=True)
class Trial:
    """One clip's audios (plus the real correct clip if recorded) and its candidates."""

    clip: Clip
    candidates: tuple[str, str]  # [spoken, corrected]
    audio: Mapping[str, AudioClip]  # set name -> audio


def peak_rss_mb() -> float | None:
    """Peak resident memory of this process in MB (Linux VmHWM), None elsewhere."""
    try:
        for line in PROC_STATUS.read_text(encoding="ascii").splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / KB_PER_MB
    except OSError:
        return None
    return None


def reset_peak_rss() -> None:
    """Start a fresh peak-memory measurement (Linux only; elsewhere the peak stays cumulative)."""
    gc.collect()
    try:
        CLEAR_REFS.write_text("5", encoding="ascii")
    except OSError:
        logger.debug("cannot reset peak RSS; peaks are cumulative on this platform")


def to_16k(clip: AudioClip) -> AudioClip:
    return resample_linear(clip, STT_SAMPLE_RATE)


def build_trials(clips: Sequence[Clip], tts: PiperTextToSpeech) -> list[Trial]:
    trials = []
    for clip in clips:
        spoken, corrected = clip.spec.text, corrected_sentence(clip.spec)
        audio = {
            SET_A: to_16k(read_wav(clip.wav)),
            SET_B: to_16k(tts.synthesize(corrected).audio),
            SET_C: to_16k(tts.synthesize(spoken).audio),
        }
        if clip.correct_wav is not None:
            audio[SET_B_REAL] = to_16k(read_wav(clip.correct_wav))
        trials.append(Trial(clip, (spoken, corrected), audio))
    return trials


def report_correct_clips(clips: Sequence[Clip]) -> None:
    missing = [clip.name for clip in clips if clip.correct_wav is None]
    if not missing:
        print(f"{SET_B_REAL}: all {len(clips)} correct clips found")
    else:
        print(
            f"{SET_B_REAL}: {len(clips) - len(missing)} of {len(clips)} correct clips recorded; "
            f"not usable: {', '.join(missing)} (not recorded, or excluded by the review filter; "
            "record with make record-clip N=NN ARGS=--correct)"
        )


def print_clip_line(clip: ScoredClip, candidates: Sequence[str], verbose: bool) -> None:
    spoken_ll, corrected_ll = clip.log_likelihoods
    verdict = "ok  " if clip.correct else "MISS"
    print(
        f"  {clip.name} {verdict} spoken {spoken_ll:9.2f} | corrected {corrected_ll:9.2f} | "
        f"pick {PICK_LABELS[clip.picked]:<9} | margin {clip.margin:6.2f} | "
        f"{clip.inference_s:.2f} s (forward {clip.encoder_s:.2f} s)"
    )
    if verbose or not clip.correct:
        print(f"      spoken    {candidates[SPOKEN_INDEX]!r}")
        print(f"      corrected {candidates[CORRECTED_INDEX]!r}")


def print_summary(title: str, clips: Sequence[ScoredClip]) -> None:
    summary = summarize(clips)
    right = sum(clip.correct for clip in clips)
    print(
        f"\n== {title}: accuracy {summary.accuracy:.1%} ({right}/{summary.clips}) | "
        f"mean margin {summary.mean_margin:.2f} nats | scoring mean "
        f"{summary.mean_inference_s:.2f} s, max {summary.max_inference_s:.2f} s =="
    )


def print_margin_table(
    sets: Mapping[str, Sequence[ScoredClip]], thresholds: Sequence[float]
) -> None:
    print("\n== margin table: accuracy on confident picks / unsure rate ==")
    print(f"  {'margin (nats)':<14}" + "".join(f"{name:>22}" for name in sets))
    tables = {name: margin_table(clips, thresholds) for name, clips in sets.items()}
    for index, threshold in enumerate(thresholds):
        cells = []
        for rows in tables.values():
            row = rows[index]
            accuracy = "n/a" if row.confident_accuracy is None else f"{row.confident_accuracy:.0%}"
            cells.append(f"{accuracy} / {row.unsure_rate:.0%} unsure".rjust(22))
        print(f"  {threshold:<14.1f}" + "".join(cells))


def score_trials(
    scorer: CtcCandidateScorer, trials: Sequence[Trial], verbose: bool
) -> dict[str, list[ScoredClip]]:
    results: dict[str, list[ScoredClip]] = {key: [] for key in EXPECTED_PICK}
    for trial in trials:
        for key, audio in trial.audio.items():
            scores = scorer.score(audio, trial.candidates)
            scored = ScoredClip(
                trial.clip.name,
                EXPECTED_PICK[key],
                scores.log_likelihoods,
                scores.inference_s,
                scores.encoder_s,
            )
            results[key].append(scored)
            if verbose or key in (SET_A, SET_B_REAL) or not scored.correct:
                print(f"  [{SET_TAGS[key]}]", end="")
                print_clip_line(scored, trial.candidates, verbose)
    return {key: clips for key, clips in results.items() if clips}


def show_phoneme_decodes(scorer: CtcCandidateScorer, trials: Sequence[Trial]) -> None:
    """Set A: what the model hears freely, next to each candidate's phonemes."""
    print("\n== free greedy decode vs candidate tokens, set A (PER = token error rate) ==")
    dropped: dict[str, int] = {}
    for trial in trials:
        heard = scorer.decode(trial.audio[SET_A])
        spoken, corrected = (scorer.targets(text) for text in trial.candidates)
        for targets in (spoken, corrected):
            for symbol in targets.oov:
                dropped[symbol] = dropped.get(symbol, 0) + 1
        spoken_tokens, corrected_tokens = (scorer.pieces(t.ids) for t in (spoken, corrected))
        print(f"  {trial.clip.name} {trial.candidates[SPOKEN_INDEX]!r}")
        print(f"      heard     {' '.join(heard)}")
        print(
            f"      spoken    {' '.join(spoken_tokens)}"
            f"   PER {word_error_rate(spoken_tokens, heard):.0%}"
        )
        print(
            f"      corrected {' '.join(corrected_tokens)}"
            f"   PER {word_error_rate(corrected_tokens, heard):.0%}"
        )
    print(f"  symbols dropped for lack of a token, over all candidates: {dropped or 'none'}")


def run_scorer(settings: Settings, trials: Sequence[Trial], args: argparse.Namespace) -> ScorerRun:
    print("\n######## scorer: phoneme ########")
    reset_peak_rss()
    scorer = create_phoneme_scorer(settings, args.phoneme_model)
    results = score_trials(scorer, trials, args.verbose)
    print("\nClips per set: " + ", ".join(f"{k} {len(v)}" for k, v in results.items()))
    show_phoneme_decodes(scorer, trials)
    peak = peak_rss_mb()
    del scorer
    gc.collect()
    for title, scored_clips in results.items():
        print_summary(f"phoneme set {title}", scored_clips)
    balanced, basis = balanced_for(results)
    print(f"\n== phoneme balanced accuracy (mean of {basis}): {balanced:.1%} ==")
    print_margin_table(results, args.margin)
    return ScorerRun("phoneme", results, peak)


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips-dir", type=Path, default=DEFAULT_CLIPS_DIR)
    parser.add_argument("--phoneme-model", default=MODEL_FILE, help="file in the phoneme model dir")
    parser.add_argument(
        "--margin",
        type=float,
        nargs="+",
        default=list(DEFAULT_MARGINS_NATS),
        help="margin thresholds in nats for the unsure table (default: 0 1 2 4)",
    )
    parser.add_argument("--verbose", action="store_true", help="show every clip and set")
    add_review_arguments(parser)
    args = parser.parse_args(argv)
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    clips, problems = discover(args.clips_dir)
    for problem in problems:
        print(f"warning: {problem}")
    try:
        selection = apply_review_filter(args, clips, include_correct=True)
    except ReviewStoreError as exc:
        logger.error("%s", exc)
        return 2
    clips = list(selection.clips)
    if not clips:
        logger.error("No clips to score in %s", args.clips_dir)
        return 1
    settings = get_settings()
    try:
        tts = PiperTextToSpeech(settings.piper_model_path, deterministic=True)
        trials = build_trials(clips, tts)
        del tts
        report_correct_clips(clips)
        run = run_scorer(settings, trials, args)
    except SpeechError as exc:
        logger.error("%s", exc)
        return 1
    print("\n== summary (timing in seconds per clip; peak = RSS incl. audio) ==")
    print(comparison_table([run]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
