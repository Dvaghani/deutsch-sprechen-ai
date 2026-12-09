"""The learner dictionary's data model: lemma entries and the surface forms that lead to them.

``content/lexicon/entries.json`` maps a ``lemma_id`` to a ``LexiconEntry`` (what a dictionary
shows for the base form). ``content/lexicon/forms.json`` maps a surface form (the key the UI
looks up: ``tokenize`` of the clicked word, so lower-cased, NFC, and ``ß`` folded to ``ss``) to
the lemmas it can belong to, each with a note describing the form ("du-form of haben (present)").
A form may lead to several lemmas ("sie": she, they, you formal). Pure logic, no I/O; reading
and writing the files is ``adapters.content.lexicon_files``.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.domain.base import DomainModel, Text
from app.domain.text import tokenize

Pos = Literal[
    "noun",
    "verb",
    "adjective",
    "adverb",
    "pronoun",
    "article",
    "preposition",
    "conjunction",
    "numeral",
    "interjection",
    "particle",
    "proper_noun",
    "phrase",
]
NounGender = Literal["m", "f", "n", "pl_only"]
Auxiliary = Literal["haben", "sein"]

# The suffix of a lemma_id per part of speech: "Hund_n", "haben_v", "schnell_adj".
POS_SUFFIX: dict[Pos, str] = {
    "noun": "n",
    "verb": "v",
    "adjective": "adj",
    "adverb": "adv",
    "pronoun": "pron",
    "article": "art",
    "preposition": "prep",
    "conjunction": "conj",
    "numeral": "num",
    "interjection": "intj",
    "particle": "part",
    "proper_noun": "prop",
    "phrase": "phr",
}
GENDER_ARTICLE: dict[NounGender, str] = {"m": "der", "f": "die", "n": "das", "pl_only": "die"}
MAX_GLOSSES = 3

_NOUN_POS: tuple[Pos, ...] = ("noun", "proper_noun")


def lemma_id_for(lemma: str, pos: Pos, homograph: int | None = None) -> str:
    """The id of a lemma: ``<lemma with spaces as hyphens>_<pos suffix>[<homograph number>]``."""
    suffix = POS_SUFFIX[pos] + (str(homograph) if homograph else "")
    return f"{lemma.replace(' ', '-')}_{suffix}"


def is_lemma_id_for(lemma_id: str, lemma: str, pos: Pos) -> bool:
    """True when ``lemma_id`` is ``lemma_id_for(lemma, pos)`` with an optional homograph number
    (``Bank_n``, ``Bank_n2``)."""
    base = lemma_id_for(lemma, pos)
    return re.fullmatch(re.escape(base) + r"\d*", lemma_id) is not None


class LexiconEntry(DomainModel):
    """One lemma, as a dictionary would show it.

    Nouns need ``gender`` and carry ``plural`` (the full plural noun, null when it has none or is
    plural-only); proper nouns may carry a gender where an article is normal (die Schweiz).
    Verbs need ``perfect_auxiliary`` and ``participle`` and may carry ``separable_prefix``.
    """

    lemma_id: Text
    lemma: Text
    pos: Pos
    gender: NounGender | None = None
    plural: Text | None = None
    genitive: Text | None = None
    separable_prefix: Text | None = None
    perfect_auxiliary: Auxiliary | None = None
    participle: Text | None = None
    irregular: bool = False
    en: Annotated[tuple[Text, ...], Field(min_length=1, max_length=MAX_GLOSSES)]
    note_en: Text | None = None

    @model_validator(mode="after")
    def _fields_fit_the_part_of_speech(self) -> Self:
        if not is_lemma_id_for(self.lemma_id, self.lemma, self.pos):
            raise ValueError(
                f"lemma_id {self.lemma_id!r} must be {lemma_id_for(self.lemma, self.pos)!r} "
                "(optionally followed by a homograph number)"
            )
        self._check_noun_fields()
        self._check_verb_fields()
        return self

    def _check_noun_fields(self) -> None:
        is_noun = self.pos in _NOUN_POS
        if self.pos == "noun" and self.gender is None:
            raise ValueError("a noun needs a gender (m, f, n or pl_only)")
        if self.pos == "noun" and not self.lemma[0].isupper():
            raise ValueError(f"noun {self.lemma!r} must start with a capital letter")
        if not is_noun and self.gender is not None:
            raise ValueError("gender is only for nouns and proper nouns")
        if not is_noun and (self.plural is not None or self.genitive is not None):
            raise ValueError("plural and genitive are only for nouns and proper nouns")
        if self.gender == "pl_only" and self.plural is not None:
            raise ValueError("a plural-only noun has no separate plural (leave plural out)")

    def _check_verb_fields(self) -> None:
        if self.pos == "verb":
            if self.perfect_auxiliary is None or self.participle is None:
                raise ValueError("a verb needs perfect_auxiliary and participle")
            return
        if (
            self.perfect_auxiliary is not None
            or self.participle is not None
            or self.separable_prefix is not None
            or self.irregular
        ):
            raise ValueError(
                "perfect_auxiliary, participle, separable_prefix and irregular are verb-only"
            )


class FormLink(DomainModel):
    """One lemma a surface form can belong to. ``note_en`` describes the form ("accusative
    masculine of der"); null for the plain base form."""

    lemma_id: Text
    note_en: Text | None = None


@dataclass(frozen=True)
class Lexicon:
    """Both files, parsed: entries by ``lemma_id`` and links by surface form."""

    entries: Mapping[str, LexiconEntry]
    forms: Mapping[str, tuple[FormLink, ...]]


def is_form_key(form: str) -> bool:
    """True when ``form`` is exactly what ``tokenize`` produces for one word."""
    return tokenize(form) == (form,)


def _sort_key(key: str) -> tuple[str, str]:
    return (key.casefold(), key)


def dumps_entries(entries: Mapping[str, LexiconEntry]) -> str:
    """Canonical ``entries.json`` text: sorted by lemma_id, one indented block per entry, nulls
    and defaults left out."""
    body = {
        key: entries[key].model_dump(mode="json", exclude_none=True, exclude_defaults=True)
        for key in sorted(entries, key=_sort_key)
    }
    return json.dumps(body, ensure_ascii=False, indent=2) + "\n"


def dumps_forms(forms: Mapping[str, tuple[FormLink, ...]]) -> str:
    """Canonical ``forms.json`` text: sorted by form, one line per form (links sorted by
    lemma_id then note), 2-space indent for the object."""
    lines: list[str] = []
    for form in sorted(forms, key=_sort_key):
        links = sorted(forms[form], key=lambda link: (link.lemma_id, link.note_en or ""))
        dumped = [link.model_dump(mode="json", exclude_none=True) for link in links]
        lines.append(f"  {json.dumps(form, ensure_ascii=False)}: {_compact(dumped)}")
    return "{\n" + ",\n".join(lines) + "\n}\n" if lines else "{}\n"


def _compact(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)
