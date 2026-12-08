"""Measure how many deliberate learner mistakes survive speech-to-text, per backend."""

import argparse
import gc
import logging
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from app.adapters.audio.wav import read_wav
from app.adapters.stt.factory import STT_BACKENDS, SttBackend, create_stt
from app.domain.language_check import is_non_german
from app.domain.stt_eval import ClipSpec, MistakeResult, Outcome, classify_mistakes
from app.domain.stt_report import BackendTotals, format_comparison_table
from app.domain.text_compare import normalize_words, word_error_rate
from app.ports.speech import SpeechError, SpeechToText
from app.settings import REPO_ROOT, get_settings

logger = logging.getLogger("stt_error_test")

DEFAULT_CLIPS_DIR = REPO_ROOT / "eval" / "stt_errors"


@dataclass(frozen=True)
class Clip:
    name: str
    wav: Path
    spec: ClipSpec


def discover(clips_dir: Path) -> tuple[list[Clip], list[str]]:
    """Pair NN.wav with NN.json. Returns the valid clips and human-readable problems."""
    problems: list[str] = []
    wavs = {path.stem: path for path in clips_dir.glob("*.wav")}
    jsons = {path.stem: path for path in clips_dir.glob("*.json")}
    clips: list[Clip] = []
    for name in sorted(wavs.keys() | jsons.keys()):
        if name not in jsons:
            problems.append(f"{name}.wav has no {name}.json (skipped)")
        elif name not in wavs:
            problems.append(f"{name}.json has no {name}.wav (not recorded yet, skipped)")
        else:
            try:
                spec = ClipSpec.model_validate_json(jsons[name].read_text(encoding="utf-8"))
            except ValidationError as exc:
                problems.append(f"{name}.json is invalid (skipped): {exc}")
                continue
            clips.append(Clip(name, wavs[name], spec))
    return clips, problems


def evaluate_clip(stt: SpeechToText, clip: Clip, totals: BackendTotals) -> None:
    try:
        audio = read_wav(clip.wav)
        transcript = stt.transcribe(audio)
    except SpeechError as exc:
        totals.failed_clips += 1
        print(f"  {clip.name}: FAILED: {exc}")
        return
    results: list[MistakeResult] = classify_mistakes(clip.spec, transcript.text)
    heard_words = normalize_words(transcript.text)
    wer = word_error_rate(clip.spec.reference_words, heard_words)
    non_german = is_non_german(clip.spec.reference_words, heard_words)
    totals.add_clip(
        [result.outcome for result in results],
        wer,
        transcript.inference_s,
        transcript.real_time_factor,
        non_german,
    )
    print(f"  {clip.name}: said   {clip.spec.text!r}")
    print(f"      heard  {transcript.text!r}")
    outcomes = ", ".join(
        f"{r.mistake.wrong}->{r.mistake.right}: {r.outcome.value}"
        + (f" (heard {r.heard!r})" if r.outcome is Outcome.OTHER and r.heard else "")
        for r in results
    )
    flag = " | NON-GERMAN" if non_german else ""
    print(
        f"      WER {wer:.2f}{flag} | {outcomes} | STT {transcript.inference_s:.3f} s "
        f"(RTF {transcript.real_time_factor:.3f})"
    )


def print_totals(backend: str, totals: BackendTotals) -> None:
    total = sum(totals.outcomes.values())
    print(f"\n== {backend}: totals ==")
    if total == 0:
        print(f"  no clips scored ({totals.failed_clips} failed)")
        return
    for outcome in Outcome:
        count = totals.outcomes[outcome]
        print(f"  {outcome.value:<10} {count:>3}  ({100 * count / total:.0f}%)")
    print(
        f"  mistakes {total} in {totals.scored_clips} clips ({totals.failed_clips} failed) | "
        f"non-German {totals.non_german_clips}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips-dir", type=Path, default=DEFAULT_CLIPS_DIR)
    parser.add_argument("--backends", nargs="+", choices=STT_BACKENDS, default=list(STT_BACKENDS))
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    if not args.clips_dir.is_dir():
        logger.error("Clips directory not found: %s", args.clips_dir)
        return 2
    clips, problems = discover(args.clips_dir)
    for problem in problems:
        print(f"warning: {problem}")
    if not clips:
        logger.error("No clips to score in %s", args.clips_dir)
        return 1

    settings = get_settings()
    summaries: list[tuple[str, BackendTotals]] = []
    for backend_name in args.backends:
        backend: SttBackend = backend_name
        try:
            started = time.perf_counter()
            stt = create_stt(backend, settings)  # one backend at a time (RAM is tight)
            print(f"\n== {backend}: loaded in {time.perf_counter() - started:.2f} s ==")
        except SpeechError as exc:
            logger.error("%s", exc)
            return 1
        totals = BackendTotals()
        for clip in clips:
            evaluate_clip(stt, clip, totals)
        print_totals(backend, totals)
        summaries.append((backend, totals))
        del stt
        gc.collect()  # free the model before the next backend loads
    print("\n== comparison ==")
    print(format_comparison_table(summaries))
    return 0


if __name__ == "__main__":
    sys.exit(main())
