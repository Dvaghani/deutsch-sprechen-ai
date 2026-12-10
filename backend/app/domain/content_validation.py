"""Cross-file content rules. Pure: works on parsed models, does no I/O.

Every rule appends to one list of issues, so a single run reports everything that is wrong.
``Sourced`` carries the file each item came from so messages can name it.

Level rule: a lesson's ``level`` must be at least the level of each of its skills (a B1 lesson may
revisit an A1 skill; an A1 lesson may not teach a B1 skill). It need not equal the highest one.
"""

import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Literal

from app.domain.blocks import DialogueBlock
from app.domain.content import (
    LessonBundle,
    SkillItemSpec,
    bundle_picture_refs,
    missing_highlights,
    skill_picture_refs,
)
from app.domain.lexicon import Lexicon
from app.domain.lexicon_rules import check_lexicon
from app.domain.lexicon_usage import german_texts
from app.domain.schemas import CEFR_ORDER, Exercise, Slide
from app.domain.speech_markup import SpeechMarkupError, narration_style_issues, parse_speech_markup
from app.domain.text import normalize_answer, tokenize

# Lesson size rules. They are errors, not warnings: a lesson below them is too thin to teach from.
MIN_SLIDES_PER_LESSON = 6
MIN_EXERCISES_PER_LESSON = 20
MIN_VOCAB_PER_LESSON = 20
MIN_DIALOGUES_PER_LESSON = 1
MIN_LISTEN_EXERCISES_PER_LESSON = 2
MIN_EXERCISE_TYPES_PER_LESSON = 3
REQUIRED_EXERCISE_MODES = ("speak", "write")
# Narration length hints (warnings): slides should stay short.
MAX_NARRATION_STEPS = 8
MAX_NARRATION_ENGLISH_WORDS = 150
MAX_SILENT_STEPS_IN_A_ROW = 2

Severity = Literal["error", "warning"]


@dataclass(frozen=True)
class Sourced[T]:
    """A parsed item and the file it came from (relative to the content folder)."""

    source: str
    item: T


@dataclass(frozen=True)
class ContentIssue:
    severity: Severity
    source: str
    field: str
    message: str

    def __str__(self) -> str:
        where = f"{self.source}: {self.field}" if self.field else self.source
        return f"{self.severity.upper()} {where}: {self.message}"


def error(source: str, field: str, message: str) -> ContentIssue:
    return ContentIssue("error", source, field, message)


def warning(source: str, field: str, message: str) -> ContentIssue:
    return ContentIssue("warning", source, field, message)


@dataclass(frozen=True)
class ContentReport:
    """Everything that parsed, plus every issue found while reading and validating."""

    skills: tuple[Sourced[SkillItemSpec], ...]
    bundles: tuple[Sourced[LessonBundle], ...]
    issues: tuple[ContentIssue, ...]

    @property
    def errors(self) -> tuple[ContentIssue, ...]:
        return tuple(i for i in self.issues if i.severity == "error")

    @property
    def warnings(self) -> tuple[ContentIssue, ...]:
        return tuple(i for i in self.issues if i.severity == "warning")

    @property
    def exercise_count(self) -> int:
        return sum(len(b.item.exercises) for b in self.bundles)

    @property
    def ok(self) -> bool:
        return not self.errors


def format_report(report: ContentReport) -> str:
    lines = [str(issue) for issue in (*report.errors, *report.warnings)]
    lines.append(
        f"{len(report.skills)} skill items, {len(report.bundles)} lessons, "
        f"{report.exercise_count} exercises; "
        f"{len(report.errors)} errors, {len(report.warnings)} warnings"
    )
    return "\n".join(lines)


def _duplicates[T](
    items: Iterable[Sourced[T]], key: Callable[[T], object]
) -> dict[object, list[str]]:
    seen: dict[object, list[str]] = defaultdict(list)
    for entry in items:
        seen[key(entry.item)].append(entry.source)
    return {k: sources for k, sources in seen.items() if len(sources) > 1}


def _check_unique_skills(skills: Sequence[Sourced[SkillItemSpec]]) -> list[ContentIssue]:
    issues: list[ContentIssue] = []
    for skill_id, sources in _duplicates(skills, lambda s: s.skill_id).items():
        for source in sources:
            issues.append(error(source, "skill_id", f"duplicate skill_id {skill_id!r}"))
    for order, sources in _duplicates(skills, lambda s: s.order).items():
        for source in sources:
            issues.append(
                error(source, "order", f"order {order} is also used by {_others(sources, source)}")
            )
    return issues


def _others(sources: Sequence[str], this: str) -> str:
    return ", ".join(s for s in sources if s != this)


def _check_prerequisites(skills: Sequence[Sourced[SkillItemSpec]]) -> list[ContentIssue]:
    by_id = {s.item.skill_id: s for s in skills}
    issues: list[ContentIssue] = []
    for entry in skills:
        for prerequisite in entry.item.prerequisites:
            target = by_id.get(prerequisite)
            if target is None:
                issues.append(
                    error(entry.source, "prerequisites", f"unknown prerequisite {prerequisite!r}")
                )
            elif CEFR_ORDER[target.item.level] > CEFR_ORDER[entry.item.level]:
                issues.append(
                    error(
                        entry.source,
                        "prerequisites",
                        f"prerequisite {prerequisite!r} is level {target.item.level}, above "
                        f"this item's level {entry.item.level}",
                    )
                )
    issues.extend(_cycle_issues(by_id))
    return issues


def _cycle_issues(by_id: Mapping[str, Sourced[SkillItemSpec]]) -> list[ContentIssue]:
    """Report each prerequisite cycle once, at the file of its first member (depth-first)."""
    graph = {sid: [p for p in s.item.prerequisites if p in by_id] for sid, s in by_id.items()}
    finished: set[str] = set()
    path: list[str] = []
    issues: list[ContentIssue] = []

    def visit(node: str) -> None:
        path.append(node)
        for child in graph[node]:
            if child in path:
                cycle = [*path[path.index(child) :], child]
                issues.append(
                    error(
                        by_id[cycle[0]].source,
                        "prerequisites",
                        f"prerequisite cycle: {' -> '.join(cycle)}",
                    )
                )
            elif child not in finished:
                visit(child)
        path.pop()
        finished.add(node)

    for skill_id in graph:
        if skill_id not in finished:
            visit(skill_id)
    return issues


def _check_lesson_ids(bundles: Sequence[Sourced[LessonBundle]]) -> list[ContentIssue]:
    issues: list[ContentIssue] = []
    for lesson_id, sources in _duplicates(bundles, lambda b: b.lesson.lesson_id).items():
        issues.extend(
            error(s, "lesson.lesson_id", f"duplicate lesson_id {lesson_id!r}") for s in sources
        )
    seen: dict[str, list[str]] = defaultdict(list)
    for entry in bundles:
        for exercise in entry.item.exercises:
            seen[exercise.exercise_id].append(entry.source)
    for exercise_id, sources in seen.items():
        if len(sources) > 1:
            for source in dict.fromkeys(sources):
                issues.append(
                    error(
                        source,
                        "exercises.exercise_id",
                        f"duplicate exercise_id {exercise_id!r} (found {len(sources)} times in: "
                        f"{', '.join(dict.fromkeys(sources))})",
                    )
                )
    return issues


def _check_bundle(
    entry: Sourced[LessonBundle],
    skills_by_id: Mapping[str, SkillItemSpec],
    *,
    require_narration: bool,
) -> list[ContentIssue]:
    bundle, source = entry.item, entry.source
    lesson = bundle.lesson
    issues: list[ContentIssue] = []
    for skill_id in lesson.skill_ids:
        skill = skills_by_id.get(skill_id)
        if skill is None:
            issues.append(error(source, "lesson.skill_ids", f"unknown skill_id {skill_id!r}"))
        elif CEFR_ORDER[skill.level] > CEFR_ORDER[lesson.level]:
            issues.append(
                error(
                    source,
                    "lesson.level",
                    f"lesson level {lesson.level} is below the level {skill.level} of "
                    f"skill {skill_id!r}",
                )
            )
    for s_index, slide in enumerate(lesson.slides):
        for e_index, example in enumerate(slide.examples):
            for word in missing_highlights(example):
                issues.append(
                    error(
                        source,
                        f"lesson.slides.{s_index}.examples.{e_index}.highlight",
                        f"{word!r} does not occur as a word in {example.de!r}",
                    )
                )
        issues.extend(check_slide_narration(source, s_index, slide, require=require_narration))
    issues.extend(_check_lesson_size(source, bundle))
    issues.extend(_check_dialogue_voices(source, bundle))
    for index, exercise in enumerate(bundle.exercises):
        issues.extend(_check_exercise(source, index, lesson.lesson_id, lesson.skill_ids, exercise))
    return issues


def _narration_texts(slide: Slide) -> list[tuple[str, str]]:
    """Every speech-markup string of a slide's narration with the field it lives in."""
    narration = slide.narration
    if narration is None:
        return []
    texts = [(f"narration.steps.{i}.say", step.say) for i, step in enumerate(narration.steps)]
    texts.extend(
        (f"narration.checks.{i}.question", c.question) for i, c in enumerate(narration.checks)
    )
    return texts


def _check_narration_present(source: str, prefix: str, slide: Slide) -> list[ContentIssue]:
    if slide.narration is None:
        return [error(source, f"{prefix}.narration", "slide has no narration script")]
    return []


def _check_cues(source: str, prefix: str, slide: Slide) -> list[ContentIssue]:
    issues: list[ContentIssue] = []
    for index, step in enumerate(slide.narration.steps if slide.narration else ()):
        cue = step.cue
        if cue is None:
            continue
        field = f"{prefix}.narration.steps.{index}.cue"
        if cue.target == "say_it" and slide.say_it is None:
            issues.append(error(source, field, "cue 'say_it' but the slide has no say_it"))
        for target, count in (("example", len(slide.examples)), ("block", len(slide.blocks))):
            if cue.target == target and cue.index is not None and cue.index >= count:
                issues.append(
                    error(
                        source,
                        f"{field}.index",
                        f"{target} cue {cue.index} but the slide has {count} {target}s",
                    )
                )
    return issues


def _check_narration_style(source: str, prefix: str, slide: Slide) -> list[ContentIssue]:
    issues: list[ContentIssue] = []
    for field, text in _narration_texts(slide):
        try:
            problems = narration_style_issues(text)
        except SpeechMarkupError as exc:
            problems = [str(exc)]
        issues.extend(error(source, f"{prefix}.{field}", problem) for problem in problems)
    return issues


def _check_quick_checks(source: str, prefix: str, slide: Slide) -> list[ContentIssue]:
    issues: list[ContentIssue] = []
    for c_index, check in enumerate(slide.narration.checks if slide.narration else ()):
        for e_index, answer in enumerate(check.expected):
            field = f"{prefix}.narration.checks.{c_index}.expected.{e_index}"
            if "{de:" in answer:
                issues.append(error(source, field, f"{answer!r} must be plain German, no markup"))
            elif not normalize_answer(answer):
                issues.append(error(source, field, f"{answer!r} is empty once normalised"))
    return issues


def _spoken_german(slide: Slide) -> list[tuple[str, ...]]:
    """Token lists of every German segment in the slide's narration steps."""
    spoken: list[tuple[str, ...]] = []
    for step in slide.narration.steps if slide.narration else ():
        try:
            segments = parse_speech_markup(step.say)
        except SpeechMarkupError:
            continue  # the model validator already rejects malformed markup
        spoken.extend(tokenize(seg.text) for seg in segments if seg.language == "de")
    return spoken


def _contains_run(tokens: Sequence[str], wanted: Sequence[str]) -> bool:
    width = len(wanted)
    return bool(wanted) and any(
        tuple(tokens[start : start + width]) == tuple(wanted)
        for start in range(len(tokens) - width + 1)
    )


def _english_word_count(slide: Slide) -> int:
    total = 0
    for step in slide.narration.steps if slide.narration else ():
        try:
            segments = parse_speech_markup(step.say)
        except SpeechMarkupError:
            continue
        total += sum(len(seg.text.split()) for seg in segments if seg.language == "en")
    return total


def _silent_runs(slide: Slide) -> list[tuple[int, int]]:
    """(first, last) step indexes of each run of too many steps with no German and no cue."""
    runs: list[tuple[int, int]] = []
    start: int | None = None
    steps = slide.narration.steps if slide.narration else ()
    for index, step in enumerate((*steps, None)):
        silent = step is not None and step.cue is None and "{de:" not in step.say
        if silent and start is None:
            start = index
        elif not silent and start is not None:
            if index - start > MAX_SILENT_STEPS_IN_A_ROW:
                runs.append((start, index - 1))
            start = None
    return runs


def _narration_warnings(source: str, prefix: str, slide: Slide) -> list[ContentIssue]:
    narration = slide.narration
    if narration is None:
        return []
    issues: list[ContentIssue] = []
    spoken = _spoken_german(slide)
    for index, example in enumerate(slide.examples):
        wanted = tokenize(example.de)
        if not any(_contains_run(tokens, wanted) for tokens in spoken):
            issues.append(
                warning(
                    source,
                    f"{prefix}.examples.{index}",
                    f"{example.de!r} is never read aloud in a {{de:...}} segment of the narration",
                )
            )
    if len(narration.steps) > MAX_NARRATION_STEPS:
        issues.append(
            warning(
                source,
                f"{prefix}.narration.steps",
                f"{len(narration.steps)} steps, keep it to {MAX_NARRATION_STEPS} or fewer",
            )
        )
    words = _english_word_count(slide)
    if words > MAX_NARRATION_ENGLISH_WORDS:
        issues.append(
            warning(
                source,
                f"{prefix}.narration.steps",
                f"{words} English words, keep it to {MAX_NARRATION_ENGLISH_WORDS} or fewer",
            )
        )
    issues.extend(
        warning(
            source,
            f"{prefix}.narration.steps.{first}",
            f"steps {first} to {last} have no German and no cue: too much talk with nothing "
            "happening on screen",
        )
        for first, last in _silent_runs(slide)
    )
    return issues


def check_slide_narration(
    source: str, slide_index: int, slide: Slide, *, require: bool
) -> list[ContentIssue]:
    """All narration rules for one slide; ``require`` makes a missing script an error."""
    prefix = f"lesson.slides.{slide_index}"
    issues = _check_narration_present(source, prefix, slide) if require else []
    issues.extend(_check_cues(source, prefix, slide))
    issues.extend(_check_narration_style(source, prefix, slide))
    issues.extend(_check_quick_checks(source, prefix, slide))
    issues.extend(_narration_warnings(source, prefix, slide))
    return issues


_FEMALE_AVATAR = re.compile(r"^(?:woman|girl|old_woman)(?:_|$)")
_MALE_AVATAR = re.compile(r"^(?:man|boy|old_man)(?:_|$)")


def _avatar_voice(avatar: str) -> str | None:
    """The voice an avatar picture clearly shows (``woman_teacher`` -> female), else ``None``."""
    if _FEMALE_AVATAR.match(avatar):
        return "female"
    if _MALE_AVATAR.match(avatar):
        return "male"
    return None


def _check_dialogue_voices(source: str, bundle: LessonBundle) -> list[ContentIssue]:
    """Warn when a dialogue line's avatar clearly shows the other gender than its voice."""
    places = [(f"lesson.slides.{i}", slide.blocks) for i, slide in enumerate(bundle.lesson.slides)]
    places += [(f"exercises.{i}", exercise.blocks) for i, exercise in enumerate(bundle.exercises)]
    issues: list[ContentIssue] = []
    for prefix, blocks in places:
        for b_index, block in enumerate(blocks):
            if not isinstance(block, DialogueBlock):
                continue
            for l_index, line in enumerate(block.lines):
                shown = _avatar_voice(line.avatar) if line.avatar is not None else None
                if shown is not None and shown != line.voice:
                    issues.append(
                        warning(
                            source,
                            f"{prefix}.blocks.{b_index}.lines.{l_index}.voice",
                            f"voice {line.voice!r} contradicts avatar {line.avatar!r} "
                            f"of {line.speaker!r}",
                        )
                    )
    return issues


def _check_lesson_size(source: str, bundle: LessonBundle) -> list[ContentIssue]:
    lesson, exercises = bundle.lesson, bundle.exercises
    issues: list[ContentIssue] = []

    def too_few(field: str, found: int, required: int, what: str) -> None:
        if found < required:
            issues.append(error(source, field, f"{found} {what}, at least {required} required"))

    too_few("lesson.slides", len(lesson.slides), MIN_SLIDES_PER_LESSON, "slides")
    too_few("lesson.vocab", len(lesson.vocab), MIN_VOCAB_PER_LESSON, "vocab items")
    too_few("exercises", len(exercises), MIN_EXERCISES_PER_LESSON, "exercises")
    dialogues = sum(isinstance(b, DialogueBlock) for slide in lesson.slides for b in slide.blocks)
    too_few("lesson.slides", dialogues, MIN_DIALOGUES_PER_LESSON, "dialogue blocks")
    listening = sum(e.mode == "listen" for e in exercises)
    too_few("exercises", listening, MIN_LISTEN_EXERCISES_PER_LESSON, "exercises with mode listen")
    types = len({e.type for e in exercises})
    too_few("exercises", types, MIN_EXERCISE_TYPES_PER_LESSON, "distinct exercise types")
    modes = {e.mode for e in exercises}
    issues.extend(
        error(source, "exercises", f"no exercise with mode {mode!r}")
        for mode in REQUIRED_EXERCISE_MODES
        if mode not in modes
    )
    return issues


def _check_exercise(
    source: str,
    index: int,
    lesson_id: str,
    lesson_skill_ids: Sequence[str],
    exercise: Exercise,
) -> list[ContentIssue]:
    prefix = f"exercises.{index}"
    issues: list[ContentIssue] = []
    if exercise.lesson_id != lesson_id:
        issues.append(
            error(
                source,
                f"{prefix}.lesson_id",
                f"{exercise.lesson_id!r} does not match the bundle's lesson {lesson_id!r}",
            )
        )
    if exercise.skill_id not in lesson_skill_ids:
        issues.append(
            error(
                source,
                f"{prefix}.skill_id",
                f"{exercise.skill_id!r} is not in the lesson's skill_ids",
            )
        )
    for field_name, answers in (
        ("expected", exercise.expected),
        ("wrong_answers", exercise.wrong_answers),
    ):
        issues.extend(_duplicate_answers(source, f"{prefix}.{field_name}", answers))
    overlap = {normalize_answer(a) for a in exercise.expected} & {
        normalize_answer(a) for a in exercise.wrong_answers
    }
    for answer in exercise.wrong_answers:
        if normalize_answer(answer) in overlap:
            issues.append(
                error(source, f"{prefix}.wrong_answers", f"{answer!r} is also an expected answer")
            )
    return issues


def _duplicate_answers(source: str, field: str, answers: Sequence[str]) -> list[ContentIssue]:
    seen: set[str] = set()
    issues: list[ContentIssue] = []
    for answer in answers:
        key = normalize_answer(answer)
        if key in seen:
            issues.append(error(source, field, f"duplicate answer {answer!r}"))
        seen.add(key)
    return issues


def _check_pictures(
    skills: Sequence[Sourced[SkillItemSpec]],
    bundles: Sequence[Sourced[LessonBundle]],
    picture_ids: AbstractSet[str],
) -> list[ContentIssue]:
    refs = [(s.source, skill_picture_refs(s.item)) for s in skills]
    refs.extend((b.source, bundle_picture_refs(b.item)) for b in bundles)
    return [
        error(source, field, f"unknown picture {picture!r} (not in the picture manifest)")
        for source, entries in refs
        for field, picture in entries
        if picture not in picture_ids
    ]


def _check_lexicon(
    lexicon: Lexicon,
    skills: Sequence[Sourced[SkillItemSpec]],
    bundles: Sequence[Sourced[LessonBundle]],
    *,
    require_coverage: bool,
) -> list[ContentIssue]:
    unit_sources = {b.item.lesson.lesson_id: b.source for b in bundles}
    unit_sources.update({f"skill:{s.item.skill_id}": s.source for s in skills})
    problems = check_lexicon(
        lexicon,
        skills,
        bundles,
        german_texts(skills, bundles),
        unit_sources,
        require_coverage=require_coverage,
    )
    return [ContentIssue(p.severity, p.source, p.field, p.message) for p in problems]


def validate_content(
    skills: Sequence[Sourced[SkillItemSpec]],
    bundles: Sequence[Sourced[LessonBundle]],
    picture_ids: AbstractSet[str] | None,
    *,
    require_narration: bool = True,
    lexicon: Lexicon | None = None,
    require_lexicon: bool = True,
) -> tuple[ContentIssue, ...]:
    """Check everything that spans items. Per-item format errors are caught when parsing.

    ``picture_ids`` are the ids in the picture manifest; ``None`` means the manifest could not be
    read (reported by the caller), so picture ids are not checked. ``require_narration=False``
    stops a slide without narration from being an error (the other narration rules still run);
    it exists for the period while lessons are being narrated and for tests of other rules.
    ``lexicon`` is the parsed dictionary (``None``: the content has none, nothing is checked);
    ``require_lexicon=False`` stops a German word without a form link from being an error (the
    other lexicon rules still run), for the period while the dictionary is being written.
    """
    issues = [*_check_unique_skills(skills), *_check_prerequisites(skills)]
    issues.extend(_check_lesson_ids(bundles))
    if picture_ids is not None:
        issues.extend(_check_pictures(skills, bundles, picture_ids))
    skills_by_id = {s.item.skill_id: s.item for s in skills}
    for entry in bundles:
        issues.extend(_check_bundle(entry, skills_by_id, require_narration=require_narration))
    if lexicon is not None:
        issues.extend(_check_lexicon(lexicon, skills, bundles, require_coverage=require_lexicon))
    taught = {sid for b in bundles for sid in b.item.lesson.skill_ids}
    issues.extend(
        warning(s.source, "skill_id", f"skill {s.item.skill_id!r} has no lesson yet")
        for s in skills
        if s.item.skill_id not in taught
    )
    return tuple(issues)
