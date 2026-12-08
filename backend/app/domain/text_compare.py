"""Word-level text comparison, used to score STT output and (later) the mistake engine."""

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

# Letters (incl. umlauts, ß) and digits make up a word; apostrophes inside a word are dropped.
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)
_UNDERSCORE = "_"
RIGHT_QUOTE = chr(0x2019)  # typographic apostrophe


class Op(StrEnum):
    MATCH = "match"
    SUB = "sub"
    DEL = "del"  # word in the reference missing from the hypothesis
    INS = "ins"  # extra word in the hypothesis


@dataclass(frozen=True)
class AlignedPair:
    op: Op
    ref: str | None
    hyp: str | None
    ref_index: int | None
    hyp_index: int | None


def normalize_words(text: str) -> list[str]:
    """Lowercase, NFC-normalise and strip punctuation; keep umlauts and ß."""
    folded = unicodedata.normalize("NFC", text).lower()
    folded = folded.replace("'", "").replace(RIGHT_QUOTE, "").replace(_UNDERSCORE, " ")
    return [word for word in _NON_WORD.split(folded) if word]


def align_words(ref: list[str], hyp: list[str]) -> list[AlignedPair]:
    """Levenshtein alignment of two word lists (ties prefer match, sub, del, ins)."""
    rows, cols = len(ref) + 1, len(hyp) + 1
    cost = [[0] * cols for _ in range(rows)]
    for i in range(rows):
        cost[i][0] = i
    for j in range(cols):
        cost[0][j] = j
    for i in range(1, rows):
        for j in range(1, cols):
            substitution = cost[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1])
            cost[i][j] = min(substitution, cost[i - 1][j] + 1, cost[i][j - 1] + 1)

    pairs: list[AlignedPair] = []
    i, j = len(ref), len(hyp)
    while i > 0 or j > 0:
        if i > 0 and j > 0 and cost[i][j] == cost[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            op = Op.MATCH if ref[i - 1] == hyp[j - 1] else Op.SUB
            pairs.append(AlignedPair(op, ref[i - 1], hyp[j - 1], i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i > 0 and cost[i][j] == cost[i - 1][j] + 1:
            pairs.append(AlignedPair(Op.DEL, ref[i - 1], None, i - 1, None))
            i -= 1
        else:
            pairs.append(AlignedPair(Op.INS, None, hyp[j - 1], None, j - 1))
            j -= 1
    pairs.reverse()
    return pairs


def word_error_rate(ref: list[str], hyp: list[str]) -> float:
    """(substitutions + deletions + insertions) / reference length.

    An empty reference gives 0.0 for an empty hypothesis and the insertion count otherwise.
    """
    errors = sum(pair.op is not Op.MATCH for pair in align_words(ref, hyp))
    if not ref:
        return float(errors)
    return errors / len(ref)
