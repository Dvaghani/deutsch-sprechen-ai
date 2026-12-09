"""Pre-generate and cache the narration audio of one lesson (--lesson ID) or all (--all).

Uses the same voices, cache folder and cache keys as the app, so a warmed cache is used as is.
With Google voices configured every uncached clip is a billed API call: --all must be explicit.
"""

import argparse
import logging
import sys
import time
from pathlib import Path

from app.adapters.db.engine import create_db_engine, create_session_factory, session_scope
from app.adapters.db.repositories import SqlContentRepository
from app.adapters.tts.audio_cache import AudioCache, voice_configuration
from app.adapters.tts.factory import create_speaker
from app.adapters.tts.usage_log import TtsUsageLog
from app.domain.narration import lesson_markups
from app.domain.schemas import Lesson
from app.domain.speech_markup import parse_speech_markup
from app.ports.repositories import NotFoundError
from app.ports.speech import MultilingualSpeaker, SpeechError
from app.settings import Settings, get_settings

LEVELS = ("A1", "A2", "B1", "B2")


def _load_lessons(settings: Settings, lesson_id: str | None) -> list[Lesson]:
    engine = create_db_engine(settings.database_url)
    try:
        with session_scope(create_session_factory(engine)) as session:
            repository = SqlContentRepository(session)
            if lesson_id is not None:
                return [repository.get_lesson(lesson_id)]
            return [lesson for level in LEVELS for lesson in repository.list_lessons(level)]  # type: ignore[arg-type]
    finally:
        engine.dispose()


def _warm(
    markups: tuple[str, ...], cache: AudioCache, speaker: MultilingualSpeaker
) -> tuple[int, int]:
    """Return (generated_clips, already_cached_clips)."""
    generated = cached = 0
    for markup in markups:
        segments = parse_speech_markup(markup)
        if not segments:
            continue
        if cache.path_for_segments(segments).exists():
            cached += 1
            continue
        _, synthesized_segments = cache.get_or_create_segments(segments, speaker)
        if synthesized_segments > 0:
            generated += 1
        else:
            cached += 1
    return generated, cached


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--lesson", help="lesson id, e.g. A1-akk-01")
    target.add_argument("--all", action="store_true", help="every lesson in the database")
    args = parser.parse_args(argv)
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(levelname)s %(name)s: %(message)s")
    try:
        lessons = _load_lessons(settings, args.lesson)
    except NotFoundError as exc:
        print(f"{exc}. Run make migrate and make content-load first.")
        return 1
    markups = tuple(dict.fromkeys(m for lesson in lessons for m in lesson_markups(lesson)))
    usage_log = TtsUsageLog(settings.tts_usage_log_path)
    cache = AudioCache(settings.audio_cache_dir, voice_configuration(settings), usage_log=usage_log)
    started = time.perf_counter()
    try:
        generated, cached = _warm(markups, cache, create_speaker(settings))
    except (SpeechError, OSError) as exc:
        print(f"Synthesis failed: {exc}")
        return 1
    elapsed = time.perf_counter() - started
    print(
        f"{len(lessons)} lesson(s), {len(markups)} clips: {generated} generated, "
        f"{cached} already cached, in {elapsed:.1f} s. Cache: {Path(settings.audio_cache_dir)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
