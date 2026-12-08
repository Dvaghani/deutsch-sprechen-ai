"""Turn candidate sentences into CTC target ids for the phoneme model. Pure.

Espeak IPA, one vocabulary token per phone (``aɪ``, ``ts``, ``uː`` are single tokens), no stress
marks and no word delimiter. Returns the ids plus the symbols the vocabulary could not
represent, so a caller can see how much of a sentence was dropped.
"""

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

STRESS_AND_LENGTH_MARKS = frozenset("ˈˌː")
TIE_AND_LINK_MARKS = frozenset("‍‌͜͡‿")


@dataclass(frozen=True)
class CtcTargets:
    """Target token ids and the symbols that had no token (dropped, in order of appearance)."""

    ids: tuple[int, ...]
    oov: tuple[str, ...]


def _nfc_vocab(vocab: Mapping[str, int]) -> dict[str, int]:
    return {unicodedata.normalize("NFC", piece): index for piece, index in vocab.items()}


def phonemes_to_targets(
    ipa: str,
    vocab: Mapping[str, int],
    respellings: Mapping[str, str] | None = None,
) -> CtcTargets:
    """Longest-match espeak IPA onto vocabulary tokens.

    ``ipa`` may separate phones or words with spaces or not; each space-free chunk is matched
    greedily from the longest vocabulary piece. Stress marks and joiners are always dropped (the
    vocabulary has none); a length mark is dropped only where no vocabulary piece covers it (so
    ``uː`` stays one token). ``respellings`` rewrites espeak spellings the vocabulary lacks to
    ones it has (applied longest-first before matching).
    """
    pieces = _nfc_vocab(vocab)
    longest = max(map(len, pieces), default=1)
    ignorable = (STRESS_AND_LENGTH_MARKS | TIE_AND_LINK_MARKS) - pieces.keys()
    rewrites = sorted(
        ((unicodedata.normalize("NFC", a), b) for a, b in (respellings or {}).items()),
        key=lambda pair: len(pair[0]),
        reverse=True,
    )
    ids: list[int] = []
    oov: list[str] = []
    for chunk in unicodedata.normalize("NFC", ipa).split():
        for old, new in rewrites:
            chunk = chunk.replace(old, new)
        position = 0
        while position < len(chunk):
            if chunk[position] in ignorable:
                position += 1
                continue
            for width in range(min(longest, len(chunk) - position), 0, -1):
                token = pieces.get(chunk[position : position + width])
                if token is not None:
                    ids.append(token)
                    position += width
                    break
            else:
                oov.append(chunk[position])
                position += 1
    return CtcTargets(tuple(ids), tuple(oov))
