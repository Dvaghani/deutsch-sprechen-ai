import json
from pathlib import Path

from app.adapters.audio.clips import correct_wav_path, discover

SPEC = {"text": "Ich habe ein Hund.", "mistakes": [{"index": 2, "wrong": "ein", "right": "einen"}]}


def write_clip(folder: Path, name: str, *, wav: bool = True, correct: bool = False) -> None:
    (folder / f"{name}.json").write_text(json.dumps(SPEC), encoding="utf-8")
    if wav:
        (folder / f"{name}.wav").write_bytes(b"")
    if correct:
        correct_wav_path(folder, name).write_bytes(b"")


def test_correct_wav_is_not_a_mistake_clip_and_raises_no_problem(tmp_path: Path) -> None:
    write_clip(tmp_path, "01", correct=True)
    (tmp_path / "99-correct.wav").write_bytes(b"")
    clips, problems = discover(tmp_path)
    assert [clip.name for clip in clips] == ["01"]
    assert problems == []


def test_clip_carries_its_correct_wav_only_when_recorded(tmp_path: Path) -> None:
    write_clip(tmp_path, "01", correct=True)
    write_clip(tmp_path, "02")
    clips, _ = discover(tmp_path)
    assert clips[0].correct_wav == tmp_path / "01-correct.wav"
    assert clips[1].correct_wav is None


def test_json_without_recording_is_reported_and_skipped(tmp_path: Path) -> None:
    write_clip(tmp_path, "01", wav=False)
    clips, problems = discover(tmp_path)
    assert clips == []
    assert "not recorded yet" in problems[0]


def test_review_json_is_not_mistaken_for_a_sentence_file(tmp_path: Path) -> None:
    write_clip(tmp_path, "01")
    (tmp_path / "review.json").write_text("{}", encoding="utf-8")
    clips, problems = discover(tmp_path)
    assert [clip.name for clip in clips] == ["01"]
    assert problems == []
