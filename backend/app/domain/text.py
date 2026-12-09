"""Small text helpers shared by schemas and content rules. Pure functions."""

import re
import unicodedata
from collections.abc import Iterable

# A word: letters or digits (umlauts, ß included), optionally joined by hyphens or apostrophes.
_TOKEN = re.compile(r"\w+(?:[-'\u2019]\w+)*")


def tokenize(text: str) -> tuple[str, ...]:
    """Lower-cased word tokens of ``text``, punctuation dropped, Unicode normalised (NFC)."""
    return tuple(match.casefold() for match in _TOKEN.findall(unicodedata.normalize("NFC", text)))


def normalize_answer(text: str) -> str:
    """Key for comparing answers: NFC, case-folded, punctuation dropped, spaces collapsed."""
    return " ".join(tokenize(text))


def missing_words(sentence: str, words: Iterable[str]) -> tuple[str, ...]:
    """The entries of ``words`` that do not occur as whole words, in order, in ``sentence``.

    An entry may be several words ("einen Hund"); they must follow each other in that order.
    Case and punctuation are ignored.
    """
    tokens = tokenize(sentence)
    missing: list[str] = []
    for entry in words:
        wanted = tokenize(entry)
        width = len(wanted)
        found = bool(wanted) and any(
            tokens[start : start + width] == wanted for start in range(len(tokens) - width + 1)
        )
        if not found:
            missing.append(entry)
    return tuple(missing)
