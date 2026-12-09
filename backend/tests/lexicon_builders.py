"""Small valid lexicon objects for tests."""

from collections.abc import Iterable
from typing import Any

from app.domain.lexicon import FormLink, Lexicon, LexiconEntry, lemma_id_for


def noun_entry(
    lemma: str = "Hund", gender: str | None = "m", plural: str | None = "Hunde", **overrides: Any
) -> LexiconEntry:
    data: dict[str, Any] = {
        "lemma_id": lemma_id_for(lemma, "noun"),
        "lemma": lemma,
        "pos": "noun",
        "gender": gender,
        "plural": plural,
        "en": ["dog"],
    }
    data.update(overrides)
    return LexiconEntry.model_validate(data)


def verb_entry(
    lemma: str = "gehen",
    auxiliary: str | None = "sein",
    participle: str | None = "gegangen",
    **overrides: Any,
) -> LexiconEntry:
    data: dict[str, Any] = {
        "lemma_id": lemma_id_for(lemma, "verb"),
        "lemma": lemma,
        "pos": "verb",
        "perfect_auxiliary": auxiliary,
        "participle": participle,
        "en": ["to go"],
    }
    data.update(overrides)
    return LexiconEntry.model_validate(data)


def word_entry(lemma: str, pos: str = "adverb", **overrides: Any) -> LexiconEntry:
    data: dict[str, Any] = {
        "lemma_id": lemma_id_for(lemma, pos),  # type: ignore[arg-type]
        "lemma": lemma,
        "pos": pos,
        "en": ["meaning"],
    }
    data.update(overrides)
    return LexiconEntry.model_validate(data)


def lexicon_of(
    entries: Iterable[LexiconEntry], forms: dict[str, list[str]] | None = None
) -> Lexicon:
    """A lexicon with ``entries``; ``forms`` maps a form to lemma_ids (default: each entry's lemma
    in lower case leads to it)."""
    listed = list(entries)
    by_id = {e.lemma_id: e for e in listed}
    links = forms if forms is not None else {e.lemma.casefold(): [e.lemma_id] for e in listed}
    return Lexicon(by_id, {f: tuple(FormLink(lemma_id=i) for i in ids) for f, ids in links.items()})
