import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.stt_eval import ClipSpec, Outcome, classify_mistakes, count_outcomes

REPO_ROOT = Path(__file__).resolve().parents[3]


def spec(text: str = "Ich habe ein Hund zu Hause.", index: int = 2) -> ClipSpec:
    return ClipSpec.model_validate(
        {"text": text, "mistakes": [{"index": index, "wrong": "ein", "right": "einen"}]}
    )


def test_valid_spec_exposes_normalised_reference_words() -> None:
    assert spec().reference_words == ["ich", "habe", "ein", "hund", "zu", "hause"]


def test_index_must_point_at_the_wrong_word() -> None:
    with pytest.raises(ValidationError, match="'habe'"):
        spec(index=1)


def test_index_outside_the_text_is_rejected() -> None:
    with pytest.raises(ValidationError, match="outside"):
        spec(index=40)


def test_unknown_fields_and_missing_mistakes_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ClipSpec.model_validate({"text": "Ich bin da", "mistakes": []})
    with pytest.raises(ValidationError):
        ClipSpec.model_validate({"text": "Ich bin da", "mistakes": [], "extra": 1})


def test_invalid_json_text_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ClipSpec.model_validate_json("{not json")


def test_wrong_form_kept_is_survived() -> None:
    (result,) = classify_mistakes(spec(), "Ich habe ein Hund zu Hause.")
    assert result.outcome is Outcome.SURVIVED


def test_right_form_heard_is_corrected() -> None:
    (result,) = classify_mistakes(spec(), "Ich habe einen Hund zu Hause.")
    assert result.outcome is Outcome.CORRECTED
    assert result.heard == "einen"


def test_something_else_is_other() -> None:
    (result,) = classify_mistakes(spec(), "Ich habe eine Hund zu Hause.")
    assert result.outcome is Outcome.OTHER
    assert result.heard == "eine"


def test_deleted_word_is_other() -> None:
    (result,) = classify_mistakes(spec(), "Ich habe Hund zu Hause.")
    assert result.outcome is Outcome.OTHER
    assert result.heard is None


def test_empty_transcript_is_other() -> None:
    (result,) = classify_mistakes(spec(), "")
    assert result.outcome is Outcome.OTHER


def test_punctuation_and_case_do_not_matter() -> None:
    (result,) = classify_mistakes(spec(), "ich habe, EIN hund zu hause")
    assert result.outcome is Outcome.SURVIVED


def test_count_outcomes() -> None:
    results = classify_mistakes(spec(), "Ich habe einen Hund zu Hause.")
    assert count_outcomes(results)[Outcome.CORRECTED] == 1


def test_committed_eval_clips_are_valid() -> None:
    paths = sorted((REPO_ROOT / "eval" / "stt_errors").glob("[0-9][0-9].json"))
    assert len(paths) == 30
    for path in paths:
        parsed = ClipSpec.model_validate(json.loads(path.read_text(encoding="utf-8")))
        assert len(parsed.mistakes) == 1
