"""Session-start plan. Pure: no I/O, no clock (the caller passes ``today``).

Order of the plan:

1. Resume: ``stopped_at`` of the most recent session summary (latest ``date``, ties broken by
   ``session_id``); ``None`` when there are no sessions.
2. Warm-up: up to ``WARMUP_MAX_PATTERNS`` (3) patterns whose status is not ``resolved``, ranked by
   ``count * 0.5 ** (days_since_last_seen / WARMUP_HALF_LIFE_DAYS)`` (descending; negative ages
   count as 0 days). Ties: more recent ``last_seen``, then ``pattern_id``. Fewer than 3 patterns
   give however many exist.
3. Due reviews: skills with ``next_review <= today``, most overdue first, then lowest mastery,
   then ``skill_id``. Skills never practised have no ``next_review`` and are not due.
4. New item: the first curriculum item (by ``order``, then ``skill_id``) that the learner has not
   started (no state, or mastery 0 and never seen), whose prerequisites ALL have mastery
   ``>= PREREQ_MASTERY`` (a missing state counts as 0), and, when ``max_level`` is given, whose
   level is at or below it. ``None`` if none qualifies.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from app.domain.curriculum import SkillItem
from app.domain.schemas import CEFR_ORDER, CefrLevel, Pattern, SessionSummary, SkillState, StoppedAt

PREREQ_MASTERY = 0.7
WARMUP_MAX_PATTERNS = 3
WARMUP_HALF_LIFE_DAYS = 7.0


@dataclass(frozen=True)
class SessionPlan:
    resume: StoppedAt | None
    warmup: tuple[Pattern, ...]
    due_reviews: tuple[SkillState, ...]
    new_item: SkillItem | None


def warmup_score(pattern: Pattern, today: date) -> float:
    age_days = max(0, (today - pattern.last_seen).days)
    return float(pattern.count * 0.5 ** (age_days / WARMUP_HALF_LIFE_DAYS))


def select_resume(sessions: Sequence[SessionSummary]) -> StoppedAt | None:
    if not sessions:
        return None
    latest = max(sessions, key=lambda s: (s.date, s.session_id))
    return latest.stopped_at


def select_warmup(patterns: Sequence[Pattern], today: date) -> tuple[Pattern, ...]:
    active = [p for p in patterns if p.status != "resolved"]
    # Sort in two stable passes: pattern_id ascending, then score and last_seen descending.
    active.sort(key=lambda p: p.pattern_id)
    active.sort(key=lambda p: (warmup_score(p, today), p.last_seen), reverse=True)
    return tuple(active[:WARMUP_MAX_PATTERNS])


def select_due_reviews(states: Sequence[SkillState], today: date) -> tuple[SkillState, ...]:
    due = [s for s in states if s.next_review is not None and s.next_review <= today]
    due.sort(key=lambda s: (s.next_review, s.mastery, s.skill_id))
    return tuple(due)


def _is_started(state: SkillState | None) -> bool:
    return state is not None and not (state.mastery == 0.0 and state.last_seen is None)


def select_new_item(
    curriculum: Sequence[SkillItem],
    states: Mapping[str, SkillState],
    max_level: CefrLevel | None = None,
) -> SkillItem | None:
    for item in sorted(curriculum, key=lambda i: (i.order, i.skill_id)):
        if max_level is not None and CEFR_ORDER[item.level] > CEFR_ORDER[max_level]:
            continue
        if _is_started(states.get(item.skill_id)):
            continue
        if all(_mastery_of(states, prereq) >= PREREQ_MASTERY for prereq in item.prerequisites):
            return item
    return None


def _mastery_of(states: Mapping[str, SkillState], skill_id: str) -> float:
    state = states.get(skill_id)
    return state.mastery if state is not None else 0.0


def plan_session_start(
    *,
    today: date,
    sessions: Sequence[SessionSummary],
    patterns: Sequence[Pattern],
    skill_states: Sequence[SkillState],
    curriculum: Sequence[SkillItem],
    max_level: CefrLevel | None = None,
) -> SessionPlan:
    """Build the ordered session-start plan from stored learner data and the curriculum."""
    states = {s.skill_id: s for s in skill_states}
    return SessionPlan(
        resume=select_resume(sessions),
        warmup=select_warmup(patterns, today),
        due_reviews=select_due_reviews(skill_states, today),
        new_item=select_new_item(curriculum, states, max_level),
    )
