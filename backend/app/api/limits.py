"""Per-learner daily limits for the public beta, as route dependencies.

Each limit counts one use per request and answers 429 with a friendly sentence when the learner's
day is used up. Nothing is enforced outside public mode.
"""

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request

from app.api.deps import LearnerIdDep, get_daily_quota, get_settings_from_app
from app.domain.quota import DAILY_LIMIT_MESSAGE
from app.settings import Settings


def daily_limit(counter: str, limit_of: Callable[[Settings], int]) -> Callable[..., None]:
    """A dependency counting ``counter`` per learner against the limit ``limit_of(settings)``."""

    def enforce(request: Request, learner_id: LearnerIdDep) -> None:
        settings = get_settings_from_app(request)
        if not settings.public_mode:
            return
        allowed = get_daily_quota(request).try_consume(
            f"{counter}:{learner_id}", limit_of(settings)
        )
        if not allowed:
            raise HTTPException(status_code=429, detail=DAILY_LIMIT_MESSAGE)

    return enforce


LiveTurnLimit = Depends(daily_limit("live_turn", lambda s: s.daily_live_turns_per_learner))
LiveSessionLimit = Depends(daily_limit("live_session", lambda s: s.daily_live_sessions_per_learner))
TutorAskLimit = Depends(daily_limit("tutor_ask", lambda s: s.daily_tutor_asks_per_learner))
SttLimit = Depends(daily_limit("stt", lambda s: s.daily_stt_per_learner))
