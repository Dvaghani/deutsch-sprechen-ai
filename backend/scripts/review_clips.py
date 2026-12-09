"""Listen to every recorded clip and confirm it contains the intended sentence.

Each clip is played with its sentence on screen (target word between » and «). Verdicts go to
eval/stt_errors/review.json after every answer. The evals skip clips marked as not matching.
"""

import argparse
import logging
import sys
from pathlib import Path

from app.adapters.audio.clips import discover
from app.adapters.audio.devices import play
from app.adapters.audio.review_selection import ReviewKinds, build_review_items
from app.adapters.audio.review_session import ReviewOutcome, review_clips
from app.adapters.audio.review_store import ReviewStore, ReviewStoreError
from app.adapters.audio.wav import read_wav
from app.domain.clip_review import REVIEW_FILE_NAME, ReviewBook, rerecord_commands
from app.ports.speech import SpeechError
from app.settings import REPO_ROOT

logger = logging.getLogger("review_clips")

DEFAULT_CLIPS_DIR = REPO_ROOT / "eval" / "stt_errors"
KINDS: dict[str | None, ReviewKinds] = {None: "all", "mistakes": "mistakes", "correct": "correct"}


def play_wav(path: Path) -> None:
    play(read_wav(path))


def print_summary(outcome: ReviewOutcome, book: ReviewBook) -> None:
    print(
        f"\nReviewed: {outcome.ok} ok, {outcome.mismatch} mismatch, {outcome.skipped} skipped"
        + (" (stopped early)" if outcome.quit_early else "")
    )
    mismatches = book.mismatches()
    if not mismatches:
        print("No clips are marked as not matching.")
        return
    print(f"\nMarked as not matching ({len(mismatches)}): {', '.join(mismatches)}")
    print("Re-record them (each is played back, and keeping it marks it verified):")
    for command in rerecord_commands(mismatches):
        print(f"  {command}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips-dir", type=Path, default=DEFAULT_CLIPS_DIR)
    parser.add_argument("--only", choices=("mistakes", "correct"), help="review one kind only")
    parser.add_argument(
        "--unreviewed", action="store_true", help="skip clips that already have a verdict"
    )
    parser.add_argument("--start", metavar="NN", help="start at clip number NN")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if not args.clips_dir.is_dir():
        logger.error("Clips directory not found: %s", args.clips_dir)
        return 2
    clips, problems = discover(args.clips_dir)
    for problem in problems:
        print(f"warning: {problem}")
    store = ReviewStore(args.clips_dir / REVIEW_FILE_NAME)
    try:
        items = build_review_items(
            clips,
            store.load(),
            kinds=KINDS[args.only],
            unreviewed_only=args.unreviewed,
            start=args.start,
        )
        if not items:
            print("No clips to review with these options.")
            return 0
        print(f"{len(items)} clips to review. Listen, then answer; quit any time with q.")
        outcome = review_clips(items, store, prompt=input, play=play_wav, say=print)
        print_summary(outcome, store.load())
    except (SpeechError, ReviewStoreError) as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
