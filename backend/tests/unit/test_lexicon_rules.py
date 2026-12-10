from typing import Any

from app.domain.content import LessonBundle, SkillItemSpec
from app.domain.content_validation import ContentIssue, Sourced, validate_content
from app.domain.lexicon import FormLink, Lexicon, LexiconEntry, lemma_id_for
from app.domain.lexicon_usage import form_usage, german_texts
from tests.content_builders import PICTURE_IDS, bundle_data, exercise_data, skill, slide_data
from tests.lexicon_builders import lexicon_of, noun_entry, verb_entry, word_entry


def lesson(lesson_id: str = "L1", **lesson_overrides: Any) -> Sourced[LessonBundle]:
    data = bundle_data(lesson_id, **lesson_overrides)
    return Sourced(f"lessons/{lesson_id}.json", LessonBundle.model_validate(data))


def skills() -> list[Sourced[SkillItemSpec]]:
    return [Sourced("skills/grammar.a.yaml", skill("grammar.a"))]


def covering(
    bundles: list[Sourced[LessonBundle]], extra: list[LexiconEntry] | None = None
) -> Lexicon:
    """A lexicon with a dummy entry for every required word of the content that ``extra`` does
    not cover; each extra entry is reached by its lower-cased lemma."""
    own = {e.lemma.casefold(): e.lemma_id for e in extra or []}
    usage = form_usage(german_texts(skills(), bundles))
    needed = sorted(u.form for u in usage.values() if not u.wrong_only and u.form not in own)
    dummy = {form: word_entry(f"w{i}") for i, form in enumerate(needed)}
    forms = {form: [e.lemma_id] for form, e in dummy.items()}
    forms.update({form: [lemma_id] for form, lemma_id in own.items()})
    return lexicon_of([*dummy.values(), *(extra or [])], forms)


def run(
    lexicon: Lexicon | None, bundles: list[Sourced[LessonBundle]] | None = None, **kwargs: Any
) -> tuple[ContentIssue, ...]:
    return validate_content(skills(), bundles or [lesson()], PICTURE_IDS, lexicon=lexicon, **kwargs)


def errors(issues: tuple[ContentIssue, ...]) -> list[str]:
    return [str(i) for i in issues if i.severity == "error"]


def warnings(issues: tuple[ContentIssue, ...]) -> list[str]:
    return [str(i) for i in issues if i.severity == "warning"]


def with_vocab(*lines: str) -> Sourced[LessonBundle]:
    vocab = [{"de": line, "en": "x"} for line in lines]
    vocab += [{"de": f"das Wort {n}", "en": "x"} for n in range(20)]
    return lesson(vocab=vocab)


# --- links and unused entries -------------------------------------------------------------


def test_no_lexicon_means_no_lexicon_rules() -> None:
    assert run(None) == ()


def test_a_complete_consistent_lexicon_is_clean() -> None:
    bundles = [lesson()]
    assert run(covering(bundles), bundles) == ()


def test_a_link_to_an_unknown_lemma_is_an_error() -> None:
    bundles = [lesson()]
    base = covering(bundles)
    broken = Lexicon(base.entries, {**base.forms, "hund": (FormLink(lemma_id="Nirgends_n"),)})
    found = errors(run(broken, bundles))
    assert any("lexicon/forms.json: hund" in m and "Nirgends_n" in m for m in found)


def test_an_entry_without_any_form_is_a_warning() -> None:
    bundles = [lesson()]
    base = covering(bundles)
    unused = word_entry("verwaist")
    lexicon = Lexicon({**base.entries, unused.lemma_id: unused}, base.forms)
    issues = run(lexicon, bundles)
    assert errors(issues) == []
    assert any("verwaist_adv" in m and "no form leads" in m for m in warnings(issues))


# --- coverage ------------------------------------------------------------------------------


def test_a_word_without_a_form_is_an_error_naming_the_lesson() -> None:
    bundles = [lesson()]
    base = covering(bundles)
    forms = {f: links for f, links in base.forms.items() if f != "hund"}
    found = errors(run(Lexicon(base.entries, forms), bundles))
    assert len(found) == 1
    assert "lessons/L1.json" in found[0] and "hund" in found[0] and "--lesson L1" in found[0]


def test_words_only_used_in_deliberate_mistakes_need_no_form() -> None:
    bundles = [lesson()]
    base = covering(bundles)
    assert "ein" not in base.forms  # the default lesson only has it in wrong_answers
    assert errors(run(base, bundles)) == []


def test_numbers_written_as_digits_need_no_form() -> None:
    bundles = [lesson()]
    assert "0" not in covering(bundles).forms
    assert errors(run(covering(bundles), bundles)) == []


def test_coverage_can_be_tolerated_while_other_rules_still_run() -> None:
    bundles = [lesson()]
    empty = lexicon_of([noun_entry()], {"hund": ["Hund_n", "Weg_n"]})
    found = errors(run(empty, bundles, require_lexicon=False))
    assert len(found) == 1 and "Weg_n" in found[0]


def test_a_long_list_of_missing_words_is_shortened() -> None:
    found = errors(run(lexicon_of([word_entry("x")], {"x": ["x_adv"]})))
    assert len(found) == 1 and "words without a lexicon form" in found[0] and "(+" in found[0]


def test_a_skill_taught_by_no_lesson_is_reported_at_the_skill_file() -> None:
    orphan = Sourced(
        "skills/grammar.z.yaml",
        skill(
            "grammar.z",
            examples=[
                {"de": "Zebra galoppiert.", "en": "x", "highlight": ["Zebra"]},
                {"de": "Die Katze schläft.", "en": "x", "highlight": ["Die"]},
                {"de": "Das Haus ist groß.", "en": "x", "highlight": ["Das"]},
            ],
        ),
    )
    bundles = [lesson()]
    issues = validate_content(
        [*skills(), orphan],
        bundles,
        PICTURE_IDS,
        lexicon=lexicon_of([word_entry("x")], {"x": ["x_adv"]}),
    )
    assert any(
        m.startswith("ERROR skills/grammar.z.yaml: lexicon") and "galoppiert" in m
        for m in errors(issues)
    )


# --- noun gender and plural ---------------------------------------------------------------


def test_a_vocab_article_that_agrees_with_the_entry_is_fine() -> None:
    bundles = [with_vocab("der Hund")]
    assert errors(run(covering(bundles, [noun_entry()]), bundles)) == []


def test_a_vocab_article_that_conflicts_with_the_entry_is_an_error() -> None:
    bundles = [with_vocab("die Hund")]
    found = errors(run(covering(bundles, [noun_entry()]), bundles))
    assert len(found) == 1
    assert (
        "lessons/L1.json: lesson.vocab.0.de" in found[0]
        and "conflicts" in found[0]
        and "der Hund" in found[0]
    )


def test_a_vocab_plural_that_conflicts_is_an_error() -> None:
    bundles = [with_vocab("der Hund, die Hunde")]
    assert errors(run(covering(bundles, [noun_entry()]), bundles)) == []
    bundles = [with_vocab("der Hund, die Hünde")]
    assert len(errors(run(covering(bundles, [noun_entry()]), bundles))) == 1


def test_die_fits_a_feminine_and_a_plural_only_noun() -> None:
    bundles = [with_vocab("die Katze", "die Eltern")]
    extra = [noun_entry("Katze", "f", "Katzen"), noun_entry("Eltern", "pl_only", None)]
    assert errors(run(covering(bundles, extra), bundles)) == []


def test_a_noun_card_is_checked_for_article_and_plural() -> None:
    card = {"type": "noun_card", "noun": "Hund", "article": "der", "plural": "Hunde", "en": "dog"}
    slides = [slide_data(n) for n in range(6)]
    slides[1]["blocks"] = [
        {
            "type": "dialogue",
            "lines": [
                {"speaker": "A", "voice": "female", "de": "Hallo.", "en": "x"},
                {"speaker": "B", "voice": "male", "de": "Hallo.", "en": "x"},
            ],
        },
        card,
    ]
    bundles = [lesson(slides=slides)]
    assert errors(run(covering(bundles, [noun_entry()]), bundles)) == []
    wrong = [noun_entry(plural="Hünde")]
    found = errors(run(covering(bundles, wrong), bundles))
    assert len(found) == 1 and "lesson.slides.1.blocks.1" in found[0]
    no_plural = [noun_entry(plural=None)]
    assert len(errors(run(covering(bundles, no_plural), bundles))) == 1


def test_a_vocab_grid_item_is_checked() -> None:
    grid = {
        "type": "vocab_grid",
        "items": [{"de": "das Hund", "en": "dog"}, {"de": "der Tisch", "en": "table"}],
    }
    slides = [slide_data(n) for n in range(6)]
    slides[1]["blocks"] = [
        {
            "type": "dialogue",
            "lines": [
                {"speaker": "A", "voice": "female", "de": "Hallo.", "en": "x"},
                {"speaker": "B", "voice": "male", "de": "Hallo.", "en": "x"},
            ],
        },
        grid,
    ]
    bundles = [lesson(slides=slides)]
    found = errors(run(covering(bundles, [noun_entry()]), bundles))
    assert len(found) == 1 and "blocks.1.items.0.de" in found[0]


def test_homographs_need_only_one_matching_entry() -> None:
    bundles = [with_vocab("die See")]
    sea = noun_entry("See", "f", None, lemma_id="See_n2", en=["sea"])
    lake = noun_entry("See", "m", "Seen", en=["lake"])
    assert errors(run(covering(bundles, [lake, sea]), bundles)) == []
    assert len(errors(run(covering(bundles, [lake]), bundles))) == 1


def test_a_noun_without_an_entry_is_left_to_the_coverage_rule() -> None:
    bundles = [with_vocab("der Unbekannt")]
    assert errors(run(covering(bundles), bundles)) == []


def test_skill_vocab_nouns_are_checked_too() -> None:
    vocab = [{"de": f"das Ding {n}", "en": "x"} for n in range(10)]
    spec = Sourced(
        "skills/grammar.a.yaml",
        skill("grammar.a", kind="vocabulary", vocab=[*vocab, {"de": "die Hund", "en": "dog"}]),
    )
    bundles = [lesson()]
    lexicon = covering(bundles, [noun_entry()])
    issues = validate_content([spec], bundles, PICTURE_IDS, lexicon=lexicon, require_lexicon=False)
    assert any("skills/grammar.a.yaml: vocab.10.de" in m for m in errors(issues))


# --- perfect auxiliary ---------------------------------------------------------------------


def test_a_vocab_perfect_line_is_checked_against_the_entry() -> None:
    bundles = [with_vocab("gehen, ist gegangen")]
    assert errors(run(covering(bundles, [verb_entry()]), bundles)) == []
    bundles = [with_vocab("gehen, hat gegangen")]
    found = errors(run(covering(bundles, [verb_entry()]), bundles))
    assert len(found) == 1 and "lesson.vocab.0.de" in found[0] and "sein gegangen" in found[0]
    bundles = [with_vocab("gehen, ist gegangt")]
    assert len(errors(run(covering(bundles, [verb_entry()]), bundles))) == 1


def test_a_perfect_sentence_with_the_wrong_auxiliary_is_a_warning() -> None:
    exercise = exercise_data(0, expected=["Ich habe gegangen."], wrong_answers=[])
    data = bundle_data()
    data["exercises"][0] = exercise
    bundles = [Sourced("lessons/L1.json", LessonBundle.model_validate(data))]
    issues = run(covering(bundles, [verb_entry()]), bundles)
    assert errors(issues) == []
    assert any("gegangen" in m and "sein" in m and "not haben" in m for m in warnings(issues))


def test_a_correct_perfect_sentence_and_a_wrong_answer_raise_nothing() -> None:
    data = bundle_data()
    data["exercises"][0] = exercise_data(
        0, expected=["Ich bin gegangen."], wrong_answers=["Ich habe gegangen."]
    )
    bundles = [Sourced("lessons/L1.json", LessonBundle.model_validate(data))]
    assert warnings(run(covering(bundles, [verb_entry()]), bundles)) == []


def test_lemma_ids_in_helpers_follow_the_convention() -> None:
    assert lemma_id_for("gehen", "verb") == verb_entry().lemma_id
