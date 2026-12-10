"""Error patterns: grouping, counting, and the "resolved" rule. Pure: no I/O, no clock.

Grouping key. An error with a ``pattern_id`` belongs to that pattern. Otherwise the id is derived
from ``(category, subtype, rule_id)`` by ``derive_pattern_id``: ``pat-<category>-<subtype slug>``
plus ``-<rule_id slug>`` when there is a rule. A slug is the lower-cased text with every run of
characters outside ``[a-z0-9]`` replaced by one hyphen, so the id is stable and id-safe. Slugging
is lossy ("a.b" and "a-b" collide); that is acceptable because curated ids use one separator.

Recording an error: ``count + 1``, ``last_seen = today``, streak reset to 0,
``seen_in_free_talk`` cleared, status ``active`` (a resolved pattern that recurs reopens).

Session close-out (``apply_session_result``): a session counts as a *correct session* for a pattern
if the learner used the target correctly at least once in it AND made no error of that pattern in
it. A correct session adds 1 to the streak (at most once per ``session_id``) and sets
``seen_in_free_talk`` if any correct use was in free talk. A session with an error changes nothing
here (recording the error already reset the streak); a session that did not exercise the pattern
changes nothing.

Status: ``resolved`` iff streak >= ``RESOLVE_STREAK_SESSIONS`` and ``seen_in_free_talk``; else
``improving`` if streak >= 1; else ``active``. Because an error resets both, the free-talk
requirement applies to the current streak.
"""

import re
from collections.abc import Mapping
from datetime import date

from app.domain.mastery import PracticeContext
from app.domain.schemas import ErrorRecord, Pattern, PatternStatus

RESOLVE_STREAK_SESSIONS = 3

_NON_SLUG = re.compile(r"[^a-z0-9]+")


def _slug(text: str) -> str:
    return _NON_SLUG.sub("-", text.lower()).strip("-")


def derive_pattern_id(category: str, subtype: str, rule_id: str | None) -> str:
    """Deterministic pattern id for errors that carry none. See the module docstring."""
    parts = ["pat", _slug(category), _slug(subtype)]
    if rule_id:
        parts.append(_slug(rule_id))
    return "-".join(part for part in parts if part)


def pattern_id_for(error: ErrorRecord) -> str:
    """The pattern an error belongs to: its own ``pattern_id`` or the derived one."""
    return error.pattern_id or derive_pattern_id(error.category, error.subtype, error.rule_id)


def plain_label(pattern: Pattern) -> str:
    """Short plain-words name of a pattern for the learner, e.g. subtype
    ``question.formal-w-question`` becomes "Formal W-question" (the frontend's
    ``focusChipLabel`` follows the same rule). Without a subtype, the description is used."""
    subtype = (pattern.subtype or "").strip()
    if not subtype:
        return pattern.description
    segments = [segment for segment in subtype.split(".") if segment]
    last_words = _words(segments[-1]) if segments else _words(subtype)
    words = (
        [*_words(segments[-2]), *last_words]
        if len(last_words) == 1 and len(segments) >= 2
        else last_words
    )
    label = " ".join(_join_single_letters(words))
    return label[:1].upper() + label[1:]


def _words(text: str) -> list[str]:
    return [word for word in re.split(r"[-_\s]+", text) if word]


def _join_single_letters(words: list[str]) -> list[str]:
    """``["w", "question"]`` becomes ``["W-question"]``: a lone letter never stands alone."""
    out: list[str] = []
    idx = 0
    while idx < len(words):
        word = words[idx]
        if len(word) == 1 and idx + 1 < len(words):
            out.append(f"{word.upper()}-{words[idx + 1]}")
            idx += 2
        else:
            out.append(word)
            idx += 1
    return out


def default_description(error: ErrorRecord) -> str:
    return f"Recurring {error.category} error: {error.subtype}"


def derive_status(correct_streak_sessions: int, seen_in_free_talk: bool) -> PatternStatus:
    if correct_streak_sessions >= RESOLVE_STREAK_SESSIONS and seen_in_free_talk:
        return "resolved"
    if correct_streak_sessions >= 1:
        return "improving"
    return "active"


def record_error(
    pattern: Pattern | None,
    error: ErrorRecord,
    today: date,
    description: str | None = None,
) -> Pattern:
    """Count ``error`` into ``pattern`` (``None`` creates it). Raises ``ValueError`` if the
    error does not belong to the given pattern."""
    pattern_id = pattern_id_for(error)
    if pattern is None:
        return Pattern(
            pattern_id=pattern_id,
            description=description or default_description(error),
            count=1,
            first_seen=today,
            last_seen=today,
            rule_id=error.rule_id,
            category=error.category,
            subtype=error.subtype,
        )
    if pattern.pattern_id != pattern_id:
        raise ValueError(f"error belongs to {pattern_id!r}, not to {pattern.pattern_id!r}")
    return pattern.model_copy(
        update={
            "count": pattern.count + 1,
            "last_seen": max(today, pattern.last_seen),
            "correct_streak_sessions": 0,
            "seen_in_free_talk": False,
            "status": "active",
        }
    )


def apply_session_result(
    pattern: Pattern,
    session_id: str,
    correct_uses_by_context: Mapping[PracticeContext, int],
    had_error: bool,
) -> Pattern:
    """Close out ``session_id`` for ``pattern``. Idempotent per session. See module docstring."""
    if had_error or pattern.last_closed_session_id == session_id:
        return pattern
    if sum(correct_uses_by_context.values()) <= 0:
        return pattern
    streak = pattern.correct_streak_sessions + 1
    in_free_talk = pattern.seen_in_free_talk or correct_uses_by_context.get("free_talk", 0) > 0
    return pattern.model_copy(
        update={
            "correct_streak_sessions": streak,
            "seen_in_free_talk": in_free_talk,
            "status": derive_status(streak, in_free_talk),
            "last_closed_session_id": session_id,
        }
    )
