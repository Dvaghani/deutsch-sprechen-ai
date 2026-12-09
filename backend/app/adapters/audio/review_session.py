"""Interactive loops for confirming a fresh recording and reviewing existing clips.

All input and output is injected (``prompt``, ``play``, ``say``), so the loops run in tests
with scripted answers and no audio device.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from app.adapters.audio.review_selection import ReviewItem
from app.adapters.audio.review_store import ReviewStore
from app.adapters.audio.wav import write_wav
from app.domain.clip_review import (
    ConfirmAction,
    ReviewAction,
    Verdict,
    parse_confirm,
    parse_review,
)
from app.ports.speech import AudioClip

CONFIRM_PROMPT = "[k]eep / [r]edo / [p]lay again / [q]uit: "
REVIEW_PROMPT = "[y] matches / [n] doesn't match / [p] play again / [s] skip / [q] quit: "

Prompt = Callable[[str], str]


def _ask[T](prompt: Prompt, text: str, parse: Callable[[str], T | None]) -> T | None:
    """Ask until the answer parses; None when input ends (EOF), which callers treat as quit."""
    while True:
        try:
            answer = prompt(text)
        except EOFError:
            return None
        choice = parse(answer)
        if choice is not None:
            return choice


def confirm_recording(prompt: Prompt, play: Callable[[], None]) -> ConfirmAction:
    """Play the take, then ask until the learner chooses keep, redo or quit."""
    play()
    while True:
        action = _ask(prompt, CONFIRM_PROMPT, parse_confirm)
        if action is None:
            return ConfirmAction.QUIT
        if action is not ConfirmAction.PLAY:
            return action
        play()


def save_take(store: ReviewStore, wav_path: Path, clip: AudioClip, *, verified: bool) -> None:
    """Write the file; a verified take is marked ok, an unverified one drops any old verdict."""
    write_wav(wav_path, clip)
    if verified:
        store.set_verdict(wav_path.name, Verdict.OK)
    else:
        store.clear(wav_path.name)  # the old verdict described the file that was just replaced


@dataclass(frozen=True)
class ReviewOutcome:
    ok: int
    mismatch: int
    skipped: int
    quit_early: bool


def review_clips(
    items: Sequence[ReviewItem],
    store: ReviewStore,
    *,
    prompt: Prompt,
    play: Callable[[Path], None],
    say: Callable[[str], None],
) -> ReviewOutcome:
    """Walk the items; each verdict is saved immediately, so quitting loses nothing."""
    ok = mismatch = skipped = 0
    for position, item in enumerate(items, start=1):
        say(f"\n[{position}/{len(items)}] {item.file_name}  ({item.reminder})")
        say(f"    {item.sentence}\n")
        play(item.wav)
        while True:
            action = _ask(prompt, REVIEW_PROMPT, parse_review) or ReviewAction.QUIT
            if action is ReviewAction.PLAY:
                play(item.wav)
                continue
            break
        if action is ReviewAction.QUIT:
            return ReviewOutcome(ok, mismatch, skipped, quit_early=True)
        if action is ReviewAction.SKIP:
            skipped += 1
        elif action is ReviewAction.MATCH:
            store.set_verdict(item.file_name, Verdict.OK)
            ok += 1
        else:
            store.set_verdict(item.file_name, Verdict.MISMATCH)
            mismatch += 1
    return ReviewOutcome(ok, mismatch, skipped, quit_early=False)
