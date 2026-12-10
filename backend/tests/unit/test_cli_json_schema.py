import json
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.adapters.llm.json_schema import cli_json_schema
from app.domain.conductor import TutorTurnReply


class _Show(BaseModel):
    type: Literal["show"]
    block: int


class _End(BaseModel):
    type: Literal["end"]


class _Reply(BaseModel):
    say: str
    actions: list[Annotated[_Show | _End, Field(discriminator="type")]]


class _FieldNamedDiscriminator(BaseModel):
    discriminator: str


def test_tagged_union_schema_has_no_discriminator_keyword() -> None:
    assert "discriminator" in json.dumps(_Reply.model_json_schema())

    schema = json.loads(cli_json_schema(_Reply))

    assert "discriminator" not in json.dumps(schema)
    union = schema["properties"]["actions"]["items"]
    assert [ref["$ref"] for ref in union["oneOf"]] == ["#/$defs/_Show", "#/$defs/_End"]


def test_field_called_discriminator_is_kept() -> None:
    schema = json.loads(cli_json_schema(_FieldNamedDiscriminator))

    assert schema["properties"]["discriminator"] == {"title": "Discriminator", "type": "string"}
    assert schema["required"] == ["discriminator"]


def test_live_tutor_reply_schema_is_accepted_shape() -> None:
    schema = cli_json_schema(TutorTurnReply)

    assert "discriminator" not in schema
    assert json.loads(schema)["type"] == "object"


def test_schema_text_is_compact() -> None:
    assert ", " not in cli_json_schema(_Show)
    assert ": " not in cli_json_schema(_Show)
