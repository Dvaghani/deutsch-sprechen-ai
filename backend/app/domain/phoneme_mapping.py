"""Map English phonemes onto what a German voice can say (for accented English). Pure logic."""
# ruff: noqa: RUF001  (IPA letters look like Latin ones by design)

from collections.abc import Collection, Iterable
from dataclasses import dataclass

# English espeak phoneme -> what a German speaker would say. Empty string drops the phoneme.
# Each character of a value must itself exist in the target voice, otherwise it is dropped.
ENGLISH_TO_GERMAN_PHONEMES: dict[str, str] = {
    "θ": "s",
    "ð": "z",
    "w": "v",
    "æ": "ɛ",
    "ɹ": "ʁ",
    "ɾ": "t",
    "ʌ": "a",
    "ɜ": "œ",
    "ɚ": "ɐ",
    "ᵻ": "ɪ",
    "ɑ": "a",
    "ɒ": "ɔ",
    "ɫ": "l",
    "ʔ": "",
    "ʰ": "",
}


@dataclass(frozen=True)
class MappedPhonemes:
    phonemes: tuple[str, ...]
    unmapped: tuple[str, ...]  # phonemes dropped because the voice could not say them


def map_phonemes(
    phonemes: Iterable[str],
    voice_phonemes: Collection[str],
    substitutions: dict[str, str] = ENGLISH_TO_GERMAN_PHONEMES,
) -> MappedPhonemes:
    """Keep phonemes the voice knows, substitute the rest, drop what is still unknown."""
    mapped: list[str] = []
    unmapped: list[str] = []
    for phoneme in phonemes:
        if phoneme in voice_phonemes:
            mapped.append(phoneme)
            continue
        replacement = substitutions.get(phoneme)
        if replacement is None:
            unmapped.append(phoneme)
            continue
        for char in replacement:
            if char in voice_phonemes:
                mapped.append(char)
            else:
                unmapped.append(char)
    return MappedPhonemes(tuple(mapped), tuple(unmapped))
