"""Level guard, markdown stripping, narration-style and praise checks for live tutor speech.

Pure domain logic, no I/O. Every German sentence the tutor speaks must:
1. Contain no markdown formatting (bold, italics, code ticks, headings, bullets).
2. Be valid speech markup (``{de:...}``) and pass ``narration_style_issues`` (German only as whole
   sentences at sentence boundaries).
3. Use only German surface forms taught up to and including the current lesson, plus a small
   allowlist of basic German function/classroom words.
4. Never praise a wrong answer with misleading phrases like "Fast richtig!" or "Almost right!".
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from app.domain.conductor import ShowVisualAction, TutorAction
from app.domain.content import LessonBundle, SkillItemSpec
from app.domain.lexicon_usage import SourcedItem, german_texts, is_skipped_token
from app.domain.schemas import CEFR_ORDER
from app.domain.speech_markup import (
    SpeechMarkupError,
    narration_style_issues,
    parse_speech_markup,
)
from app.domain.text import tokenize

# Small allowlist of basic A1 German function words and brief classroom utterances that are safe
# in any level even before a dedicated lesson introduces them.
FUNCTION_WORD_ALLOWLIST: frozenset[str] = frozenset(
    {
        # Affirmations, politeness, greetings
        "ja",
        "nein",
        "bitte",
        "danke",
        "hallo",
        "tschüss",
        "okay",
        "gut",
        "sehr",
        "super",
        "prima",
        "richtig",
        "genau",
        "toll",
        "perfekt",
        "klasse",
        # Pronouns & articles
        "ich",
        "du",
        "er",
        "sie",
        "es",
        "wir",
        "ihr",
        "der",
        "die",
        "das",
        "den",
        "dem",
        "ein",
        "eine",
        "einen",
        "einem",
        "einer",
        "kein",
        "keine",
        "keinen",
        "mein",
        "meine",
        "meinen",
        "dein",
        "deine",
        "deinen",
        # Core verbs (sein, haben)
        "bin",
        "bist",
        "ist",
        "sind",
        "seid",
        "habe",
        "hast",
        "hat",
        "haben",
        "habt",
        # Question words, connectors, negation, basic adverbs
        "was",
        "wer",
        "wen",
        "wie",
        "wo",
        "warum",
        "und",
        "oder",
        "aber",
        "auch",
        "nicht",
        "noch",
        "mal",
        "einmal",
        "jetzt",
        "hier",
        "da",
        "so",
        "zu",
        "in",
        "im",
        "mit",
        "für",
        "auf",
        "an",
        "am",
        "von",
        "aus",
        "bei",
        "nach",
        "alles",
        "etwas",
        "nichts",
        "mehr",
        "weiter",
        "fertig",
    }
)

_MARKDOWN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\*\*[^*]+\*\*"),
    re.compile(r"__[^_]+__"),
    re.compile(r"(?<!\*)\*(?!\s)[^*\n]+(?<!\s)\*(?!\*)"),
    re.compile(r"`[^`]+`"),
    re.compile(r"(?m)^\s*#{1,6}\s+"),
    re.compile(r"(?m)^\s*[-*]\s+\S"),
    re.compile(r"\[[^\]]+\]\([^)]+\)"),
)

_MISLEADING_PRAISE_RE = re.compile(
    r"^\s*(?:"
    r"fast\s+richtig|"
    r"almost\s+(?:right|correct|there)|"
    r"very\s+close|"
    r"so\s+close|"
    r"great\s+job|"
    r"well\s+done|"
    r"perfect|"
    r"excellent|"
    r"exactly\s+right|"
    r"that['\u2019]?s\s+right|"
    r"richtig|"
    r"genau|"
    r"perfekt|"
    r"super|"
    r"prima"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _SimpleSourced[T]:
    source: str
    item: T


@dataclass(frozen=True)
class SpeechGuardResult:
    """Result of validating one tutor spoken reply (or one sentence of it)."""

    ok: bool
    issues: tuple[str, ...]
    disallowed_words: tuple[str, ...]


def has_markdown(text: str) -> bool:
    """True when ``text`` contains markdown formatting that must never reach TTS."""
    return any(pattern.search(text) is not None for pattern in _MARKDOWN_PATTERNS)


def strip_markdown(text: str) -> str:
    """Remove common markdown syntax cleanly while preserving spoken words and ``{de:...}``."""
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__([^_]+)__", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\*)\*(?!\s)([^*\n]+?)(?<!\s)\*(?!\*)", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"(?m)^\s*#{1,6}\s+", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*[-*]\s+", "", cleaned)
    return " ".join(cleaned.split())


def has_misleading_praise(say: str) -> bool:
    """True when a reply starts with misleading praise (e.g. 'Fast richtig!', 'Almost right!')."""
    plain = re.sub(r"\{(?:de|en):([^}]*)\}", r"\1", say).strip()
    return _MISLEADING_PRAISE_RE.search(plain) is not None


def build_allowed_vocab(
    skills: Sequence[SkillItemSpec],
    bundles: Sequence[LessonBundle],
    target_lesson_id: str,
) -> frozenset[str]:
    """Return every non-wrong German surface form used in lessons up to and including
    ``target_lesson_id`` in curriculum order."""
    skill_order = {spec.skill_id: spec.order for spec in skills}

    def _lesson_key(bundle: LessonBundle) -> tuple[int, int, str]:
        lesson = bundle.lesson
        min_order = min((skill_order.get(sid, 10**9) for sid in lesson.skill_ids), default=10**9)
        return (CEFR_ORDER[lesson.level], min_order, lesson.lesson_id)

    ordered_bundles = sorted(bundles, key=_lesson_key)
    selected_bundles: list[LessonBundle] = []
    target_found = False
    for bundle in ordered_bundles:
        selected_bundles.append(bundle)
        if bundle.lesson.lesson_id == target_lesson_id:
            target_found = True
            break

    if not target_found:
        # Unknown lesson id: fall back to whatever bundles were provided so caller still has forms.
        selected_bundles = list(ordered_bundles)

    selected_skill_ids = {sid for b in selected_bundles for sid in b.lesson.skill_ids}
    selected_skills = [spec for spec in skills if spec.skill_id in selected_skill_ids]

    sourced_skills: list[SourcedItem[SkillItemSpec]] = [
        _SimpleSourced(spec.skill_id, spec) for spec in selected_skills
    ]
    sourced_bundles: list[SourcedItem[LessonBundle]] = [
        _SimpleSourced(b.lesson.lesson_id, b) for b in selected_bundles
    ]

    forms: set[str] = set()
    for entry in german_texts(sourced_skills, sourced_bundles):
        if entry.wrong:
            continue
        for token in tokenize(entry.text):
            if not is_skipped_token(token):
                forms.add(token)
    return frozenset(forms)


def check_tutor_speech(
    say: str,
    allowed_vocab: Collection[str],
    *,
    last_answer_wrong: bool = False,
) -> SpeechGuardResult:
    """Validate tutor speech against markdown, markup, narration style, level vocab, and praise."""
    issues: list[str] = []
    disallowed: list[str] = []

    if has_markdown(say):
        issues.append("contains markdown formatting (no **bold**, *italics*, backticks or lists)")

    try:
        segments = parse_speech_markup(say)
    except SpeechMarkupError as exc:
        issues.append(f"malformed speech markup: {exc}")
        return SpeechGuardResult(ok=False, issues=tuple(issues), disallowed_words=())

    if not segments:
        issues.append("spoken reply is empty")
        return SpeechGuardResult(ok=False, issues=tuple(issues), disallowed_words=())

    for style_issue in narration_style_issues(say):
        issues.append(f"narration style: {style_issue}")

    permitted = set(allowed_vocab) | FUNCTION_WORD_ALLOWLIST
    seen_disallowed: set[str] = set()
    for segment in segments:
        if segment.language != "de":
            continue
        for token in tokenize(segment.text):
            if is_skipped_token(token):
                continue
            if token not in permitted and token not in seen_disallowed:
                seen_disallowed.add(token)
                disallowed.append(token)

    if disallowed:
        issues.append(
            "uses German words outside the taught vocabulary: " + ", ".join(disallowed[:8])
        )

    if last_answer_wrong and has_misleading_praise(say):
        issues.append(
            "starts with misleading praise for a wrong answer (do not say 'Fast richtig!' or "
            "'Almost right!')"
        )

    return SpeechGuardResult(
        ok=not issues,
        issues=tuple(issues),
        disallowed_words=tuple(disallowed),
    )


class SentenceBuffer:
    """Incrementally splits streamed speech-markup text into complete sentences.

    Respects ``{de:...}`` braces so a sentence boundary inside a ``{de:...}`` tag closes with the
    tag ``}`` before being emitted.
    """

    def __init__(self) -> None:
        self._buf = ""

    def push(self, delta: str) -> list[str]:
        """Append ``delta`` and return any complete sentences now ready."""
        if not delta:
            return []
        self._buf += delta
        return self._drain_complete()

    def flush(self) -> list[str]:
        """Emit any trailing buffered text at end of stream."""
        remaining = self._buf.strip()
        self._buf = ""
        return [remaining] if remaining else []

    def _drain_complete(self) -> list[str]:
        sentences: list[str] = []
        while True:
            split_at = self._find_boundary(self._buf)
            if split_at is None:
                break
            head = self._buf[:split_at].strip()
            self._buf = self._buf[split_at:].lstrip()
            if head:
                sentences.append(head)
        return sentences

    @staticmethod
    def _find_boundary(text: str) -> int | None:
        depth = 0
        length = len(text)
        for idx, ch in enumerate(text):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
                if (
                    depth == 0
                    and idx > 0
                    and text[idx - 1] in ".!?"
                    and idx + 1 < length
                    and text[idx + 1].isspace()
                ):
                    return idx + 1
            elif depth == 0 and ch in ".!?" and idx + 1 < length and text[idx + 1].isspace():
                return idx + 1
        return None


def visual_issues(visual: ShowVisualAction, allowed_vocab: Collection[str]) -> tuple[str, ...]:
    """Why a tutor-made table or example list must not be shown (empty when it is fine).

    German (table cells, example sentences) must use taught words only, like spoken German.
    """
    issues: list[str] = []
    english = [visual.title, *visual.columns, *(r.label or "" for r in visual.rows)]
    english += [ex.en for ex in visual.examples]
    german = [cell for row in visual.rows for cell in row.cells]
    german += [ex.de for ex in visual.examples]
    if any(has_markdown(text) for text in (*english, *german)):
        issues.append("contains markdown")
    if visual.kind == "table":
        if not visual.columns or not visual.rows:
            issues.append("a table needs columns and rows")
        elif any(len(row.cells) != len(visual.columns) for row in visual.rows):
            issues.append("every table row needs one cell per column")
    elif not visual.examples:
        issues.append("an example list needs examples")
    disallowed = _disallowed_tokens(german, allowed_vocab)
    if disallowed:
        issues.append("uses German words outside the taught vocabulary: " + ", ".join(disallowed))
    return tuple(issues)


def keep_level_safe_visuals(
    actions: Sequence[TutorAction], allowed_vocab: Collection[str]
) -> tuple[tuple[TutorAction, ...], int]:
    """Drop visuals with issues and keep only the last good one; return actions and drop count."""
    good_visuals = [
        a
        for a in actions
        if isinstance(a, ShowVisualAction) and not visual_issues(a, allowed_vocab)
    ]
    keep = good_visuals[-1] if good_visuals else None
    kept: list[TutorAction] = [
        _without_stray_highlights(a) if a is keep else a
        for a in actions
        if not isinstance(a, ShowVisualAction) or a is keep
    ]
    dropped = sum(isinstance(a, ShowVisualAction) for a in actions) - (keep is not None)
    return tuple(kept), dropped


def _without_stray_highlights(action: TutorAction) -> TutorAction:
    if not isinstance(action, ShowVisualAction):
        return action
    examples = tuple(
        ex
        if ex.highlight is None or ex.highlight.casefold() in ex.de.casefold()
        else ex.model_copy(update={"highlight": None})
        for ex in action.examples
    )
    return action.model_copy(update={"examples": examples})


def _disallowed_tokens(texts: Sequence[str], allowed_vocab: Collection[str]) -> list[str]:
    permitted = set(allowed_vocab) | FUNCTION_WORD_ALLOWLIST
    found: list[str] = []
    for text in texts:
        for token in tokenize(text):
            if not is_skipped_token(token) and token not in permitted and token not in found:
                found.append(token)
    return found[:8]
