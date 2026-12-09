"""Render the block catalog for the lesson-generating AI: ``content/BLOCKS.md`` (guide, size rules,
one section per block with props table and example) and the JSON Schema of a lesson bundle.

Pure: returns text. ``scripts/blocks_catalog.py`` writes the files, and a test fails when they
are stale, so the documents always match the models.
"""

import inspect
import json
from typing import Any

from app.domain import content_validation as rules
from app.domain.blocks import BLOCK_CATALOG, BlockModel, block_type_name
from app.domain.content import LessonBundle

_ExampleJson = dict[str, Any]
_Schema = dict[str, Any]

GUIDE = """\
## How to compose a lesson

A lesson is a JSON file `content/lessons/<lesson_id>.json`: `{"lesson": {...}, "exercises": [...]}`
(see `content/lessons/README.md`). A **slide** is an explanation plus examples plus blocks:
`title`, `explanation_en`, `examples` (German sentence, English, highlighted words), optionally
`say_it` (a sentence the learner repeats), `blocks` (the interactive parts listed below) and
`narration` (the spoken script, see "Narration").
Exercises may carry `blocks` too, for example a `picture_scene` for `describe_picture` or a
`dialogue` for listening.

Pick blocks by what the slide teaches:

- Corrections and rules in action: `transform` (old form turns into the new one) and
  `contrast_pair` (the typical mistake next to the right sentence; use the skill item's common
  errors).
- Verb position and sentence building: `word_order` (verb in position 2, prefix or second verb at
  the end, time-manner-place) and `separable_verb`.
- Verbs: `conjugation_table`, with the irregular forms in `highlight`.
- Articles and cases: `article_table`, with `highlight_changes_from` to show what changed.
- Nouns: `noun_card` for one noun, `vocab_grid` for a themed set; give both a `picture`.
- Context: `dialogue` shows the language in a real situation. Every lesson has at least one.
- Time: `clock`.
- One thing not to miss: `callout`, used sparingly.

A slide usually has one to three blocks; do not stack all of them on one slide. German in the
blocks follows the same rules as everywhere: correct, at the lesson's level, nouns with their
article.

## Pictures

`picture` fields (and dialogue `avatar`) take a picture id from `content/pictures/manifest.json`:
the snake_case name of a Fluent Emoji ("Red apple" is `red_apple`, "Dog" is `dog`). Look an id up
with `grep -o '"[a-z0-9_]*dog[a-z0-9_]*"' content/pictures/manifest.json`. An id that is not in the
manifest is a validation error. `make pictures` downloads the SVGs the content uses into
`frontend/public/pictures/`.
"""

NARRATION_EXAMPLE: _ExampleJson = {
    "title": "The object takes a different article",
    "explanation_en": "The man does the seeing, the dog is seen.",
    "examples": [
        {"de": "Der Mann sieht den Hund.", "en": "The man sees the dog.", "highlight": ["den"]},
        {"de": "Ich kaufe einen Kuchen.", "en": "I buy a cake.", "highlight": ["einen"]},
    ],
    "blocks": [
        {
            "type": "transform",
            "before": "Der Hund ist groß.",
            "after": "Ich sehe den Hund.",
            "label_en": "subject becomes object",
        }
    ],
    "narration": {
        "steps": [
            {
                "say": "Look at this sentence.",
                "cue": {"target": "example", "index": 0},
            },
            {
                "say": "{de:Der Mann sieht den Hund.}",
                "cue": {"target": "example", "index": 0},
            },
            {
                "say": (
                    "The man is doing the seeing, so he is the subject. The dog is the one "
                    "being seen. That's the object."
                ),
                "cue": {"target": "block", "index": 0},
            },
            {
                "say": (
                    "With a masculine noun, the article changes when it is the object. "
                    "Listen. {de:Der Hund. Den Hund.}"
                ),
            },
            {
                "say": "Here's another one. {de:Ich kaufe einen Kuchen.}",
                "cue": {"target": "example", "index": 1},
            },
        ],
        "checks": [
            {
                "question": "How do you say: I see the dog?",
                "expected": ["Ich sehe den Hund."],
                "hint_en": "The dog is the object.",
            }
        ],
    },
}

_NARRATION_FIELDS = """\
`narration` is an object on the slide. Every slide must have one (an error otherwise).

- `steps` (1 or more): played in order. Each step has `say` (speech markup, see below) and
  optionally `cue`, what the slide highlights while that step plays.
- `cue` is `{"target": ..., "index": ...}`. `target` is one of `title`, `explanation`, `example`,
  `say_it`, `block`. `index` (counting from 0) is required for `example` and `block` and not
  allowed for the others. `example` points at `examples[index]`, `block` at `blocks[index]`,
  `say_it` needs the slide to have `say_it`. An index past the end is an error.
- `checks` (1 or 2): quick-check questions played after the steps. Each has `question` (speech
  markup, spoken to the learner), `expected` (1 or more accepted German answers, plain text with
  no markup; the learner may say or type one) and optionally `hint_en` (plain English).
"""

_NARRATION_STYLE = """\
Style, in short: a friendly English teacher explains and a German native voice speaks the German.

- English is the default. German goes inside `{de:...}`.
- The two voices hand over only between sentences. A `{de:...}` segment is one or more whole
  sentences or phrases that end with `.`, `!` or `?`. What comes before it is nothing or an
  English sentence ending in `.`, `!`, `?` or `:`. What comes after it is nothing or a new English
  sentence that starts with a capital letter or digit.
- Never put a German word inside an English sentence. Refer to a German word in English indirectly
  ("this article", "the masculine form", "the ending"), or let the German voice say it in its own
  sentence.
- The German voice reads every example on the slide aloud, with a `cue` to that example. Quote the
  example exactly as in `examples[].de`.
- Use `cue` to point at blocks (`{"target": "block", "index": 0}`) while you talk about them.
- Keep it short and spoken: at most 8 steps and about 150 English words per slide. Contractions
  are fine. Do not use markdown, brackets, lists, emoji or IPA, and do not read symbols aloud.
  Do not leave 3 or more steps in a row with no German and no cue.
- Quick checks ask for a short German answer the learner can say or type. `expected` lists every
  natural correct variant (for example with and without a pronoun).

Good and bad:

- Bad: `Hund is masculine, so {de:der} becomes {de:den}.` (German word inside an English
  sentence). Good: `Listen. {de:Der Hund. Den Hund.}`
- Bad: `Say {de:Guten Morgen} to a friend.` (no end punctuation, English continues after it).
  Good: `Say this to a friend. {de:Guten Morgen!}`
- Bad: `{de:Ich sehe den Hund.} means I see the dog.` (the English after it starts lowercase).
  Good: `{de:Ich sehe den Hund.} That means: I see the dog.`
- Bad: `Check the table (columns 1-3) -> only one form changes!` (brackets and symbols).
  Good: `Look at the table. Only one form changes.`
- Bad: a check with `"expected": ["{de:Ich sehe den Hund.}"]` (markup in an answer).
  Good: `"expected": ["Ich sehe den Hund."]`
- Bad: an example on the slide that no `{de:...}` segment reads. Good: a step that says it in
  `{de:...}` with a cue to that example.
"""


def _narration_section() -> str:
    example = json.dumps(NARRATION_EXAMPLE, indent=2, ensure_ascii=False)
    return "\n".join(
        [
            "## Narration",
            "",
            _NARRATION_FIELDS,
            "Speech markup: English by default, German inside `{de:...}`. It is spoken aloud.",
            "",
            _NARRATION_STYLE,
            "A complete slide (its examples are read aloud, one block is pointed at, one quick "
            "check follows):",
            "",
            "```json",
            example,
            "```",
            "",
        ]
    )


_JSON_TYPES = {
    "string": "text",
    "integer": "integer",
    "number": "number",
    "boolean": "true/false",
}


def _ref_name(schema: _Schema) -> str:
    return str(schema["$ref"]).rsplit("/", 1)[-1]


def _type_text(schema: _Schema) -> str:
    """A short human type for a JSON Schema fragment."""
    if "$ref" in schema:
        return f"`{_ref_name(schema)}`"
    if "anyOf" in schema:
        return " or ".join(_type_text(part) for part in schema["anyOf"])
    if "const" in schema:
        return f'"{schema["const"]}"'
    if "enum" in schema:
        return " / ".join(f'"{value}"' for value in schema["enum"])
    kind = schema.get("type")
    if kind == "array":
        return f"list of {_type_text(schema.get('items', {}))}"
    if kind == "null":
        return "null"
    return _JSON_TYPES.get(str(kind), str(kind))


def _constraints(schema: _Schema) -> list[str]:
    options = schema.get("anyOf")
    if options:
        found: list[str] = []
        for part in options:
            found.extend(_constraints(part))
        return found
    out: list[str] = []
    if schema.get("minLength", 0) > 1:
        out.append(f"at least {schema['minLength']} character(s)")
    if "pattern" in schema:
        out.append(f"pattern `{schema['pattern']}`")
    if "minItems" in schema:
        out.append(f"at least {schema['minItems']} item(s)")
    if "maxItems" in schema:
        out.append(f"at most {schema['maxItems']} item(s)")
    return out


def _markdown(text: str) -> str:
    """Docstrings use reStructuredText double backticks; Markdown wants single ones."""
    return text.replace("``", "`")


def _cell(text: str) -> str:
    return _markdown(text).replace("|", "\\|").replace("\n", " ")


def _props_table(schema: _Schema) -> str:
    required = set(schema.get("required", ()))
    rows = ["| Prop | Type | Required | Constraints and meaning |", "| --- | --- | --- | --- |"]
    for name, prop in schema["properties"].items():
        notes = _constraints(prop)
        if "default" in prop:
            notes.append(f"default {json.dumps(prop['default'], ensure_ascii=False)}")
        if description := prop.get("description"):
            notes.append(description)
        needed = "no"
        if name in required:
            needed = "yes (may be null)" if _nullable(prop) else "yes"
        rows.append(
            f"| `{name}` | {_cell(_type_text(prop))} | {needed} | {_cell('; '.join(notes))} |"
        )
    return "\n".join(rows)


def _nullable(prop: _Schema) -> bool:
    return any(part.get("type") == "null" for part in prop.get("anyOf", ()))


def _nested_refs(schema: _Schema) -> list[str]:
    """Names of the nested model definitions a schema's properties refer to, in order."""
    names: list[str] = []

    def walk(node: Any) -> None:  # JSON Schema fragment
        if isinstance(node, dict):
            if "$ref" in node and (name := _ref_name(node)) not in names:
                names.append(name)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema["properties"])
    return names


def _block_section(model: type[BlockModel], example: _ExampleJson) -> str:
    schema = model.model_json_schema()
    parts = [
        f"### `{block_type_name(model)}`",
        _markdown(inspect.cleandoc(model.__doc__ or "")),
        _props_table(schema),
    ]
    defs = schema.get("$defs", {})
    queue = _nested_refs(schema)
    seen: set[str] = set()
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        parts.append(f"`{name}` has these props:\n\n{_props_table(defs[name])}")
        queue.extend(_nested_refs(defs[name]))
    parts.append(
        "Example:\n\n```json\n" + json.dumps(example, indent=2, ensure_ascii=False) + "\n```"
    )
    return "\n\n".join(parts)


def _size_rules() -> str:
    modes = " and ".join(f"`{mode}`" for mode in rules.REQUIRED_EXERCISE_MODES)
    return f"""\
## Lesson size rules (errors, enforced by `make content-check`)

- At least {rules.MIN_SLIDES_PER_LESSON} slides.
- At least {rules.MIN_VOCAB_PER_LESSON} vocab items in `lesson.vocab`.
- At least {rules.MIN_EXERCISES_PER_LESSON} exercises.
- At least {rules.MIN_DIALOGUES_PER_LESSON} `dialogue` block in the slides.
- At least {rules.MIN_LISTEN_EXERCISES_PER_LESSON} exercises with mode `listen`.
- At least {rules.MIN_EXERCISE_TYPES_PER_LESSON} distinct exercise types, and exercises in both
  modes {modes}.
- Every picture id (vocab, blocks in slides and exercises) is in the picture manifest.

Exercise rules: `multiple_choice` needs at least 2 distinct `choices` and every `expected` answer
is one of them; a `listen` exercise needs `audio_de` (the text the app speaks) or a `dialogue`
block; `dictation` has mode `listen`, `audio_de`, and `expected` is exactly `[audio_de]`.
"""


def render_blocks_markdown() -> str:
    """The text of ``content/BLOCKS.md``."""
    sections = [_block_section(model, example) for model, example in BLOCK_CATALOG]
    header = (
        "# Lesson blocks\n\n"
        "<!-- Generated by `make blocks-catalog` from backend/app/domain/blocks.py. "
        "Do not edit by hand. -->\n\n"
        "A block is a named interactive element that a slide or exercise lists in its `blocks` "
        'array as `{"type": "<name>", ...props}`. The React components arrive in Phase 5; '
        "until then the props are validated by `make content-check`. The full machine-readable "
        "schema is `content/schema/lesson-bundle.schema.json`.\n"
    )
    return (
        "\n".join(
            [
                header,
                _size_rules(),
                GUIDE,
                _narration_section(),
                "## Blocks\n",
                "\n\n".join(sections),
            ]
        ).rstrip()
        + "\n"
    )


def render_lesson_schema() -> str:
    """The text of ``content/schema/lesson-bundle.schema.json`` (input shape of a lesson file)."""
    schema = LessonBundle.model_json_schema()
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
