"""Record one STT error-test clip from the microphone into eval/stt_errors (16 kHz).

``NN`` records the sentence with its deliberate mistake as ``NN.wav``; ``NN --correct`` records
the corrected sentence as ``NN-correct.wav`` (the real "correct" set of the candidate scoring).
"""

import argparse
import logging
import re
import sys
from pathlib import Path

from pydantic import ValidationError

from app.adapters.audio.clips import correct_wav_path
from app.adapters.audio.devices import record_until_silence
from app.adapters.audio.endpointer import EndpointerConfig
from app.adapters.audio.wav import write_wav
from app.domain.candidate_eval import corrected_sentence
from app.domain.stt_eval import ClipSpec
from app.ports.speech import SpeechError
from app.settings import REPO_ROOT

logger = logging.getLogger("record_clip")

DEFAULT_CLIPS_DIR = REPO_ROOT / "eval" / "stt_errors"
CLIP_NUMBER = re.compile(r"\d{2,3}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("number", help="clip number, e.g. 07")
    parser.add_argument("--clips-dir", type=Path, default=DEFAULT_CLIPS_DIR)
    parser.add_argument(
        "--correct",
        action="store_true",
        help="record the corrected sentence (NN-correct.wav) instead of the one with the mistake",
    )
    parser.add_argument("--force", action="store_true", help="overwrite an existing recording")
    parser.add_argument("--silence-s", type=float, default=EndpointerConfig.silence_s)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if not CLIP_NUMBER.fullmatch(args.number):
        logger.error("Clip number must be 2-3 digits such as 07, got %r", args.number)
        return 2
    json_path = args.clips_dir / f"{args.number}.json"
    if not json_path.is_file():
        logger.error("No sentence file %s", json_path)
        return 2
    try:
        spec = ClipSpec.model_validate_json(json_path.read_text(encoding="utf-8"))
        sentence = corrected_sentence(spec) if args.correct else spec.text
    except (ValidationError, ValueError) as exc:
        logger.error("Invalid %s:\n%s", json_path.name, exc)
        return 2
    wav_path = (
        correct_wav_path(args.clips_dir, args.number)
        if args.correct
        else args.clips_dir / f"{args.number}.wav"
    )
    if wav_path.exists() and not args.force:
        logger.error("%s exists; use --force to overwrite", wav_path)
        return 2

    if args.correct:
        print(f"\nRead this aloud naturally (the corrected sentence):\n\n    {sentence}\n")
    else:
        print(f"\nRead this aloud EXACTLY as written, including the mistake:\n\n    {sentence}\n")
    try:
        print("Recording (calibrating 0.3 s, then speak; it stops after silence)...")
        clip, reason = record_until_silence(EndpointerConfig(silence_s=args.silence_s))
    except SpeechError as exc:
        logger.error("%s", exc)
        return 1
    write_wav(wav_path, clip)
    print(f"Saved {wav_path} ({clip.duration_s:.1f} s, ended by {reason.value})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
