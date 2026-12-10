"""Strict JSON Schema for Groq's constrained decoding (``response_format`` with ``strict: true``).

Pydantic emits schemas that the strict mode refuses: ``oneOf`` and the OpenAPI ``discriminator``
keyword for tagged unions, ``const`` tags, ``default`` values, and objects whose properties are
optional. The converter rewrites those into the subset strict mode accepts:

- every object is closed (``additionalProperties: false``) and lists all its properties as
  required, so a field with a default is simply always written out;
- ``oneOf`` becomes ``anyOf``, ``const`` becomes a one-value ``enum``;
- ``title``, ``description``, ``default`` and the OpenAPI ``discriminator`` are dropped.

Nothing is lost for correctness: every reply is validated against the pydantic model afterwards.
"""

from pydantic import BaseModel

from app.adapters.llm.json_schema import DISCRIMINATOR_MARKER, JsonValue

# Keywords that carry no constraint (labels, docs, defaults) or that strict mode does not know.
DROPPED_KEYWORDS = frozenset({"title", "description", "default", "discriminator", "examples"})
# Keys whose value maps arbitrary names to schemas; the names must not be treated as keywords.
SCHEMA_MAP_KEYWORDS = frozenset({"properties", "$defs"})


def groq_strict_schema(response_model: type[BaseModel]) -> dict[str, JsonValue]:
    """Strict-mode JSON Schema of ``response_model``."""
    converted = _convert(response_model.model_json_schema())
    assert isinstance(converted, dict)  # a model's schema is always an object  # noqa: S101
    return converted


def _convert(node: JsonValue) -> JsonValue:
    if isinstance(node, list):
        return [_convert(item) for item in node]
    if not isinstance(node, dict):
        return node
    out: dict[str, JsonValue] = {}
    for key, value in node.items():
        if key in SCHEMA_MAP_KEYWORDS and isinstance(value, dict):
            out[key] = {name: _convert(sub) for name, sub in value.items()}
        elif key == "const":
            out["enum"] = [value]
        elif key == "oneOf":
            out["anyOf"] = _convert(value)
        elif key in DROPPED_KEYWORDS and not _is_foreign_discriminator(key, value):
            continue
        else:
            out[key] = _convert(value)
    properties = out.get("properties")
    if isinstance(properties, dict):
        out["additionalProperties"] = False
        out["required"] = list(properties)
    return out


def _is_foreign_discriminator(key: str, value: JsonValue) -> bool:
    # A "discriminator" that is not an OpenAPI object is left alone (it is not our keyword).
    return key == "discriminator" and not (
        isinstance(value, dict) and DISCRIMINATOR_MARKER in value
    )
