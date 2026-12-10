"""Shared request dependencies: things built once at startup and kept on ``app.state``."""

import re
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.adapters.audio.runtime import AudioRuntime
from app.adapters.db.engine import SessionFactory, session_scope
from app.adapters.db.repositories import SqlLearnerRepository
from app.adapters.tts.audio_cache import AudioCache
from app.adapters.tts.budget import TtsBudget
from app.adapters.tts.usage_log import TtsUsageLog
from app.domain.quota import DailyQuota
from app.domain.schemas import Learner
from app.ports.llm import LlmChoices, LLMClient
from app.ports.repositories import AlreadyExistsError, NotFoundError
from app.ports.speech import CandidateScorer, MultilingualSpeaker, SpeechToText
from app.settings import Settings

DEFAULT_NATIVE_LANGUAGE = "en"
LEARNER_ID_HEADER = "X-Learner-Id"
# One anonymous learner per browser: the front end makes "web-" plus 32 hex characters once.
BROWSER_LEARNER_ID_PATTERN = re.compile(r"web-[0-9a-f]{32}")


def get_session_factory(request: Request) -> SessionFactory:
    factory: SessionFactory = request.app.state.session_factory
    return factory


def get_session(request: Request) -> Iterator[Session]:
    """One transaction per request (runs in the thread pool, like the endpoints using it)."""
    factory: SessionFactory = request.app.state.session_factory
    with session_scope(factory) as session:
        yield session


def get_settings_from_app(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_daily_quota(request: Request) -> DailyQuota:
    quota: DailyQuota = request.app.state.daily_quota
    return quota


def get_learner_id(request: Request) -> str:
    """The configured local learner, or in public mode the browser's id from ``X-Learner-Id``.

    Outside public mode the header is ignored, so the local user's data stays under one id.
    """
    if not get_settings_from_app(request).public_mode:
        learner_id: str = request.app.state.learner_id
        return learner_id
    raw = request.headers.get(LEARNER_ID_HEADER)
    if raw is None or BROWSER_LEARNER_ID_PATTERN.fullmatch(raw) is None:
        raise HTTPException(
            status_code=400,
            detail=f"Missing or invalid {LEARNER_ID_HEADER} header (expected web-<32 hex digits>).",
        )
    return raw


def ensure_learner(session: Session, learner_id: str, now: datetime | None = None) -> Learner:
    """Return the learner row, creating it on first use when sign-in is not yet wired."""
    repo = SqlLearnerRepository(session)
    try:
        return repo.get(learner_id)
    except NotFoundError:
        learner = Learner(learner_id=learner_id, native_language=DEFAULT_NATIVE_LANGUAGE)
        try:
            repo.create(learner, now or datetime.now(UTC))
        except AlreadyExistsError:
            return repo.get(learner_id)
        return learner


def get_audio_runtime(request: Request) -> AudioRuntime:
    runtime: AudioRuntime = request.app.state.audio_runtime
    return runtime


def get_audio_cache(request: Request) -> AudioCache:
    """The cache of the current voices; replaced when the voice choice changes."""
    return get_audio_runtime(request).state.cache


def get_tts_usage_log(request: Request) -> TtsUsageLog:
    usage_log: TtsUsageLog = request.app.state.tts_usage_log
    return usage_log


def get_tts_budget(request: Request) -> TtsBudget:
    budget: TtsBudget = request.app.state.tts_budget
    return budget


def get_speaker(request: Request) -> MultilingualSpeaker | None:
    """The speaker built at startup (within the public daily voice budget), or ``None``."""
    return get_tts_budget(request).wrap(get_audio_runtime(request).state.speaker)


def get_stt(request: Request) -> SpeechToText | None:
    """The speech-to-text model built at startup, or ``None`` when it could not be built."""
    return get_audio_runtime(request).state.stt


def get_llm(request: Request) -> LLMClient | None:
    """The LLM client built at startup, or ``None`` when it could not be built."""
    llm: LLMClient | None = request.app.state.llm
    return llm


def get_live_llm(request: Request) -> LLMClient | None:
    """The streaming LLM client for live conversational lessons, or ``None`` if unavailable."""
    llm: LLMClient | None = request.app.state.live_llm
    return llm


def get_live_llm_choices(request: Request) -> LlmChoices | None:
    """The live tutor's selectable models, or ``None`` if the live LLM could not be built."""
    choices: LlmChoices | None = request.app.state.live_llm_choices
    return choices


def get_drill_scorer(request: Request) -> CandidateScorer | None:
    """The phoneme drill checker loaded at startup, or ``None`` when disabled or unavailable."""
    scorer: CandidateScorer | None = request.app.state.drill_scorer
    return scorer


def get_drill_unsure_margin(request: Request) -> float:
    margin: float = request.app.state.drill_unsure_margin
    return margin


AudioRuntimeDep = Annotated[AudioRuntime, Depends(get_audio_runtime)]
SessionFactoryDep = Annotated[SessionFactory, Depends(get_session_factory)]
SessionDep = Annotated[Session, Depends(get_session)]
LearnerIdDep = Annotated[str, Depends(get_learner_id)]
AudioCacheDep = Annotated[AudioCache, Depends(get_audio_cache)]
TtsBudgetDep = Annotated[TtsBudget, Depends(get_tts_budget)]
SettingsDep = Annotated[Settings, Depends(get_settings_from_app)]
TtsUsageLogDep = Annotated[TtsUsageLog, Depends(get_tts_usage_log)]
SpeakerDep = Annotated[MultilingualSpeaker | None, Depends(get_speaker)]
SttDep = Annotated[SpeechToText | None, Depends(get_stt)]
LLMDep = Annotated[LLMClient | None, Depends(get_llm)]
LiveLLMDep = Annotated[LLMClient | None, Depends(get_live_llm)]
LiveLlmChoicesDep = Annotated[LlmChoices | None, Depends(get_live_llm_choices)]
DrillScorerDep = Annotated[CandidateScorer | None, Depends(get_drill_scorer)]
DrillUnsureMarginDep = Annotated[float, Depends(get_drill_unsure_margin)]
