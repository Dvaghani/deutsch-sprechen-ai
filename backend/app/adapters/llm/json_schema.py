"""JSON Schema text for the CLI backends' ``--json-schema`` flag.

Pydantic emits the OpenAPI ``discriminator`` keyword for tagged unions. The ``claude`` CLI checks
schemas in strict mode and rejects unknown keywords, so it is removed here. Nothing is lost:
``oneOf`` with a ``const`` tag still constrains the answer, and pydantic validates every reply.
"""

import json

from pydantic import BaseModel

DISCRIMINATOR_KEY = "discriminator"
DISCRIMINATOR_MARKER = "propertyName"  # an OpenAPI discriminator object always has this key

type JsonValue = dict[str, JsonValue] | list[JsonValue] | str | int | float | bool | None


def cli_json_schema(response_model: type[BaseModel]) -> str:
    """Compact JSON Schema of ``response_model`` without OpenAPI-only keywords."""
    schema = _strip_discriminators(response_model.model_json_schema())
    return json.dumps(schema, separators=(",", ":"))


def _strip_discriminators(node: JsonValue) -> JsonValue:
    if isinstance(node, list):
        return [_strip_discriminators(item) for item in node]
    if not isinstance(node, dict):
        return node
    return {
        key: _strip_discriminators(value)
        for key, value in node.items()
        if not _is_discriminator(key, value)
    }


def _is_discriminator(key: str, value: JsonValue) -> bool:
    # A field that happens to be called "discriminator" is a schema without "propertyName".
    return key == DISCRIMINATOR_KEY and isinstance(value, dict) and DISCRIMINATOR_MARKER in value
