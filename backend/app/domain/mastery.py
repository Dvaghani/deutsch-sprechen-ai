"""Mastery updates and spaced review. Pure: no I/O, no clock (the caller passes ``today``).

Rules (all numbers are the named constants below):

* A new skill starts at mastery 0.0 and ladder step 0.
* Correct answer: ``m += gain * (1 - m)``; the gain is ``GAIN_DRILL_GUIDED`` in drill and guided
  practice and ``GAIN_FREE_TALK`` in free talk. If a hint was used the gain is halved.
* Error (any context): ``m -= LOSS_ON_ERROR * m``. Mastery is clamped to [0, 1].
* Review ladder ``REVIEW_LADDER_DAYS``; the state holds the step index, and the interval is
  ``ladder[step]``.

  - Correct without hint ("unprompted"): step + 1 (capped at the last step).
  - Correct with hint ("prompted"): step unchanged.
  - Error: step resets to 0.
  - In all cases ``next_review = today + ladder[step]`` and ``last_seen = today``.
* Several outcomes for one skill on the same day are simply applied in order; each recomputes
  ``next_review`` from ``today``, so the last outcome wins the schedule.
"""

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Literal

from pydantic import AwareDatetime

from app.domain.base import DomainModel
from app.domain.schemas import IdStr, SkillState

PracticeContext = Literal["drill", "guided", "free_talk"]

GAIN_DRILL_GUIDED = 0.15
GAIN_FREE_TALK = 0.25
HINT_GAIN_FACTOR = 0.5
LOSS_ON_ERROR = 0.3
REVIEW_LADDER_DAYS: tuple[int, ...] = (1, 2, 4, 7, 14, 30, 60)
LAST_LADDER_STEP = len(REVIEW_LADDER_DAYS) - 1


class PracticeOutcome(DomainModel):
    """One scored use of a skill by the learner."""

    skill_id: IdStr
    correct: bool
    context: PracticeContext
    hint_used: bool = False
    at: AwareDatetime
    session_id: IdStr


def new_skill_state(skill_id: str) -> SkillState:
    """A skill the learner has not practised yet."""
    return SkillState(skill_id=skill_id)


def interval_days(state: SkillState) -> int:
    """Days until the next review at the state's ladder step."""
    return REVIEW_LADDER_DAYS[state.review_step]


def _gain(outcome: PracticeOutcome) -> float:
    gain = GAIN_FREE_TALK if outcome.context == "free_talk" else GAIN_DRILL_GUIDED
    return gain * HINT_GAIN_FACTOR if outcome.hint_used else gain


def _next_mastery(mastery: float, outcome: PracticeOutcome) -> float:
    if outcome.correct:
        updated = mastery + _gain(outcome) * (1.0 - mastery)
    else:
        updated = mastery - LOSS_ON_ERROR * mastery
    return min(1.0, max(0.0, updated))


def _next_step(step: int, outcome: PracticeOutcome) -> int:
    if not outcome.correct:
        return 0
    if outcome.hint_used:
        return step
    return min(step + 1, LAST_LADDER_STEP)


def apply_outcome(state: SkillState, outcome: PracticeOutcome, today: date) -> SkillState:
    """Return the state after ``outcome``. Raises ``ValueError`` for a different skill."""
    if outcome.skill_id != state.skill_id:
        raise ValueError(
            f"outcome is for skill {outcome.skill_id!r}, state is for {state.skill_id!r}"
        )
    step = _next_step(state.review_step, outcome)
    return state.model_copy(
        update={
            "mastery": _next_mastery(state.mastery, outcome),
            "review_step": step,
            "last_seen": today,
            "next_review": today + timedelta(days=REVIEW_LADDER_DAYS[step]),
        }
    )


def apply_outcomes(
    state: SkillState, outcomes: Iterable[PracticeOutcome], today: date
) -> SkillState:
    """Apply ``outcomes`` in the given order."""
    for outcome in outcomes:
        state = apply_outcome(state, outcome, today)
    return state
