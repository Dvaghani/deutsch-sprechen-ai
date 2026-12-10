"""FastAPI application factory."""

import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from app.adapters.audio.runtime import AudioRuntime
from app.adapters.audio.settings_file import AudioChoicesStore
from app.adapters.db.engine import create_db_engine, create_session_factory
from app.adapters.llm.choices import create_live_llm_choices
from app.adapters.llm.factory import create_llm
from app.adapters.stt.ctc_models import create_phoneme_scorer
from app.adapters.stt.factory import create_stt
from app.adapters.tts.budget import TtsBudget
from app.adapters.tts.factory import CachingSpeakerFactory
from app.adapters.tts.usage_log import TtsUsageLog
from app.api import (
    audio_settings,
    exercises,
    health,
    lessons,
    lexicon,
    live,
    narration,
    progress,
    speech,
    stt,
    tutor,
)
from app.api.deps import LEARNER_ID_HEADER
from app.api.lexicon import build_lexicon_payload
from app.api.static import mount_frontend
from app.domain.quota import DailyQuota
from app.ports.llm import AsyncCloseable, LlmChoices, LLMClient
from app.ports.speech import CandidateScorer, MultilingualSpeaker, SpeechToText
from app.settings import Settings, get_settings

logger = logging.getLogger(__name__)


def configure_logging(settings: Settings) -> None:
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


SpeakerFactory = Callable[[Settings], MultilingualSpeaker]
SttFactory = Callable[[Settings], SpeechToText]
LLMFactory = Callable[[Settings], LLMClient]
LlmChoicesFactory = Callable[[Settings], LlmChoices]
DrillScorerFactory = Callable[[Settings], CandidateScorer]


def _default_stt_factory(settings: Settings) -> SpeechToText:
    return create_stt(settings.stt_backend, settings)


def _build_llm(settings: Settings, factory: LLMFactory) -> LLMClient | None:
    """Build the LLM client once. If it cannot be built, the app still serves lessons and the
    tutor endpoint answers 503."""
    try:
        return factory(settings)
    except Exception:  # startup boundary: log it, keep the rest of the app available
        logger.exception("Could not build the LLM client; AI tutor is disabled")
        return None


async def _close_llms(*clients: LLMClient | None) -> None:
    """Release the connection pools of LLM clients that hold one (each client once)."""
    seen: set[int] = set()
    for client in clients:
        if isinstance(client, AsyncCloseable) and id(client) not in seen:
            seen.add(id(client))
            await client.aclose()


def _build_live_choices(
    settings: Settings, factory: LLMFactory | None, choices_factory: LlmChoicesFactory
) -> LlmChoices | None:
    """Build the live tutor's model registry once (or a one-model registry from ``factory``)."""
    try:
        if factory is not None:
            return LlmChoices.single(factory(settings))
        return choices_factory(settings)
    except Exception:  # startup boundary: log it, keep the rest of the app available
        logger.exception("Could not build the live LLM clients; the live tutor is scripted")
        return None


def _build_drill_scorer(settings: Settings, factory: DrillScorerFactory) -> CandidateScorer | None:
    """Load the phoneme drill checker once. Without it (switched off, model or espeak-ng
    missing) the app still works: drills grade the transcript instead."""
    if settings.drill_checker == "off":
        return None
    started = time.perf_counter()
    try:
        scorer = factory(settings)
    except Exception as exc:  # startup boundary: log it, keep the app available
        logger.warning("drill checker disabled: %s", exc)
        return None
    logger.info("Drill checker loaded in %.1f s", time.perf_counter() - started)
    return scorer


def create_app(
    settings: Settings | None = None,
    *,
    speaker_factory: SpeakerFactory | None = None,
    stt_factory: SttFactory = _default_stt_factory,
    llm_factory: LLMFactory = create_llm,
    live_llm_factory: LLMFactory | None = None,
    live_llm_choices_factory: LlmChoicesFactory = create_live_llm_choices,
    drill_scorer_factory: DrillScorerFactory = create_phoneme_scorer,
) -> FastAPI:
    settings = settings or get_settings()
    speaker_factory = speaker_factory or CachingSpeakerFactory()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings)
        engine = create_db_engine(settings.database_url)
        app.state.session_factory = create_session_factory(engine)
        app.state.settings = settings
        app.state.learner_id = settings.learner_id
        # In-memory, one process: the daily counters reset when the server restarts.
        daily_quota = DailyQuota()
        app.state.daily_quota = daily_quota
        app.state.tts_budget = TtsBudget(
            daily_quota, settings.daily_tts_chars_global, enabled=settings.public_mode
        )
        app.state.drill_unsure_margin = settings.drill_unsure_margin_nats
        usage_log = TtsUsageLog(settings.tts_usage_log_path)
        app.state.tts_usage_log = usage_log
        # Load the learner dictionary once at startup.
        app.state.lexicon_payload = await run_in_threadpool(
            build_lexicon_payload, settings.content_dir
        )
        # Heavy models: loaded once here, in a thread so startup does not block the event loop.
        runtime = AudioRuntime(
            settings,
            speaker_factory=speaker_factory,
            stt_factory=stt_factory,
            store=AudioChoicesStore(settings.audio_settings_path),
            usage_log=usage_log,
        )
        await run_in_threadpool(runtime.start)
        app.state.audio_runtime = runtime
        app.state.llm = _build_llm(settings, llm_factory)
        live_choices = await run_in_threadpool(
            _build_live_choices, settings, live_llm_factory, live_llm_choices_factory
        )
        app.state.live_llm_choices = live_choices
        app.state.live_llm = live_choices.default if live_choices is not None else None
        app.state.drill_scorer = await run_in_threadpool(
            _build_drill_scorer, settings, drill_scorer_factory
        )
        logger.info("Application started")
        yield
        live_clients = live_choices.clients() if live_choices is not None else ()
        await _close_llms(app.state.llm, *live_clients)
        engine.dispose()
        logger.info("Application stopped")

    app = FastAPI(title="German Tutor Brain", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type", "If-None-Match", LEARNER_ID_HEADER],
    )
    app.include_router(health.router)
    app.include_router(audio_settings.router)
    app.include_router(lessons.router)
    app.include_router(lexicon.router)
    app.include_router(narration.router)
    app.include_router(exercises.router)
    app.include_router(progress.router)
    app.include_router(speech.router)
    app.include_router(speech.say_router)
    app.include_router(stt.router)
    app.include_router(tutor.router)
    app.include_router(live.router)
    # Last, so that the /api routes above take precedence over the catch-all static mount.
    mount_frontend(app, settings.frontend_dist_dir)
    return app


app = create_app()
