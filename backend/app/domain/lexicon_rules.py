"""Lexicon validation rules. Pure: works on the parsed lexicon and content, does no I/O.

Returns ``LexiconProblem`` values; ``content_validation`` turns them into content issues.

Rules: every form link points to an existing entry (error); every entry is used by a form
(warning); every German word of the content has a form link, except words only used in
deliberate mistakes and numbers written as digits (error, behind ``require_coverage``); noun
gender and plural agree with the vocab lists and noun cards (error); the perfect auxiliary
agrees with "gehen, ist gegangen" vocab lines (error) and with participles in example sentences
(warning, because "Das Geschäft ist geschlossen" is a legitimate state, not a perfect).
"""

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.domain.blocks import NounCardBlock, VocabGridBlock
from app.domain.content import LessonBundle, SkillItemSpec
from app.domain.lexicon import GENDER_ARTICLE, Lexicon, LexiconEntry
from app.domain.lexicon_usage import GermanText, SourcedItem, form_usage
from app.domain.text import tokenize

LEXICON_ENTRIES_SOURCE = "lexicon/entries.json"
LEXICON_FORMS_SOURCE = "lexicon/forms.json"
MISSING_FORMS_SHOWN = 8

_HABEN_FORMS = frozenset(
    {"habe", "hast", "hat", "haben", "habt", "hatte", "hattest", "hatten", "hattet"}
)
_SEIN_FORMS = frozenset(
    {"bin", "bist", "ist", "sind", "seid", "war", "warst", "waren", "wart", "wäre"}
)
_NOUN_LINE = re.compile(r"^(der|die|das)\s+(\S+)(?:,\s*die\s+(\S+))?$", re.IGNORECASE)
_PERFECT_LINE = re.compile(r"^(\S+),\s*(hat|ist)\s+(\S+)$", re.IGNORECASE)


@dataclass(frozen=True)
class LexiconProblem:
    severity: Literal["error", "warning"]
    source: str
    field: str
    message: str


def _links_resolve(lexicon: Lexicon) -> list[LexiconProblem]:
    return [
        LexiconProblem("error", LEXICON_FORMS_SOURCE, form, f"unknown lemma_id {link.lemma_id!r}")
        for form, links in lexicon.forms.items()
        for link in links
        if link.lemma_id not in lexicon.entries
    ]


def _unused_entries(lexicon: Lexicon) -> list[LexiconProblem]:
    used = {link.lemma_id for links in lexicon.forms.values() for link in links}
    return [
        LexiconProblem("warning", LEXICON_ENTRIES_SOURCE, key, "no form leads to this entry")
        for key in lexicon.entries
        if key not in used
    ]


def _coverage(
    lexicon: Lexicon, texts: Sequence[GermanText], unit_sources: Mapping[str, str]
) -> list[LexiconProblem]:
    """One error per lesson (or skill item) listing its words that have no form link."""
    missing_by_unit: dict[str, list[str]] = defaultdict(list)
    for form, usage in form_usage(texts).items():
        if usage.wrong_only or form in lexicon.forms:
            continue
        for unit in usage.units:
            missing_by_unit[unit].append(form)
    problems: list[LexiconProblem] = []
    for unit, forms in sorted(missing_by_unit.items()):
        shown = ", ".join(sorted(forms)[:MISSING_FORMS_SHOWN])
        more = (
            f", ... (+{len(forms) - MISSING_FORMS_SHOWN})"
            if len(forms) > MISSING_FORMS_SHOWN
            else ""
        )
        problems.append(
            LexiconProblem(
                "error",
                unit_sources.get(unit, unit),
                "lexicon",
                f"{len(forms)} words without a lexicon form: {shown}{more} "
                f"(make lexicon-forms ARGS='--missing --lesson {unit}')",
            )
        )
    return problems


# --- Noun gender and plural ---------------------------------------------------------------


@dataclass(frozen=True)
class _NounClaim:
    """A noun as the content states it: with its article, maybe its plural."""

    source: str
    field: str
    article: str
    noun: str
    plural: str | None
    plural_stated: bool


def _nouns_by_lemma(lexicon: Lexicon) -> dict[str, list[LexiconEntry]]:
    by_lemma: dict[str, list[LexiconEntry]] = defaultdict(list)
    for entry in lexicon.entries.values():
        if entry.pos in ("noun", "proper_noun") and entry.gender is not None:
            by_lemma[entry.lemma].append(entry)
    return by_lemma


def _agrees(entry: LexiconEntry, claim: _NounClaim) -> bool:
    if entry.gender is None or GENDER_ARTICLE[entry.gender] != claim.article:
        return False
    return not claim.plural_stated or entry.plural == claim.plural


def _noun_problem(entries: Sequence[LexiconEntry], claim: _NounClaim) -> list[LexiconProblem]:
    if not entries or any(_agrees(e, claim) for e in entries):
        return []
    known = "; ".join(
        f"{GENDER_ARTICLE[e.gender] if e.gender else '?'} {e.lemma}, plural {e.plural or '-'}"
        for e in entries
    )
    said = f"{claim.article} {claim.noun}"
    if claim.plural_stated:
        said += f", plural {claim.plural or '-'}"
    message = f"{said!r} conflicts with the lexicon entry ({known})"
    return [LexiconProblem("error", claim.source, claim.field, message)]


def _line_claims(source: str, lines: Iterable[tuple[str, str]]) -> list[_NounClaim]:
    """Claims from vocab lines "der Hund" and "der Hund, die Hunde"."""
    claims: list[_NounClaim] = []
    for path, line in lines:
        match = _NOUN_LINE.match(line.strip())
        if match:
            article, noun, plural = match.groups()
            claims.append(
                _NounClaim(source, path, article.casefold(), noun, plural, plural is not None)
            )
    return claims


def _block_claims(source: str, path: str, block: object) -> list[_NounClaim]:
    if isinstance(block, NounCardBlock):
        return [_NounClaim(source, path, block.article, block.noun, block.plural, True)]
    if isinstance(block, VocabGridBlock):
        items = [(f"{path}.items.{i}.de", item.de) for i, item in enumerate(block.items)]
        return _line_claims(source, items)
    return []


def _bundle_claims(entry: SourcedItem[LessonBundle]) -> list[_NounClaim]:
    source, lesson = entry.source, entry.item.lesson
    claims = _line_claims(
        source, [(f"lesson.vocab.{i}.de", v.de) for i, v in enumerate(lesson.vocab)]
    )
    for s, slide in enumerate(lesson.slides):
        for b, block in enumerate(slide.blocks):
            claims.extend(_block_claims(source, f"lesson.slides.{s}.blocks.{b}", block))
    for e, exercise in enumerate(entry.item.exercises):
        for b, block in enumerate(exercise.blocks):
            claims.extend(_block_claims(source, f"exercises.{e}.blocks.{b}", block))
    return claims


def _noun_consistency(
    lexicon: Lexicon,
    skills: Sequence[SourcedItem[SkillItemSpec]],
    bundles: Sequence[SourcedItem[LessonBundle]],
) -> list[LexiconProblem]:
    by_lemma = _nouns_by_lemma(lexicon)
    claims = [c for bundle in bundles for c in _bundle_claims(bundle)]
    for skill in skills:
        vocab = [(f"vocab.{i}.de", v.de) for i, v in enumerate(skill.item.vocab)]
        claims.extend(_line_claims(skill.source, vocab))
    return [p for claim in claims for p in _noun_problem(by_lemma.get(claim.noun, []), claim)]


# --- Perfect auxiliary --------------------------------------------------------------------


def _verbs_by_lemma(lexicon: Lexicon) -> dict[str, list[LexiconEntry]]:
    by_lemma: dict[str, list[LexiconEntry]] = defaultdict(list)
    for entry in lexicon.entries.values():
        if entry.pos == "verb":
            by_lemma[entry.lemma].append(entry)
    return by_lemma


def _perfect_line_problems(
    by_lemma: Mapping[str, list[LexiconEntry]], source: str, field: str, line: str
) -> list[LexiconProblem]:
    match = _PERFECT_LINE.match(line.strip())
    if not match:
        return []
    infinitive, aux_word, participle = match.groups()
    entries = by_lemma.get(infinitive, [])
    wanted = "haben" if aux_word.casefold() == "hat" else "sein"
    if not entries or any(
        e.perfect_auxiliary == wanted and e.participle == participle for e in entries
    ):
        return []
    known = "; ".join(f"{e.perfect_auxiliary} {e.participle}" for e in entries)
    message = f"{line!r} conflicts with the lexicon entry ({known})"
    return [LexiconProblem("error", source, field, message)]


def _vocab_lines(
    skills: Sequence[SourcedItem[SkillItemSpec]], bundles: Sequence[SourcedItem[LessonBundle]]
) -> list[tuple[str, str, str]]:
    lines = [
        (b.source, f"lesson.vocab.{i}.de", v.de)
        for b in bundles
        for i, v in enumerate(b.item.lesson.vocab)
    ]
    lines.extend(
        (s.source, f"vocab.{i}.de", v.de) for s in skills for i, v in enumerate(s.item.vocab)
    )
    return lines


def _auxiliary_in_sentences(lexicon: Lexicon, texts: Sequence[GermanText]) -> list[LexiconProblem]:
    """Warn when a participle follows the wrong auxiliary ("ist gemacht" for machen)."""
    allowed: dict[str, set[str]] = defaultdict(set)
    for entry in lexicon.entries.values():
        if entry.pos == "verb" and entry.participle and entry.perfect_auxiliary:
            folded = tokenize(entry.participle)
            if len(folded) == 1:
                allowed[folded[0]].add(entry.perfect_auxiliary)
    problems: list[LexiconProblem] = []
    for item in texts:
        if item.wrong:
            continue
        aux: str | None = None
        for token in tokenize(item.text):
            if token in _HABEN_FORMS:
                aux = "haben"
            elif token in _SEIN_FORMS:
                aux = "sein"
            elif aux and token in allowed and aux not in allowed[token]:
                problems.append(
                    LexiconProblem(
                        "warning",
                        item.source,
                        item.field,
                        f"{item.text!r}: {token!r} is perfect with "
                        f"{'/'.join(sorted(allowed[token]))}, not {aux}",
                    )
                )
    return problems


def check_lexicon(
    lexicon: Lexicon,
    skills: Sequence[SourcedItem[SkillItemSpec]],
    bundles: Sequence[SourcedItem[LessonBundle]],
    texts: Sequence[GermanText],
    unit_sources: Mapping[str, str],
    *,
    require_coverage: bool,
) -> list[LexiconProblem]:
    """All lexicon rules. ``unit_sources`` maps a lesson id (or ``skill:<id>``) to its file.
    ``require_coverage=False`` skips the "every word has a form" rule."""
    problems = [*_links_resolve(lexicon), *_unused_entries(lexicon)]
    if require_coverage:
        problems.extend(_coverage(lexicon, texts, unit_sources))
    problems.extend(_noun_consistency(lexicon, skills, bundles))
    by_lemma = _verbs_by_lemma(lexicon)
    for source, field, line in _vocab_lines(skills, bundles):
        problems.extend(_perfect_line_problems(by_lemma, source, field, line))
    problems.extend(_auxiliary_in_sentences(lexicon, texts))
    return problems
