# ruff: noqa: RUF001  (IPA letters look like Latin ones by design)
from app.domain.phoneme_mapping import ENGLISH_TO_GERMAN_PHONEMES, map_phonemes

GERMAN = {"s", "z", "v", "ɛ", "ʁ", "t", "a", "œ", "ɐ", "ɪ", "ɔ", "l", "h", "ə"}


def test_known_phonemes_are_kept() -> None:
    assert map_phonemes(["h", "ə"], GERMAN).phonemes == ("h", "ə")


def test_unknown_phonemes_are_substituted() -> None:
    result = map_phonemes(["θ", "w", "ɹ", "ɫ"], GERMAN)
    assert result.phonemes == ("s", "v", "ʁ", "l")
    assert result.unmapped == ()


def test_dropped_phonemes_vanish_silently() -> None:
    result = map_phonemes(["ʔ", "t", "ʰ"], GERMAN)
    assert result.phonemes == ("t",)
    assert result.unmapped == ()


def test_phoneme_with_no_rule_is_reported_unmapped() -> None:
    result = map_phonemes(["h", "ŋ"], GERMAN)
    assert result.phonemes == ("h",)
    assert result.unmapped == ("ŋ",)


def test_substitute_missing_from_voice_is_dropped_and_reported() -> None:
    result = map_phonemes(["æ"], {"a"})
    assert result.phonemes == ()
    assert result.unmapped == ("ɛ",)


def test_multi_character_substitution_maps_each_character() -> None:
    result = map_phonemes(["x"], GERMAN, {"x": "sz"})
    assert result.phonemes == ("s", "z")


def test_table_matches_the_agreed_mapping() -> None:
    assert ENGLISH_TO_GERMAN_PHONEMES["θ"] == "s"
    assert ENGLISH_TO_GERMAN_PHONEMES["ʔ"] == ""
    assert len(ENGLISH_TO_GERMAN_PHONEMES) == 15


def test_empty_input() -> None:
    result = map_phonemes([], GERMAN)
    assert result.phonemes == () and result.unmapped == ()
