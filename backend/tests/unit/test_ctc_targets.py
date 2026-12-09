from app.domain.ctc_targets import CtcTargets, phonemes_to_targets

PHONE_VOCAB = {
    "<pad>": 0,
    "n": 4,
    "t": 6,
    "h": 39,
    "ʊ": 29,
    "a": 9,
    "aɪ": 37,
    "aʊ": 53,
    "ts": 54,
    "uː": 46,
    "u": 34,
    "ɑː": 41,
    "ç": 64,
    "ɪ": 17,
    "y": 47,
    "ɔø": 90,
    "ɑ̃": 48,
}


def ids(ipa: str, **kwargs: dict[str, str]) -> tuple[int, ...]:
    return phonemes_to_targets(ipa, PHONE_VOCAB, **kwargs).ids


def test_longest_match_prefers_the_multi_character_token() -> None:
    assert ids("aɪn") == (37, 4)  # not a + ɪ + n
    assert ids("tsuː") == (54, 46)  # not t + s + u + length mark


def test_stress_marks_are_dropped_because_the_vocabulary_has_none() -> None:
    assert ids("hˈʊnt") == (39, 29, 4, 6)
    assert ids("ˌaɪn") == (37, 4)


def test_length_mark_kept_inside_a_token_and_dropped_when_standalone() -> None:
    assert ids("uː") == (46,)
    assert ids("aː") == (9,)  # no "aː" piece and no bare "ː" piece


def test_length_mark_is_a_token_when_the_vocabulary_has_it() -> None:
    vocab = {**PHONE_VOCAB, "ː": 99}
    assert phonemes_to_targets("aː", vocab).ids == (9, 99)


def test_space_separated_phones_and_words_give_the_same_ids_as_unseparated() -> None:
    assert ids("h ʊ n t  a ɪ") == (39, 29, 4, 6, 9, 17)
    assert ids("hʊnt aɪn") == ids("hʊnt") + ids("aɪn")


def test_decomposed_input_matches_precomposed_vocabulary() -> None:
    assert ids("ç") == (64,)  # c + combining cedilla, as a decomposed phonemizer returns it
    assert ids("ɑ̃") == (48,)


def test_unknown_symbols_are_dropped_and_reported_in_order() -> None:
    result = phonemes_to_targets("hʏnt!", PHONE_VOCAB)
    assert result == CtcTargets((39, 4, 6), ("ʏ", "!"))


def test_respellings_map_unseen_espeak_spellings_longest_first() -> None:
    respell = {"ʏ": "y", "ɔʏ": "ɔø"}
    assert ids("ɔʏ", respellings=respell) == (90,)
    assert ids("hʏ", respellings=respell) == (39, 47)


def test_empty_and_whitespace_only_input_give_no_tokens() -> None:
    assert phonemes_to_targets("  \n ", PHONE_VOCAB) == CtcTargets((), ())
