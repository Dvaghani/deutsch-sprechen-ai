"""Shared command-line plumbing for the scripts that use only verified clips."""

import argparse
from collections.abc import Sequence
from pathlib import Path

from app.adapters.audio.clips import Clip
from app.adapters.audio.review_selection import (
    ClipSelection,
    describe_selection,
    resolve_mode,
    select_clips,
)
from app.adapters.audio.review_store import ReviewStore
from app.domain.clip_review import REVIEW_FILE_NAME


def add_review_arguments(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--verified-only",
        action="store_true",
        help=f"use only clips marked ok by review-clips (default when {REVIEW_FILE_NAME} exists)",
    )
    group.add_argument(
        "--include-unreviewed",
        action="store_true",
        help="also use clips nobody reviewed yet (clips marked mismatch are always excluded)",
    )


def apply_review_filter(
    args: argparse.Namespace, clips: Sequence[Clip], *, include_correct: bool
) -> ClipSelection:
    """Select the clips to use, and print the mode, the counts and what was excluded.

    Raises ``ReviewStoreError`` when review.json is corrupt.
    """
    store = ReviewStore(Path(args.clips_dir) / REVIEW_FILE_NAME)
    book = store.load()
    mode = resolve_mode(
        verified_only=args.verified_only,
        include_unreviewed=args.include_unreviewed,
        book_exists=store.exists(),
    )
    selection = select_clips(clips, book, mode, include_correct=include_correct)
    for line in describe_selection(mode, len(clips), selection):
        print(line)
    return selection
