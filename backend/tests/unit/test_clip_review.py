import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from app.adapters.audio.clips import Clip
from app.adapters.audio.review_selection import (
    ReviewMode,
    build_review_items,
    describe_selection,
    resolve_mode,
    select_clips,
)
from app.adapters.audio.review_session import confirm_recording, review_clips, save_take
from app.adapters.audio.review_store import ReviewStore, ReviewStoreError
from app.adapters.audio.wav import read_wav
from app.domain.candidate_eval import marked_sentence, target_form
from app.domain.clip_review import (
    ConfirmAction,
    ReviewAction,
    ReviewBook,
    Verdict,
    parse_confirm,
    parse_review,
    rerecord_commands,
)
from app.domain.stt_eval import ClipSpec, Mistake
from app.ports.speech import AudioClip

NOW = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)


def spec(text: str, index: int, wrong: str, right: str) -> ClipSpec:
    return ClipSpec(text=text, mistakes=(Mistake(index=index, wrong=wrong, right=right),))


# --- highlighter -------------------------------------------------------------------------------


def test_marks_the_wrong_word_in_the_mistake_sentence() -> None:
    clip = spec("Er spielen jeden Tag Gitarre.", 1, "spielen", "spielt")
    assert marked_sentence(clip, correct=False) == "Er »spielen« jeden Tag Gitarre."


def test_marks_the_right_word_in_the_corrected_sentence() -> None:
    clip = spec("Er spielen jeden Tag Gitarre.", 1, "spielen", "spielt")
    assert marked_sentence(clip, correct=True) == "Er »spielt« jeden Tag Gitarre."


def test_keeps_punctuation_next_to_the_marked_word() -> None:
    clip = spec("Ich habe ein Hund zu Hause.", 2, "ein", "einen")
    assert marked_sentence(clip, correct=True) == "Ich habe »einen« Hund zu Hause."
    last = spec("Wir müssen heute früh aufstehe.", 4, "aufstehe", "aufstehen")
    assert marked_sentence(last, correct=False).endswith("»aufstehe«.")


def test_marks_unicode_words_and_keeps_original_casing() -> None:
    apples = spec("Wir kaufen drei Apfel auf dem Markt.", 3, "apfel", "äpfel")
    assert "drei »Äpfel« auf" in marked_sentence(apples, correct=True)
    assert "drei »Apfel« auf" in marked_sentence(apples, correct=False)
    brothers = spec("Ich habe zwei Bruder und eine Schwester.", 3, "bruder", "brüder")
    assert "zwei »Brüder« und" in marked_sentence(brothers, correct=True)


def test_marks_a_capitalised_first_word() -> None:
    clip = spec("Die Kind spielen im Garten.", 0, "die", "das")
    assert marked_sentence(clip, correct=True).startswith("»Das« Kind")


def test_target_form_is_the_wrong_or_right_word() -> None:
    clip = spec("Ich habe ein Hund.", 2, "ein", "einen")
    assert target_form(clip, correct=False) == "ein"
    assert target_form(clip, correct=True) == "einen"


# --- answer parsing ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("k", ConfirmAction.KEEP),
        (" R ", ConfirmAction.REDO),
        ("play", ConfirmAction.PLAY),
        ("Q", ConfirmAction.QUIT),
        ("", None),
        ("x", None),
    ],
)
def test_parse_confirm(answer: str, expected: ConfirmAction | None) -> None:
    assert parse_confirm(answer) is expected


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("y", ReviewAction.MATCH),
        ("N", ReviewAction.MISMATCH),
        ("p", ReviewAction.PLAY),
        ("s", ReviewAction.SKIP),
        ("quit", ReviewAction.QUIT),
        ("k", None),
    ],
)
def test_parse_review(answer: str, expected: ReviewAction | None) -> None:
    assert parse_review(answer) is expected


def test_rerecord_commands_cover_both_clip_kinds() -> None:
    assert rerecord_commands(["07.wav", "20-correct.wav"]) == [
        "make record-clip N=07 ARGS=--force",
        'make record-clip N=20 ARGS="--correct --force"',
    ]


# --- review store ------------------------------------------------------------------------------


def test_store_round_trips_a_verdict(tmp_path: Path) -> None:
    store = ReviewStore(tmp_path / "review.json", now=lambda: NOW)
    assert store.load().root == {}
    store.set_verdict("07.wav", Verdict.MISMATCH)
    stored = json.loads((tmp_path / "review.json").read_text(encoding="utf-8"))
    assert stored == {"07.wav": {"verdict": "mismatch", "reviewed_at": "2026-12-08T10:00:00Z"}}
    assert ReviewStore(tmp_path / "review.json").load().verdict_for("07.wav") is Verdict.MISMATCH


def test_store_overwrites_and_clears_a_verdict(tmp_path: Path) -> None:
    store = ReviewStore(tmp_path / "review.json", now=lambda: NOW)
    store.set_verdict("07.wav", Verdict.MISMATCH)
    store.set_verdict("07.wav", Verdict.OK)
    assert store.load().verdict_for("07.wav") is Verdict.OK
    store.clear("07.wav")
    store.clear("08.wav")  # unknown name: no error
    assert store.load().root == {}


def test_store_write_is_atomic_and_leaves_no_temp_file(tmp_path: Path) -> None:
    store = ReviewStore(tmp_path / "review.json", now=lambda: NOW)
    store.set_verdict("01.wav", Verdict.OK)
    assert [p.name for p in tmp_path.iterdir()] == ["review.json"]


def test_failed_replace_keeps_the_old_file_and_removes_the_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ReviewStore(tmp_path / "review.json", now=lambda: NOW)
    store.set_verdict("01.wav", Verdict.OK)
    before = (tmp_path / "review.json").read_text(encoding="utf-8")

    def broken_replace(_src: object, _dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("app.adapters.audio.review_store.os.replace", broken_replace)
    with pytest.raises(ReviewStoreError, match="disk full"):
        store.set_verdict("02.wav", Verdict.MISMATCH)
    assert (tmp_path / "review.json").read_text(encoding="utf-8") == before
    assert [p.name for p in tmp_path.iterdir()] == ["review.json"]


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[]",
        '{"07.wav": {"verdict": "maybe", "reviewed_at": "2026-12-08T10:00:00Z"}}',
        '{"07.wav": {"verdict": "ok", "reviewed_at": "yesterday"}}',
        '{"07.wav": {"verdict": "ok", "reviewed_at": "2026-12-08T10:00:00"}}',
        '{"notes.txt": {"verdict": "ok", "reviewed_at": "2026-12-08T10:00:00Z"}}',
    ],
)
def test_corrupt_store_raises_and_is_never_reset(tmp_path: Path, content: str) -> None:
    path = tmp_path / "review.json"
    path.write_text(content, encoding="utf-8")
    store = ReviewStore(path, now=lambda: NOW)
    with pytest.raises(ReviewStoreError, match=r"review\.json"):
        store.load()
    with pytest.raises(ReviewStoreError):
        store.set_verdict("01.wav", Verdict.OK)
    assert path.read_text(encoding="utf-8") == content


# --- confirm and review loops ------------------------------------------------------------------


def scripted(answers: list[str]) -> "ScriptedInput":
    return ScriptedInput(answers)


class ScriptedInput:
    def __init__(self, answers: list[str]) -> None:
        self.answers = list(answers)
        self.prompts = 0

    def __call__(self, _text: str) -> str:
        self.prompts += 1
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)


def test_confirm_plays_once_then_keeps() -> None:
    plays: list[int] = []
    action = confirm_recording(scripted(["k"]), lambda: plays.append(1))
    assert action is ConfirmAction.KEEP
    assert len(plays) == 1


def test_confirm_replays_on_p_and_ignores_unknown_answers() -> None:
    plays: list[int] = []
    prompt = scripted(["p", "huh", "", "p", "r"])
    assert confirm_recording(prompt, lambda: plays.append(1)) is ConfirmAction.REDO
    assert len(plays) == 3


def test_confirm_treats_end_of_input_as_quit() -> None:
    assert confirm_recording(scripted([]), lambda: None) is ConfirmAction.QUIT


def make_clip(folder: Path, name: str, *, correct: bool = True) -> Clip:
    wav = folder / f"{name}.wav"
    correct_wav = folder / f"{name}-correct.wav" if correct else None
    return Clip(name, wav, spec("Ich habe ein Hund.", 2, "ein", "einen"), correct_wav)


def test_review_saves_each_verdict_immediately_and_stops_on_quit(tmp_path: Path) -> None:
    clips = [make_clip(tmp_path, "01"), make_clip(tmp_path, "02")]
    items = build_review_items(clips, ReviewBook())
    store = ReviewStore(tmp_path / "review.json", now=lambda: NOW)
    played: list[Path] = []
    outcome = review_clips(
        items,
        store,
        prompt=scripted(["y", "n", "p", "s", "q"]),
        play=played.append,
        say=lambda _line: None,
    )
    book = store.load()
    assert book.verdict_for("01.wav") is Verdict.OK
    assert book.verdict_for("01-correct.wav") is Verdict.MISMATCH
    assert book.verdict_for("02.wav") is None  # skipped
    assert (outcome.ok, outcome.mismatch, outcome.skipped, outcome.quit_early) == (1, 1, 1, True)
    assert played.count(tmp_path / "02.wav") == 2  # auto-play plus "play again"


def test_review_shows_the_highlighted_sentence_with_a_reminder(tmp_path: Path) -> None:
    items = build_review_items([make_clip(tmp_path, "01")], ReviewBook())
    lines: list[str] = []
    review_clips(
        items,
        ReviewStore(tmp_path / "review.json"),
        prompt=scripted(["q"]),
        play=lambda _p: None,
        say=lines.append,
    )
    text = "\n".join(lines)
    assert "Ich habe »ein« Hund." in text
    assert "mistake" in text


def test_review_end_of_input_quits_without_writing(tmp_path: Path) -> None:
    items = build_review_items([make_clip(tmp_path, "01")], ReviewBook())
    store = ReviewStore(tmp_path / "review.json")
    outcome = review_clips(
        items, store, prompt=scripted([]), play=lambda _p: None, say=lambda _line: None
    )
    assert outcome.quit_early
    assert not store.exists()


# --- keeping a take ----------------------------------------------------------------------------


def tone() -> AudioClip:
    return AudioClip(np.zeros(1600, dtype=np.float32), 16000)


def test_kept_take_is_written_and_marked_ok(tmp_path: Path) -> None:
    store = ReviewStore(tmp_path / "review.json", now=lambda: NOW)
    store.set_verdict("05.wav", Verdict.MISMATCH)
    save_take(store, tmp_path / "05.wav", tone(), verified=True)
    assert read_wav(tmp_path / "05.wav").sample_rate == 16000
    assert store.load().verdict_for("05.wav") is Verdict.OK


def test_unverified_take_drops_the_stale_verdict(tmp_path: Path) -> None:
    store = ReviewStore(tmp_path / "review.json", now=lambda: NOW)
    store.set_verdict("05.wav", Verdict.OK)
    save_take(store, tmp_path / "05.wav", tone(), verified=False)
    assert store.load().verdict_for("05.wav") is None


# --- filtering and item selection --------------------------------------------------------------


def book_of(**verdicts: Verdict) -> ReviewBook:
    book = ReviewBook()
    for key, verdict in verdicts.items():
        book = book.with_verdict(key.replace("_", "-") + ".wav", verdict, NOW)
    return book


def test_default_mode_depends_on_whether_review_json_exists() -> None:
    flags = {"verified_only": False, "include_unreviewed": False}
    assert resolve_mode(**flags, book_exists=True) is ReviewMode.VERIFIED_ONLY
    assert resolve_mode(**flags, book_exists=False) is ReviewMode.EXCLUDE_MISMATCH
    assert (
        resolve_mode(verified_only=False, include_unreviewed=True, book_exists=True)
        is ReviewMode.EXCLUDE_MISMATCH
    )
    assert (
        resolve_mode(verified_only=True, include_unreviewed=False, book_exists=False)
        is ReviewMode.VERIFIED_ONLY
    )
    with pytest.raises(ValueError, match="exclude each other"):
        resolve_mode(verified_only=True, include_unreviewed=True, book_exists=True)


def test_mismatch_clips_are_always_excluded(tmp_path: Path) -> None:
    clips = [make_clip(tmp_path, n) for n in ("01", "02", "03")]
    book = book_of(**{"01": Verdict.OK, "02": Verdict.MISMATCH})
    loose = select_clips(clips, book, ReviewMode.EXCLUDE_MISMATCH)
    assert [c.name for c in loose.clips] == ["01", "03"]
    strict = select_clips(clips, book, ReviewMode.VERIFIED_ONLY, include_correct=False)
    assert [c.name for c in strict.clips] == ["01"]
    assert [(e.file_name, e.reason) for e in strict.excluded] == [
        ("02.wav", "mismatch"),
        ("03.wav", "unreviewed"),
    ]


def test_a_bad_correct_clip_only_drops_the_correct_recording(tmp_path: Path) -> None:
    clips = [make_clip(tmp_path, "01")]
    book = book_of(**{"01": Verdict.OK, "01_correct": Verdict.MISMATCH})
    selection = select_clips(clips, book, ReviewMode.EXCLUDE_MISMATCH)
    assert selection.clips[0].correct_wav is None
    assert [e.file_name for e in selection.excluded] == ["01-correct.wav"]
    ignored = select_clips(clips, book, ReviewMode.EXCLUDE_MISMATCH, include_correct=False)
    assert ignored.clips[0].correct_wav == tmp_path / "01-correct.wav"
    assert ignored.excluded == ()


def test_selection_description_names_the_mode_counts_and_exclusions(tmp_path: Path) -> None:
    clips = [make_clip(tmp_path, "01"), make_clip(tmp_path, "02")]
    selection = select_clips(clips, book_of(**{"01": Verdict.MISMATCH}), ReviewMode.VERIFIED_ONLY)
    lines = describe_selection(ReviewMode.VERIFIED_ONLY, len(clips), selection)
    assert "verified-only" in lines[0]
    assert lines[1] == "Clips used: 0 of 2"
    assert "01.wav (mismatch)" in lines[2]


def test_review_items_respect_only_unreviewed_and_start(tmp_path: Path) -> None:
    clips = [make_clip(tmp_path, n) for n in ("01", "02", "03")]
    book = book_of(**{"02": Verdict.OK})
    everything = build_review_items(clips, book)
    assert [i.file_name for i in everything][:3] == ["01.wav", "01-correct.wav", "02.wav"]
    mistakes = build_review_items(clips, book, kinds="mistakes")
    assert [i.file_name for i in mistakes] == ["01.wav", "02.wav", "03.wav"]
    correct = build_review_items(clips, book, kinds="correct", start="02")
    assert [i.file_name for i in correct] == ["02-correct.wav", "03-correct.wav"]
    todo = build_review_items(clips, book, kinds="mistakes", unreviewed_only=True)
    assert [i.file_name for i in todo] == ["01.wav", "03.wav"]


def test_review_items_mark_the_right_word_per_kind(tmp_path: Path) -> None:
    mistake, correct = build_review_items([make_clip(tmp_path, "01")], ReviewBook())
    assert "»ein«" in mistake.sentence
    assert "»einen«" in correct.sentence
    assert "correct" in correct.reminder


def test_correct_item_is_skipped_when_not_recorded(tmp_path: Path) -> None:
    items = build_review_items([make_clip(tmp_path, "01", correct=False)], ReviewBook())
    assert [i.file_name for i in items] == ["01.wav"]
