import json
from typing import Any, Literal

import pytest
from pydantic import BaseModel, Field

from app.adapters.llm.groq_schema import groq_strict_schema
from app.domain.conductor import TutorTurnReply
from app.domain.latency_probe import NounFacts
from app.domain.mistake_engine import MistakeCheckReply
from app.domain.tutor import TutorReply
from app.services.live_session import SessionSummaryDraft, TutorRewriteReply

APP_RESPONSE_MODELS: list[type[BaseModel]] = [
    NounFacts,
    TutorReply,
    TutorRewriteReply,
    SessionSummaryDraft,
    MistakeCheckReply,
    TutorTurnReply,
]
FORBIDDEN = ("oneOf", "discriminator", "const", '"default"')


def converted(model: type[BaseModel]) -> dict[str, Any]:
    """The converted schema as plain dicts (a JSON round trip, so tests can index freely)."""
    result: dict[str, Any] = json.loads(json.dumps(groq_strict_schema(model)))
    return result


class Tag(BaseModel):
    kind: Literal["a"] = "a"


class Other(BaseModel):
    kind: Literal["b"] = "b"
    note: str | None = None


class Holder(BaseModel):
    """Docstring that must not reach the model."""

    items: tuple[Tag | Other, ...] = ()
    title: str = "x"  # a property called "title" is a property, not a keyword


def test_every_object_is_closed_and_lists_all_properties_as_required() -> None:
    schema = converted(Holder)
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["items", "title"]
    assert "title" in schema["properties"]
    other = schema["$defs"]["Other"]
    assert other["required"] == ["kind", "note"]
    assert other["additionalProperties"] is False


def test_union_tags_and_unsupported_keywords_are_rewritten() -> None:
    text = json.dumps(groq_strict_schema(Holder))
    assert '"enum": ["a"]' in text
    assert '"anyOf"' in text
    assert "Docstring" not in text
    for keyword in ("oneOf", "discriminator", "const", '"default"'):
        assert keyword not in text


@pytest.mark.parametrize("model", APP_RESPONSE_MODELS, ids=lambda m: m.__name__)
def test_real_response_models_have_no_unsupported_keywords(model: type[BaseModel]) -> None:
    text = json.dumps(groq_strict_schema(model))
    for keyword in FORBIDDEN:
        assert keyword not in text, keyword


def test_converted_schema_keeps_constraints_so_pydantic_rules_still_guide_the_model() -> None:
    wins = converted(SessionSummaryDraft)["properties"]["wins"]
    assert (wins["minItems"], wins["maxItems"]) == (1, 3)


def test_defaulted_fields_written_out_by_the_model_validate_into_the_same_model() -> None:
    reply = TutorTurnReply.model_validate_json(
        '{"say": "Hallo", "actions": [{"type": "request_advance", "reason": null}, '
        '{"type": "end_session"}]}'
    )
    assert len(reply.actions) == 2
    assert MistakeCheckReply.model_validate_json(
        '{"is_correct": true, "off_topic": false, "answered_in_english": false, '
        '"needs_help": false, "errors": []}'
    ).is_correct


class Plain(BaseModel):
    value: int = Field(default=1, ge=0)


def test_input_model_is_not_changed() -> None:
    before = Plain.model_json_schema()
    groq_strict_schema(Plain)
    assert Plain.model_json_schema() == before
